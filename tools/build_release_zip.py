# -*- coding: utf-8 -*-
"""第 24/28 项（绿色版 zip 分享包）：把 onedir 程序目录 + 使用说明.txt + 截图 打成给用户直接解压即用的 zip。

用法：
  python tools/build_release_zip.py                 # 生成 dist/RingtoneArchive-v<版本>-win64.zip（并写 .sha256）
  python tools/build_release_zip.py --check         # 只检查输入是否齐全，不生成
  python tools/build_release_zip.py --out <路径.zip> # 指定输出路径（可选）

zip 结构（解压后只有一个同名顶层文件夹，不散落文件）：
  RingtoneArchive-v1.0.0-win64/
    RingtoneArchive.exe     主程序（原样存储，不二次压缩）
    _internal/              onedir 运行库 + 站点资源（index/、webview2/、图标等；必须与 exe 放在同一目录）
    使用说明.txt            给使用者看的说明（UTF-8 带 BOM + CRLF，记事本可直接打开）
    截图/01_目录页.png …    4 张界面截图（Pillow 可用时把超限的等比缩到 ≤1440×1400，且只有更省字节才用缩图；不可用则原图）
    SHA256SUMS.txt          上面各文件（含 _internal/ 下全部文件）的 SHA256 校验值

版本号读自 tools/exe_entry.py 的 VERSION；统计数字读自 index/catalog_data.js 的 stats；
「构建时间」用 exe 的修改时间（同输入重复构建 zip 字节一致，便于核对哈希）。
不打包 dist/.workbuddy/（那是本机运行残留的日志/状态/配置）。
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import sys
import time
import zipfile

if __package__:
    from . import catalog_paths as paths, release_guard as guard, build_exe
else:
    import catalog_paths as paths
    import release_guard as guard
    import build_exe

HERE = paths.SITE_ROOT
TOOLS = os.path.join(HERE, "tools")
DIST = os.path.join(HERE, "dist")
SHOTS_DIR = os.path.join(paths.DATA_DIR, "shots")
# 第 28 项：onedir 产物是 dist/RingtoneArchive/（RingtoneArchive.exe + _internal/）
APP_DIR = os.path.join(DIST, "RingtoneArchive")
EXE = os.path.join(APP_DIR, "RingtoneArchive.exe")
INTERNAL = os.path.join(APP_DIR, "_internal")
ENTRY = os.path.join(TOOLS, "exe_entry.py")
EXE_NAME = "RingtoneArchive.exe"
README_NAME = "使用说明.txt"
SUMS_NAME = "SHA256SUMS.txt"

# (源文件, zip 内相对路径)：截图素材取自 .workbuddy/shots/（第 25 项还会另做帖子用素材，这里只选 4 张代表性界面）
SHOTS = [
    ("desk_v2.png", "截图/01_目录页.png"),
    ("file_desktop.png", "截图/02_文件浏览.png"),
    ("lan_qr.png", "截图/03_手机访问二维码.png"),
    ("phone_v3.png", "截图/04_手机页面.png"),
]
# 这些截图的素材在 .workbuddy/shots/ 里如果缺了，就回退用 dist/.workbuddy/shots/（发布构建时把素材另存一份，清掉 .workbuddy 也能重建）
SHOTS_FALLBACK_DIR = os.path.join(DIST, ".workbuddy", "shots")
MAX_SHOT_W = 1440
MAX_SHOT_H = 1400

README_TEMPLATE = """============================================================
  系统铃声档案馆  v@@VERSION@@  绿色版（Windows 10/11 x64）
============================================================

一个离线目录页 + 本地试听工具：收录 @@PACKAGES@@ 个整包（@@SUBPACKAGES@@ 个子包）、
@@AUDIO@@ 条系统铃声（@@SIZE_GB@@ GB），覆盖 @@BRANDS@@ 个品牌 / @@OS_FAMILIES@@ 个系统家族。
所有数据都在你本机的素材库里，本程序只读、不联网、不上传。

