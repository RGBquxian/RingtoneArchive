# -*- coding: utf-8 -*-
r"""补充拆包（v2）：对旧索引里 170 个尚未拆分的 package 粒度整包做增量拆包。

背景
----
旧 build_index.py 的拆包规则只认「包名/目录含现成信号（N款、系列、顿号、区间、特定系统名…）」，
对剩余 170 个整包 0 命中（4 个名称命中的包内只有一个顶层目录）。
其中一部分其实是「多主题 / 多游戏 / 多系统音效主题 / 多模式 / 多软件包」的合集，
只是包名里没有旧规则认得的字样（如「ROG限定主题（11款）」「Windows 7」「OPPO LAB」）。

本脚本沿用旧脚本同一套子包口径与字段，只追加一套补充判定：
  1. 候选 = granularity=package 且 split=false，且有效顶层目录 ≥ 2（音频数>0）；
  2. 有效顶层目录 = 非内部资源目录（framework/app/bundle… 与 (root)，同旧规则）、
     且不是「类型目录 / 格式目录 /结构目录」（ringtones、ui、sounds、system、midi、ogg…）；
  3. 有效顶层目录中音频数 ≥ 2 的至少 2 个（避免 1 条音频的零碎目录）；
  4. 最大顶层目录占比 < 0.95（避免整包只有 1 个主目录 + 1 个附属目录）；
  5. 系统 APP 音效 / 系统文件音效类包默认不拆（它们按「应用/组件」组织，不按机型/主题拆）；
  6. 少数包人工判定后覆盖：FORCE_SPLIT（放松音乐库按主题拆）、FORCE_KEEP（设计音效库/同内容多格式）。

只读所选素材库的 ZIP 目录项，不解压、不写原目录。复用项目内的 build_index。
输出：本工作区 index/split_supplement.json（可重复运行，结果确定）。
"""
import collections
import datetime
import json
import os
import re
import zipfile

if __package__:
    from ._config import paths
    from .. import build_index as BI
else:
    from _config import paths
    import build_index as BI


APP_FAMILY_RE = re.compile(r"系统APP音效|系统文件音效")
# 顶层为「类型 / 格式 / 结构」目录时不计入可拆目录（小写比较）
STRUCT_TOPS = {
    "ringtones", "ringtone", "notifications", "notification", "alarms", "alarm",
    "ui", "sounds", "sound", "ring", "sysring", "sms", "system", "audio", "media",
    "default", "predef", "mid", "aac", "ogg", "wav", "midi", "converted", "digital",
    "ringing tones", "notice alerts", "alerts", "previews", "emergency", "timer",
    "dial", "weather", "volume", "windowsapps", "programs",
    "系统文件音效", "系统界面", "animationsounds",
}
# 内部/系统资源式顶层：com.xxx / com_xxx
STRUCT_TOP_RE = re.compile(r"^com[._]", re.I)
MIN_TOP_AUDIO = 2          # 单个子目录至少 2 条音频才有资格成为子包
TOP1_SHARE_MAX = 0.95      # 最大顶层目录占比上限（>= 该值视为「单主题 + 附属目录」，不拆）

