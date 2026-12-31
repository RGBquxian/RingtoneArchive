# -*- coding: utf-8 -*-
"""仓库自检（CI 与本地共用，纯标准库）：Python 编译（语法告警视为错误）、JSON 有效性、必需文件。

用法：python tools/ci_check.py
说明：CI 另用 unittest 生成临时 ZIP，运行构建、校验和服务。此处仅做静态自检。
"""
import argparse
import json
import os
import py_compile
import sys
import tempfile
import warnings

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

ROOT = paths.SITE_ROOT

REQUIRED = [
    "README.md", "LICENSE", "NOTICE.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
    "templates/catalog_template.html", "templates/catalog.css", "templates/catalog.js",
    "tools/ci_check.py", "tools/exe_entry.py", "tools/serve_catalog.py", "tools/build_catalog.py", "tools/pwa_assets.py",
    "tools/release_manifest.py", "tools/catalog_references.py", "tools/import_package.py", "tools/import_recovery.py",
    "tools/build_index.py", "tools/catalog_access.py", "tools/catalog_audio.py", "tools/catalog_process.py", "tools/catalog_paths.py", "tools/legacy/_config.py",
    "tests/fixtures/mini_catalog.py", "tests/test_portability.py",
    "tools/validate_catalog.py", "tools/smoke_exe.py", "tools/catalog_update.py", "tools/catalog_ffmpeg.py",
    "tools/build_name_index.py", "tools/verify_release.py",
    "tools/release_guard.py", "tools/release_build.py", "tools/installer.iss", "tools/inno/ChineseSimplified.isl",
    "tools/inno/legacy-files.json",
    ".github/workflows/ci.yml",
] + ["templates/pwa/" + name for name in paths.STATIC_FILES]

# 模板占位符：模板必须包含，pwa_assets.py 必须替换（两边一致，防止改名漏改）
TEMPLATE_PLACEHOLDERS = ["/*__CSS__*/", "/*__JS__*/", "__GENERATED_AT__", "__CATALOG_VERSION__"]


def check_templates_sync(errors):
    """模板占位符与构建脚本替换是否一致；CSS 花括号是否配对。只在模板/构建脚本存在时检查。"""
    tpl_path = os.path.join(ROOT, "templates", "catalog_template.html")
    build_path = os.path.join(ROOT, "tools", "pwa_assets.py")
    css_path = os.path.join(ROOT, "templates", "catalog.css")
    if os.path.isfile(tpl_path) and os.path.isfile(build_path):
        with open(tpl_path, encoding="utf-8") as fh:
            tpl = fh.read()
        with open(build_path, encoding="utf-8") as fh:
            build = fh.read()
        for ph in TEMPLATE_PLACEHOLDERS:
            if ph not in tpl:
                errors.append("模板缺少占位符 %s（templates/catalog_template.html）" % ph)
            if ('"%s"' % ph) not in build and ("'%s'" % ph) not in build:
                errors.append("pwa_assets.py 未替换占位符 %s" % ph)
    if os.path.isfile(css_path):
        with open(css_path, encoding="utf-8") as fh:
            css = fh.read()
        if css.count("{") != css.count("}"):
            errors.append("templates/catalog.css 花括号不配对: { %d / } %d" % (css.count("{"), css.count("}")))


def main(argv=None):
    parser = argparse.ArgumentParser(description="仅检查项目源码，不依赖素材库和预生成索引")
    paths.add_arguments(parser)
    parser.parse_args(argv)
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

    check_templates_sync(errors)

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
