# -*- coding: utf-8 -*-
"""Validate generated catalog/index consistency and representative audio files."""
import io
import json
import os
import sys
import zipfile

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths


def main(argv=None):
    args = paths.parse_paths("校验目录文件、分片与前 20 个 ZIP", argv, staging=True)
    INDEX = args.index_dir
    errors = []
    idx = paths.load_index(INDEX)
    packages = {p["id"]: p for p in idx.get("packages", [])}
    if len(packages) != len(idx.get("packages", [])):
        errors.append("存在重复 package id")
    files_path = os.path.join(INDEX, "files.jsonl")
    if not os.path.isfile(files_path):
        errors.append("文件索引缺失: " + files_path)
    count = 0
    by_pkg = {}
    with (open(files_path, encoding="utf-8") if os.path.isfile(files_path) else io.StringIO()) as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            count += 1
            by_pkg.setdefault(row.get("p"), 0)
            by_pkg[row.get("p")] += 1
            if row.get("p") not in packages:
                errors.append("文件记录引用不存在的包: %s" % row.get("p"))
                break
    catalog = os.path.join(INDEX, "catalog.html")
    data = os.path.join(INDEX, "catalog_data.js")
    if not os.path.isfile(catalog) or not os.path.isfile(data):
        errors.append("目录产物缺失")
    missing_parts = [pid for pid in by_pkg if not os.path.isfile(os.path.join(INDEX, "files", pid + ".js"))]
    if missing_parts:
        errors.append("缺少文件分片: %s" % ",".join(missing_parts[:5]))
    root = paths.source_root(args.source_root, directory=INDEX, meta=idx.get("meta", {}))
    checked = 0
    sample = dict(list(packages.items())[:20])
    if args.staged_package:
        targets = [(pid, p) for pid, p in packages.items()
                   if paths.package_file(root, p["path"], args.staged_package) == args.staged_package[1]]
        if len(targets) != 1:
            errors.append("候选包未唯一登记")
        for pid, p in targets:
            if by_pkg.get(pid, 0) != p["audio_count"] or not by_pkg.get(pid):
                errors.append("候选包音频数不一致或为空")
            sample[pid] = p
    for pid, p in sample.items():
        path = paths.package_file(root, p["path"], args.staged_package)
        if not os.path.isfile(path):
            errors.append("源 zip 不存在: %s" % path)
            continue
        try:
            with zipfile.ZipFile(path) as zf:
                if zf.testzip() is not None:
                    errors.append("zip 校验失败: %s" % pid)
                checked += 1
        except (OSError, zipfile.BadZipFile) as exc:
            errors.append("无法读取 zip %s: %s" % (pid, exc))
    result = {"packages": len(packages), "files": count, "file_parts": len(by_pkg), "zips_checked": checked, "errors": errors}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
