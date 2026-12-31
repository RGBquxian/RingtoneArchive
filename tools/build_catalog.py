# -*- coding: utf-8 -*-
r"""目录页/浏览页生成器：把包索引、文件清单与可选的年份补强结果，打包成离线可用的单页目录。

输入（只读）：
  <索引目录>/index.json
  <索引目录>/files.jsonl
  <索引目录>/year_hints_v2.json
  <索引目录>/year_research.json
  <索引目录>/year_report.json
  <索引目录>/split_supplement.json   （补充拆包 v2，可选）
  <索引目录>/charts.json             （第 39 项热门铃声榜，tools/build_charts.py 生成，可选）
  <索引目录>/covers_map.json         （第 40 项封面映射，tools/build_covers.py 生成，可选）
输出：
  index/catalog_data.js      前端数据（window.CATALOG）
  index/catalog.html         目录页/浏览页（纯静态，file:// 直接打开）

原则：只读原始索引与素材库，不改动增量索引；所有数据由本脚本从索引重算，可重复运行。
入口 main 按「读取 → 归属 → 统计 → 写出」拆分为独立函数（路线图 11）；输出结构与顺序保持不变。
"""
import collections
import json
import os
from pathlib import Path
import posixpath
import sys

if __package__:
    from . import build_name_index, catalog_references, catalog_paths as paths, pwa_assets
else:
    import build_name_index
    import catalog_paths as paths
    import catalog_references
    import pwa_assets

HERE = paths.SITE_ROOT

SRC_LABEL = {
    "explicit": "显式年份",
    "os": "系统版本",
    "os_est": "系统版本(推断)",
    "model": "机型发布",
    "research": "本次核查",
    "entry": "包内文件时间",
    "parent": "继承父包",
}
CONF_LABEL = {"high": "高", "mid": "中", "low": "低"}
KIND_LABEL = {
    "ringtone": "来电铃声",
    "notification": "通知提示音",
    "alarm": "闹钟音",
    "ui": "系统UI音效",
    "keytone": "按键/触感音",
    "boot": "开机/关机音",
    "camera": "相机音",
    "assistant": "语音助手",
    "music": "内置音乐",
    "alarm_voice": "闹钟报时语音",
    "app_sound": "APP/系统音效",
    "other": "其他/未归类",
}


def load_optional(directory, name):
    path = os.path.join(directory, name)
    return paths.read_json(path) if os.path.isfile(path) else {}


def explicit_year(record):
    if record.get("year") or record.get("year_range"):
        return {"y": record.get("year"), "r": record.get("year_range"), "src": "explicit", "c": "high"}
    return {}


def _dir_key(directory):
    """ZIP 内目录按路径段匹配，保留文件名大小写。"""
    return posixpath.normpath((directory or "").replace("\\", "/")).strip("/")


def assign_subpackages(files_by_pkg, subs, supplement):
    """补齐文件归属，并在写任何分片前校验所有子包的计数。"""
    expected = {(s["pkg"], s["id"]): s["audio"] for s in subs}
    if len(expected) != len(subs):
        raise ValueError("子包 ID 重复")
    by_dir = {}
    for s in supplement:
        key = (s["package"], _dir_key(s["dir"]))
        if key[1] in ("", ".", "(root)") or key in by_dir:
            raise ValueError("补充拆包目录无效或重复: %r" % (key,))
        by_dir[key] = s["id"]

    actual = collections.Counter()
    parents = {pid for pid, _ in by_dir}
    for pid, rows in files_by_pkg.items():
        for row in rows:
            if pid in parents:
                directory = _dir_key(row["d"])
                # 匹配当前目录或最近的上级目录，避免 Theme1 误匹配 Theme10。
                while directory:
                    sid = by_dir.get((pid, directory))
                    if sid:
                        if row["sp"] and row["sp"] != sid:
                            raise ValueError("文件归属冲突: %s/%s/%s" % (pid, row["d"], row["n"]))
                        row["sp"] = sid
                        break
                    directory = posixpath.dirname(directory)
            if row["sp"]:
                key = (pid, row["sp"])
                if key not in expected:
                    raise ValueError("文件引用无效子包: %r" % (key,))
                actual[key] += 1

    for key, count in expected.items():
        if actual[key] != count:
            raise ValueError("子包 %s 声明 %d 条，实际归属 %d 条" % (key[1], count, actual[key]))


# ---------- 读取 ----------