【一、包里有什么】

  RingtoneArchive.exe      主程序（免安装；约 @@EXE_MB@@ MB）
  _internal\\ 文件夹        运行库与页面资源（目录页、WebView2 组件等；约 @@APP_MB@@ MB，
                           必须和 RingtoneArchive.exe 放在同一层，不能单独删改移动）
  使用说明.txt              本文件
  截图/                     4 张界面截图（目录页 / 文件浏览 / 手机访问二维码 / 手机页面）
  SHA256SUMS.txt            上面各文件的 SHA256 校验值

【二、解压即用（3 步）】

  1. 把整个 RingtoneArchive-v@@VERSION@@-win64 文件夹解压到任意位置
     （例如 D:\\RingtoneArchive 或桌面；_internal 要跟 exe 在一起）。
     程序自身不写程序目录：状态、日志、配置放在 %LOCALAPPDATA%\\RingtoneArchive\\
     （见第八节），所以放在 Program Files 这类只读目录也能用。
  2. 双击 RingtoneArchive.exe —— 启动后系统托盘出现蓝色图标，
     自动以自带的应用窗口打开目录页 http://127.0.0.1:8765/index/catalog.html
     （默认端口 8765；若被其他程序占用会自动改用空闲端口，页面地址以状态栏/托盘为准。
       窗口标题「系统铃声合集 · 目录浏览」，有自己的任务栏图标；
       点窗口右上角 X 只是收起到托盘，再点托盘图标或再次双击 exe 立即恢复；
       关闭窗口不会中断后台的试听服务）。
     若 WebView2 运行时不可用（Win10/11 一般随 Edge 自带，缺失时窗口会回退：
     装了 Chrome / Edge 用无地址栏的独立窗口，找不到 Chromium 才用系统默认浏览器；
     没有自动打开时手动把地址复制进浏览器即可）。
  3. 用完：右键托盘图标 →「退出托盘并停止服务」，或在 cmd 里执行
       RingtoneArchive.exe stop
     （「关闭窗口」只是收起到托盘；要让托盘图标和服务完全退出请用上面的方法）

  首次运行若出现 Windows SmartScreen 提示（程序未做代码签名），
  点「更多信息」→「仍要运行」即可。

【三、试听需要的素材库目录】

  目录页的浏览 / 搜索 / 筛选 / 统计 / 收藏 / 备份等功能不需要素材库；
  「试听」是按需从素材库目录里的 zip 现场解压音频，所以需要一个
  包含各品牌子文件夹的素材库根目录。

  · 默认素材库取自随包索引，可用服务命令 --source-root 指定本次路径。
    试听只读解压，不改动或删除文件。
  · 素材库不在默认位置（或没有这个目录）：
      页面右上角状态灯 → 服务面板 →「素材库目录（试听来源）」
      → 点「浏览…」选目录，或点「输入路径」粘贴完整路径；
      也可以：托盘右键 →「选择素材库目录…」；
      或命令行：RingtoneArchive.exe library "E:\\你的素材库"
    选到「里面包含各品牌子文件夹（zip）」的那个根目录即可；
    目录不可用时页面顶部会出现黄色横幅并说明原因。
  · 换目录不需要重启服务，下次试听即生效；配置写在数据目录
    %LOCALAPPDATA%\\RingtoneArchive\\library.json，换浏览器也仍然生效。
  · 想恢复默认：服务面板「恢复默认」或 RingtoneArchive.exe library auto。
  · 老式铃声：mid / imy / mxmf / mmf 由内置合成器直接合成，不需要 ffmpeg；
    amr / wma / aiff / ape / qcp（约 3%）需要 ffmpeg 转码。第 30 项起主包不再自带
    ffmpeg（主包小约 100 MB）：需要这 6 类格式时，自行下载 Windows 版 ffmpeg，
    把 ffmpeg.exe 放到 程序目录\\ffmpeg\\ 或 %LOCALAPPDATA%\\RingtoneArchive\\ffmpeg\\
    （或安装 ffmpeg 加入 PATH / 设环境变量 RINGTONE_FFMPEG=<ffmpeg.exe 路径>）即可；
    缺 ffmpeg 时其余 97% 照常试听，页面会提示「需要 ffmpeg 转码」。

