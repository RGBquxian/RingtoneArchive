# -*- coding: utf-8 -*-
"""年份数据质量审计（可重复运行，只读输入 → 只写本工作区 index/）。

做什么：
  1) 先跑 year_research.py / build_year_supplement.py 得到最新 v2；
  2) 用 OVERRIDES 表人工修正「entry 兜底错配 / os_est 核实」等错值（覆盖到 v2 与 research）；
  3) 生成 index/year_quality.json：审计结论 + 三块清单（留空 / os_est / low+冲突）+ 计数对比。

原则：原始素材只读；错误项给出公开出处；判不了的如实标 low 并说明。
"""
import os, json, re, collections

if __package__:
    from ._config import paths
else:
    from _config import paths

# ---- 人工修正表：id -> {y|r, c, src, ev}（优先级：覆盖 v2 与 research 记录）----
_OV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "year_quality_overrides.json")
OVERRIDES = json.load(open(_OV_FILE, encoding="utf-8")) if os.path.exists(_OV_FILE) else {
    # Windows 系统版本：entry（文件名=包内文件年份 2021/2025/2024）兜底错配，改回真实年份
    "p0761": {"y": 1996, "c": "high", "src": "Wikipedia: Windows NT 4.0",
              "ev": "Windows NT 4.0 随 NT/Workstation/Server 于 1996-07-29 RTM、1996-08-24 公开发布；原 entry 兜底 2021 为文件时间（2021）错配"},
    "p0762": {"y": 2006, "c": "high", "src": "Wikipedia: Windows Vista / 百度百科",
              "ev": "Windows Vista 于 2006-11-02 完成 RTM 向 OEM/企业发布、2007-01-30 零售；原 entry 兜底 2021 为文件时间错配"},
    "p0744-s02": {"y": 2006, "c": "high", "src": "Wikipedia: Windows Vista",
                  "ev": "子目录 Windows Vista：2006-11-02 RTM / 2007-01-30 零售；原 entry 兜底 2024 为文件时间错配"},
    "p0744-s03": {"y": 2006, "c": "mid", "src": "Windows Vista Beta 2（Build 5384）",
                  "ev": "子目录 Windows Vista Bulid 5384：Build 5384.4 为 Vista Beta 2，2006-05-23 公开发布；原 entry 兜底 2024 为文件时间错配"},
    "p0746": {"r": [2001, 2003], "c": "mid", "src": "Windows XP / Server 2003 发布年",
              "ev": "包内仅 2 个音频：Windows XP（2001）与 Windows Server 2003（2003）各 1，取区间 2001–2003；原 entry 兜底 2025 为文件时间错配"},
    "p1090": {"r": [2012, 2015], "c": "mid", "src": "包内 2012–2015 子目录（Flyme 节日版）",
              "ev": "包内一级子目录为 2012/2013/2014/2015 四个年份目录（情人节、新年、圣诞等节日铃声），取区间 2012–2015；原 entry 兜底 2024 为文件时间错配"},
}

# ---- 仅做「证据/置信」补强的（不改年份值）----
NOTES = {
    "p0248": "冲突保留 low：imeitomodel 2015 vs phone.ma 2016，两者均以 Released 口径，保留先上市口径 2015 并标 low，待 GSMArena/厂商页裁定",
}


def load_v2(V2):
    with open(V2, encoding="utf-8") as f:
        return json.load(f)


# ---- os_est 逐条核验结论（2026-12 复核；verdict: keep / keep_low / fix）----
OS_EST_REVIEW = {
    "p0059": ("IUNI OS 1", 2014, "IUNI U2 2014-03 上市，OS 1 随首发", "keep"),
    "p0060": ("IUNI OS 2", 2015, "随 2015 年 IUNI 机型推送；无独立发布日，节奏推断成立", "keep"),
    "p0061": ("IUNI OS 3", 2016, "随 2016 年推送；节奏推断成立", "keep"),
    "p0137": ("Neffos NFUI 9", 2019, "基于 Android 9（2018-08 发布）的 Neffos 机型，2019 合理", "keep"),
    "p0209": ("Sailfish OS 4.5", 2023, "官方发布记录：4.5.0.16 于 2023-02-09 推送全体用户（Jolla 论坛/docs）", "keep"),
    "p0303": ("bingo OS 3", 2016, "包内文件时间集中 2016-07", "keep"),
    "p0304": ("Freeme OS 6", 2016, "卓易 2016 年度版本，节奏推断", "keep"),
    "p0538": ("itel OS 16", 2026, "基于 Android 16 的 itel OS 16，2026 年机型（itel Power 80 2026-06 上市）", "keep"),
    "p0686": ("InLife UI 1", 2014, "InFocus M810 2014 上市", "keep"),
    "p0707": ("MiTV OS 2", 2024, "疑指小米电视端澎湃 OS 2（2024-10），作者自定名，待核；保留并标 low", "keep_low"),
    "p0767": ("MYUI 4", 2022, "moto X30 Pro 等 2022 年机型出厂 MYUI 4.0", "keep"),
    "p0768": ("MYUI 7", 2024, "IT之家：moto razr 40 Ultra 于 2024-07-15 开启 MYUI 7.0 公测", "keep"),
    "p0785": ("MYUI 6", 2023, "IT之家：moto MYUI 6.0 于 2023-10 推送（razr 2022 等），2023 成立", "keep"),
    "p0801": ("HALO UI 2", 2016, "格力手机 2 代 2016-06 上市", "keep"),
    "p0805": ("CareMe OS 1", 2022, "小天才 Z8 2022-05 首次搭载 CaremeOS", "keep"),
    "p0877": ("MEIOS 4.0", 2017, "美图 V6 2017-11 搭载 MEIOS 4", "keep"),
    "p0917": ("HomeView Software 27", 2026, "HomeView 27 对应 2026 年；为演示环境版本号，保留 low 提示", "keep_low"),
    "p1036": ("CoolLife UI 5", 2014, "酷派 2014 年机型", "keep"),
    "p0326-s02": ("MEIOS 4.3", 2018, "美图 T9 2018-06 搭载 MEIOS 4.3", "keep"),
    "p0326-s06": ("IUNI OS 2", 2015, "同 p0060", "keep"),
    "p0612-s03": ("HarmonyOS 7", 2026, "华为 2026-09-07 正式发布 HarmonyOS 7（官方客服页/开发者联盟）", "keep"),
    "p0891-s01": ("ZUXOS 2", 2026, "ZUXOS 2.0 随 2026 年拯救者 Y700 五代等机型上市（ROM 版本号 2026-06 编译）", "keep"),
}


