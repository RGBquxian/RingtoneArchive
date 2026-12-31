# -*- coding: utf-8 -*-
"""按源索引逐条核对生成目录。默认抽检前 20 个 ZIP，入库时额外检查候选包。"""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile
import zlib

if __package__:
    from . import catalog_references, catalog_paths as paths, pwa_assets
else:
    import catalog_paths as paths
    import catalog_references
    import pwa_assets


def _assignment(path, prefix, kind):
    """只解析生成器约定的 JSON 赋值，不执行目录中的 JavaScript。"""
    text = path.read_text(encoding="utf-8").strip()
    if not text.startswith(prefix) or not text.endswith(";"):
        raise ValueError(f"{path.name} 赋值不完整或名称错误")
    try:
        value = json.loads(text[len(prefix):-1])
    except ValueError as exc:
        raise ValueError(f"{path.name} JSON 无效：{exc}") from exc
    if not isinstance(value, kind):
        raise ValueError(f"{path.name} 数据结构错误")
    return value


def _packages(records, filename, count_key):
    if not isinstance(records, list) or not records:
        raise ValueError(f"{filename} 缺少有效包清单")
    result = {}
    for row in records:
        pid = row.get("id") if isinstance(row, dict) else None
        if not isinstance(pid, str) or not re.fullmatch(r"p[0-9]{4,}", pid):
            raise ValueError(f"{filename} 包号无效：{pid!r}")
        if pid in result:
            raise ValueError(f"{filename} 存在重复 package id：{pid}")
        count, path = row.get(count_key), row.get("path")
        if type(count) is not int or count < 0:
            raise ValueError(f"{filename} {pid} 音频数量无效")
        if (not isinstance(path, str) or not path.lower().endswith(".zip")
                or path.startswith(("/", "\\")) or ":" in path or ".." in path.replace("\\", "/").split("/")):
            raise ValueError(f"{filename} {pid} 的 ZIP 相对路径无效")
        result[pid] = row
    return result


def _same_keys(expected, actual, what):
    missing, extra = sorted(expected - actual), sorted(actual - expected)
    if missing or extra:
        parts = []
        if missing:
            parts.append("缺少 " + ", ".join(missing[:5]))
        if extra:
            parts.append("多出 " + ", ".join(extra[:5]))
        raise ValueError(what + "不一致：" + "，".join(parts))


def _shard_rows(directory, pid, cache=None):
    key = (directory, pid)
    if cache is not None and key in cache:
        return cache[key]
    prefix = f'window.CATALOG_FILES=window.CATALOG_FILES||{{}};window.CATALOG_FILES["{pid}"]='
    rows = _assignment(Path(directory) / "files" / (pid + ".js"), prefix, list)
    if cache is not None:
        cache[key] = rows
    return rows