【四、手机扫码访问（局域网模式）】

  1. 电脑与手机连同一个 Wi-Fi。
  2. 托盘右键 →「开启局域网模式」，再点「显示手机访问二维码」；
     （或页面状态灯 → 服务面板 → 打开「局域网模式」后直接看二维码）
  3. 手机相机 / 浏览器扫一扫，打开后即可在手机上浏览、试听。
  4. 用完建议关闭局域网模式（托盘右键或服务面板）。
  注意：局域网模式下同一 Wi-Fi 下的设备都能访问本机这个页面
       （页面内容为本地静态目录与试听服务，不涉及账号/密码）。

【五、常用命令（在 cmd / PowerShell 里执行）】

  RingtoneArchive.exe                      启动托盘 + 打开目录页（同双击，应用窗口）
  RingtoneArchive.exe status               查看服务是否在运行、PID、地址
  RingtoneArchive.exe stop                 停止服务并关闭托盘
  RingtoneArchive.exe start | restart      启动 / 重启本地服务（仅本机）
  RingtoneArchive.exe lan on | off         运行中切换局域网模式
  RingtoneArchive.exe autostart on|off|status   开机自启开关 / 状态
  RingtoneArchive.exe library status       查看素材库目录
  RingtoneArchive.exe library "E:\\素材库"   设置素材库目录
  RingtoneArchive.exe library auto         恢复默认素材库目录
  RingtoneArchive.exe diag [--open]        导出诊断报告（反馈问题用）
  RingtoneArchive.exe --help               查看全部用法
  RingtoneArchive.exe --version            查看版本

【六、应用窗口说明（第 27 项）】

  · 应用窗口是 Windows 11 自带的 WebView2 控件外层加一个普通窗口，不是浏览器：
    没有地址栏/标签页/右键菜单，页面内容与浏览器访问完全相同。
  · 窗口位置、大小、最大化会记住，下次打开还原；最小 640×440。
  · 右上角 X = 收起到托盘（页面状态保留，再打开瞬间恢复）。
  · 双击 exe 时若已有窗口：直接还原并置前（单实例，不会开出第二个窗口）。
  · 页面里的外部链接交给系统默认浏览器打开，不会把目录页挤走。
  · 想不用应用窗口、改回 Chrome/Edge 独立窗口或默认浏览器：
      在 cmd 里先执行  set RINGTONE_WEBVIEW2=0  再执行 RingtoneArchive.exe
    （只对当前 cmd 窗口有效；也可以在「系统属性 → 环境变量」里新建用户变量）。
      RINGTONE_WEBVIEW2=0     禁用应用窗口（回退第 26 项：--app 独立窗口/默认浏览器）
      RINGTONE_WEBVIEW2_ARGS  自定义 WebView2 浏览器参数（高级排查用）
      RINGTONE_APP_DEBUG=1    在数据目录 app_window.log 写窗口调试日志
  · 极少数受限环境（低权限/作业对象限制的会话）下 WebView2 沙箱会起不来：
    程序会自动识别并用 --no-sandbox 重试一次，结果记在数据目录的
    app_window_compat.json；正常环境不会出现这个文件。

【七、反馈问题】

  遇到试听失败、服务起不来、目录不对等问题：
  托盘右键 →「导出诊断报告…」，或执行 RingtoneArchive.exe diag
  → 报告生成在数据目录 %LOCALAPPDATA%\\RingtoneArchive\\catalog_diag_YYYYMMDD-HHMM.txt
    （纯文本，可直接用记事本打开）。
  把该文件附在反馈里即可帮助定位问题。
  报告只读采集、不联网；其中含本机路径与最近日志，公开前请自行检查。

