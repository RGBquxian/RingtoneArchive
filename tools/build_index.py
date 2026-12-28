# -*- coding: utf-8 -*-
"""扫描指定素材库，只读压缩包目录，生成索引。不修改任何原始文件。

输出（index/ 目录）：
  index.json     包级索引：每个 ZIP 一条
  files.jsonl    音频级索引：每条音频一行
  coverage.json  覆盖率统计
"""
import os, re, json, zipfile, collections, datetime, itertools

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

if __package__:
    from .catalog_audio import AUDIO_EXT, decode_zip_filename
else:
    from catalog_audio import AUDIO_EXT, decode_zip_filename

JUNK = {"__macosx", ".ds_store", "thumbs.db", "desktop.ini"}

KIND_ORDER = ["ringtone", "notification", "alarm", "ui", "keytone", "boot",
              "camera", "assistant", "music", "alarm_voice", "app_sound", "other"]
KIND_NAME = {
    "ringtone": "来电铃声", "notification": "通知提示音", "alarm": "闹钟音",
    "ui": "系统UI音效", "keytone": "按键/触感音", "boot": "开机/关机音",
    "camera": "相机音", "assistant": "语音助手", "music": "内置音乐",
    "alarm_voice": "闹钟报时语音", "app_sound": "APP/系统音效", "other": "其他/未归类",
}
# 目录名精确匹配
KIND_DIR_EXACT = {
    "ringtones": "ringtone", "ringtone": "ringtone", "ring": "ringtone", "铃声": "ringtone",
    "振动版铃声": "ringtone", "振动版": "ringtone", "无振动版": "ringtone",
    "notifications": "notification", "notification": "notification", "notif": "notification",
    "alarms": "alarm", "alarm": "alarm", "闹钟": "alarm", "alarmclock": "alarm",
    "ui": "ui", "uisounds": "ui", "ui_sounds": "ui", "systemui": "ui", "sounds": "ui", "sound": "ui",
    "keytone": "keytone", "keytones": "keytone", "keypress": "keytone", "keyboard": "keytone",
    "effect_tick": "keytone", "按键音": "keytone",
    "poweron": "boot", "poweroff": "boot", "bootaudio": "boot", "boot": "boot",
    "startup": "boot", "shutdown": "boot", "开机": "boot", "关机": "boot",
    "camera": "camera", "相机": "camera",
    "bixby": "assistant", "语音": "assistant", "助手": "assistant", "语音助手": "assistant",
    "小布": "assistant", "小布助手": "assistant", "小艺": "assistant", "siri": "assistant",
    "voice": "assistant", "folax": "assistant", "bixby 语音": "assistant",
    "music": "music", "内置音乐": "music", "背景音乐": "music", "选择背景音乐": "music",
    "闹钟时间": "alarm_voice",
    "系统app音效": "app_sound", "系统音效": "app_sound", "系统app音效": "app_sound",
}
# 目录名包含匹配（按顺序尝试，长词优先）
KIND_DIR_KEYS = [
    ("alarm_voice", ("闹钟时间",)),
    ("ringtone", ("ringtone", "铃声", "ring_", "动态铃声")),
    ("notification", ("notification", "notif", "通知", "提示音")),
    ("alarm", ("alarm", "闹钟")),
    ("ui", ("uisound", "ui_sound", "systemui", "ui音效", "system_ui", "freedesktop", "sound-icons")),
    ("keytone", ("keytone", "keypress", "keyboard", "按键", "effect_tick", "输入法")),
    ("boot", ("poweron", "poweroff", "bootaudio", "开机", "关机")),
    ("camera", ("camera", "相机")),
    ("assistant", ("bixby", "assistant", "助手", "语音", "tts", "voicepreviews", "小爱", "红魔姬", "魔姬", "鲨鲨酱", "小星", "breeno", "yoyo")),
    ("music", ("音乐",)),
    ("app_sound", ("系统app音效", "系统音效", "app音效", "photos", "相册")),
]
# 文件名前缀/包含（仅在目录无法判断时使用）
KIND_FILE_KEYS = [
    ("notification", ("notification", "notif", "voicemail")),
    ("ringtone", ("ringtone", "ring_", "ring-")),
    ("alarm", ("alarm", "闹钟")),
    ("camera", ("camera", "shutter")),
    ("keytone", ("keytone", "keypress", "effect_tick")),
    ("boot", ("bootaudio", "poweron", "poweroff", "shutaudio", "shutdown", "startup")),
    ("ui", ("ui_", "ui-", "uisound", "screenshot", "locksound", "unlock")),
    ("assistant", ("bixby", "siri", "xiaoyi", "yoyo", "tts")),
]
# 逐条归类可用的最低占比：低于该值视为"整包"粒度（不按条展示类型）
GRANULARITY_MIN_RATIO = 0.5

# 重复/重叠判定：内容指纹 = zip 中央目录里的 CRC32 + 文件字节数（不需要解压，CRC 是 zip 自带的校验值）。
# 两个包共享的指纹数记为 shared；ua/ub 为各自包内去重后的音频数。
# jaccard = shared / (ua + ub - shared)；containment = shared / min(ua, ub)（较小包被对方覆盖的比例）。
OVERLAP_MIN_JACCARD = 0.5      # 显著重叠门槛之一
OVERLAP_MIN_CONTAIN = 0.8      # 显著重叠门槛之二（小包 80% 以上被大包覆盖）
NEAR_DUP_MIN_JACCARD = 0.95    # 近重复门槛：进入 dup_groups 的边
SUBSET_MIN_CONTAIN = 0.98      # 包含关系门槛（除近重复外）
OVERLAP_KINDS = ["identical", "near_duplicate", "subset", "overlap"]  # 包对计数用；subset 含 subset/superset 两种方向

