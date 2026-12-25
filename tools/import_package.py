# -*- coding: utf-8 -*-
"""按包名自动导入新铃声 zip，并重建当前目录索引。

示例：
  python tools/import_package.py --zip "C:/incoming/Galaxy S99.zip" --brand "三星"
  python tools/import_package.py --zip "C:/incoming/OPPO Find X99.zip" --brand "OPPO＆真我"

默认行为：复制到 D:\铃声音效合集\品牌\包名.zip，然后调用旧索引器，再把索引同步到当前工作区并重建目录。
原 zip 不修改；同名目标默认拒绝覆盖，使用 --replace 才允许替换。
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import traceback
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD_TOOLS = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\tools"
OLD_INDEX = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\index"
DEFAULT_ROOT = r"D:\铃声音效合集"
AUDIO_EXT = {".ogg", ".wav", ".mp3", ".opus", ".mid", ".midi", ".m4a", ".aac", ".flac", ".amr", ".oga", ".wma", ".aif", ".aiff", ".mka", ".imy", ".3gp", ".m4r", ".mmf", ".qcp", ".ape", ".pmd", ".mxmf"}


def safe_name(value):
    value = (value or "").strip().replace("/", "_").replace("\\", "_")
    value = "".join(c for c in value if ord(c) >= 32 and c not in '<>:"|?*')
    return value.strip(" .")


def validate_zip(path):
    with zipfile.ZipFile(path) as zf:
        if zf.testzip() is not None:
            raise ValueError("zip 校验失败，存在损坏文件")
        audio = 0
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or "../" in name.split("/"):
                raise ValueError("zip 含有不安全路径: " + name)
            if not info.is_dir() and os.path.splitext(name.lower())[1] in AUDIO_EXT:
                audio += 1
        if audio == 0:
            raise ValueError("zip 内没有识别到常见音频文件")
        return len(zf.infolist()), audio


def run(cmd, cwd=None, log=None):
    line = "$ " + " ".join(cmd)
    print(line)
    if log:
        log.write(line + "\n")
        log.flush()
    result = subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.stdout:
        print(result.stdout, end="")
        if log: log.write(result.stdout)
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
        if log: log.write(result.stderr)


def timestamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def main():
    ap = argparse.ArgumentParser(description="按品牌和包名自动导入铃声 zip")
    ap.add_argument("--zip", required=True, dest="zip_path", help="待导入 zip 路径")
    ap.add_argument("--brand", required=True, help="品牌目录名")
    ap.add_argument("--name", help="包名；省略时使用 zip 文件名")
    ap.add_argument("--source-root", default=None, help="只读源合集目录（省略时读 library.json 的素材库配置，未配置则用 %s）" % DEFAULT_ROOT)
    ap.add_argument("--replace", action="store_true", help="允许覆盖同名目标包")
    args = ap.parse_args()
    if not args.source_root:
        # 第 22 项（素材库路径可配置）：与试听服务共用 library.json 的素材库目录配置
        configured = None
        try:
            if os.path.join(HERE, "tools") not in sys.path:
                sys.path.insert(0, os.path.join(HERE, "tools"))
            import catalog_library
            configured = catalog_library.configured_or_none()
        except Exception:
            configured = None
        args.source_root = configured or DEFAULT_ROOT
    src = os.path.abspath(args.zip_path)
    if not os.path.isfile(src) or not src.lower().endswith(".zip"):
        raise SystemExit("待导入文件不存在或不是 zip: " + src)
    files, audio = validate_zip(src)
    brand = safe_name(args.brand)
    name = safe_name(args.name or os.path.splitext(os.path.basename(src))[0])
    if not brand or not name:
        raise SystemExit("品牌和包名不能为空")
    dest_dir = os.path.join(args.source_root, brand)
    dest = os.path.join(dest_dir, name + ".zip")
    if os.path.exists(dest) and not args.replace:
        raise SystemExit("目标包已存在；如确认替换，请添加 --replace: " + dest)
    os.makedirs(dest_dir, exist_ok=True)
    report_dir = os.path.join(HERE, "index", "import_reports")
    os.makedirs(report_dir, exist_ok=True)
    stamp = timestamp()
    report_path = os.path.join(report_dir, "import_%s.json" % stamp)
    log_path = os.path.join(report_dir, "import_%s.log" % stamp)
    backup_dir = os.path.join(report_dir, "backup_%s" % stamp)
    report = {"started_at": datetime.datetime.now().isoformat(timespec="seconds"), "source": src, "target": dest, "brand": brand, "name": name, "zip_entries": files, "audio_files": audio, "status": "started", "log": log_path, "backup": backup_dir}
    with open(log_path, "w", encoding="utf-8") as log:
        log.write(json.dumps(report, ensure_ascii=False) + "\n")
        if os.path.exists(dest):
            os.makedirs(backup_dir, exist_ok=True)
            backup_target = os.path.join(backup_dir, os.path.basename(dest))
            shutil.copy2(dest, backup_target)
            report["backup_file"] = backup_target
            log.write("backup: %s\n" % backup_target)
        shutil.copy2(src, dest)
        print(json.dumps({"imported": dest, "zip_entries": files, "audio_files": audio, "log": log_path, "backup": report.get("backup_file")}, ensure_ascii=False, indent=1))
        log.write("imported: %s\n" % dest)

        # 复用原项目索引器，保持既有分类、编码修复、重复分析口径。
        run([sys.executable, os.path.join(OLD_TOOLS, "build_index.py")], log=log)
        for fn in ("index.json", "files.jsonl", "coverage.json"):
            src_index = os.path.join(OLD_INDEX, fn)
            if os.path.exists(src_index):
                shutil.copy2(src_index, os.path.join(HERE, "index", fn))
    # 当前工作区的年份/拆包/目录产物按既有流程重建。
    commands = [
        [sys.executable, os.path.join(HERE, "tools", "legacy", "year_research.py")],
        [sys.executable, os.path.join(HERE, "tools", "legacy", "build_year_supplement.py")],
        [sys.executable, os.path.join(HERE, "tools", "legacy", "build_year_quality.py")],
        [sys.executable, os.path.join(HERE, "tools", "legacy", "build_split_supplement.py")],
        [sys.executable, os.path.join(HERE, "tools", "legacy", "build_entry_cleanup.py")],
        [sys.executable, os.path.join(HERE, "tools", "build_catalog.py")],
        [sys.executable, os.path.join(HERE, "tools", "legacy", "build_batches.py")],
        [sys.executable, os.path.join(HERE, "tools", "validate_catalog.py")],
    ]
    try:
        for cmd in commands:
            run(cmd, cwd=HERE)
        report["status"] = "success"
        report["finished_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        print("导入完成：包已按品牌/包名归档，索引、文件浏览、子包、年份和目录页均已重建。")
    except Exception as exc:
        report["status"] = "failed"
        report["finished_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        report["error"] = str(exc)
        print("导入失败，详情见日志和报告：%s" % log_path, file=sys.stderr)
        raise
    finally:
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        with open(log_path, "a", encoding="utf-8") as log:
            log.write("report: %s\n" % report_path)


if __name__ == "__main__":
    main()
