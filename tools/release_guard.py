"""构建期专用。站点、onedir、安装清单及最终分享包共用同一份准入规则。"""
import hashlib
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
SUMS_NAME = "SHA256SUMS.txt"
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
    assets = set()
    for rel, _ in _walk(directory, skip_legacy=skip_legacy):
        _check_path(rel)
        if paths.is_site_asset(rel):
            assets.add(rel)
    return assets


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


def _same_contents(first, second):
    """时间戳、文件长度相同也要比对内容。按块读取，避免大文件占用过多内存。"""
    with first.open("rb") as a, second.open("rb") as b:
        while True:
            chunk = a.read(128 * 1024)
            if chunk != b.read(128 * 1024):
                return False
            if not chunk:
                return True


def _runtime_index(path):
    data = paths.read_json(path)
    if not isinstance(data, dict) or not isinstance(data.setdefault("meta", {}), dict):
        raise UnsafeRelease("索引结构无效：" + path.name)
    # build_exe --source-root 只允许覆盖素材库位置，其余字段必须来自同一份索引。
    data["meta"].pop("source_root", None)
    return data


def _compare_site(source, site, expected, actual, projection=None):
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing or extra:
        detail = []
        if missing:
            detail.append("缺少 " + ", ".join(missing[:5]))
        if extra:
            detail.append("多出 " + ", ".join(extra[:5]))
        raise UnsafeRelease("目录版站点清单与所选索引不一致，请重新构建：" + "，".join(detail))
    # 公开副本只有路径脱敏及由此产生的页面、Worker 版本差异。独立重算预期字节。
    replacements = projection(source) if projection else {}
    for rel, payload in replacements.items():
        if (site / rel).read_bytes() != payload:
            raise UnsafeRelease("发行站点内容不一致，请重新构建：" + rel)
    for rel in sorted(expected - replacements.keys()):
        if not _same_contents(source / rel, site / rel):
            raise UnsafeRelease("目录版文件与所选索引内容不一致，请重新构建：" + rel)
    if not projection and _runtime_index(source / "index.json") != _runtime_index(site / "embed_index.json"):
        raise UnsafeRelease("embed_index.json 与所选索引不一致，请重新构建")


def require_app_payload(sizes):
    """目录版和独立 ZIP 共用最低启动要求；两份相同的残缺清单也不能通过。"""
    if EXE not in sizes:
        raise UnsafeRelease("缺少 " + EXE)
    prefix = "_internal/index/"
    site = {n[len(prefix):] for n in sizes if n.startswith(prefix)}
    _require_site(site)
    required = {EXE} | {prefix + n for n in site if n in REQUIRED_SITE or n.startswith("files/")}
    empty = sorted(n for n in required if not sizes[n])
    if empty:
        raise UnsafeRelease("关键程序文件为空：" + ", ".join(empty[:5]))
    return site


def app_files(directory, source=None, *, projection=None):
    """核验目录版清单。有源索引时，拒绝混用旧分片、旧封面或不同版本的站点。"""
    expected = check_source(source) if source is not None else None
    sizes = {}
    for rel, p in _walk(directory):
        _app_file(rel)
        if rel == RUNTIME_ZIP:
            _check_runtime_zip(p)
        sizes[rel] = p.stat().st_size
    site_names = require_app_payload(sizes)
    if expected is not None:
        _compare_site(Path(source), Path(directory) / "_internal/index", expected,
                      site_names - {"embed_index.json"}, projection)
    return sorted(sizes)


def _verify_sums(z, prefix, members):
    """从已写好的 ZIP 逐项复算，捕获生成清单到压缩之间的文件变化。"""
    sums = z.getinfo(prefix + SUMS_NAME)
    # 每行最多 64 位十六进制、两个空格、UTF-8 文件名和 CRLF。
    limit = sum(68 + len(name.encode("utf-8")) for name in members)
    if sums.file_size > limit:
        raise UnsafeRelease("SHA256SUMS.txt 超出清单长度")
    digests = {}
    try:
        lines = z.read(sums).decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise UnsafeRelease("SHA256SUMS.txt 非 UTF-8") from exc
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            raise UnsafeRelease("SHA256SUMS.txt 行格式错误")
        digest, name = match.groups()
        if name in digests or name not in members:
            raise UnsafeRelease("SHA256SUMS.txt 存在重复或清单外条目：" + name)
        digests[name] = digest
    missing = members - digests.keys()
    if missing:
        raise UnsafeRelease("SHA256SUMS.txt 缺少条目：" + ", ".join(sorted(missing)[:5]))
    for name, expected in digests.items():
        digest = hashlib.sha256()
        with z.open(prefix + name) as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != expected:
            raise UnsafeRelease("ZIP 内容与 SHA256SUMS.txt 不一致：" + name)
    return digests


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
        if SUMS_NAME in seen:
            return _verify_sums(z, prefix, seen - {SUMS_NAME})


def append_errors(errors, checker, *args):
    try:
        checker(*args)
    except (OSError, ValueError) as exc:
        errors.append("拒绝发布：" + str(exc))