def _check_rows(directory, packages, subs, published, cache=None):
    # 生成器按包写入。调用方传入的缓存支持交错排列，避免把全部音频行常驻内存。
    directory = Path(directory)
    directory_key = str(directory)

    def shard(pid):
        rows = _shard_rows(directory_key, pid, cache)
        if len(rows) != packages[pid]["audio_count"]:
            raise ValueError(f"{pid}.js 音频数量不一致，实际 {len(rows)}")
        return rows

    positions, owners = Counter(), Counter()
    with (directory / "files.jsonl").open(encoding="utf-8") as records:
        for line_no, line in enumerate(records, 1):
            if not line.strip():
                continue
            location = f"files.jsonl 第 {line_no} 行"
            try:
                raw = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{location} JSON 无效：{exc}") from exc
            pid = raw.get("p") if isinstance(raw, dict) else None
            if not isinstance(pid, str) or pid not in packages:
                raise ValueError(f"{location} 引用不存在的包：{pid!r}")
            pos = positions[pid]
            if pos >= packages[pid]["audio_count"]:
                raise ValueError(f"{location} 超出 {pid} 声明的音频数量")
            row = shard(pid)[pos]
            if not isinstance(row, dict):
                raise ValueError(f"{pid}.js 第 {pos + 1} 条记录无效")
            for key, default in (("p", None), ("d", ""), ("n", ""), ("e", ""), ("s", 0), ("k", None)):
                if row.get(key) != raw.get(key, default):
                    raise ValueError(f"{location} 与 {pid}.js 第 {pos + 1} 条的 {key} 字段不一致")
            sid = row.get("sp")
            # 原始拆包应原样保留，补充分包仅在生成目录时写入分片。
            if raw.get("sp") and sid != raw["sp"]:
                raise ValueError(f"{location} 与 {pid}.js 的原始子包不一致")
            if sid is not None:
                if not isinstance(sid, str) or sid not in subs or subs[sid]["pkg"] != pid:
                    raise ValueError(f"{location} 对应的 {pid}.js 子包归属错误：{sid!r}")
                owners[sid] += 1
            positions[pid] += 1
    for pid, pkg in packages.items():
        if positions[pid] != pkg["audio_count"]:
            raise ValueError(f"{pid} 音频数量不一致：索引 {pkg['audio_count']}，files.jsonl {positions[pid]}")
    for sid, sub in subs.items():
        if owners[sid] != sub["audio"]:
            raise ValueError(f"子包 {sid} 音频数量不一致：目录 {sub['audio']}，分片 {owners[sid]}")
    catalog_references.load(directory, packages, shard, published=published)
    return positions


def _check_name_index(directory, data, packages, cache=None):
    """逐行核对可选文件名索引与最终分片（schema 2）。未声明时跳过（旧站点兼容）。"""
    if "name_index" not in data:
        return
    declared = data.get("name_index")
    if not isinstance(declared, dict):
        raise ValueError("catalog_data.js 的 name_index 元数据格式无效")
    path = directory / "name_index.js"
    if not path.is_file() or path.is_symlink():
        raise ValueError("目录声明了文件名索引但文件缺失：name_index.js")
    raw = path.read_bytes()
    payload = _assignment(path, "window.CATALOG_NAME_INDEX = ", dict)
    schema = payload.get("schema")
    if schema != 2 or declared.get("schema") != 2:
        raise ValueError("文件名索引 schema 与目录声明不一致（应为 2）")
    owners = payload.get("owners")
    entries = payload.get("entries")
    if not isinstance(owners, list) or not owners or not all(isinstance(x, str) and x for x in owners):
        raise ValueError("文件名索引 owners 无效")
    if len(set(owners)) != len(owners):
        raise ValueError("文件名索引 owners 存在重复")
    if not isinstance(entries, list):
        raise ValueError("文件名索引 entries 无效")
    directory = str(directory)
    expected_pkgs = sorted(pid for pid, pkg in packages.items() if pkg["audio_count"])
    rows_by_owner = []
    sub_owners = set()
    for pid in expected_pkgs:
        rows = _shard_rows(directory, pid, cache)
        for pos, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise ValueError(f"{pid}.js 第 {pos} 条记录无效（文件名索引）")
            name = row.get("n")
            if not isinstance(name, str) or not name:
                raise ValueError(f"{pid}.js 第 {pos} 条文件名为空（文件名索引）")
            sp = row.get("sp")
            owner = sp if sp not in (None, "") else pid
            rows_by_owner.append((owner, name))
            if owner != pid:
                sub_owners.add(owner)
    expected_owners = expected_pkgs + sorted(sub_owners)
    if owners != expected_owners:
        raise ValueError("文件名索引 owners 与最终分片归属不一致")
    if declared.get("owners") != len(owners):
        raise ValueError("文件名索引 owners 数量与目录元数据不一致")
    if declared.get("rows") != len(entries):
        raise ValueError("文件名索引行数与目录元数据不一致")
    total = len(rows_by_owner)
    if len(entries) != total or len(entries) != data["file_index"]["count"]:
        raise ValueError("文件名索引行数与最终分片不一致：索引 %d，分片 %d" % (len(entries), total))
    if declared.get("bytes") != len(raw):
        raise ValueError("文件名索引字节数与实际文件不一致")
    digest = base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii")
    if declared.get("integrity") != digest:
        raise ValueError("文件名索引摘要与目录数据不一致")
    for line, (entry, expected) in enumerate(zip(entries, rows_by_owner), 1):
        if not isinstance(entry, list) or len(entry) != 2:
            raise ValueError(f"文件名索引第 {line} 行结构无效")
        owner_index, name = entry
        if type(owner_index) is not int or not 0 <= owner_index < len(owners):
            raise ValueError(f"文件名索引第 {line} 行归属下标无效")
        if owners[owner_index] != expected[0]:
            raise ValueError(f"文件名索引第 {line} 行归属与最终分片不一致：{owners[owner_index]} != {expected[0]}")
        if name != expected[1]:
            raise ValueError(f"文件名索引第 {line} 行文件名与最终分片不一致：{name!r} != {expected[1]!r}")