OS_ALIASES = {
    "Android": ["Android"],
    "iOS": ["iOS", "iPhone OS", "iPhoneOS"],
    "iPadOS": ["iPadOS"], "watchOS": ["watchOS"], "visionOS": ["visionOS"], "tvOS": ["tvOS"],
    "macOS": ["macOS", "Mac OS", "MacOS X", "OS X"],
    "Windows Phone": ["Windows Phone"],
    "Windows Mobile": ["Windows Mobile", "Pocket PC", "Windows CE", "Microsoft Smartphone", "Smartphone 2002"],
    "Windows": ["Windows"],
    "Symbian": ["Symbian", "Series 60", "Series 40", "塞班"],
    "Bada": ["Bada OS", "Bada"],
    "Tizen": ["Tizen"], "webOS": ["webOS", "HP webOS"],
    "Palm OS": ["Palm OS", "PalmOS", "Garnet OS"],
    "BlackBerry": ["BlackBerry OS", "BlackBerry"],
    "Firefox OS": ["Firefox OS", "FirefoxOS"], "Sailfish OS": ["Sailfish OS", "Sailfish"],
    "Ubuntu": ["Ubuntu Touch", "Ubuntu"], "MeeGo": ["MeeGo", "Maemo"], "Openmoko": ["Openmoko"],
    "KaiOS": ["KaiOS"], "BeOS": ["BeOS"], "KDE": ["KDE Plasma", "KDE"], "GNOME": ["GNOME"],
    "Debian": ["Debian"], "deepin": ["deepin"], "UOS": ["UOS", "统信"], "openKylin": ["openKylin", "开放麒麟"],
    "MIUI": ["MIUI"], "HyperOS": ["HyperOS", "澎湃OS", "澎湃"],
    "ColorOS": ["ColorOS", "Color OS"], "Color ROM": ["Color ROM"],
    "OxygenOS": ["OxygenOS"], "HydrogenOS": ["HydrogenOS"], "Realme UI": ["Realme UI", "realme UI"],
    "Flyme": ["Flyme"], "EMUI": ["EMUI"], "Magic UI": ["Magic UI", "MagicUI"], "MagicOS": ["MagicOS"],
    "HarmonyOS": ["HarmonyOS", "鸿蒙"], "OpenHarmony": ["OpenHarmony"],
    "One UI": ["One UI", "OneUI", "Samsung One UI"], "Funtouch OS": ["Funtouch OS", "Funtouch", "FuntouchOS"],
    "OriginOS": ["OriginOS"], "HiOS": ["HiOS"], "XOS": ["XOS"], "ZUI": ["ZUI"],
    "VIBE UI": ["VIBE UI", "VIBEUI"], "ZUXOS": ["ZUXOS"], "360OS": ["360OS", "360 OS"],
    "CoolUI": ["CoolUI", "Cool UI"], "EUI": ["EUI"], "JoyUI": ["JoyUI", "Joy UI"],
    "Nubia UI": ["Nubia UI", "努比亚UI"], "RedMagic OS": ["RedMagic OS", "Redmagic OS", "RedMagicOS"],
    "MyOS": ["MyOS"], "Smartisan OS": ["Smartisan OS", "Smartisan"], "Amigo OS": ["Amigo OS", "Amigo", "amigoOS"],
    "Freeme OS": ["Freeme OS"], "YunOS": ["YunOS", "阿里云OS", "AliOS", "云OS"],
    "WaterOS": ["WaterOS"], "HALO UI": ["HALO UI"], "dido OS": ["dido OS"], "CONG OS": ["CONG OS"],
    "FLY OS": ["FLY OS"], "Step AOS": ["Step AOS"], "Jovi": ["Jovi"],
    "IUNI OS": ["IUNI OS"], "NFUI": ["NFUI"], "FOS": ["FOS"], "SudaOS": ["SudaOS"],
    # 补录：此前未收录的系统写法
    "Nothing OS": ["Nothing OS"], "HydrogenOS": ["HydrogenOS", "氢OS"], "OxygenOS": ["OxygenOS", "氧OS"],
    "iQOO UI": ["iQOO UI"], "COOLOS": ["COOLOS", "CoolOS"], "CoolLife UI": ["CoolLife UI"],
    "Journey UI": ["Journey UI"], "MEIOS": ["MEIOS"], "MYUI": ["MYUI"],
    "MiFavor UI": ["MiFavor UI", "MiFavor", "MiFavorUI"], "XUI": ["XUI"], "itel OS": ["itel OS"],
    "OPhone OS": ["OPhone OS", "OPhone"], "InLife UI": ["InLife UI"], "Smile UX": ["Smile UX"],
    "ChangeUI": ["ChangeUI"], "SkyUI": ["SkyUI"], "TencentOS": ["TencentOS"], "tita": ["tita"],
    "Obric UI": ["Obric UI"], "imoo Study OS": ["imoo Study OS"], "CareMe OS": ["CareMe OS"],
    "MiTV OS": ["MiTV OS"], "HomePod Software": ["HomePod Software"], "HomeView Software": ["HomeView Software"],
    "Wear OS": ["Wear OS", "WearOS"], "CyanogenMod": ["CyanogenMod"], "LineageOS": ["LineageOS"],
    "bingo OS": ["bingo OS"], "海客HUI": ["海客HUI"], "点心OS": ["点心OS"], "NebulaAIOS": ["NebulaAIOS"],
    "Sense": ["HTC Sense", "Sense"],
}
_alias_pairs = sorted(((a, c) for c, al in OS_ALIASES.items() for a in al), key=lambda x: -len(x[0]))
OS_RE = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(re.escape(a) for a, _ in _alias_pairs) + r")(?![A-Za-z0-9])", re.IGNORECASE)
ALIAS2CANON = {a.lower(): c for a, c in _alias_pairs}