def load_files(out, packages):
    """读取 files.jsonl 并按包分组；拒绝未登记或不安全的包号。"""
    files_by_pkg = collections.defaultdict(list)
    with open(os.path.join(out, "files.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                row = json.loads(line)
                pid = row["p"]
                if pid not in packages or not pid.isalnum():
                    raise ValueError("文件引用无效包：" + str(pid))
                files_by_pkg[pid].append({"p": pid, "sp": row.get("sp"), "k": row.get("k"),
                                          "d": row.get("d", ""), "n": row.get("n", ""),
                                          "e": row.get("e", ""), "s": row.get("s", 0)})
    return files_by_pkg


def flatten_overlaps(idx):
    """重叠关系扁平化，便于专门分析视图使用。"""
    overlap_pairs = []
    seen_pairs = set()
    for p in idx["packages"]:
        for o in p.get("overlaps") or []:
            a, b = p["id"], o.get("id")
            key = tuple(sorted((a, b)))
            if key in seen_pairs or not b:
                continue
            seen_pairs.add(key)
            overlap_pairs.append({"a": a, "an": p.get("name", ""), "b": b,
                                  "bn": o.get("name", ""), "shared": o.get("shared", 0),
                                  "unique": o.get("unique", 0), "jaccard": o.get("jaccard", 0),
                                  "containment": o.get("containment", 0), "kind": o.get("kind", "overlap")})
    return overlap_pairs


def check_templates():
    """校验基础模板文件存在。"""
    for p in ("catalog_template.html", "catalog.css", "catalog.js"):
        fp = os.path.join(HERE, "templates", p)
        if not os.path.exists(fp):
            raise SystemExit("缺少模板文件: " + fp)


def load_year_inputs(out):
    """读取年份提示、人工核查与质量覆盖表。"""
    hints = load_optional(out, "year_hints_v2.json")
    research = load_optional(out, "year_research.json")
    report = load_optional(out, "year_report.json")
    # 年份数据质量覆盖（人工修正）：命中后 src 记为 research、置信按覆盖表
    qo_path = os.path.join(HERE, "tools", "year_quality_overrides.json")
    # 独立生成的新库没有作者的年份表，不能仅凭同名编号套用历史校订。
    qo = paths.read_json(qo_path) if hints and os.path.isfile(qo_path) else {}
    return hints, research, report, qo


def load_supplement(out):
    """补充拆包 v2（可选）。"""
    sp_path = os.path.join(out, "split_supplement.json")
    return paths.read_json(sp_path) if os.path.exists(sp_path) else None


# ---------- 归属 ----------

def build_packages(idx, hints, research, qo):
    """简化包记录：只保留浏览页需要的字段。"""
    hp = hints.get("packages", {})
    audit = {r["id"]: r for r in research.get("records", [])}
    pkgs = []
    for p in idx["packages"]:
        pid = p["id"]
        h = hp.get(pid) if hints else explicit_year(p)
        r = audit.get(pid, {})
        # 年份提示：优先用 v2（覆盖补强后），没有则 null
        y = h.get("y") if h else None
        rng = h.get("r") if h else None
        src = h.get("src") if h else None
        conf = h.get("c") if h else None
        if pid in qo:
            o = qo[pid]
            y = o.get("y"); rng = o.get("r"); src = "research"; conf = o.get("c")
        pkgs.append({
            "id": pid,
            "name": p["name"],
            "brand": p["brand"] or "",
            "folders": p.get("folders") or [],
            "path": p["path"],
            "granularity": p["granularity"],
            "special": bool(p.get("is_special")),
            "split": bool(p.get("split")),
            "subpackage_count": p.get("subpackage_count", 0),
            "audio": p.get("audio_count", 0),
            "audio_unique": p.get("audio_unique", 0),
            "dup_intra": p.get("dup_intra", 0),
            "size_bytes": p.get("size_bytes", 0),
            "file_count": p.get("file_count", 0),
            "formats": p.get("formats", {}),
            "kinds": p.get("kinds", {}),
            "os_family": p.get("os_family"),
            "os_version": p.get("os_version"),
            "os_line": p.get("os_line"),
            "os_line_version": p.get("os_line_version"),
            "y": y,
            "r": rng,
            "src": src,
            "c": conf,
            "dup_group": p.get("dup_group"),
            "dup_primary": bool(p.get("dup_primary")),
            "overlaps": len(p.get("overlaps") or []),
            "entry": p.get("entry_date_min") if p.get("entry_date_min") != "2009-01-01" else None,
            "review": (r.get("kind") if r else None),
            "review_ev": (r.get("evidence") if r else None),
            "review_src": (r.get("source") if r else None),
            "review_group": (r.get("group") if r else None),
        })
    return pkgs


def build_subpackages(idx, hints, supp, pkgs, qo):
    """子包索引：先合并原始子包，再并入补充子包并补齐父包名/品牌。"""
    hs = hints.get("subpackages", {})
    subs = []
    for s in idx.get("subpackages", []):
        h = hs.get(s["id"]) if hints else explicit_year(s)
        subs.append({
            "id": s["id"],
            "pkg": s["package"],
            "name": s["name"],
            "audio": s.get("audio_count", 0),
            "bytes": s.get("audio_bytes", 0),
            "granularity": s["granularity"],
            "y": (qo.get(s["id"], {}).get("y") if s["id"] in qo else (h.get("y") if h else None)),
            "r": (qo.get(s["id"], {}).get("r") if s["id"] in qo else (h.get("r") if h else None)),
            "src": ("research" if s["id"] in qo else (h.get("src") if h else None)),
            "c": (qo.get(s["id"], {}).get("c") if s["id"] in qo else (h.get("c") if h else None)),
            "os_family": s.get("os_family"),
            "os_version": s.get("os_version"),
            "formats": s.get("formats", {}),
        })
    if supp is not None:
        pkg_by_id = {p["id"]: p for p in pkgs}
        for pid, u in supp.get("packages", {}).items():
            p = pkg_by_id.get(pid)
            if not p:
                continue
            p["split"] = True
            p["subpackage_count"] = u["subpackage_count"]
            p["supplement_split"] = True
        for s in supp.get("subpackages", []):
            h = s.get("hint") or {}
            par = pkg_by_id.get(s["package"], {})
            subs.append({
                "id": s["id"],
                "pkg": s["package"],
                "pname": s.get("package_name") or par.get("name", ""),
                "brand": s.get("brand") or par.get("brand", ""),
                "name": s["name"],
                "audio": s.get("audio_count", 0),
                "bytes": s.get("audio_bytes", 0),
                "granularity": s["granularity"],
                "y": h.get("y"),
                "r": h.get("r"),
                "src": h.get("src"),
                "c": h.get("c"),
                "os_family": s.get("os_family"),
                "os_version": s.get("os_version"),
                "formats": s.get("formats", {}),
                "kinds": s.get("kinds", {}),
                "source": "supplement",
            })
        # 给旧子包补父包名/品牌与 kinds，前端统一渲染
        for s in subs:
            if "pname" not in s:
                par = pkg_by_id.get(s["pkg"], {})
                s["pname"] = par.get("name", "")
                s["brand"] = par.get("brand", "")
                s["source"] = "legacy"
    return subs


# ---------- 统计与写出 ----------

def compute_stats(pkgs, subs):
    """全局统计；字段顺序与既有 catalog_data.js 一致。"""
    total_audio = sum(p["audio"] for p in pkgs)
    total_size = sum(p["size_bytes"] for p in pkgs)
    with_hint = sum(1 for p in pkgs if p["y"] is not None or p["r"] is not None)
    no_hint = len(pkgs) - with_hint
    src_cnt = collections.Counter(p["src"] for p in pkgs if p["src"])
    conf_cnt = collections.Counter(p["c"] for p in pkgs if p["c"])
    brand_cnt = collections.Counter(p["brand"] for p in pkgs)
    brand_order = [b for b, _ in brand_cnt.most_common()]
    fam_cnt = collections.Counter(p["os_family"] for p in pkgs if p["os_family"])
    years = [p["y"] for p in pkgs if p["y"]]
    year_min, year_max = (min(years), max(years)) if years else (None, None)
    legacy_subs = sum(1 for s in subs if s.get("source") != "supplement")
    supp_subs = len(subs) - legacy_subs
    stats = {
        "packages": len(pkgs),
        "audio": total_audio,
        "size_bytes": total_size,
        "subpackages": len(subs),
        "brands": len(brand_cnt),
        "os_families": len(fam_cnt),
        "with_hint": with_hint,
        "no_hint": no_hint,
        "year_min": year_min,
        "year_max": year_max,
        "legacy_subpackages": legacy_subs,
        "supplement_subpackages": supp_subs,
        "split_packages": sum(1 for p in pkgs if p["split"]),
        "by_src": dict(src_cnt),
        "by_conf": dict(conf_cnt),
    }
    return stats, brand_order


def write_shards(out, files_by_pkg):
    """把每个包的文件清单写成 JS 分片；内容未变时不重写，返回离线摘要映射。"""
    file_dir = Path(out) / "files"
    file_dir.mkdir(exist_ok=True)
    shards = {}
    for pid, rows in files_by_pkg.items():
        script = ("window.CATALOG_FILES=window.CATALOG_FILES||{};window.CATALOG_FILES[" +
                  json.dumps(pid) + "]=" + json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + ";")
        payload = script.encode("utf-8")
        pwa_assets.write_if_changed(file_dir / (pid + ".js"), payload)
        shards[pid] = pwa_assets.integrity(payload)
    return shards


def build_dup_migration(idx, source_root, args):
    """第 4 项（清单）：近重复成员独有音频迁移清单（只读 zip 中央目录 CRC32+size，与旧索引器同口径）。"""
    dup_migration = {"generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"), "readonly": True, "summary": {"groups": 0, "members": 0, "unique_only": 0, "unique_only_bytes": 0, "members_with_unique": 0, "conflicts": 0, "missing": 0}, "groups": []}
    try:
        if __package__:
            from . import catalog_fp
        else:
            import catalog_fp
        _dm = catalog_fp.build_plan(idx, source_root, staged=args.staged_package)
        dup_migration["groups"] = _dm["groups"]
        dup_migration["summary"] = _dm["summary"]
        dup_migration["readonly"] = True
    except Exception as _e:  # 原目录不可读时不影响目录页构建
        if args.staged_package:
            raise
        dup_migration["error"] = str(_e)
    return dup_migration


def assemble_data(idx, source_root, pkgs, subs, files_by_pkg, overlap_pairs, supp,
                  charts, covers, stats, brand_order, research, report, dup_migration, name_index_meta):
    """按既有字段顺序组装 window.CATALOG 数据对象。"""
    return {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "covers": covers,
        "charts": charts,
        "meta": {
            "collection": idx["meta"].get("collection", "系统铃声合集"),
            "source_root": source_root,
            "schema_version": idx["meta"].get("schema_version"),
        },
        "stats": stats,
        "labels": {
            "src": SRC_LABEL,
            "conf": CONF_LABEL,
            "kind": KIND_LABEL,
        },
        "supplement": {
            "counts": (supp or {}).get("meta", {}).get("counts", {}),
            "rule": (supp or {}).get("meta", {}).get("rule", ""),
            "split_packages": sorted((supp or {}).get("packages", {}).keys()),
        },
        "research": {
            "counts": research.get("counts", {}),
            "no_hint_packages": research.get("no_hint_packages", 0),
            "report": {
                "before": report.get("before"),
                "after": report.get("after"),
            },
        },
        "brands": brand_order,
        "packages": pkgs,
        "subpackages": subs,
        "file_index": {"dir": "files", "packages": len(files_by_pkg), "count": sum(len(v) for v in files_by_pkg.values())},
        "name_index": name_index_meta,
        "dup_groups": idx.get("dup_groups", []),
        "overlap_pairs": overlap_pairs,
        "dup_migration": dup_migration,
    }


def main(argv=None):
    args = paths.parse_paths("用包级索引与文件清单生成离线目录页和 JS 分片", argv, staging=True)
    OUT = args.index_dir
    idx = paths.load_index(OUT)
    source_root = paths.source_root(args.source_root, directory=OUT, meta=idx.get("meta", {}))
    packages = {p["id"] for p in idx["packages"]}
    files_by_pkg = load_files(OUT, packages)
    overlap_pairs = flatten_overlaps(idx)
    check_templates()

    hints, research, report, qo = load_year_inputs(OUT)
    supp = load_supplement(OUT)
    pkgs = build_packages(idx, hints, research, qo)
    subs = build_subpackages(idx, hints, supp, pkgs, qo)
    assign_subpackages(files_by_pkg, subs, (supp or {}).get("subpackages", []))

    tpl_dir = os.path.join(HERE, "templates")
    charts, covers = catalog_references.load(
        OUT, packages, lambda pid: files_by_pkg.get(pid, ()), staged=bool(args.staged_package))
    # 可选全库文件名索引随目录一起生成；使用与最终分片相同的归属结果。
    name_payload = build_name_index.build_from_rows(files_by_pkg)
    name_index = build_name_index.render(name_payload)
    name_index_meta = build_name_index.describe(name_payload, name_index)
    pwa_assets.write_if_changed(Path(OUT) / "name_index.js", name_index)
    pwa = pwa_assets.plan(OUT, tpl_dir)
    shards = write_shards(OUT, files_by_pkg)
    stats, brand_order = compute_stats(pkgs, subs)
    dup_migration = build_dup_migration(idx, source_root, args)
    data = assemble_data(idx, source_root, pkgs, subs, files_by_pkg, overlap_pairs, supp,
                         charts, covers, stats, brand_order, research, report, dup_migration,
                         name_index_meta)
    version = pwa_assets.publish(OUT, tpl_dir, data, shards, pwa)

    print(json.dumps({
        "cache_version": version, "custom_pwa": pwa.custom,
        "packages": stats["packages"], "audio": stats["audio"], "subpackages": stats["subpackages"],
        "brands": stats["brands"], "with_hint": stats["with_hint"], "no_hint": stats["no_hint"],
        "year_min": stats["year_min"], "year_max": stats["year_max"],
        "catalog_data.js": os.path.getsize(os.path.join(OUT, "catalog_data.js")),
        "catalog.html": os.path.getsize(os.path.join(OUT, "catalog.html")),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    try:
        main()
    except catalog_references.InvalidReference as exc:
        print(f"目录补充资料无效：{exc}", file=sys.stderr)
        sys.exit(catalog_references.REVIEW_EXIT)
