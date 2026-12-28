# -*- coding: utf-8 -*-
"""entry 来源年份清理（系统性，可重复运行）。

背景：year_hints 的 `entry` 兜底 = 用「包内最早/最晚文件时间」的年份当发布年，而文件时间实际是
     打包/拷贝日期（2021-2024 等），置信只有 low。本脚本做两件事：
  1) 对已核实的明显错配（ENGINE_FIXES）改回公开年份，src 记为 research；
  2) 对其余 entry 条目按可信度分级（tag），输出「待核清单」index/entry_audit.json|md。

产出的 tag：
  suspect_bundle  —— 打包日聚集（同一天打包 >=3 个包）或打包日在 2020 年后且包名无线索
  suspect_old     —— 包名含旧机型/旧系统代际（E15i/X10i/Lumia/BlackBerry/GT-* 等）而 entry 年份很晚
  ok_range        —— 区间型（信息量低但不算错，仅作参考）
  ok_single       —— 单年型且无明显矛盾（仍为 low，仅作参考）
输出：index/entry_audit.json、index/entry_audit.md
"""
import os, json, re, collections, datetime

if __package__:
    from ._config import paths
else:
    from _config import paths

# 已核实的 entry 兜底错配：改为公开年份
ENGINE_FIXES = {
    "p0867": {"y": 2010, "c": "high", "src": "百度百科 / 新浪科技 2010",
              "ev": "索尼爱立信 X10i（E10i 同代）2010-03 上市（百度百科/新浪科技）；原 entry 2023 为打包日期错配"},
    "p0868": {"y": 2010, "c": "high", "src": "百度百科 索尼爱立信 E15i(X8)",
              "ev": "索尼爱立信 X8（E15i）2010-09 上市（百度百科/搜狗百科）；原 entry 2023 为打包日期错配"},
    "p0834": {"y": 2014, "c": "high", "src": "百度百科 海信 X8T / 海信官方论坛 2014-03",
              "ev": "海信 X8T（X8 系列）2014-03 发布、2014-04 开售（百度百科/海信官方论坛）；原 entry 2021 为打包日期错配"},
    "p0984": {"y": 2013, "c": "high", "src": "人民网 / CNMO 2013",
              "ev": "Nokia Lumia 1020 2013-09 发布（人民网/CNMO 诺基亚机型盘点）；原 entry [2014,2019] 为打包日期区间错配"},
    "p0986": {"y": 2013, "c": "high", "src": "人民网 / CNMO 2013-10-22",
              "ev": "Nokia Lumia 1520 2013-10-22 发布（人民网/CNMO）；原 entry [2014,2019] 为打包日期区间错配"},
    "p0987": {"y": 2014, "c": "high", "src": "人民网 2014-04-08",
              "ev": "Nokia Lumia 630 2014-04-08 中国发布（人民网/CNMO）；原 entry 2015 为打包日期错配"},
    "p1100": {"y": 2017, "c": "high", "src": "中关村在线 黑莓 KEYone",
              "ev": "黑莓 KEYone 上市 2017-08（中关村在线）；原 entry 2020 为打包日期错配"},
    "p1106": {"y": 2014, "c": "high", "src": "中关村在线 黑莓 Passport",
              "ev": "黑莓 Passport 2014-09 上市（Silver Edition 为 2015-08）；原 entry 2020 为打包日期错配"},
    "p1107": {"y": 2015, "c": "high", "src": "中关村在线 / GSMArena 黑莓 Priv",
              "ev": "黑莓 Priv 2015-11 上市；原 entry 2020 为打包日期错配"},
    "p1108": {"y": 2013, "c": "high", "src": "中关村在线 黑莓 Z10",
              "ev": "黑莓 Z10 2013-01 上市；原 entry 2020 为打包日期错配"},
}

OLD_MODEL_RX = re.compile(
    r"(E15i|X10i|X8\b|Lumia|Blackberry|BlackBerry|E71|E72|N97|5800|5230|C5-|E52|6120|3100|1100|"
    r"K800i|W810i|S700i|P990|GT-S\d|GT-I\d|SM-G\d|SM-A\d|iPhone \d|iPh)")
BUNDLE_YEAR_MIN = 2020


def load_catalog(OUT):
    p = os.path.join(OUT, "catalog_data.js")
    with open(p, encoding="utf-8") as f:
        t = f.read()
    t = t[t.index("{"):].rstrip().rstrip(";")
    return json.loads(t)


