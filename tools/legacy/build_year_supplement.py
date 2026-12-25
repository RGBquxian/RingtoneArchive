# -*- coding: utf-8 -*-
"""年份补强（在当前工作区运行）：对 111 个无年份提示的包补录“机型/上市年”。

输入：旧工作区 index/{index.json,year_hints.json}（只读）
输出（当前工作区 index/）：
  year_supplement.json  补录表本体（逐包：id/name/year|range/confidence/evidence/source），可继续增补
  year_hints_v2.json    合并后的年份提示（旧 999 包 + 补录），格式与原 year_hints.json 指标一致（同口径）
  year_report.json      新旧对比 + 未补项分类
  year_supplement.md    可读版（人看用）

原则：只补有公开出处的，不确定/非单一型号如实留空，不硬凑单年。
"""
import os, json, collections, datetime, re

OLD = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19"
HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(HERE, "index")
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "year_research.py")

GROUPS = {
    "model": "机型/设备", "os_version": "系统版本", "os_line": "系统子版本/渠道",
    "not_single": "合集/多代（非单一型号）", "unreviewed": "未核查",
}


def _extract_plan():
    """静态切出 year_research.py 里的 R = {...} 字面量（ast.literal_eval，不执行代码）。"""
    import ast
    with open(SRC, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "R" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError("R not found")


def load_plan():
    """从 year_research.py 的 R 表读取补录计划（单一数据源，避免重复维护）。"""
    return _extract_plan()


def summarize(hints):
    items = list(hints.items())
    ids_pkg = None
    cnt = collections.Counter()
    for _k, v in items:
        cnt[v["src"]] += 1
    return cnt


def main():
    idx = json.load(open(os.path.join(OLD, "index", "index.json"), encoding="utf-8"))
    old = json.load(open(os.path.join(OLD, "index", "year_hints.json"), encoding="utf-8"))
    hp = old["packages"]
    pkgs = idx["packages"]
    by_id = {p["id"]: p for p in pkgs}
    plan = load_plan()

    now = datetime.datetime.now().isoformat(timespec="seconds")

    # ---- 1) 补录表（逐条 only 无提示包）
    sup = []
    for pid, r in plan.items():
        p = by_id[pid]
        sup.append({
            "id": pid, "name": p["name"], "brand": p.get("brand"), "path": p["path"],
            "year": r.get("y"), "range": r.get("r"),
            "confidence": r.get("c"), "group": r.get("grp"),
            "evidence": r.get("ev", ""), "source": r.get("src", ""),
        })
    sup.sort(key=lambda x: (0 if x["year"] or x["range"] else 1, x["id"]))

    # ---- 2) 合并年份提示
    new_hints = dict(hp)
    added = {}
    for s in sup:
        if s["year"] is not None:
            rec = {"y": s["year"], "src": "research", "c": s["confidence"]}
        elif s["range"] is not None:
            rec = {"r": s["range"], "src": "research", "c": s["confidence"]}
        else:
            continue
        new_hints[s["id"]] = rec
        added[s["id"]] = rec

    def summary_block(hints, n_total):
        c = collections.Counter(v["src"] for v in hints.values())
        cc = collections.Counter(v["c"] for v in hints.values())
        return {
            "total": n_total,
            "with_hint": len(hints),
            "with_hint_pct": round(100 * len(hints) / n_total, 1),
            "by_src": {k: c.get(k, 0) for k in ["explicit", "os", "os_est", "model", "entry", "research"]},
            "by_conf": {"high": cc.get("high", 0), "mid": cc.get("mid", 0), "low": cc.get("low", 0)},
            "conf_high_pct": round(100 * cc.get("high", 0) / n_total, 1),
            "conf_mid_pct": round(100 * cc.get("mid", 0) / n_total, 1),
            "conf_low_pct": round(100 * cc.get("low", 0) / n_total, 1),
            "no_hint": n_total - len(hints),
        }

    pkg_sum = summary_block(new_hints, len(pkgs))
    sub_hints = old.get("subpackages", {})
    sub_sum = summary_block(sub_hints, len(idx.get("subpackages", [])) if "subpackages" in idx else 0)

    out = {
        "generated_at": now,
        "based_on": OLD + r"\index\year_hints.json",
        "summary": {"packages": pkg_sum, "subpackages": sub_sum},
        "packages": {k: new_hints[k] for k in sorted(new_hints)},
        "subpackages": old.get("subpackages", {}),
        "note": "packages 优先级 explicit > os > os_est > model > research > entry；research 为本次人工核查补录（有公开出处，置信 high/mid）。留空项见 year_supplement.json。dump_code 沿用旧版 dump，未改动原包/原索引。",
    }
    with open(os.path.join(OUT, "year_hints_v2.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    # ---- 3) 补录表本体
    sup_doc = {
        "generated_at": now,
        "based_on": OLD + r"\index\year_hints.json",
        "note": "逐包结论：year=补出单年 / range=补出区间 / 两者皆 null=明确留空（reason 说明）。confidence 仅对补出项有效。",
        "count": {
            "no_hint_before": sum(1 for p in pkgs if p["id"] not in hp),
            "filled_year": sum(1 for s in sup if s["year"] is not None),
            "filled_range": sum(1 for s in sup if s["range"] is not None),
            "left_empty": sum(1 for s in sup if s["year"] is None and s["range"] is None),
            "unreviewed": sum(1 for s in sup if s["group"] == "unreviewed"),
        },
        "records": sup,
    }
    with open(os.path.join(OUT, "year_supplement.json"), "w", encoding="utf-8") as f:
        json.dump(sup_doc, f, ensure_ascii=False, indent=1)

    # ---- 4) 报告
    before = summary_block(hp, len(pkgs))
    after = pkg_sum
    gcount = collections.Counter((s["group"], "filled" if (s["year"] or s["range"]) else "empty") for s in sup)
    report = {
        "generated_at": now,
        "before": before,
        "after": after,
        "delta": {
            "with_hint": after["with_hint"] - before["with_hint"],
            "no_hint": after["no_hint"] - before["no_hint"],
            "by_src_research": added and sum(1 for v in added.values() if v["src"] == "research") or 0,
            "by_conf": {
                "high": after["by_conf"]["high"] - before["by_conf"]["high"],
                "mid": after["by_conf"]["mid"] - before["by_conf"]["mid"],
                "low": after["by_conf"]["low"] - before["by_conf"]["low"],
            },
        },
        "left_empty_breakdown": [
            {"group": g, "label": GROUPS.get(g, g), "filled": gcount.get((g, "filled"), 0), "empty": gcount.get((g, "empty"), 0)}
            for g in ["model", "os_version", "os_line", "not_single", "unreviewed"]
            if gcount.get((g, "filled"), 0) or gcount.get((g, "empty"), 0)
        ],
        "left_empty_ids": [s["id"] for s in sup if s["year"] is None and s["range"] is None],
    }
    with open(os.path.join(OUT, "year_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    # ---- 5) 可读版 md
    L = ["# 年份补强结果（111 个无年份提示包）", "",
         f"生成时间：{now}",
         f"依据：旧工作区 `index/year_hints.json`（999/1110 有提示）；本工作区仅新增 `research` 来源。",
         "",
         f"- 补出：单年 {sup_doc['count']['filled_year']} 包、区间 {sup_doc['count']['filled_range']} 包",
         f"- 留空：{sup_doc['count']['left_empty']} 包（合集/多代/系统子版本/取消机型等）",
         "",
         "## 覆盖变化", "",
         "| 指标 | 补强前 | 补强后 |", "|---|---|---|",
         f"| 有提示 | {before['with_hint']} ({before['with_hint_pct']}%) | {after['with_hint']} ({after['with_hint_pct']}%) |",
         f"| 无提示 | {before['no_hint']} | {after['no_hint']} |",
         f"| high | {before['by_conf']['high']} ({before['conf_high_pct']}%) | {after['by_conf']['high']} ({after['conf_high_pct']}%) |",
         f"| mid | {before['by_conf']['mid']} ({before['conf_mid_pct']}%) | {after['by_conf']['mid']} ({after['conf_mid_pct']}%) |",
         f"| low | {before['by_conf']['low']} ({before['conf_low_pct']}%) | {after['by_conf']['low']} ({after['conf_low_pct']}%) |",
         "",
         "## 补出的（按 id）", "",
         "| id | 包名 | 年份 | 置信 | 依据 | 来源 |", "|---|---|---|---|---|---|"]
    for s in sup:
        if s["year"] is None and s["range"] is None:
            continue
        y = str(s["year"]) if s["year"] else f"{s['range'][0]}–{s['range'][1]}"
        L.append(f"| {s['id']} | {s['name']} | {y} | {s['confidence']} | {s['evidence']} | {s['source']} |")
    L += ["", "## 仍然留空（不硬凑）", ""]
    for g in ["not_single", "os_line", "model"]:
        rows = [s for s in sup if s["year"] is None and s["range"] is None and s["group"] == g]
        if rows:
            L.append(f"### {GROUPS.get(g, g)}（{len(rows)}）")
            for s in rows:
                L.append(f"- {s['id']} {s['name']}：{s['evidence']}")
            L.append("")
    with open(os.path.join(OUT, "year_supplement.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    print(json.dumps({"before": before, "after": after,
                      "delta": report["delta"],
                      "left_empty": report["left_empty_ids"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