# 人工覆盖（经逐包核查）：ID -> 理由
FORCE_SPLIT = {
    "p0181": "OPPO O Relax 2 放松纯音乐库：explore / Sound mix / listen / unwind 四个功能分区，按分区拆",
    "p0182": "OPPO LAB 白噪音库：10 个主题目录（ChaseDream…Yearn），按主题拆",
    "p0183": "OPPO Relax 1：Ambient Sounds / Music 两个分区，按分区拆",
}
FORCE_KEEP = {
    "p0607": "HarmonyOS 设计音效库：按音效类别（Sound_Effects/Notification/Instruments…）组织的素材库，保留整包",
    "p1020": "Material Design 2 Product Sounds：ogg 与 wav 是同内容两种格式，拆开只会重复，保留整包",
    "p0931": "Mindfulness.app：应用资源包，Guidance 占 98%，拆开无浏览意义，保留整包",
    "p0660": "大众 ID 系列：audiomgnt 占 96%、abox-test 为测试音，保留整包",
    "p0657": "夏普 SH-06D NERV：主应用目录 + ui 类型目录，按应用组织，保留整包",
    "p0598": "OpenHarmony 4：com.ohos.contacts 占 12/17，其余为单条占位音，保留整包",
    "p0014": "AGM M8 Flip：System/Audio/SMS 均为类型目录，保留整包",
    "p0544": "itel MagicX Pro 4G：System/SMS 为类型目录，保留整包",
    "p0039": "HMD Barbie Phone：Ringing Tones / Notice Alerts 为类型目录，保留整包",
    "p0977": "Nokia 6300 4G：Ringing Tones / Notice Alerts 为类型目录，保留整包",
    "p0979": "Nokia 808 PureView：digital / sounds 为类型目录，保留整包",
    "p0980": "Nokia 9500：mid / aac 为格式目录，保留整包",
    "p0847": "现代 H718：midi / converted 为格式目录，保留整包",
    "p0490": "京瓷 Phantom：default / predef 为类型目录，保留整包",
    "p0491": "京瓷 Slider：default / system / predef 为类型目录，保留整包",
    "p0921": "watchOS 10：系统文件音效目录 + AudioResources/AlertTones 为资源类型目录，保留整包",
    "p0985": "Nokia Lumia 1320：WINDOWSAPPS / PROGRAMS / media 为系统级目录，保留整包",
    "p0955": "荣耀 MagicPad 3 Pro 专属：两目录各 1 条开机音（新旧版本），拆开无意义，保留整包",
    "p1063": "金立 ELIFE E7：dial/ringtones/notifications/ui/weather/alarms/volume 均为类型目录，保留整包",
    "p1050": "酷派 S60：sysring / ring 为类型目录，保留整包",
    "p0636": "华硕 P750：system / alarm 为类型目录，保留整包",
    "p0111": "KDE Plasma 6.6：oxygen/ocean 为主题名，但 (root) 下 50 条为 Oxygen 主题散件，拆后边界不清；经核查仍拆为 oxygen/ocean 两个主题子包（见 FORCE_SPLIT）",
}
# 上一行 p0111 实际要拆：从 FORCE_KEEP 移出 —— 改为在 FORCE_SPLIT 中显式声明
FORCE_KEEP.pop("p0111", None)
FORCE_SPLIT["p0111"] = "KDE Plasma 6.6：oxygen 与 ocean 两套系统音效主题，按主题拆"


def is_struct_top(t):
    low = t.lower().strip()
    if low in STRUCT_TOPS:
        return True
    if STRUCT_TOP_RE.match(t):
        return True
    return False


def scan_tops(zp, pkg_name):
    """只读 zip 目录项，按顶层目录汇总音频统计；口径与旧 build_index.py 一致。"""
    tops = collections.OrderedDict()
    with zipfile.ZipFile(zp) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            iname, _fixed = BI.decode_zip_filename(info)
            iname = iname.replace("\\", "/")
            base = iname.rsplit("/", 1)[-1]
            low = iname.lower()
            if "__macosx" in low or base.lower() in BI.JUNK:
                continue
            ext = os.path.splitext(base)[1].lower()
            if ext not in BI.AUDIO_EXT:
                continue
            top = iname.split("/")[0] if "/" in iname else "(root)"
            t = tops.get(top)
            if t is None:
                t = tops[top] = {
                    "audio": 0, "bytes": 0,
                    "formats": collections.Counter(), "kinds": collections.Counter(),
                    "subdirs": collections.Counter(), "dates": [], "rows": [],
                }
            kind = BI.classify(iname)
            t["audio"] += 1
            t["bytes"] += info.file_size
            t["formats"][ext.lstrip(".")] += 1
            t["kinds"][kind] += 1
            inner_dir = iname.rsplit("/", 1)[0] if "/" in iname else "(root)"
            sub = inner_dir.split("/", 1)[1] if "/" in inner_dir else "(root)"
            t["subdirs"][sub] += 1
            t["rows"].append((inner_dir, base, ext.lstrip("."), info.file_size, kind))
            try:
                d = datetime.date(*info.date_time[:3])
                if 1995 <= d.year <= 2026:
                    t["dates"].append(d)
            except Exception:
                pass
    return tops