def check_snapshot(directory, packages):
    directory = Path(directory)
    if not (directory / "catalog.html").is_file():
        raise ValueError("目录产物缺失：catalog.html")
    data = _assignment(directory / "catalog_data.js", "window.CATALOG = ", dict)
    visible = _packages(data.get("packages"), "catalog_data.js", "audio")
    _same_keys(packages.keys(), visible.keys(), "目录包号")
    for pid, pkg in packages.items():
        if (pkg["path"], pkg["audio_count"]) != (visible[pid]["path"], visible[pid]["audio"]):
            raise ValueError(f"catalog_data.js 中 {pid} 的 ZIP 路径或音频数量与 index.json 不一致")
    expected = {pid + ".js" for pid, pkg in packages.items() if pkg["audio_count"]}
    actual = {p.name for p in (directory / "files").iterdir()
              if p.is_file() and paths.is_site_asset("files/" + p.name)}
    _same_keys(expected, actual, "文件分片")
    subs = {}
    for item in data["subpackages"]:
        sid = item["id"]
        if (not isinstance(sid, str) or not sid or sid in subs or item["pkg"] not in packages
                or type(item["audio"]) is not int or item["audio"] < 0):
            raise ValueError(f"catalog_data.js 子包记录无效或重复：{sid!r}")
        subs[sid] = item
    cache = {}
    positions = _check_rows(directory, packages, subs, data, cache)
    total = sum(positions.values())
    for key, value in (("packages", len(packages)), ("subpackages", len(subs)), ("audio", total)):
        if data["stats"][key] != value:
            raise ValueError(f"catalog_data.js 的 stats.{key} 应为 {value}")
    if data["file_index"] != {"dir": "files", "packages": len(positions), "count": total}:
        raise ValueError("catalog_data.js 的 file_index 与实际分片不一致")
    pwa_assets.verify(directory, data, expected)
    _check_name_index(directory, data, packages, cache)
    return positions


def _compare_packages(filename, current):
    data = paths.read_json(filename)
    if not isinstance(data, dict):
        raise ValueError("对照索引不是对象")
    previous = _packages(data.get("packages"), str(filename), "audio_count")

    def record(pkg):
        return {key: pkg[key] for key in ("id", "path", "audio_count", "size_bytes") if key in pkg}

    return {
        "added": [record(current[k]) for k in sorted(current.keys() - previous.keys())],
        "removed": [record(previous[k]) for k in sorted(previous.keys() - current.keys())],
        "changed": [{"before": record(previous[k]), "after": record(current[k])}
                    for k in sorted(current.keys() & previous.keys())
                    if record(previous[k]) != record(current[k])],
    }


_ZIP_ERRORS = (OSError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error, ValueError)


