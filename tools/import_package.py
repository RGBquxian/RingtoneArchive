# -*- coding: utf-8 -*-
"""按包名自动导入新铃声 zip，并重建当前目录索引。

示例：
  python tools/import_package.py --zip "C:/incoming/Galaxy S99.zip" --brand "三星"
  python tools/import_package.py --zip "C:/incoming/OPPO Find X99.zip" --brand "OPPO＆真我"

先在同盘暂存，重建并校验候选索引，通过后再提交 ZIP 和索引。
原 zip 不修改；同名目标默认拒绝覆盖，使用 --replace 才允许替换。
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import zipfile
from contextlib import contextmanager, ExitStack
from pathlib import Path
import tempfile
import time

if __package__:
    from . import catalog_paths as paths
    from .catalog_audio import AUDIO_EXT
else:
    import catalog_paths as paths
    from catalog_audio import AUDIO_EXT

HERE = paths.SITE_ROOT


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
            if name.startswith("/") or ":" in name or ".." in name.split("/"):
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
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if result.stdout:
        print(result.stdout, end="")
        if log: log.write(result.stdout)
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
        if log: log.write(result.stderr)
    result.check_returncode()


def timestamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _move(src, dst):
    """Windows 有时短暂占用刚生成的目录。只重试占用类错误，超时走原回滚路径。"""
    for delay in (0.02, 0.05, 0.1, 0.2, 0.4, None):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)


def _report(path, data):
    """整份替换，避免留下被截断的成功报告。"""
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
        fp.flush()
        os.fsync(fp.fileno())
    _move(temp, path)


@contextmanager
def _exclusive(lock):
    """在每个资源所在目录独占登记，不允许另一项入库交叉提交。"""
    try:
        fp = lock.open("x", encoding="utf-8")
    except FileExistsError:
        raise RuntimeError("已有导入或上次异常中断，先核对锁文件和报告：" + str(lock)) from None
    try:
        with fp:
            fp.write(str(os.getpid()))
        yield
    finally:
        try:
            lock.unlink()
        except OSError as exc:
            print("导入锁未释放：%s" % exc, file=sys.stderr)


def _signature(path):
    try:
        st = path.stat()
        return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size
    except FileNotFoundError:
        return None


def _seed(index, candidate, private):
    if not index.exists():
        candidate.mkdir()
        return
    # 继承原索引中的包号、高水位和补充表。只在候选目录重建生成器管理的分片。
    def skip(folder, names):
        folder = Path(folder)
        ignored = set()
        for name in names:
            child = folder / name
            if child.is_symlink() or (hasattr(child, "is_junction") and child.is_junction()):
                raise ValueError("索引内含链接，无法安全提交：" + str(child))
            if folder == index and name == "import_reports":
                ignored.add(name)
            if folder == index / "files" and paths.is_site_asset("files/" + name) and child.is_file():
                ignored.add(name)
        return ignored

    shutil.copytree(index, candidate, ignore=skip)
    legacy = index / "import_reports"
    if legacy.exists():
        shutil.copytree(legacy, private / "legacy_import_reports", ignore=skip)


def _build(candidate, library, dest, staged, log):
    scripts = ["build_index.py"]
    if any((candidate / name).is_file() for name in ("year_hints.json", "year_hints_v2.json")):
        scripts += ["legacy/year_research.py", "legacy/build_year_supplement.py",
                    "legacy/build_year_quality.py"]
    scripts += ["legacy/build_split_supplement.py", "build_catalog.py",
                "legacy/build_entry_cleanup.py", "legacy/build_batches.py", "validate_catalog.py"]
    options = ["--index-dir", str(candidate), "--source-root", str(library)]
    readers = {"build_index.py", "legacy/build_split_supplement.py", "build_catalog.py", "validate_catalog.py"}
    for script in scripts:
        cmd = [sys.executable, os.path.join(HERE, "tools", script)] + options
        if script in readers:
            cmd += ["--staged-package", str(dest), str(staged)]
        run(cmd, cwd=HERE, log=log)


def _commit(dest, staged, index, candidate, report_path, report):
    """两个文件系统分别同盘更名。每一步成功后立即登记逆操作，写报告也在事务内。"""
    old_zip, old_index = staged.parent / "previous", candidate.parent / "previous"
    with ExitStack() as undo:
        if dest.exists():
            _move(dest, old_zip)
            undo.callback(_move, old_zip, dest)
        _move(staged, dest)
        undo.callback(_move, dest, staged)
        if index.exists():
            _move(index, old_index)
            undo.callback(_move, old_index, index)
        _move(candidate, index)
        undo.callback(_move, index, candidate)
        _report(report_path, dict(report, status="success", finished_at=_now()))
        undo.pop_all()


def _transaction(src, library, index, dest, replace, private, report):
    report_path = private / "report.json"
    log_path = private / "build.log"
    report.update(log=str(log_path), index_dir=str(index), source_root=str(library))
    areas = []
    committed = False
    try:
        before = _signature(dest)
        if before and not replace:
            raise FileExistsError("目标包已存在；如确认替换，请添加 --replace：" + str(dest))
        if before and (not dest.is_file() or src.samefile(dest)):
            raise ValueError("目标不是普通文件或与原文件相同")
        original = _signature(index / "index.json")
        for parent in (dest.parent, index.parent):
            area = Path(tempfile.mkdtemp(dir=parent, prefix=".ringtone-stage-"))
            areas.append((parent, area))
        staged = areas[0][1] / "incoming.part"  # 素材库扫描器不会把它当作另一个 ZIP
        candidate = areas[1][1] / "candidate"
        report.update(status="staging", staged=str(staged), candidate=str(candidate))
        _report(report_path, report)
        shutil.copyfile(src, staged)
        entries, audio = validate_zip(staged)
        report.update(zip_entries=entries, audio_files=audio)
        _seed(index, candidate, private)
        with log_path.open("w", encoding="utf-8") as log:
            _build(candidate, library, dest, staged, log)
        if before:
            backup = private / "backup" / dest.name
            backup.parent.mkdir()
            shutil.copy2(dest, backup)
            report["backup_file"] = str(backup)
        report["status"] = "committing"
        _report(report_path, report)
        if (_signature(dest) != before or _signature(index / "index.json") != original
                or dest.resolve() != dest or index.resolve() != index):
            raise RuntimeError("构建期间目标或索引已变化，已取消提交")
        _commit(dest, staged, index, candidate, report_path, report)
        committed = True
    except BaseException as exc:
        report.update(status="failed", error=str(exc), finished_at=_now())
        try:
            _report(report_path, report)
        except OSError as err:
            print("写失败报告时出错：%s" % err, file=sys.stderr)
        raise
    finally:
        for parent, area in areas:
            # 逆操作本身被系统拒绝时，绝不能把尚未恢复的旧文件连同暂存目录清掉。
            if not committed and (area / "previous").exists():
                print("自动恢复未完成，保留原件：" + str(area), file=sys.stderr)
                continue
            if area.resolve() == area and area.parent == parent and area.name.startswith(".ringtone-stage-"):
                try:
                    shutil.rmtree(area)
                except OSError as exc:
                    print("暂存目录待清理：%s" % exc, file=sys.stderr)


def import_package(args):
    src = Path(args.zip_path).resolve()
    if not src.is_file() or src.suffix.lower() != ".zip":
        raise ValueError("待导入文件不存在或不是 zip：" + str(src))
    library = Path(paths.source_root(args.source_root, directory=args.index_dir)).resolve()
    index = Path(args.index_dir).absolute()
    reports = Path(paths.DATA_DIR).resolve() / "import_reports"
    brand = safe_name(args.brand)
    name = safe_name(args.name or src.stem)
    if not brand or not name:
        raise ValueError("品牌和包名不能为空")
    dest = library / brand / (name + ".zip")
    if (dest.resolve() != dest or index.resolve() != index or index == index.parent
            or any(p.is_relative_to(index) for p in (library, dest, src, reports, Path(HERE).resolve()))
            or index.is_relative_to(reports) or reports.is_relative_to(library)):
        raise ValueError("索引、原件、素材库与私有报告路径重叠或目标指向链接，无法安全提交")
    if index.exists() and not index.is_dir():
        raise ValueError("索引路径必须是目录")
    reports.mkdir(parents=True, exist_ok=True)
    private = Path(tempfile.mkdtemp(prefix="import_%s_" % timestamp(), dir=reports))
    report = dict(started_at=_now(), source=str(src), target=str(dest), brand=brand, name=name)
    try:
        library.mkdir(parents=True, exist_ok=True)
        index.parent.mkdir(parents=True, exist_ok=True)
        with _exclusive(library / ".ringtone-import.lock"), \
                _exclusive(index.parent / ("." + index.name + ".import.lock")):
            dest.parent.mkdir(exist_ok=True)
            _transaction(src, library, index, dest, args.replace, private, report)
    except BaseException as exc:
        print("导入失败，报告目录：" + str(private), file=sys.stderr)
        if not (private / "report.json").exists():
            try:
                _report(private / "report.json", dict(report, status="failed", error=str(exc), finished_at=_now()))
            except OSError:
                pass
        raise
    return dict(imported=str(dest), report=str(private / "report.json"),
                zip_entries=report["zip_entries"], audio_files=report["audio_files"],
                log=report["log"], backup=report.get("backup_file"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="按品牌和包名自动导入铃声 zip")
    ap.add_argument("--zip", required=True, dest="zip_path", help="待导入 zip 路径")
    ap.add_argument("--brand", required=True, help="品牌目录名")
    ap.add_argument("--name", help="包名；省略时使用 zip 文件名")
    ap.add_argument("--replace", action="store_true", help="允许覆盖同名目标包")
    args = paths.add_arguments(ap).parse_args(argv)
    try:
        result = import_package(args)
    except Exception as exc:
        print("未提交导入：" + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    print("导入完成：已提交并校验所选素材与索引。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