YEAR_RE = re.compile(r"(?<![0-9A-Za-z])(19[89]\d|20[0-2]\d)(?![0-9A-Za-z])")
YEAR_RANGE_RE = re.compile(r"(?<![0-9A-Za-z])(19[89]\d|20[0-2]\d)\s*(?:年)?\s*[—–\-~至到]\s*(19[89]\d|20[0-2]\d)")

# 根目录散包（没有一级目录）按包名开头推断品牌；这些包名开头就是品牌/机型名。
# brand_source 会标为 "name"，与目录品牌（"dir"）区分开。
BRAND_NAME_RULES = [
    (r"^AGM\b", "AGM"), (r"^Allview\b", "Allview"), (r"^BALMUDA\b", "BALMUDA"),
    (r"^BeOS\b", "Be"), (r"^Celkon\b", "Celkon"), (r"^Elephone\b", "Elephone"),
    (r"^Essential\b", "Essential"), (r"^Explay\b", "Explay"), (r"^Fly\b", "Fly"),
    (r"^GFive\b", "GFive"), (r"^ICE\b", "ICE"), (r"^Jio\b", "Jio"), (r"^Leagoo\b", "Leagoo"),
    (r"^Mudita\b", "Mudita"), (r"^NIU\b", "NIU"), (r"^Neffos\b", "Neffos"),
    (r"^Openmoko\b", "Openmoko"), (r"^Orange$", "Orange"), (r"^Pyongyang\b", "Pyongyang"),
    (r"^Rage\b", "Rage"), (r"^SK\s*telesys\b", "SK Telesys"), (r"^Sailfish\b", "Jolla"),
    (r"^Symphony\b", "Symphony"), (r"^The Light Phone\b", "Light"), (r"^Unihertz\b", "Unihertz"),
    (r"^WAO\b", "WAO"), (r"^YotaPhone\b", "Yota"), (r"^Yu\b", "Yu"),
    (r"^万利达", "万利达"), (r"^乐丰", "乐丰"), (r"^京崎", "京崎"), (r"^任天堂", "任天堂"),
    (r"^凯利通", "凯利通"), (r"^国美", "国美"), (r"^大众", "大众"), (r"^天时达", "天时达"),
    (r"^天语", "天语"), (r"^宇飞来", "宇飞来"), (r"^庚Phone", "庚Phone"), (r"^康佳", "康佳"),
    (r"^柔派", "柔宇"), (r"^格力", "格力"), (r"^现代", "现代"), (r"^糖葫芦", "糖葫芦"),
    (r"^菠萝", "菠萝"), (r"^酷比", "酷比"), (r"^长虹", "长虹"), (r"^阶跃星辰", "阶跃星辰"),
    (r"^青葱", "青葱"),
]
BRAND_NAME_RULES = [(re.compile(p), b) for p, b in BRAND_NAME_RULES]

# 子系列（手表/电视/车机/Home…）：包名里是"系统名 + 子系列 + 自带版本"，
# 该版本属于子系列，不是主系版本，记到 os_line_version，os_version 保持空。
OS_LINE_RULES = [
    ("ColorOS", r"ColorOS\s*Watch\s*[vV]?(\d+(?:\.\d+)*)?", "Watch"),
    ("Flyme", r"Flyme\s*Auto\s*[vV]?(\d+(?:\.\d+)*)?", "Auto"),
    ("Flyme", r"Flyme\s*(?:for\s*)?Watch\s*[vV]?(\d+(?:\.\d+)*)?", "Watch"),
    ("Flyme", r"Flyme\s*Tune", "Tune"),
    ("MIUI", r"MIUI\s*TV", "TV"),
    ("MIUI", r"MIUI\s*Home", "Home"),
    ("XOS", r"XOS\s*Chameleon\s*[vV]?(\d+(?:\.\d+)*)?", "Chameleon"),
    ("KDE", r"KDE\s*Plasma\s*Mobile", "Plasma Mobile"),
    ("Android", r"Android\s+Open\s+Source\s+Project", "AOSP"),
]
# 渠道/素材类：整个包不是某代系统的铃声，而是主题商店、废弃提示音、素材库或测试渠道
OS_CHANNEL_RULES = [
    (r"主题商店", "主题商店"), (r"相册音乐库", "相册音乐库"), (r"废弃提示音", "废弃提示音"),
    (r"设计音效库", "设计音效库"), (r"示例音乐", "示例音乐"), (r"开箱体验音乐", "开箱体验音乐"),
    (r"Ultimate\s+Extras", "Ultimate Extras"), (r"Media\s+Center", "Media Center"),
    (r"漫游", "漫游"), (r"\balpha\b", "alpha"), (r"主题", "主题"),
]
# 版本号前带修饰词的系统：营销名（macOS Sonoma 14）或 Version 字样
OS_VERSION_EXTRA = {
    "macOS": r"(?:Sonoma|Ventura|Monterey|Big\s+Sur|Catalina|Mojave|High\s+Sierra|Sierra|El\s+Capitan|Yosemite|Mavericks|Mountain\s+Lion|Lion|Snow\s+Leopard|Leopard|Tiger)\s+(\d+(?:\.\d+)*)",
    "HomePod Software": r"Version\s+(\d+(?:\.\d+)*)",
}