def main(argv=None):
    OUT = paths.parse_paths("按所选目录的 catalog_data.js 生成核查清单", argv).index_dir
    cat = load_catalog(OUT)
    pkgs = cat["packages"]
    subs = cat["subpackages"]
    by_id = {x["id"]: x for x in pkgs}
    by_id.update({x["id"]: x for x in subs})

    # 打包日聚集度（仅包级有 entry 日期字段）
    day_cnt = collections.Counter((p.get("entry") or "")[:10] for p in pkgs if p.get("entry"))

    # 修正项：以覆盖表 year_quality_overrides.json 中「原 entry 项」为准（幂等展示）
    changed = []
    for pid, fx in ENGINE_FIXES.items():
        x = by_id.get(pid)
        if not x:
            continue
        changed.append({"id": pid, "name": x["name"],
                        "before": "entry(打包日期)", "after": fx["y"],
                        "ev": fx["ev"], "src": fx["src"]})

    # ---- 分级 ----
    items = []
    for kind, lst in (("pkg", pkgs), ("sub", subs)):
        for x in lst:
            if x.get("src") != "entry":
                continue
            y = x.get("y"); r = x.get("r")
            nm = x.get("name") or ""
            ent = x.get("entry") or ""
            tags = []
            if r:
                tags.append("ok_range")
            elif y:
                if OLD_MODEL_RX.search(nm) and y >= 2015:
                    tags.append("suspect_old")
                if kind == "pkg" and ent:
                    d10 = ent[:10]
                    if day_cnt.get(d10, 0) >= 3:
                        tags.append("suspect_bundle")
                    elif int(ent[:4]) >= BUNDLE_YEAR_MIN:
                        tags.append("suspect_bundle")
                if not tags:
                    tags.append("ok_single")
            else:
                tags.append("empty")
            items.append({"id": x["id"], "kind": kind, "name": nm, "y": y, "r": r,
                          "entry_date": ent, "tags": tags})

    cnt = collections.Counter(t for it in items for t in it["tags"])
    doc = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "summary": {
            "entry_total": len(items),
            "pkg_entry": sum(1 for it in items if it["kind"] == "pkg"),
            "sub_entry": sum(1 for it in items if it["kind"] == "sub"),
            "fixed": len(changed),
            "tags": dict(cnt),
        },
        "fixes": changed,
        "suspect": [it for it in items if any(t.startswith("suspect") for t in it["tags"])],
        "items": items,
    }
    with open(os.path.join(OUT, "entry_audit.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    # ---- 可读版 ----
    L = ["# entry 来源年份清理与待核清单", "",
         f"生成时间：{doc['generated_at']}", "",
         f"- entry 条目共 {len(items)} 条（包级 {doc['summary']['pkg_entry']} / 子包 {doc['summary']['sub_entry']}）",
         f"- 本次核实修正 {len(changed)} 条", ""]
    if changed:
        L += ["## 已修正（entry 打包日错配 → 公开年份）", "",
              "| id | 名称 | 原 entry 值 | 修正为 | 依据 |", "|---|---|---|---|---|"]
        for c in changed:
            L.append(f"| {c['id']} | {c['name']} | {c['before']} | {c['after']} | {c['ev']} |")
        L.append("")
    L += ["## 待核清单（suspect）", "",
          "| id | 类型 | 名称 | entry 值 | 标记 |", "|---|---|---|---|---|"]
    for it in doc["suspect"][:200]:
        val = it["y"] if it["y"] else (f"{it['r'][0]}–{it['r'][1]}" if it["r"] else "空")
        L.append(f"| {it['id']} | {it['kind']} | {it['name'][:44]} | {val} | {','.join(it['tags'])} |")
    L += ["", f"（共 {len(doc['suspect'])} 条，完整见 entry_audit.json）", ""]
    with open(os.path.join(OUT, "entry_audit.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    # ---- low 置信完整清单（user 要求：low 的 408 条列出清单）----
    low = [("pkg", x) for x in pkgs if x.get("c") == "low"] + \
          [("sub", x) for x in subs if x.get("c") == "low"]
    lrows = []
    for k, x in low:
        lrows.append({"id": x["id"], "kind": k, "name": x.get("name"),
                      "y": x.get("y"), "r": x.get("r"), "src": x.get("src")})
    ldoc = {"generated_at": doc["generated_at"],
            "note": "全部 c=low 的年份提示（entry 打包日兜底为主，另有低置信 research 与继承父包）。",
            "count": {"pkg": sum(1 for r in lrows if r["kind"] == "pkg"),
                      "sub": sum(1 for r in lrows if r["kind"] == "sub"), "total": len(lrows)},
            "by_src": dict(collections.Counter(r["src"] for r in lrows)),
            "items": lrows}
    with open(os.path.join(OUT, "low_year_list.json"), "w", encoding="utf-8") as f:
        json.dump(ldoc, f, ensure_ascii=False, indent=1)
    LL = ["# low 置信年份清单（%d 条）" % len(lrows), "",
          f"生成时间：{doc['generated_at']}", "",
          "| 来源 | 条数 |", "|---|---|"] + \
         [f"| {k} | {v} |" for k, v in collections.Counter(r["src"] for r in lrows).most_common()] + \
         ["", "| id | 类型 | 名称 | 年份 | 来源 |", "|---|---|---|---|---|"]
    for r_ in lrows:
        val = r_["y"] if r_["y"] else (f"{r_['r'][0]}–{r_['r'][1]}" if r_["r"] else "空")
        LL.append(f"| {r_['id']} | {r_['kind']} | {(r_['name'] or '')[:46]} | {val} | {r_['src']} |")
    with open(os.path.join(OUT, "low_year_list.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(LL) + "\n")

    print(json.dumps({"summary": doc["summary"],
                      "low_count": ldoc["count"],
                      "fixed_ids": [c["id"] for c in changed]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