def _read_zip(path):
    """逐个用 ZipInfo 读取，以免同名条目被覆盖。目录项异常也保留为严格失败。"""
    files = dirs = 0
    issues = []
    failed = 0
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            try:
                with archive.open(item) as src:
                    while src.read(1024 * 1024):
                        pass
            except _ZIP_ERRORS as exc:
                failed += 1
                if len(issues) < 10:
                    issues.append({"entry": item.filename, "directory": item.is_dir(),
                                   "error": f"{type(exc).__name__}: {exc}"})
            else:
                if item.is_dir():
                    dirs += 1
                else:
                    files += 1
    return {"files_ok": files, "directories_ok": dirs, "failed_members": failed, "issues": issues}


def _check_zips(args, idx, packages, positions, result):
    root = paths.source_root(args.source_root, directory=args.index_dir, meta=idx.get("meta", {}))
    sample = packages if args.all_zips else dict(list(packages.items())[:20])
    staged = args.staged_package
    if staged:
        targets = [pid for pid, p in packages.items()
                   if paths.package_file(root, p["path"], staged) == staged[1]]
        if len(targets) != 1:
            raise ValueError("候选包未唯一登记")
        pid, = targets
        if not positions[pid]:
            raise ValueError("候选包音频数为空")
        sample[pid] = packages[pid]
    failures, unavailable = [], []
    for pid, p in sample.items():
        path = paths.package_file(root, p["path"], staged)
        try:
            report = _read_zip(path)
        except _ZIP_ERRORS as exc:
            result["errors"].append(f"无法读取 ZIP {pid}：{exc}")
            if isinstance(exc, OSError):
                unavailable.append(pid)
            else:
                failures.append({"id": pid, "path": p["path"], "error": str(exc)})
            continue
        if report["failed_members"]:
            failures.append({"id": pid, "path": p["path"], **report})
            first = report["issues"][0]
            kind = "目录项" if first["directory"] else "文件"
            result["errors"].append(f"ZIP 校验失败 {pid}：{kind} {first['entry']}，{first['error']}")
        else:
            result["zips_checked"] += 1
    if args.all_zips or failures or unavailable:
        result["zip_report"] = {
            "requested": len(sample), "passed": result["zips_checked"],
            "failed": failures, "unavailable": unavailable,
            "status": "incomplete" if unavailable else "failed" if failures else "passed",
        }


def main(argv=None):
    parser = paths.add_arguments(argparse.ArgumentParser(
        description="核对目录、分片和源索引，默认抽检前 20 个 ZIP"), staging=True)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--metadata-only", action="store_true", help="只核对目录数据，不访问素材库")
    scope.add_argument("--all-zips", action="store_true", help="逐包检查所有 ZIP，耗时取决于素材库大小")
    parser.add_argument("--compare-index", type=Path, metavar="INDEX_JSON",
                        help="对照另一份 index.json，列出包号增删和路径、音频数、大小变化")
    args = parser.parse_args(argv)
    if args.metadata_only and args.staged_package:
        parser.error("入库校验不能跳过候选 ZIP")
    result = {"packages": 0, "files": 0, "file_parts": 0, "zips_checked": 0, "errors": []}
    if args.metadata_only or args.all_zips:
        result["zip_scope"] = "none" if args.metadata_only else "all"
    try:
        idx = paths.load_index(args.index_dir)
        if not isinstance(idx, dict) or not isinstance(idx.get("meta", {}), dict):
            raise ValueError("index.json 结构无效")
        packages = _packages(idx.get("packages"), "index.json", "audio_count")
        result["packages"] = len(packages)
        if args.compare_index:
            result["package_diff"] = _compare_packages(args.compare_index, packages)
        positions = check_snapshot(args.index_dir, packages)
        result.update(files=sum(positions.values()), file_parts=len(positions))
        if not args.metadata_only:
            _check_zips(args, idx, packages, positions, result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result["errors"].append(f"目录校验失败：{exc}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
