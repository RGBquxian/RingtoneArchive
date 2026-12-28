# -*- coding: utf-8 -*-
r"""第 39 项：热门铃声榜数据生成器（P0，2026-12-25）。

输入（只读）：
  <索引目录>/index.json
  <索引目录>/files.jsonl
  tools/charts_seed.json             人工策展种子（标准名 / 别名 / 版本引用 / 编辑热度 / 依据）
输出：
  index/charts.json                  榜单数据；build_catalog.py 会合并进 catalog_data.js 的 charts 字段

用法：
  python tools/build_charts.py            校验种子 + 计算覆盖度 + 写 index/charts.json
  python tools/build_charts.py --check    只校验并打印汇总，不写文件

热度口径（与前端 renderCharts 的说明一致）：
  editor          0–100 编辑热度：依据公开资料（经典默认铃声盘点、厂商/社区资料）人工设定
  coverage        合集覆盖：本库中「品牌（或 match.brands 列出的多品牌）+ 文件名正则（可选目录子串 match.dir）」命中的整包数（自动统计，按包去重）
  coverage_score  round(100 * sqrt(min(coverage, 40) / 40))
  heat            round(0.75 * editor + 0.25 * coverage_score)
  本机试听 / 收藏加成由前端计算（最多 +12），不写入本文件。

原则：只读索引与种子，不改动 D:\铃声音效合集；可重复运行；种子引用写错会直接报错退出。
"""
import collections
import datetime
import json
import math
import os
import re
import sys

import argparse
if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

HERE = paths.SITE_ROOT
SEED = os.path.join(HERE, "tools", "charts_seed.json")

COVERAGE_CAP = 40
EDITOR_WEIGHT = 0.75
COVERAGE_WEIGHT = 0.25
KIND_LABELS = {
    "ringtone": "来电铃声",
    "alarm": "闹钟",
    "notification": "通知提示音",
    "other": "其他",
}


def half_up(x):
    return int(math.floor(x + 0.5))