【八、数据与隐私（第 28 项：onedir 与数据目录）】

  · 第 28 项起打包形态改为 onedir 目录版：不再每次启动把上百 MB 解压到
    %TEMP%\\_MEI*，冷启动从约 7 秒降到 1–3 秒，%TEMP% 也不留临时目录。
  · 状态、日志、素材库配置、诊断报告、应用窗口位置与 WebView2 缓存都写在
    数据目录 %LOCALAPPDATA%\\RingtoneArchive\\（不在程序目录、不在 %TEMP%）：
      catalog_service.json / catalog_tray.json   服务与托盘状态（含实际端口）
      catalog_service.log / exe_error.log        运行日志
      library.json                               素材库目录配置
      app_window*.json / app_window_webview2/    应用窗口记录与缓存
      catalog_diag_*.txt / lan_qr.svg            诊断报告 / 局域网二维码
    不写注册表（除开机自启项）、不写系统目录。
  · 默认端口 8765 被其他程序占用时，服务会自动改用空闲端口（如 8766），
    页面、状态面板、二维码、托盘和 exe 子命令统一使用实际端口。
  · 程序不联网、不上传任何内容；试听音频只从你的素材库只读解压到
    内存，不落盘、不修改原始 zip。
  · 移动或删除程序文件夹不影响数据目录；需要彻底清理时删除
    %LOCALAPPDATA%\\RingtoneArchive\\ 即可。
  · 移动 exe 位置后，开机自启项需要重新执行一次 autostart on。
  · 删除整个文件夹即可卸载（如开过开机自启，先执行 autostart off）。
  · 第 30 项起 ffmpeg 为可选组件：不再随包，放到 程序目录\\ffmpeg\\ 或
    %LOCALAPPDATA%\\RingtoneArchive\\ffmpeg\\ 即启用（不放入也不影响其余功能）。

【九、版本信息】

  版本：v@@VERSION@@
  构建：@@BUILD_TIME@@
  RingtoneArchive.exe 大小：@@EXE_BYTES@@ 字节（@@EXE_MB@@ MB）
  程序目录总大小：@@APP_BYTES@@ 字节（@@APP_MB@@ MB）
  RingtoneArchive.exe SHA256：@@EXE_SHA@@