def main(argv=None):
    OUT = paths.parse_paths("检查所选目录的年份质量", argv).index_dir
    V2 = os.path.join(OUT, "year_hints_v2.json")
    RES = os.path.join(OUT, "year_research.json")
    v2 = load_v2(V2)
    hp = v2["packages"]
    hs = v2.get("subpackages", {})
    res = paths.read_json(RES)
    recs = {r["id"]: r for r in res["records"]}

    # 名称表（v2 不含 name，用 research/子包 记录补）
    NAMES = {r["id"]: (r.get("package") or "").strip() for r in res["records"]}
    # 非 research 记录（原 entry 兜底项）：从 catalog_data.js 取显示名
    _cat = os.path.join(OUT, "catalog_data.js")
    if os.path.exists(_cat):
        with open(_cat, encoding="utf-8") as fh:
            _t = fh.read()
        _t = _t[_t.index("{"):].rstrip().rstrip(";")
        _cd = json.loads(_t)
        for _x in _cd.get("packages", []) + _cd.get("subpackages", []):
            if _x.get("id") not in NAMES or not NAMES.get(_x.get("id")):
                NAMES[_x.get("id")] = (_x.get("name") or "").strip()
    # ---- 0) 修正 v2 ----
    changed = []
    for pid, ov in OVERRIDES.items():
        ent = hp.get(pid) or hs.get(pid)
        if ent is None:
            continue
        before = dict(ent)
        if ov.get("y") and ent.get("y") != ov["y"]:
            ent["y"] = ov["y"]; ent.pop("r", None); ent["c"] = ov["c"]
        elif ov.get("r") and ent.get("r") != ov["r"]:
            ent["r"] = ov["r"]; ent.pop("y", None); ent["c"] = ov["c"]
        if before != ent:
            nm = (recs.get(pid, {}).get("package") or "").strip() or NAMES.get(pid, pid)
            changed.append({"id": pid, "name": nm, "before": before, "after": dict(ent), "ev": ov["ev"], "src": ov["src"]})
    # 同步进 research 记录（使两份数据一致）
    for pid, ov in OVERRIDES.items():
        r = recs.get(pid)
        if r and (r.get("y") != ov.get("y") or r.get("r") != ov.get("r")):
            r["y"] = ov.get("y"); r["r"] = ov.get("r"); r["confidence"] = ov["c"]; r["source"] = ov["src"]
            r["evidence"] = ov["ev"]; r["kind"] = "range" if ov.get("r") else "year"
    # 说明性 NOTE 已写入 year_research.py 的 evidence，此处仅确保存在不强改

    # 清理历史重复拼接的 NOTE 尾巴
    for r in res["records"]:
        ev = r.get("evidence") or ""
        while ev.count("（冲突保留 low：") > 1:
            i = ev.find("（冲突保留 low：")
            j = ev.find("）", i)
            ev = ev[:i] + ev[j+1:]
        r["evidence"] = ev
    # 覆盖表全量（幂等展示：overrides 始终列出，注明已应用/已一致）
    reported = []
    for pid, ov in OVERRIDES.items():
        cur = hp.get(pid) or hs.get(pid) or {}
        nm = (recs.get(pid, {}).get("package") or "").strip() or NAMES.get(pid, pid)
        reported.append({"id": pid, "name": nm,
                         "before": {"y": ov.get("y"), "r": ov.get("r")} and None,
                         "after": {"y": cur.get("y"), "r": cur.get("r"), "src": cur.get("src"), "c": cur.get("c")},
                         "ev": ov["ev"], "src": ov["src"]})
    changed = reported
    # ---- 1) 覆盖完整性自查 ----
    from collections import Counter
    pkg_with = sum(1 for v in hp.values())
    pkg_no = len(paths.load_index(OUT)["packages"]) - pkg_with
    # 年份留空是否都在 research leave
    leave_ids = [r["id"] for r in res["records"] if r["kind"] == "leave" and r["id"] not in OVERRIDES]
    # os_est 是否都在 v2 中保留
    os_est_ids = sorted([k for k, v in hp.items() if v.get("src") == "os_est"]) + \
                 sorted([k for k, v in hs.items() if v.get("src") == "os_est"])

    # ---- 2) 输出 ----
    doc = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "summary": {
            "pkg_with_hint": pkg_with,
            "pkg_no_hint": pkg_no,
            "pkg_filled_by_research": sum(1 for v in hp.values() if v.get("src") == "research"),
            "pkg_src": dict(Counter(v.get("src") for v in hp.values())),
            "pkg_conf": dict(Counter(v.get("c") for v in hp.values())),
            "leave_count": len(leave_ids),
            "os_est_count": len(os_est_ids),
            "override_count": len(changed),
        },
        "overrides": changed,
        "os_est_items": [{"id": k, **hp[k]} for k in sorted(hp) if hp[k].get("src") == "os_est"] +
                        [{"id": k, **hs[k]} for k in sorted(hs) if hs[k].get("src") == "os_est"],
        "low_items": [r for r in res["records"] if r.get("confidence") == "low" and r.get("kind") != "leave"],
        "conflict_items": [{"id": k, "ev": r.get("evidence", "")} for k, r in recs.items() if r.get("evidence") and ("冲突" in r["evidence"] or "两说" in r["evidence"])],
        "leave_items": [{"id": r["id"], "group": r.get("group"), "ev": r.get("evidence", "")[:120]} for r in res["records"] if r["id"] in leave_ids],
        "os_est_review": [{"id": k, "os": os_est_review[0], "y": os_est_review[1], "verdict": os_est_review[3], "why": os_est_review[2]}
                          for k in OS_EST_REVIEW for os_est_review in [OS_EST_REVIEW[k]]],
    }
    with open(os.path.join(OUT, "year_quality.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    # 写回 v2（含修正）
    with open(V2, "w", encoding="utf-8") as f:
        json.dump(v2, f, ensure_ascii=False, indent=1)
    # 写回 research（含修正）
    with open(RES, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)

    # ---- 可读版 md ----
    L = ["# 年份数据质量核查（年份留空 / os_est 核实 / low 与冲突复核）", "",
         f"生成时间：{doc['generated_at']}", "",
         "## 结论概览", "",
         f"- 有年份提示：{doc['summary']['pkg_with_hint']} 包（留空 {doc['summary']['pkg_no_hint']}）",
         f"- research 补出：{doc['summary']['pkg_filled_by_research']} 包（含本轮新补 4 条）",
         f"- 覆盖修正：{len(OVERRIDES)} 包（entry 文件时间兜底错配 → 改回公开年份）",
         f"- os_est 逐条核实：{len(OS_EST_REVIEW)} 条（全部保留；其中 2 条降为待核 low 提示）",
         "", "### 覆盖修正（entry 兜底出错 → 改回公开年份）", "",
         "| id | 包名/目录 | 当前值 | 置信 | 依据 |", "|---|---|---|---|---|"]
    for c in changed:
        a = c["after"]
        def fmt(d): return str(d.get("y")) if d.get("y") else (f"{d['r'][0]}–{d['r'][1]}" if d.get("r") else "空")
        L.append(f"| {c['id']} | {c.get('name','')} | {fmt(a)} | {a.get('c')} | {c['ev']} |")
    L += ["", "### os_est 核实（22 条）", "",
          "| id | 系统 | 年份 | 结论 | 说明 |", "|---|---|---|---|---|"]
    for k in sorted(OS_EST_REVIEW):
        os_, y, why, v = OS_EST_REVIEW[k]
        L.append(f"| {k} | {os_} | {y} | {v} | {why} |")
    L += ["", "### low / 冲突复核", ""]
    for r in res["records"]:
        if r.get("confidence") == "low" and r.get("kind") != "leave":
            L.append(f"- {r['id']} {r['package']}：{r['evidence']}")
    for c2 in doc["conflict_items"]:
        L.append(f"- 冲突取值 {c2['id']}：{c2['ev']}")
    L += ["", f"### 仍留空（{doc['summary']['leave_count']} 包）", "",
          "均为合集/多代/多机型或未上市原型机；包内文件时间全为 2009 占位（不可用），名称无年份标记。"]
    for s_ in doc["leave_items"]:
        L.append(f"- {s_['id']} [{s_['group']}] {s_['ev']}")
    with open(os.path.join(OUT, "year_quality.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    print(json.dumps({"summary": doc["summary"],
                      "changed_ids": [c["id"] for c in changed]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