def load_index(directory):
    with open(os.path.join(directory, "index.json"), encoding="utf-8") as f:
        idx = json.load(f)
    pkgs = {p["id"]: p for p in idx["packages"]}
    rows_by_pkg = collections.defaultdict(list)
    with open(os.path.join(directory, "files.jsonl"), encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                rows_by_pkg[r.get("p")].append(r)
    return idx, pkgs, rows_by_pkg


def pick_row(rows, file_name, sub=None, dir_name=None):
    """在包的文件行里挑出种子引用的那一行。

    同名文件可能有多行（例如一加按振动频率分目录、魅族闹钟目录与来电目录同名），
    优先：子包匹配 → 显式 dir 精确匹配（如 alarms / ringtones）→ k=ringtone
    → 目录含 ringtones → 目录名更短/字典序。
    """
    cands = [r for r in rows if (r.get("n") or "").lower() == file_name.lower()]
    if sub:
        cands = [r for r in cands if r.get("sp") == sub]
    if dir_name:
        cands = [r for r in cands if (r.get("d") or "").lower() == dir_name.lower()]
    if not cands:
        return None
    cands.sort(key=lambda r: (
        0 if r.get("k") == "ringtone" else 1,
        0 if "ringtones" in (r.get("d") or "").lower() else 1,
        len(r.get("d") or ""),
        r.get("d") or "",
        r.get("s") or 0,
    ))
    return cands[0]


def main():
    parser = paths.add_arguments(argparse.ArgumentParser(description="从索引生成或检查热门榜单"))
    parser.add_argument("--check", action="store_true", help="只校验引用")
    args = parser.parse_args()
    OUT = args.index_dir
    check_only = args.check
    idx, pkgs, rows_by_pkg = load_index(OUT)
    with open(SEED, encoding="utf-8") as f:
        seed = json.load(f)

    errors = []
    warnings = []
    entries = []
    seen = set()
    covered_all = set()

    for raw in seed.get("entries") or []:
        eid = raw.get("id") or ""
        if not eid or eid in seen:
            errors.append("条目 id 缺失或重复：%r" % eid)
            continue
        seen.add(eid)
        brand = raw.get("brand") or ""
        match = raw.get("match") or {}
        regex = match.get("regex") or ""
        if not brand or not regex:
            errors.append("%s：match.brand / match.regex 必填" % eid)
            continue
        if brand not in set(p.get("brand") for p in pkgs.values()):
            errors.append("%s：品牌 %r 在索引中不存在" % (eid, brand))
            continue
        all_brands = set(p.get("brand") for p in pkgs.values())
        allowed_brands = [brand]
        for b in (match.get("brands") or []):
            if b not in all_brands:
                errors.append("%s：match.brands 中的品牌 %r 在索引中不存在" % (eid, b))
            elif b not in allowed_brands:
                allowed_brands.append(b)
        kind = raw.get("kind") or "ringtone"
        if kind not in KIND_LABELS:
            errors.append("%s：kind %r 不支持" % (eid, kind))
        try:
            pat = re.compile(regex, re.I)
        except re.error as exc:
            errors.append("%s：match.regex 非法：%s" % (eid, exc))
            continue

        editor = raw.get("editor")
        if not isinstance(editor, int) or not (0 <= editor <= 100):
            errors.append("%s：editor 必须是 0–100 的整数" % eid)
            editor = 0

        dir_filter = (match.get("dir") or "").strip().lower()
        cov_pkgs = set()
        cov_files = 0
        for pid, rows in rows_by_pkg.items():
            p = pkgs.get(pid)
            if not p or p.get("brand") not in allowed_brands:
                continue
            hit = False
            for r in rows:
                if dir_filter and dir_filter not in (r.get("d") or "").lower():
                    continue
                if pat.search(r.get("n") or ""):
                    cov_files += 1
                    hit = True
            if hit:
                cov_pkgs.add(pid)
        coverage = len(cov_pkgs)
        coverage_score = half_up(100.0 * math.sqrt(min(coverage, COVERAGE_CAP) / float(COVERAGE_CAP)))
        heat = half_up(EDITOR_WEIGHT * editor + COVERAGE_WEIGHT * coverage_score)

        versions = []
        primary_index = 0
        primary_marked = False
        for rv in raw.get("versions") or []:
            pid = rv.get("pkg") or ""
            p = pkgs.get(pid)
            if not p:
                errors.append("%s：版本包不存在 %s" % (eid, pid))
                continue
            row = pick_row(rows_by_pkg.get(pid, []), rv.get("file") or "", rv.get("sub"), rv.get("dir"))
            if row is None:
                errors.append("%s：%s%s%s 里找不到文件 %r" % (
                    eid, pid, ("/" + rv["sub"]) if rv.get("sub") else "",
                    (" d=" + rv["dir"]) if rv.get("dir") else "", rv.get("file")))
                continue
            if p.get("brand") not in allowed_brands:
                warnings.append("%s：版本包 %s 品牌为 %s（条目品牌/允许品牌 %s）" % (eid, pid, p.get("brand"), "/".join(allowed_brands)))
            versions.append({
                "p": pid,
                "sp": row.get("sp"),
                "d": row.get("d", ""),
                "n": row.get("n", ""),
                "e": row.get("e", ""),
                "s": row.get("s", 0),
                "k": row.get("k") or "other",
                "label": rv.get("label") or p.get("name") or pid,
                "year": rv.get("year", p.get("y")),
                "pkg_name": p.get("name") or pid,
                "os_family": p.get("os_family"),
            })
            if rv.get("primary"):
                primary_index = len(versions) - 1
                primary_marked = True
        if not versions:
            errors.append("%s：没有任何可用版本" % eid)
            continue
        if not primary_marked:
            primary_index = 0

        evidence = []
        for ev in raw.get("evidence") or []:
            u = (ev.get("url") or "").strip()
            if not (u.startswith("http://") or u.startswith("https://")):
                errors.append("%s：evidence.url 必须是 http(s) 链接：%r" % (eid, u))
            evidence.append({"title": ev.get("title") or u, "url": u})

        covered_all |= cov_pkgs
        entries.append({
            "id": eid,
            "name": raw.get("name") or eid,
            "sub": raw.get("sub") or "",
            "aliases": raw.get("aliases") or [],
            "brand": brand,
            "brand_label": raw.get("brand_label") or brand,
            "family": raw.get("family") or "",
            "kind": kind,
            "kind_label": KIND_LABELS.get(kind, kind),
            "year": raw.get("year"),
            "status": raw.get("status") or "",
            "tags": raw.get("tags") or [],
            "editor": editor,
            "coverage": coverage,
            "coverage_files": cov_files,
            "coverage_score": coverage_score,
            "heat": heat,
            "primary_index": primary_index,
            "versions": versions,
            "note": raw.get("note") or "",
            "evidence": evidence,
        })

    if errors:
        print(json.dumps({"ok": False, "errors": errors, "warnings": warnings}, ensure_ascii=False, indent=1))
        return 1

    entries.sort(key=lambda e: (-e["heat"], -e["editor"], e["name"]))
    for i, e in enumerate(entries, 1):
        e["rank"] = i
        # 版本引用不能重复（同一包同一文件同一子包）
        seenv = set()
        for v in e["versions"]:
            k = (v["p"], v.get("sp"), v.get("d"), v["n"], v["s"])
            if k in seenv:
                warnings.append("%s：版本重复引用 %s/%s" % (e["id"], v["p"], v["n"]))
            seenv.add(k)

    data = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "version": 1,
        "note": seed.get("note") or "编辑热度依据公开资料人工设定；合集覆盖由本库自动统计；榜单不是全网播放量统计。",
        "formula": {
            "editor_weight": EDITOR_WEIGHT,
            "coverage_weight": COVERAGE_WEIGHT,
            "coverage_cap": COVERAGE_CAP,
            "local_play_cap": 10,
            "local_fav_bonus": 2,
        },
        "sources": seed.get("sources") or [],
        "summary": {
            "entries": len(entries),
            "versions": sum(len(e["versions"]) for e in entries),
            "brands": len(set(e["brand"] for e in entries)),
            "covered_packages": len(covered_all),
            "max_heat": max(e["heat"] for e in entries),
        },
        "entries": entries,
    }

    if not check_only:
        with open(os.path.join(OUT, "charts.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")

    print(json.dumps({
        "ok": True,
        "check_only": check_only,
        "summary": data["summary"],
        "warnings": warnings,
        "top": [{"rank": e["rank"], "id": e["id"], "name": e["name"], "heat": e["heat"],
                 "editor": e["editor"], "coverage": e["coverage"], "versions": len(e["versions"])} for e in entries],
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