"""


def app_version():
    """从 tools/exe_entry.py 读 VERSION（不 import，避免副作用）。"""
    try:
        with open(ENTRY, "r", encoding="utf-8") as fh:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', fh.read(), re.M)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return ""


def load_stats(directory=None):
    """读 index/catalog_data.js 的 stats（包数/子包/音频/体积/品牌/系统家族）。"""
    out = {}
    try:
        with open(os.path.join(paths.index_dir(directory), "catalog_data.js"), "r", encoding="utf-8") as fh:
            raw = fh.read()
        i = raw.find("=")
        j = raw.rstrip()
        if j.endswith(";"):
            j = j[:-1].rstrip()
        import json
        data = json.loads(j[i + 1:])
        st = data.get("stats") or {}
        out = {
            "packages": int(st.get("packages") or 0),
            "subpackages": int(st.get("subpackages") or 0),
            "audio": int(st.get("audio") or 0),
            "size_bytes": int(st.get("size_bytes") or 0),
            "brands": int(st.get("brands") or 0),
            "os_families": int(st.get("os_families") or 0),
        }
    except Exception as exc:
        print("读取索引统计失败（忽略，使用占位数字）：%s" % exc)
    return out


def _fmt_int(n):
    return "{:,}".format(int(n))


def _fmt_mb(n):
    return "%.1f" % (float(n) / 1048576.0)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# 和 PyInstaller 使用同一份源文件清单；构建期的 catalog_fp、release_guard 等不进入 EXE。
BUNDLED_SOURCES = build_exe.RUNTIME_SOURCES


def src_newest(directory=None):
    """返回 (mtime, 路径) 中最新的「会打进 exe 的源码」时间（见 BUNDLED_SOURCES 与 templates/、index/ 入口产物）。"""
    INDEX = paths.index_dir(directory)
    newest = (0.0, "")
    cands = [os.path.join(TOOLS, f) for f in BUNDLED_SOURCES]
    cands += [os.path.join(HERE, "templates", f) for f in
              ("catalog.js", "catalog.css", "catalog_template.html")]
    cands += [os.path.join(INDEX, "catalog.html"), os.path.join(INDEX, "catalog_data.js"),
              os.path.join(INDEX, "service-worker.js")]
    for p in cands:
        try:
            t = os.path.getmtime(p)
        except OSError:
            continue
        if t > newest[0]:
            newest = (t, p)
    return newest


def warn_stale(directory=None):
    if not os.path.isfile(EXE):
        return
    newest_t, newest_p = src_newest(directory)
    if newest_t > os.path.getmtime(EXE):
        print("提示：exe 比部分源码旧（最新：%s），发布前请重新构建。" % newest_p)


def shot_src(name):
    """截图素材的源路径：优先 .workbuddy/shots/，缺了回退 dist/.workbuddy/shots/；都没有返回 None。"""
    for d in (SHOTS_DIR, SHOTS_FALLBACK_DIR):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def check_inputs(directory=None):
    """检查生成分享包需要的输入；返回缺失项列表（空 = 齐全）。"""
    missing = []
    if not os.path.isfile(EXE):
        missing.append(EXE + "（先执行 python tools/build_exe.py 打包）")
    if not app_version():
        missing.append(ENTRY + "（读不到 VERSION）")
    CATALOG_DATA = os.path.join(paths.index_dir(directory), "catalog_data.js")
    if not os.path.isfile(CATALOG_DATA):
        missing.append(CATALOG_DATA)
    for name, _arc in SHOTS:
        if shot_src(name) is None:
            missing.append(os.path.join(SHOTS_DIR, name) + "（截图素材；也可放 dist/.workbuddy/shots/ 同名文件）")
    guard.append_errors(missing, guard.check_source, paths.index_dir(directory))
    guard.append_errors(missing, guard.app_files, APP_DIR)
    return missing


def _shot_bytes(src):
    """读取截图；Pillow 可用时把超过 MAX_SHOT_W×MAX_SHOT_H 的等比缩到限内（只缩不放），
    且只有缩图字节数更少才采用（桌面截图的文字经 LANCZOS 重采样后 PNG 反而更大，保留原图更清晰也更小）；
    Pillow 不可用则原图。返回 (bytes, 说明文字)。"""
    with open(src, "rb") as fh:
        raw = fh.read()
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        w, h = im.size
        scale = min(1.0, float(MAX_SHOT_W) / w, float(MAX_SHOT_H) / h)
        if scale < 0.999:
            nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
            im2 = im.resize((nw, nh), Image.LANCZOS)
            buf = io.BytesIO()
            im2.save(buf, format="PNG", optimize=True)
            out = buf.getvalue()
            # 截图本身已压得很小，缩放后偶尔反而更大——哪种小用哪种
            if len(out) < len(raw):
                return out, "%dx%d→%dx%d（%d→%d B）" % (w, h, nw, nh, len(raw), len(out))
        return raw, "%dx%d 原图" % (w, h)
    except Exception:
        return raw, "原图 %d B" % len(raw)


def readme_text(version, build_time, exe_size, exe_sha, stats, app_size=None):
    t = README_TEMPLATE
    if app_size is None:
        app_size = exe_size
    pairs = [
        ("@@VERSION@@", version),
        ("@@BUILD_TIME@@", build_time),
        ("@@EXE_BYTES@@", _fmt_int(exe_size)),
        ("@@EXE_MB@@", _fmt_mb(exe_size)),
        ("@@APP_BYTES@@", _fmt_int(app_size)),
        ("@@APP_MB@@", _fmt_mb(app_size)),
        ("@@EXE_SHA@@", exe_sha),
        ("@@PACKAGES@@", _fmt_int(stats.get("packages", 0))),
        ("@@SUBPACKAGES@@", _fmt_int(stats.get("subpackages", 0))),
        ("@@AUDIO@@", _fmt_int(stats.get("audio", 0))),
        ("@@SIZE_GB@@", "%.1f" % (stats.get("size_bytes", 0) / 1073741824.0)),
        ("@@BRANDS@@", _fmt_int(stats.get("brands", 0))),
        ("@@OS_FAMILIES@@", _fmt_int(stats.get("os_families", 0))),
    ]
    for k, v in pairs:
        t = t.replace(k, v)
    assert "@@" not in t, "使用说明仍有未替换的占位符"
    return t.replace("\n", "\r\n")


def _zip_dt(ts):
    """文件 mtime → zip date_time（本地时间、2 秒精度、年份下限 1980）。"""
    lt = time.localtime(ts)
    y = max(1980, lt.tm_year)
    return (y, lt.tm_mon, lt.tm_mday, lt.tm_hour, lt.tm_min, lt.tm_sec - (lt.tm_sec % 2))


def _add_dir(zf, arc, dt):
    zi = zipfile.ZipInfo(arc, date_time=dt)
    zi.compress_type = zipfile.ZIP_STORED
    zi.external_attr = (0o40755 << 16) | 0x10
    zf.writestr(zi, b"")


def _add_bytes(zf, arc, data, dt):
    zi = zipfile.ZipInfo(arc, date_time=dt)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    zf.writestr(zi, data)


def _internal_files():
    """从核验过的清单生成文件列表；文件消失或不可读时停止构建。"""
    files = []
    for rel in guard.app_files(APP_DIR):
        if rel.startswith("_internal/"):
            path = os.path.join(APP_DIR, rel)
            files.append((path, rel, os.path.getsize(path)))
    return files


def _app_total_size():
    total = 0
    for root, _dirs, files in os.walk(APP_DIR):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def build(out_path=None, quiet=False, directory=None):
    t0 = time.time()
    missing = check_inputs(directory)
    if missing:
        print("分享包检查未通过：")
        for m in missing:
            print("  -", m)
        return 1
    version = app_version()
    exe_stat = os.stat(EXE)
    exe_sha = sha256_file(EXE)
    warn_stale(directory)
    top = "RingtoneArchive-v%s-win64" % version
    out = os.path.abspath(out_path) if out_path else os.path.join(DIST, top + ".zip")
    out_dir = os.path.dirname(out)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    build_time = time.strftime("%Y-%m-%d %H:%M", time.localtime(exe_stat.st_mtime))
    stats = load_stats(directory)
    app_size = _app_total_size()
    readme = readme_text(version, build_time, exe_stat.st_size, exe_sha, stats, app_size).encode("utf-8-sig")

    shots = []
    for src_name, arc_name in SHOTS:
        src = shot_src(src_name)
        data, note = _shot_bytes(src)
        shots.append((arc_name, data, os.path.getmtime(src), note))

    # 第 28 项：onedir 的 _internal/ 全部文件也列进 SHA256SUMS（相对 zip 顶层文件夹）
    internal = _internal_files()
    if not internal:
        print("缺少 _internal/ 目录：%s（先执行 python tools/build_exe.py 打包）" % INTERNAL)
        return 1
    sums_lines = ["%s  %s" % (exe_sha, EXE_NAME)]
    for p, rel, _sz in internal:
        sums_lines.append("%s  %s" % (sha256_file(p), rel))
    r_sha = hashlib.sha256(readme).hexdigest()
    sums_lines.append("%s  %s" % (r_sha, README_NAME))
    for arc_name, data, _mt, _note in shots:
        sums_lines.append("%s  %s" % (hashlib.sha256(data).hexdigest(), arc_name))
    sums = ("\r\n".join(sums_lines) + "\r\n").encode("utf-8")

    exe_dt = _zip_dt(exe_stat.st_mtime)
    tmp = out + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            _add_dir(zf, top + "/", exe_dt)
            # 使用说明.txt：时间用 exe 的 mtime，保证同输入重复构建字节一致
            _add_bytes(zf, top + "/" + README_NAME, readme, exe_dt)
            # exe：已压缩过，原样存储；流式写入避免整块读进内存
            zi = zipfile.ZipInfo(top + "/" + EXE_NAME, date_time=exe_dt)
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            with open(EXE, "rb") as src_fh, zf.open(zi, "w") as dst_fh:
                shutil.copyfileobj(src_fh, dst_fh, 1024 * 1024)
            # 第 28 项：_internal/ 目录树（onedir 运行库 + index/ + webview2/；第 30 项起不含 ffmpeg）
            added_dirs = set()
            for p, rel, _sz in internal:
                parts = rel.split("/")[:-1]
                for i in range(1, len(parts) + 1):
                    d = "/".join(parts[:i])
                    if d not in added_dirs:
                        added_dirs.add(d)
                        _add_dir(zf, top + "/" + d + "/", exe_dt)
                zi = zipfile.ZipInfo(top + "/" + rel, date_time=_zip_dt(os.path.getmtime(p)))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                with open(p, "rb") as src_fh, zf.open(zi, "w") as dst_fh:
                    shutil.copyfileobj(src_fh, dst_fh, 1024 * 1024)
            _add_dir(zf, top + "/截图/", exe_dt)
            for arc_name, data, mt, _note in shots:
                _add_bytes(zf, top + "/" + arc_name, data, _zip_dt(mt))
            _add_bytes(zf, top + "/" + SUMS_NAME, sums, exe_dt)
        expected = {EXE_NAME} | {rel for _, rel, _ in internal}
        extras = {README_NAME, SUMS_NAME} | {arc for _, arc in SHOTS}
        guard.check_archive(tmp, top, expected, extras)
        os.replace(tmp, out)
    except PermissionError as exc:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        print("无法写入分享包（文件被占用？）：%s —— %s" % (out, exc))
        return 1
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise

    zip_size = os.path.getsize(out)
    zip_sha = sha256_file(out)
    sha_file = out + ".sha256"
    try:
        with open(sha_file, "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write("%s  %s\n" % (zip_sha, os.path.basename(out)))
    except OSError as exc:
        print("（提示：写入 %s 失败，忽略：%s）" % (sha_file, exc))

    if not quiet:
        print("分享包已生成：%s" % out)
        print("  大小：%s 字节（%s MB）；SHA256：%s" % (_fmt_int(zip_size), _fmt_mb(zip_size), zip_sha))
        print("  校验文件：%s" % sha_file)
        print("  顶层文件夹：%s\\（内含 %s、_internal/（%d 个文件，%.1f MB）、%s、4 张截图、%s）"
              % (top, EXE_NAME, len(internal), app_size / 1048576.0, README_NAME, SUMS_NAME))
        for arc_name, data, _mt, note in shots:
            print("  %s  %d B（%s）" % (arc_name, len(data), note))
        print("  版本 v%s；构建时间 %s；耗时 %.1fs" % (version, build_time, time.time() - t0))
        print("解压后双击 %s\\%s 即可使用（说明见 %s）。" % (top, EXE_NAME, README_NAME))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成绿色版 zip 分享包（onedir 程序目录 + 使用说明 + 截图，解压即用）")
    parser.add_argument("--check", action="store_true", help="只检查输入是否齐全，不生成")
    parser.add_argument("--out", default=None, help="输出 zip 路径（默认 dist/RingtoneArchive-v<版本>-win64.zip）")
    ns = paths.add_arguments(parser).parse_args(argv)
    directory = ns.index_dir
    if ns.check:
        warn_stale(directory)
        missing = check_inputs(directory)
        if missing:
            print("构建检查未通过：")
            for m in missing:
                print("  -", m)
            return 1
        version = app_version()
        exe_stat = os.stat(EXE)
        print("输入齐全：%s（v%s，%s 字节，修改于 %s）；4 张截图素材齐全；索引统计可读。"
              % (EXE_NAME, version, _fmt_int(exe_stat.st_size), time.strftime("%Y-%m-%d %H:%M", time.localtime(exe_stat.st_mtime))))
        return 0
    return build(out_path=ns.out, directory=directory)


if __name__ == "__main__":
    sys.exit(main())
