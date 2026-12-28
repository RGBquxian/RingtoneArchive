"""为独立运行的历史脚本接入同一份 catalog_paths 和本地年份基表。"""
import os
import sys

if __package__:
    from .. import catalog_paths as paths
else:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import catalog_paths as paths


def year_inputs(directory, research):
    """优先使用本目录基表，缺失时从 v2 扣除可重新生成的研究记录。

    已注销的包号不再参与统计。仅在本目录的核查记录与 ZIP 相对路径一致时
    套用内置的历史补录，防止把相同编号的另一个素材库当成本库。
    """
    index = paths.load_index(directory)
    files = ("year_hints.json", "year_hints_v2.json")
    base = next((name for name in files if os.path.isfile(os.path.join(directory, name))), None)
    hints = paths.read_json(os.path.join(directory, base)) if base else {}
    known = {}
    for name in ("year_supplement.json", "year_research.json"):
        path = os.path.join(directory, name)
        if os.path.isfile(path):
            known.update({r["id"]: r["path"] for r in paths.read_json(path)["records"]})
    selected = {p["id"]: research[p["id"]] for p in index["packages"]
                if p["id"] in research and p["path"] == known.get(p["id"])}
    current = {}
    for group in ("packages", "subpackages"):
        entries = current[group] = {}
        for item in index.get(group, []):
            key = item["id"]
            hint = hints.get(group, {}).get(key)
            if hint and not (key in selected and hint.get("src") == "research"):
                entries[key] = hint
            elif not hint and (item.get("year") or item.get("year_range")):
                entries[key] = {"y": item.get("year"), "r": item.get("year_range"),
                                "src": "explicit", "c": "high"}
    plan = {pid: rec for pid, rec in selected.items() if pid not in current["packages"]}
    return index, current, plan, base or "index.json"