# ---- 整包再切分：合集型整包按包内一级子目录拆成“子包”（每机型/版本/年份一条）----
# 只对 granularity=package 的包做；命中条件=包名或所在目录带多条目信号（N款/系列/顿号/区间/…）
# 且不是主题/标识/配乐/音效库类；子目录少于 2 个有效目录的不拆。
SPLIT_NAME_PATTERNS = re.compile(
    r"（\d+款）|系列|、|[—–]|▲ 特3|Plus!|Over_the_Horizon|Flyme Tune"
    r"|Windows (?:Media Center|示例音乐|开箱体验音乐|10|8|2000|Phone 7\.X|Phone 8\.X|Mobile 6\.X|Mobile 5\.0)"
    r"|诺基亚N8|漫游 Windows XP|振动版铃声|部分机型硬件提示音|iPod nano"
)
SPLIT_NAME_EXCLUDE_RE = re.compile(r"主题|标识|配乐|音效库|专属$")
SPLIT_NAME_EXCLUDE = {"大众ID系列2978", "系统APP音效（Xperia数字系列）"}
# 不作为子包的顶层目录：系统/应用内部资源目录与包根文件
SPLIT_INTERNAL_RE = re.compile(
    r"(\.(framework|app|bundle|component|plugin|lproj|xpc|service|appex|kext|bundlex?|dylib|bin)$)"
    r"|^com_|^\(root\)$|\.(asset|axbundle|loginPlugin)$", re.I)


def parse_meta(text, name=None):
    out = {"os": None, "year": None, "year_range": None, "os_line": None, "os_line_version": None}
    nm = name if name is not None else text
    m = YEAR_RANGE_RE.search(text)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a <= b:
            out["year_range"] = [a, b]
    years = [int(y) for y in YEAR_RE.findall(text)]
    if years:
        out["year"] = out["year_range"][0] if out["year_range"] else years[0]
    hits = []
    for m in OS_RE.finditer(text):
        canon = ALIAS2CANON.get(m.group(0).lower())
        if not canon:
            continue
        tail = text[m.end(): m.end() + 12]
        vm = re.match(r"\s*[vV]?(?:ersion\s*)?(\d+(?:\.\d+)*)", tail)
        hits.append({"family": canon, "version": vm.group(1) if vm else None,
                     "alias_pos": m.start()})
    if hits:
        withv = [h for h in hits if h["version"]]
        h = withv[0] if withv else hits[0]
        out["os"] = {"family": h["family"], "version": h["version"]}
        fam = h["family"]
        # 版本号前带营销名 / Version 字样
        if out["os"]["version"] is None and fam in OS_VERSION_EXTRA:
            m2 = re.search(OS_VERSION_EXTRA[fam], nm, re.I)
            if m2:
                out["os"]["version"] = m2.group(1)
        # 子系列（手表/电视/车机…）：自带版本记到 os_line_version，不当作主系版本
        for f, rx, line in OS_LINE_RULES:
            if f != fam:
                continue
            m2 = re.search(rx, nm, re.I)
            if m2:
                out["os_line"] = line
                if m2.groups() and m2.group(1):
                    out["os_line_version"] = m2.group(1)
                out["os"]["version"] = None
                break
        # 仍无版本：识别是主题商店/废弃提示音/素材库这类渠道包
        if out["os_line"] is None and out["os"]["version"] is None:
            for rx, label in OS_CHANNEL_RULES:
                if re.search(rx, nm, re.I):
                    out["os_line"] = label
                    break
    return out


def dir_kind(seg):
    k = KIND_DIR_EXACT.get(seg.lower().strip())
    if k:
        return k
    low = seg.lower()
    for kind, keys in KIND_DIR_KEYS:
        for key in keys:
            if key in low:
                return kind
    return None


def file_kind(base):
    low = base.lower()
    for kind, keys in KIND_FILE_KEYS:
        for key in keys:
            if key in low:
                return kind
    return "other"


def classify(iname):
    segs = iname.split("/")[:-1]
    for seg in reversed(segs):
        k = dir_kind(seg)
        if k:
            return k
    return file_kind(iname.rsplit("/", 1)[-1])


def package_key(relative):
    return os.path.normcase(os.path.normpath(relative.replace("\\", "/")))


def existing_ids(directory):
    """相对路径标识包。编号一经使用即保留空位，删除最大编号也不会在下轮复用。"""
    previous = {}
    next_id = 1
    if os.path.isfile(os.path.join(directory, "index.json")):
        old = paths.load_index(directory)
        next_id = max(1, int(old.get("meta", {}).get("next_package_id", 1)))
        seen = set()
        for package in old["packages"]:
            key, pid = package_key(package["path"]), package["id"]
            if key in previous or pid in seen or not re.fullmatch(r"p[0-9]+", pid):
                raise ValueError("索引包路径或编号冲突：" + package["path"] + " / " + str(pid))
            previous[key] = pid
            seen.add(pid)
            next_id = max(next_id, int(pid[1:]) + 1)
    return previous, next_id