def build_sub(p, top, ts, idx, parent_hint):
    """构造子包记录：字段与旧 index.json 的 subpackages 保持一致，另加 hint/source。"""
    pid = p["id"]
    spid = "%s-s%02d" % (pid, idx)
    sratio = (ts["audio"] - ts["kinds"].get("other", 0)) / ts["audio"]
    sgran = "file" if sratio >= BI.GRANULARITY_MIN_RATIO else "package"
    meta = BI.parse_meta(top, top)
    # 子包年份提示：先看子目录名里的显式年份，否则继承父包提示（标注 src=parent）
    hint = None
    if meta["year"]:
        hint = {"y": meta["year"], "src": "explicit", "c": "high"}
    elif meta["year_range"]:
        hint = {"r": list(meta["year_range"]), "src": "explicit", "c": "high"}
    elif parent_hint:
        hint = dict(parent_hint)
        hint["src"] = "parent"
        hint["c"] = parent_hint.get("c")
    rec = {
        "id": spid, "package": pid, "package_name": p["name"], "brand": p["brand"],
        "name": top, "dir": top,
        "granularity": sgran, "classified_ratio": round(sratio, 3),
        "audio_count": ts["audio"], "audio_bytes": ts["bytes"],
        "formats": dict(ts["formats"].most_common()),
        "kinds": {k: ts["kinds"][k] for k in BI.KIND_ORDER if ts["kinds"][k]},
        "subdirs": dict(ts["subdirs"].most_common(12)),
        "os_family": meta["os"]["family"] if meta["os"] else None,
        "os_version": meta["os"]["version"] if meta["os"] else None,
        "os_version_status": (
            "versioned" if meta["os"]["version"]
            else ("line_only" if meta["os_line"] else "unversioned")
        ) if meta["os"] else None,
        "os_line": meta["os_line"], "os_line_version": meta["os_line_version"],
        "year": meta["year"], "year_range": meta["year_range"],
        "entry_date_min": min(ts["dates"]).isoformat() if ts["dates"] else None,
        "entry_date_max": max(ts["dates"]).isoformat() if ts["dates"] else None,
        "hint": hint,
        "source": "supplement",
    }
    # 逐条类型（页面不展示，但保留可追溯性：子包粒度=file 时 kinds 才有统计意义）
    return rec


def keep_reviewed_hints(previous, records):
    """保留相同父包和目录的已有提示。子包序号按文件数重排，不能单用 ID 匹配。"""
    def identity(item):
        return tuple(item.get(k) for k in ("package", "package_name", "brand", "dir"))

    existing = {}
    for item in previous:
        key = identity(item)
        if key in existing:
            raise ValueError(f"旧拆包表的目录身份重复：{key!r}")
        existing[key] = item
    review = []
    for record in records:
        before = existing.get(identity(record))
        if not before or not before.get("hint") or record.get("year") or record.get("year_range"):
            continue
        old = before["hint"]
        proposed = record.get("hint")
        if old == proposed:
            continue
        # 目录同名但素材已更换时，不能把旧日期无条件套到新素材上。
        if any(before.get(k) != record.get(k) for k in ("audio_count", "audio_bytes", "formats")):
            raise ValueError(f"{record['id']} 素材与年份均变化，请先核对 split_supplement.json 的 {record['dir']}")
        record["hint"] = old
        review.append({"id": record["id"], "dir": record["dir"], "kept": old, "proposed": proposed})
    return review


