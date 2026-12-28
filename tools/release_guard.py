"""构建期专用。站点、onedir、安装清单及最终分享包共用同一份准入规则。"""
import io
import os
from pathlib import Path, PurePosixPath
import re
import zipfile

if __package__:
    from . import catalog_paths as paths
    from .catalog_audio import AUDIO_EXT
else:
    import catalog_paths as paths
    from catalog_audio import AUDIO_EXT


class UnsafeRelease(ValueError):
    pass


PRIVATE_NAMES = {"import_reports", "library.json", "catalog_service.json", "catalog_tray.json",
                 "lan_qr.svg", "webview2userdata", "ffmpeg", "components", "settings.json",
                 "config.json", "preferences", "user data", "local storage"}
FORBIDDEN = AUDIO_EXT | {".zip", ".7z", ".rar", ".tar", ".gz", ".log", ".bak", ".ini",
                         ".sqlite", ".sqlite3", ".db", ".part", ".tmp", ".m4b", ".caf", ".au"}
RUNTIME_ZIP = "_internal/base_library.zip"
EXE = "RingtoneArchive.exe"
REQUIRED_SITE = {"embed_index.json", "catalog.html", "catalog_data.js"}


def _check_path(name):
    parts = name.split("/")
    if any(not p or p.endswith((" ", ".")) or p.startswith(".") or p.lower() in PRIVATE_NAMES
           or p.lower().startswith(("backup_", "catalog_diag_", "catalog_backup_", "import_"))
           or re.search(r'[\x00-\x1f<>:"\\|?*{}]', p) for p in parts):
        raise UnsafeRelease("禁止路径或个人数据：" + name)
    if PurePosixPath(name).suffix.lower() in FORBIDDEN:
        raise UnsafeRelease("禁止随包分发的文件：" + name)


def _site_file(name):
    return name == "embed_index.json" or paths.is_site_asset(name)


def _app_file(name):
    if name == RUNTIME_ZIP:
        return
    _check_path(name)
    if name == EXE:
        return
    if name.startswith("_internal/index/"):
        if _site_file(name[len("_internal/index/"):]):
            return
    elif name.startswith("_internal/"):
        rel = name[len("_internal/"):]
        if rel in {"ringtone_archive.ico", "webview2/NOTICE.txt", "webview2/LICENSE.txt"}:
            return
        if rel.lower().endswith((".dll", ".pyd")):
            return
        # 第三方运行库随附的包元数据与许可证，拒绝任意配置文件和报告。
        if re.fullmatch(r"[^/]+\.dist-info/(?:DELVEWHEEL|INSTALLER|METADATA|RECORD|WHEEL|"
                        r"entry_points\.txt|top_level\.txt|(?:licenses/(?:[^/]+/)*)?[^/]*(?:LICENSE|COPYING|NOTICE)"
                        r"(?:\.(?:txt|md))?)", rel, re.I):
            return
    raise UnsafeRelease("不在发布白名单：" + name)


def _check_runtime_zip(source):
    """唯一的嵌套 ZIP 例外是 PyInstaller 的 Python 字节码标准库。"""
    try:
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
            if not names or not all(re.fullmatch(r"[\w/]+\.pyc", n) for n in names):
                raise UnsafeRelease("标准库 ZIP 含非字节码文件")
    except zipfile.BadZipFile as exc:
        raise UnsafeRelease("标准库 ZIP 无效") from exc


def _walk(directory, *, skip_legacy=False):
    base = Path(directory).absolute()
    if not base.is_dir() or base.is_symlink() or base.resolve() != base:
        raise UnsafeRelease("源目录不存在或为链接：" + str(base))

    def fail(err):
        raise err

    for folder, dirs, files in os.walk(base, onerror=fail):
        if skip_legacy and Path(folder) == base and "import_reports" in dirs:
            dirs.remove("import_reports")
        for name in dirs + files:
            p = Path(folder) / name
            rel = p.relative_to(base).as_posix()
            if p.is_symlink() or p.resolve(strict=True) != p:
                raise UnsafeRelease("禁止打包链接：" + rel)
            if name in dirs:
                _check_path(rel)
                continue
            if not p.is_file():
                raise UnsafeRelease("非常规文件：" + rel)
            yield rel, p


def check_source(directory, *, skip_legacy=False):
    """正式构建前拒绝污染源。原始索引和研究表允许留在源目录，不在暂存白名单中。"""
    for rel, _ in _walk(directory, skip_legacy=skip_legacy):
        _check_path(rel)


def check_site(directory):
    names = set()
    for rel, _ in _walk(directory):
        if not _site_file(rel):
            raise UnsafeRelease("非站点文件：" + rel)
        names.add(rel)
    _require_site(names)


def _require_site(names):
    missing = REQUIRED_SITE - names
    if missing or not any(n.startswith("files/") for n in names):
        raise UnsafeRelease("站点不完整：" + ", ".join(sorted(missing or {"files/p*.js"})))


def app_files(directory):
    """只返回完整核验过的相对文件名，供 Inno 与 ZIP 使用。"""
    names = set()
    for rel, p in _walk(directory):
        _app_file(rel)
        if rel == RUNTIME_ZIP:
            _check_runtime_zip(p)
        names.add(rel)
    if EXE not in names:
        raise UnsafeRelease("缺少 " + EXE)
    _require_site({n[len("_internal/index/"):] for n in names if n.startswith("_internal/index/")})
    return sorted(names)


def check_archive(filename, top, expected, extras):
    """创建完成再读实际中央目录，校验通过后才允许替换旧输出。"""
    _check_path(top)
    prefix = top + "/"
    seen = set()
    with zipfile.ZipFile(filename) as z:
        for item in z.infolist():
            if not item.filename.startswith(prefix) or (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise UnsafeRelease("发布包顶层或链接异常：" + item.filename)
            name = item.filename[len(prefix):]
            if item.is_dir():
                if name:
                    _check_path(name[:-1])
                continue
            if name in seen:
                raise UnsafeRelease("发布包有重复条目：" + name)
            seen.add(name)
            if name in extras:
                _check_path(name)
            else:
                _app_file(name)
                if name == RUNTIME_ZIP:
                    if item.file_size > 64 * 1024 * 1024:
                        raise UnsafeRelease("标准库 ZIP 大小异常")
                    _check_runtime_zip(io.BytesIO(z.read(item)))
        if seen != set(expected) | set(extras):
            raise UnsafeRelease("发布包内容与审核清单不一致")


def append_errors(errors, checker, *args):
    try:
        checker(*args)
    except (OSError, ValueError) as exc:
        errors.append("拒绝发布：" + str(exc))
