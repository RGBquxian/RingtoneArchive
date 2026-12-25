# -*- coding: utf-8 -*-
"""仓库自检（CI 与本地共用，纯标准库）：Python 编译（语法告警视为错误）、JSON 有效性、必需文件。

用法：python tools/ci_check.py
说明：完整的 build_catalog / validate_catalog / smoke_exe 需要本机合集与生成好的 index/，不在 CI 范围。
"""
import json
import os
import py_compile
import sys
import tempfile
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED = [
    "README.md", "LICENSE", "NOTICE.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
    "templates/catalog_template.html", "templates/catalog.css", "templates/catalog.js",
    "tools/ci_check.py", "tools/exe_entry.py", "tools/serve_catalog.py", "tools/build_catalog.py",
    "tools/validate_catalog.py", "tools/smoke_exe.py", "tools/catalog_update.py",
    "tools/installer.iss", "tools/inno/ChineseSimplified.isl",
    ".github/workflows/ci.yml",
]


def main():
    errors = []
    py_files = []
    for r, ds, fs in os.walk(os.path.join(ROOT, "tools")):
        ds[:] = sorted(d for d in ds if d != "__pycache__")
        for f in sorted(fs):
            if f.endswith(".py"):
                py_files.append(os.path.join(r, f))

    with tempfile.TemporaryDirectory() as td:
        for path in py_files:
            rel = os.path.relpath(path, ROOT)
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", SyntaxWarning)
                    py_compile.compile(path, cfile=os.path.join(td, "check.pyc"), doraise=True)
            except Exception as e:
                errors.append("编译失败 %s: %s" % (rel, str(e).splitlines()[0][:160]))

    json_files = []
    for r, ds, fs in os.walk(os.path.join(ROOT, "tools")):
        ds[:] = sorted(d for d in ds if d != "__pycache__")
        for f in sorted(fs):
            if f.endswith(".json"):
                json_files.append(os.path.join(r, f))
    for path in json_files:
        rel = os.path.relpath(path, ROOT)
        try:
            with open(path, encoding="utf-8") as fh:
                json.load(fh)
        except Exception as e:
            errors.append("JSON 解析失败 %s: %s" % (rel, str(e)[:160]))

    for rel in REQUIRED:
        if not os.path.isfile(os.path.join(ROOT, rel.replace("/", os.sep))):
            errors.append("缺少文件 %s" % rel)

    print("python files: %d, json files: %d, required: %d" % (len(py_files), len(json_files), len(REQUIRED)))
    if errors:
        print("CI CHECK FAILED: %d" % len(errors))
        for e in errors:
            print("  -", e)
        return 1
    print("CI CHECK OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