def main(argv=None):
    args = paths.parse_paths("对所选索引做增量拆包", argv, staging=True)
    idx = paths.load_index(args.index_dir)
    ROOT = paths.source_root(args.source_root, meta=idx.get("meta", {}))
    if not os.path.isdir(ROOT):
        raise SystemExit("素材库目录不存在，保留原拆包表：" + ROOT)
    OUT = os.path.join(args.index_dir, "split_supplement.json")
    hp = os.path.join(args.index_dir, "year_hints_v2.json")
    hints = paths.read_json(hp) if os.path.exists(hp) else {}
    hpkg = hints.get("packages", {})
    pkgs = idx["packages"]

    # zip 路径映射（只读定位，按索引 path 直接拼）
    def zip_path(p):
        return paths.package_file(ROOT, p["path"], args.staged_package)

    unsplit = [p for p in pkgs if p["granularity"] == "package" and not p["split"]]
    new_subs = []
    upd = {}
    audit = []
    skipped_missing = []

    for p in unsplit:
        pid = p["id"]
        zp = zip_path(p)
        if not os.path.exists(zp):
            skipped_missing.append(pid)
            audit.append({"id": pid, "name": p["name"], "decision": "keep",
                          "reason": "zip 文件不存在", "tops": []})
            continue
        tops = scan_tops(zp, p["name"])
        valid = [(t, ts) for t, ts in tops.items()
                 if ts["audio"] > 0 and not BI.SPLIT_INTERNAL_RE.search(t)]
        top_brief = [[t, ts["audio"]] for t, ts in sorted(tops.items(), key=lambda x: -x[1]["audio"])[:14]]

        reason = None
        if pid in FORCE_KEEP:
            reason = FORCE_KEEP[pid]
            decision = "keep"
        elif pid in FORCE_SPLIT:
            decision = "split"
            reason = FORCE_SPLIT[pid]
        else:
            cand = [(t, ts) for t, ts in valid if not is_struct_top(t)]
            cand_audio = [(t, ts) for t, ts in cand if ts["audio"] >= MIN_TOP_AUDIO]
            total = sum(ts["audio"] for _, ts in valid) or 0
            top1 = (max(ts["audio"] for _, ts in valid) / total) if total else 0.0
            # 候选足够多（≥3 个，如「N款」主题包里有几款只有 1 条充电动画音）时，允许 1 条音频的目录也成为子包；
            # 只有 2 个候选目录时，要求两者都 ≥ MIN_TOP_AUDIO 条，避免「主目录 + 1 条杂物」被误拆。
            enough = len(cand_audio) >= 2 or (len(cand) >= 3 and len(cand_audio) >= 2)
            if APP_FAMILY_RE.search(p["name"]):
                decision, reason = "keep", "系统 APP/系统文件音效包：按应用/组件目录组织，不按机型或主题拆"
            elif len(valid) < 2:
                decision, reason = "keep", "有效顶层目录不足 2 个（单目录或均为内部资源目录）"
            elif not enough:
                decision, reason = "keep", "去掉类型/格式/结构目录后，可成子包的顶层目录不足 2 个"
            elif top1 >= TOP1_SHARE_MAX:
                decision, reason = "keep", "最大顶层目录占比 %.0f%%（单主题 + 附属目录），拆开无意义" % (top1 * 100)
            else:
                decision, reason = "split", "多条目合集：%d 个有效顶层目录（最大占比 %.0f%%）" % (len(cand), top1 * 100)

        if decision == "split":
            cand = [(t, ts) for t, ts in valid if not is_struct_top(t)]
            if len(cand) < 3:
                cand = [(t, ts) for t, ts in cand if ts["audio"] >= MIN_TOP_AUDIO]
            cand.sort(key=lambda x: (-x[1]["audio"], x[0]))
            ph = hpkg.get(pid)
            sub_ids = []
            for i, (t, ts) in enumerate(cand, 1):
                rec = build_sub(p, t, ts, i, ph)
                new_subs.append(rec)
                sub_ids.append(rec["id"])
            in_subs = sum(r["audio_count"] for r in new_subs if r["package"] == pid)
            upd[pid] = {
                "split": True, "subpackage_count": len(sub_ids), "subpackages": sub_ids,
                "audio_in_subs": in_subs, "audio_out_subs": p["audio_count"] - in_subs,
            }
            audit.append({"id": pid, "name": p["name"], "decision": "split",
                          "reason": reason, "tops": top_brief, "sub_count": len(sub_ids)})
        else:
            audit.append({"id": pid, "name": p["name"], "decision": "keep",
                          "reason": reason, "tops": top_brief})

    previous = paths.read_json(OUT).get("subpackages", []) if os.path.isfile(OUT) else []
    review = keep_reviewed_hints(previous, new_subs)
    by_pkg = collections.Counter(s["package"] for s in new_subs)
    out = {
        "meta": {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "source_index": "index.json",
            "source_root": ROOT,
            "schema": "split_supplement/v2",
            "rule": (
                "补充拆包规则 v2（仅对旧索引中 granularity=package 且 split=false 的 170 个整包）："
                "顶层目录按旧规则排除内部资源目录（framework/app/bundle… 与 (root)）后，"
                "再去掉类型/格式/结构目录（ringtones、ui、sounds、system、midi、ogg 等），"
                "剩余目录中音频数≥2 的须有≥2 个、且最大目录占比<95%；"
                "系统APP音效/系统文件音效包默认不拆；个别包经人工核查由 FORCE_SPLIT/FORCE_KEEP 覆盖。"
                "子包 id 形如 pXXXX-sNN（按子目录音频数降序编号），字段口径与旧索引 subpackages 相同；"
                "子包年份提示 hint：子目录名含显式年份则 src=explicit，否则继承父包提示 src=parent，已有提示与重算差异列入 year_review 并保留旧值。"
                "只读 zip 目录项，不解压、不改动原始文件。"
            ),
            "counts": {
                "unsplit_packages": len(unsplit),
                "split_packages": len(upd),
                "new_subpackages": len(new_subs),
                "kept_packages": len(unsplit) - len(upd),
                "missing_zips": len(skipped_missing),
            },
        },
        "year_review": review,
        "subpackages": new_subs,
        "packages": upd,
        "audit": audit,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({
        "unsplit": len(unsplit), "split": len(upd), "new_subs": len(new_subs),
        "year_review": len(review), "kept": len(unsplit) - len(upd),
        "out": OUT, "bytes": os.path.getsize(OUT),
    }, ensure_ascii=False, indent=1))
    print("split packages:", ", ".join("%s(%d)" % (k, v) for k, v in by_pkg.items()))


if __name__ == "__main__":
    main()
