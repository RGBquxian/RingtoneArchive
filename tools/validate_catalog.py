# -*- coding: utf-8 -*-
"""Validate generated catalog/index consistency and representative audio files."""
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(HERE, "index")
OLD = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\index"


def load_index():
    """Load the read-only source index used by build_catalog.py.

    The current workspace stores generated catalog artifacts, while the
    authoritative index.json/files.jsonl remain in the legacy read-only
    workspace. Keep a local fallback for projects that copy those files in.
    """
    candidates = [os.path.join(INDEX, "index.json"), os.path.join(OLD, "index.json")]
    for path in candidates:
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh), os.path.dirname(path)
    raise FileNotFoundError("未找到 index.json；已检查: %s" % ", ".join(candidates))


def main():
    errors = []
    idx, source_index_dir = load_index()
    packages = {p["id"]: p for p in idx.get("packages", [])}
    if len(packages) != len(idx.get("packages", [])):
        errors.append("存在重复 package id")
    files_path = os.path.join(source_index_dir, "files.jsonl")
    if not os.path.isfile(files_path):
        errors.append("文件索引缺失: %s" % files_path)
    count = 0
    by_pkg = {}
    if os.path.isfile(files_path):
        fh = open(files_path, encoding="utf-8")
    else:
        fh = []
    with fh:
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
    root = idx.get("meta", {}).get("source_root", r"D:\铃声音效合集")
    # 第 22 项（素材库路径可配置）：用户在 library.json 里设置了素材库目录时以它为准，没配置沿用索引默认
    try:
        sys.path.insert(0, os.path.join(HERE, "tools"))
        import catalog_library
        root = catalog_library.configured_or_none() or root
    except Exception:
        pass
    checked = 0
    for pid, p in list(packages.items())[:20]:
        path = os.path.join(root, p["path"])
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