def main(argv=None):
    args = paths.parse_paths("读取素材库 ZIP，生成包索引与文件清单", argv, staging=True)
    OUT = args.index_dir
    ROOT = paths.source_root(args.source_root, directory=OUT)
    if not os.path.isdir(ROOT):
        raise SystemExit("素材库目录不存在：" + ROOT)
    previous, next_id = existing_ids(OUT)
    def scan_error(exc):
        # 入库时任何子目录读取失败都不能被当成现有包被移除。
        raise exc

    zips = []
    for root, dirs, files in os.walk(ROOT, onerror=scan_error if args.staged_package else None):
        for f in files:
            if f.lower().endswith(".zip"):
                zips.append(os.path.join(root, f))
    if args.staged_package:
        target, staged = args.staged_package
        if os.path.commonpath((ROOT, target)) != ROOT or not os.path.isfile(staged):
            raise ValueError("候选素材必须映射到指定素材库")
        if not any(os.path.normcase(z) == os.path.normcase(target) for z in zips):
            zips.append(target)
    if not zips:
        raise SystemExit("未找到 ZIP，保留原索引：" + ROOT)
    zips.sort()
    print("zip count:", len(zips))

    packages, rows = [], []
    subpackages = []
    kind_totals = collections.Counter()
    sub_kind_totals = collections.Counter()
    ext_audio = collections.Counter()
    errs = []
    pkg_fp_sets = {}   # pid -> 包内音频指纹集合 set((CRC32, size))

    for idx, zp in enumerate(zips, 1):
        rel = os.path.relpath(zp, ROOT).replace("\\", "/")
        parts = rel.split("/")
        name = os.path.splitext(parts[-1])[0]
        dirs = parts[:-1]
        pid = previous.get(package_key(rel))
        if pid is None:
            pid = "p%04d" % next_id
            next_id += 1
        if dirs:
            brand, brand_source = dirs[0], "dir"
        else:
            brand, brand_source = None, None
            for rx, b in BRAND_NAME_RULES:
                if rx.match(name):
                    brand, brand_source = b, "name"
                    break
        folders = dirs[1:] if dirs else []
        parsed = parse_meta(" / ".join(dirs + [name]), name)
        split_cand = bool(
            SPLIT_NAME_PATTERNS.search(" / ".join(dirs + [name]))
            and not SPLIT_NAME_EXCLUDE_RE.search(name)
            and name not in SPLIT_NAME_EXCLUDE
        )
        top_stats = {}

        kinds = collections.Counter()
        subdirs = collections.Counter()
        formats = collections.Counter()
        pkg_rows = []
        pkg_fps = []
        n_files = n_audio = n_junk = 0
        n_name_fixed = 0
        audio_bytes = 0
        zp = paths.package_file(ROOT, rel, args.staged_package)
        zip_bytes = os.path.getsize(zp)
        dates = []

        try:
            with zipfile.ZipFile(zp) as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    iname, fixed = decode_zip_filename(info)
                    if fixed:
                        n_name_fixed += 1
                    iname = iname.replace("\\", "/")
                    base = iname.rsplit("/", 1)[-1]
                    low = iname.lower()
                    if "__macosx" in low or base.lower() in JUNK:
                        n_junk += 1
                        continue
                    n_files += 1
                    ext = os.path.splitext(base)[1].lower()
                    top = iname.split("/")[0] if "/" in iname else "(root)"
                    inner_dir = iname.rsplit("/", 1)[0] if "/" in iname else "(root)"
                    subdirs[top] += 1
                    if ext in AUDIO_EXT:
                        n_audio += 1
                        audio_bytes += info.file_size
                        ext_audio[ext] += 1
                        formats[ext.lstrip(".")] += 1
                        pkg_fps.append((info.CRC, info.file_size))
                        kind = classify(iname)
                        kinds[kind] += 1
                        r = {"p": pid, "k": kind, "d": inner_dir, "n": base,
                             "e": ext.lstrip("."), "s": info.file_size}
                        pkg_rows.append(r)
                        if split_cand:
                            ts = top_stats.get(top)
                            if ts is None:
                                ts = top_stats[top] = {
                                    "audio": 0, "bytes": 0,
                                    "formats": collections.Counter(), "kinds": collections.Counter(),
                                    "subdirs": collections.Counter(), "dates": [], "rows": [],
                                }
                            ts["audio"] += 1
                            ts["bytes"] += info.file_size
                            ts["formats"][ext.lstrip(".")] += 1
                            ts["kinds"][kind] += 1
                            sub = inner_dir.split("/", 1)[1] if "/" in inner_dir else "(root)"
                            ts["subdirs"][sub] += 1
                            ts["rows"].append(r)
                        try:
                            d = datetime.date(*info.date_time[:3])
                            if 1995 <= d.year <= 2026:
                                dates.append(d)
                                if split_cand and top in top_stats:
                                    top_stats[top]["dates"].append(d)
                        except Exception:
                            pass
        except Exception as e:
            errs.append({"path": rel, "error": str(e)})
            print("ERR", rel, e)
            continue

        # 混合口径：能逐条归类的走"文件粒度"，归不了的整包标记、不按条展示类型
        ratio = (n_audio - kinds.get("other", 0)) / n_audio if n_audio else 0.0
        gran = "file" if ratio >= GRANULARITY_MIN_RATIO else "package"
        split_done = False
        sub_ids = []
        if gran == "package":
            if split_cand:
                valid_tops = [t for t, ts in top_stats.items()
                              if ts["audio"] > 0 and not SPLIT_INTERNAL_RE.search(t)]
                split_done = len(valid_tops) >= 2
            if not split_done:
                for r in pkg_rows:
                    r["k"] = None
        if split_done:
            # 子包：每个有效一级子目录一条记录（机型/系统版本/年份/平台）
            valid_tops.sort(key=lambda t: (-top_stats[t]["audio"], t))
            valid_set = set(valid_tops)
            for i, t in enumerate(valid_tops, 1):
                ts = top_stats[t]
                spid = "%s-s%02d" % (pid, i)
                sub_ids.append(spid)
                sratio = (ts["audio"] - ts["kinds"].get("other", 0)) / ts["audio"]
                sgran = "file" if sratio >= GRANULARITY_MIN_RATIO else "package"
                for r in ts["rows"]:
                    r["sp"] = spid
                    if sgran == "package":
                        r["k"] = None
                    else:
                        sub_kind_totals[r["k"]] += 1
                sp_meta = parse_meta(t, t)
                subpackages.append({
                    "id": spid, "package": pid, "package_name": name, "brand": brand,
                    "name": t, "dir": t,
                    "granularity": sgran, "classified_ratio": round(sratio, 3),
                    "audio_count": ts["audio"], "audio_bytes": ts["bytes"],
                    "formats": dict(ts["formats"].most_common()),
                    "kinds": {k: ts["kinds"][k] for k in KIND_ORDER if ts["kinds"][k]},
                    "subdirs": dict(ts["subdirs"].most_common(12)),
                    "os_family": sp_meta["os"]["family"] if sp_meta["os"] else None,
                    "os_version": sp_meta["os"]["version"] if sp_meta["os"] else None,
                    "os_version_status": (
                        "versioned" if sp_meta["os"]["version"]
                        else ("line_only" if sp_meta["os_line"] else "unversioned")
                    ) if sp_meta["os"] else None,
                    "os_line": sp_meta["os_line"], "os_line_version": sp_meta["os_line_version"],
                    "year": sp_meta["year"], "year_range": sp_meta["year_range"],
                    "entry_date_min": min(ts["dates"]).isoformat() if ts["dates"] else None,
                    "entry_date_max": max(ts["dates"]).isoformat() if ts["dates"] else None,
                })
            # 不在任何子包里的行（内部资源目录、(root)）不再保留类型
            for r in pkg_rows:
                top = r["d"].split("/")[0] if r["d"] != "(root)" else "(root)"
                if top not in valid_set:
                    r["k"] = None
        rows.extend(pkg_rows)

        # 内容指纹去重：包内重复（同包内 CRC+size 完全一致的多份）
        fp_set = set(pkg_fps)
        pkg_fp_sets[pid] = fp_set
        dup_intra = n_audio - len(fp_set)

        packages.append({
            "id": pid, "path": rel, "name": name, "brand": brand, "brand_source": brand_source,
            "folders": folders,
            "is_special": bool(brand and brand.startswith("▲")),
            "granularity": gran, "classified_ratio": round(ratio, 3),
            "split": split_done, "subpackage_count": len(sub_ids), "subpackages": sub_ids,
            "size_bytes": zip_bytes, "file_count": n_files, "audio_count": n_audio,
            "audio_unique": len(fp_set), "dup_intra": dup_intra,
            "audio_bytes": audio_bytes, "junk_count": n_junk,
            "name_encoding_fixed": n_name_fixed,
            "formats": dict(formats.most_common()),
            "kinds": {k: kinds[k] for k in KIND_ORDER if kinds[k]},
            "subdirs": dict(subdirs.most_common()),
            "os_family": parsed["os"]["family"] if parsed["os"] else None,
            "os_version": parsed["os"]["version"] if parsed["os"] else None,
            "os_version_status": (
                "versioned" if parsed["os"]["version"]
                else ("line_only" if parsed["os_line"] else "unversioned")
            ) if parsed["os"] else None,
            "os_line": parsed["os_line"], "os_line_version": parsed["os_line_version"],
            "year": parsed["year"], "year_range": parsed["year_range"],
            "entry_date_min": min(dates).isoformat() if dates else None,
            "entry_date_max": max(dates).isoformat() if dates else None,
        })
        if idx % 200 == 0:
            print("progress", idx, "/", len(zips))

    for p in packages:
        if p["granularity"] == "file":
            for k, v in p["kinds"].items():
                kind_totals[k] += v

    # ---------------- 重复/重叠分析（包级，只读 CRC+size 指纹） ----------------
    pkg_by_id = {p["id"]: p for p in packages}
    inv = collections.defaultdict(list)
    for pid, s in pkg_fp_sets.items():
        for fp in s:
            inv[fp].append(pid)
    pair_shared = collections.Counter()
    for pids in inv.values():
        if len(pids) > 1:
            for a, b in itertools.combinations(sorted(pids), 2):
                pair_shared[(a, b)] += 1
    del inv

    overlaps = collections.defaultdict(list)
    near_edges = []
    kind_pairs = collections.Counter()
    for (a, b), shared in pair_shared.items():
        ua, ub = len(pkg_fp_sets[a]), len(pkg_fp_sets[b])
        if not ua or not ub:
            continue
        jac = shared / (ua + ub - shared)
        # 较小包被对方覆盖的比例 = shared / min(ua, ub)
        contain_small = shared / min(ua, ub)
        if jac < OVERLAP_MIN_JACCARD and contain_small < OVERLAP_MIN_CONTAIN:
            continue
        if ua == ub == shared:
            kind = "identical"
        elif jac >= NEAR_DUP_MIN_JACCARD:
            kind = "near_duplicate"
        elif contain_small >= SUBSET_MIN_CONTAIN:
            kind = "subset" if ua < ub else "superset"   # 以 a 相对 b 计
        else:
            kind = "overlap"
        overlap_ab = {"id": b, "name": pkg_by_id[b]["name"], "shared": shared,
                      "unique": ub, "jaccard": round(jac, 3),
                      "containment": round(contain_small, 3), "kind": kind}
        overlap_ba = {"id": a, "name": pkg_by_id[a]["name"], "shared": shared,
                      "unique": ua, "jaccard": round(jac, 3),
                      "containment": round(contain_small, 3),
                      "kind": "subset" if kind == "superset" else ("superset" if kind == "subset" else kind)}
        overlaps[a].append(overlap_ab)
        overlaps[b].append(overlap_ba)
        kind_pairs["subset" if kind in ("subset", "superset") else kind] += 1
        if kind in ("identical", "near_duplicate"):
            near_edges.append((a, b))

    for pid, lst in overlaps.items():
        lst.sort(key=lambda x: (-x["jaccard"], -x["shared"], x["id"]))

    # 近重复组：jaccard>=NEAR_DUP_MIN_JACCARD 的边求连通分量；只标记不删除
    uf = {}

    def find(x):
        uf.setdefault(x, x)
        while uf[x] != x:
            uf[x] = uf[uf[x]]
            x = uf[x]
        return x

    for a, b in near_edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            uf[rb] = ra
    comp = collections.defaultdict(list)
    for x in list(uf):
        comp[find(x)].append(x)

    def rep_key(pid):
        # 代表包：去重后音频更多 > 文件粒度可逐条用 > 有系统或年份 > id 小
        p = pkg_by_id[pid]
        return (-p["audio_unique"], 0 if p["granularity"] == "file" else 1,
                0 if (p["os_family"] or p["year"]) else 1, pid)

    dup_groups = []
    edge_jac = {}
    for (a, b), shared in pair_shared.items():
        ua, ub = len(pkg_fp_sets[a]), len(pkg_fp_sets[b])
        if ua and ub:
            edge_jac[(a, b)] = round(shared / (ua + ub - shared), 3)
    comps = [sorted(m, key=rep_key) for m in comp.values() if len(m) > 1]
    comps.sort(key=lambda m: (-len(m), m[0]))
    for i, members in enumerate(comps, 1):
        gid = "g%02d" % i
        primary = members[0]
        pair_j = [edge_jac[(a, b)] for a, b in itertools.combinations(sorted(members), 2)
                  if (a, b) in edge_jac]
        for pid in members:
            pkg_by_id[pid]["dup_group"] = gid
            pkg_by_id[pid]["dup_primary"] = (pid == primary)
        dup_groups.append({
            "id": gid, "primary": primary,
            "members": members,
            "names": [pkg_by_id[x]["name"] for x in members],
            "audio_unique_min": min(pkg_by_id[x]["audio_unique"] for x in members),
            "audio_unique_max": max(pkg_by_id[x]["audio_unique"] for x in members),
            "min_jaccard": min(pair_j) if pair_j else None,
        })

    for p in packages:
        p["overlaps"] = overlaps.get(p["id"], [])
        p.setdefault("dup_group", None)
        p.setdefault("dup_primary", False)

    unique_all = len(set().union(*pkg_fp_sets.values())) if pkg_fp_sets else 0
    sum_unique = sum(len(s) for s in pkg_fp_sets.values())

    meta = {
        "collection": "系统铃声合集", "source_root": ROOT, "next_package_id": next_id,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "schema_version": 5,
        "counts": {"packages": len(packages), "subpackages": len(subpackages),
                   "audio_rows": len(rows), "errors": len(errs), "dup_groups": len(dup_groups)},
        "overlap_rule": (
            "内容指纹 = zip 中央目录的 CRC32 + 文件字节数（不解压）。overlaps 收录满足 杰卡德>=%.2f 或 较小包被覆盖比例>=%.2f 的包对；"
            "kind：identical=音频集合完全相同；near_duplicate=杰卡德>=%.2f；subset/superset=较小包被覆盖>=%.2f（以本包相对对方计：subset=本包被对方覆盖）；overlap=其余显著重叠。"
            "dup_group=按 near_duplicate 边求连通分量的近重复组（只标记、不删除、不改动任何原始文件），dup_primary=组内代表包（去重后音频多 > 文件粒度 > 有系统/年份 > id 小）。"
        ) % (OVERLAP_MIN_JACCARD, OVERLAP_MIN_CONTAIN, NEAR_DUP_MIN_JACCARD, SUBSET_MIN_CONTAIN),
        "kinds_legend": KIND_NAME,
        "granularity_rule": "granularity=file：包内已归类音频占比>=%.1f%%，按条展示类型（剩余 other 归'其他/未归类'）；granularity=package：占比不足，按整包展示，files.jsonl 中 k=null。" % (GRANULARITY_MIN_RATIO * 100),
        "split_rule": "对 granularity=package 的合集型整包（包名/目录带 N款、系列、顿号、区间等信号，且非主题/标识/配乐类），按包内一级子目录拆出子包（index.json 的 subpackages，id 形如 p0417-s01，按音频数降序编号，s01 最大）；framework/app 等内部资源目录与 (root) 不拆。子包各自重新判定粒度：子包内已归类占比>=%.1f%% 则为 file 粒度（files.jsonl 中该子包的行带 sp 且 k 有类型），否则 k=null。父包保留为合集记录（split=true、subpackages=[...]），不对应逐条类型。" % (GRANULARITY_MIN_RATIO * 100),
        "fields": {
            "index.json": "packages=包级：brand=一级目录品牌或根目录包名推断（brand_source=dir/name）；folders=中间目录；granularity=粒度(file/package)；classified_ratio=已归类占比；split/subpackage_count/subpackages=是否已拆子包及子包 id 列表；audio_unique=包内去重后音频数（按 CRC32+size）；dup_intra=包内重复条目数；overlaps=与其他包的显著重叠列表（id/name/shared/unique/jaccard/containment/kind）；dup_group=近重复组 id 或 null；dup_primary=是否组内代表；os_family/os_version=从路径与包名显式文本解析（os_version 只放数字版本号）；os_version_status=versioned/line_only/unversioned；os_line/os_line_version=子系列(Watch/TV/Auto/Home/Chameleon/Tune/Plasma Mobile/AOSP)或渠道(主题商店/相册音乐库/废弃提示音/设计音效库/示例音乐/开箱体验音乐/主题/Media Center/Ultimate Extras/alpha/漫游)及其自带版本；year/year_range=显式年份；entry_date_min/max=包内文件时间（仅兜底，不可靠）；kinds=按包内路径判断的类型计数（package 粒度仅参考）；name_encoding_fixed=修复编码的条目数。subpackages=子包级：package=父包 id；package_name=父包名；name/dir=包内一级子目录名；其余字段含义同上（year/os 从子目录名解析；subdirs=子包内二级目录计数；entry_date=子包音频文件时间）。dup_groups=顶层：近重复组列表（id/primary/members/names/audio_unique_min/max/min_jaccard）",
            "files.jsonl": "音频级：p=包id；sp=子包id（仅拆分出的子包内音频有该字段）；k=类型（文件粒度包/文件粒度子包有值，整包粒度为 null）；d=包内目录；n=文件名（已修复编码）；e=格式；s=字节数",
        },
    }
    if errs or not packages:
        raise SystemExit("存在无法读取的 ZIP 或无有效包，保留原索引。")
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "files.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "packages": packages, "subpackages": subpackages,
                   "dup_groups": dup_groups}, f, ensure_ascii=False, indent=1)

    n = len(packages)
    audio_total = sum(p["audio_count"] for p in packages)
    cov = {
        "packages": n,
        "size_gb": round(sum(p["size_bytes"] for p in packages) / 1024**3, 2),
        "audio_files": audio_total,
        "audio_bytes_gb": round(sum(p["audio_bytes"] for p in packages) / 1024**3, 2),
        "brand_resolved": sum(1 for p in packages if p["brand"]),
        "brand_from_dir": sum(1 for p in packages if p["brand_source"] == "dir"),
        "brand_from_name": sum(1 for p in packages if p["brand_source"] == "name"),
        "brand_dirs": len({p["brand"] for p in packages if p["brand"]}),
        "brand_missing_root_zips": sum(1 for p in packages if not p["brand"]),
        "os_family": sum(1 for p in packages if p["os_family"]),
        "os_family_pct": round(100 * sum(1 for p in packages if p["os_family"]) / n, 1),
        "os_with_version": sum(1 for p in packages if p["os_family"] and p["os_version"]),
        "os_line_only": sum(1 for p in packages if p["os_version_status"] == "line_only"),
        "os_unversioned": sum(1 for p in packages if p["os_version_status"] == "unversioned"),
        "os_version_status": {
            "versioned": sum(1 for p in packages if p["os_version_status"] == "versioned"),
            "line_only": sum(1 for p in packages if p["os_version_status"] == "line_only"),
            "unversioned": sum(1 for p in packages if p["os_version_status"] == "unversioned"),
        },
        "os_line_counts": dict(collections.Counter(p["os_line"] for p in packages if p["os_line"]).most_common()),
        "os_line_versioned": sum(1 for p in packages if p["os_line"] and p["os_line_version"]),
        "zip_name_encoding_fixed": sum(p["name_encoding_fixed"] for p in packages),
        "zip_name_encoding_packages": sum(1 for p in packages if p["name_encoding_fixed"]),
        "year_explicit": sum(1 for p in packages if p["year"]),
        "year_range": sum(1 for p in packages if p["year_range"]),
        "entry_date": sum(1 for p in packages if p["entry_date_min"]),
        "kinds_by_file": {k: kind_totals[k] for k in KIND_ORDER},
        "kinded_audio_files": sum(kind_totals.values()),
        "granularity": {"file": sum(1 for p in packages if p["granularity"] == "file"),
                        "package": sum(1 for p in packages if p["granularity"] == "package")},
        "audio_in_file_granularity": sum(p["audio_count"] for p in packages if p["granularity"] == "file"),
        "audio_in_package_granularity": sum(p["audio_count"] for p in packages if p["granularity"] == "package"),
        "split_packages": sum(1 for p in packages if p["split"]),
        "subpackage_count": len(subpackages),
        "subpackage_granularity": {
            "file": sum(1 for s in subpackages if s["granularity"] == "file"),
            "package": sum(1 for s in subpackages if s["granularity"] == "package"),
        },
        "audio_in_subpackage_file_granularity": sum(s["audio_count"] for s in subpackages if s["granularity"] == "file"),
        "audio_in_subpackage_package_granularity": sum(s["audio_count"] for s in subpackages if s["granularity"] == "package"),
        "audio_not_in_subpackages": sum(p["audio_count"] for p in packages if p["split"]) - sum(s["audio_count"] for s in subpackages),
        "kinds_in_subpackages": {k: sub_kind_totals[k] for k in KIND_ORDER},
        "audio_unique_fingerprints": unique_all,
        "audio_redundant_entries": audio_total - unique_all,
        "intra_package_duplicates": sum(p["dup_intra"] for p in packages),
        "intra_package_dup_packages": sum(1 for p in packages if p["dup_intra"]),
        "cross_package_redundancy": sum_unique - unique_all,
        "overlap": {
            "pairs_by_kind": {k: kind_pairs.get(k, 0) for k in OVERLAP_KINDS},
            "pairs_total": sum(kind_pairs.values()),
            "packages_with_overlaps": sum(1 for p in packages if p["overlaps"]),
            "max_overlaps_per_package": max((len(p["overlaps"]) for p in packages), default=0),
            "dup_groups": len(dup_groups),
            "dup_group_packages": sum(len(g["members"]) for g in dup_groups),
            "dup_group_primaries": [g["primary"] for g in dup_groups],
        },
        "audio_ext": dict(ext_audio.most_common()),
        "zero_audio_packages": [p["path"] for p in packages if p["audio_count"] == 0],
        "errors": errs,
    }
    with open(os.path.join(OUT, "coverage.json"), "w", encoding="utf-8") as f:
        json.dump(cov, f, ensure_ascii=False, indent=1)
    print(json.dumps(cov, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
