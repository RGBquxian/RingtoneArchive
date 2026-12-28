# -*- coding: utf-8 -*-
"""FFmpeg 可选组件。只管理本应用校验后安装的副本，外部安装只改变使用偏好。

python tools/catalog_ffmpeg.py status|download|remove|enable
RINGTONE_FFMPEG_OFFLINE=1 禁止下载。HTTPS 镜像也必须提供完全相同的固定版本。
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile

if __package__:
    from . import catalog_paths as paths, catalog_access as access
else:
    import catalog_paths as paths
    import catalog_access as access

# 发布记录 https://github.com/GyanD/codexffmpeg/releases/tag/9.1 (asset 770807296)
# 独立核对 https://github.com/microsoft/winget-pkgs/blob/master/manifests/g/Gyan/FFmpeg/Essentials/9.1/Gyan.FFmpeg.Essentials.installer.yaml
VERSION = "9.1"
BUILD = "ffmpeg-" + VERSION + "-essentials_build"
DEFAULT_URL = "https://github.com/GyanD/codexffmpeg/releases/download/" + VERSION + "/" + BUILD + ".zip"
ZIP_SIZE = 119467219
ZIP_SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
MEMBER = BUILD + "/bin/ffmpeg.exe"
MIN_EXE = 20 * 1024 * 1024
MAX_EXE = 384 * 1024 * 1024
STATE_NAME = "receipt.json"
USER_AGENT = "RingtoneArchive-FFmpegFetch"
OWNER = "RingtoneArchive/ffmpeg/v1"
_LOCK = threading.Lock()


def _base():
    return Path(paths.managed_ffmpeg_dir())


def _dir():
    return _base() / VERSION


def _target():
    return _dir() / "bin" / "ffmpeg.exe"


def _state_file():
    return _dir() / STATE_NAME


def _preference():
    return _base() / "preferences.json"


def _safe(path):
    return path.is_absolute() and path.resolve() == path and not path.is_symlink()


def _regular(path):
    if not _safe(path):
        return False
    st = path.lstat()
    return stat.S_ISREG(st.st_mode) and st.st_nlink == 1


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _load_state():
    """没有可核验收据时，旧版路径、手动文件、被替换的组件一律不归应用所有。"""
    receipt, target = _state_file(), _target()
    try:
        if not _regular(receipt) or receipt.stat().st_size > 8192 or not _regular(target):
            return {}
        info = json.loads(receipt.read_text(encoding="utf-8"))
        st = target.stat()
        required = {"owner": OWNER, "version": VERSION, "path": str(target), "size": st.st_size,
                    "archive_sha256": ZIP_SHA256, "archive_size": ZIP_SIZE, "file_id": st.st_ino,
                    "mtime_ns": st.st_mtime_ns}
        if (not isinstance(info, dict) or any(info.get(k) != v for k, v in required.items())
                or not MIN_EXE <= st.st_size <= MAX_EXE or _hash(target) != info.get("sha256")):
            return {}
        return info
    except (OSError, ValueError, RuntimeError):
        return {}


def _manual_disabled():
    try:
        config = _preference()
        if not config.exists():
            return False
        if not _regular(config):
            return True
        data = json.loads(config.read_text(encoding="utf-8"))
        return not isinstance(data, dict) or data.get("owner") != OWNER or data.get("manual_disabled") is not False
    except (OSError, ValueError, RuntimeError):
        return True


def _manual_allowed_file(value):
    if not value or not os.path.isfile(value):
        return False
    # 手动发现路径不能把托管目录里未通过校验的文件重新选回来。
    path = Path(value).absolute()
    return not (path.is_relative_to(_base()) or path.resolve().is_relative_to(_base().resolve()))


def _detect(owned, disabled):
    env = (os.environ.get("RINGTONE_FFMPEG") or "").strip()
    if env.lower() in ("0", "off", "none"):
        return "", "环境变量已禁用"
    if not disabled:
        for candidate, source in ((env, "环境变量 RINGTONE_FFMPEG"), (shutil.which("ffmpeg"), "系统 PATH")):
            if _manual_allowed_file(candidate):
                return os.path.abspath(candidate), source
    if owned:
        return str(_target()), "应用托管"
    if not disabled:
        optional = paths.find_optional_ffmpeg()
        if _manual_allowed_file(optional):
            return optional, "可选组件目录"
        try:
            import imageio_ffmpeg
            candidate = imageio_ffmpeg.get_ffmpeg_exe()
            if _manual_allowed_file(candidate):
                return candidate, "imageio_ffmpeg"
        except Exception:
            pass
    return "", "已停用外部组件" if disabled else ""


def detect():
    return _detect(_load_state(), _manual_disabled())


def status():
    owned, disabled = _load_state(), _manual_disabled()
    path, source = _detect(owned, disabled)
    return dict(installed=bool(path), path=path, source=source, managed=bool(owned),
                unverified=_dir().exists() and not owned, manual_disabled=disabled,
                dirs=paths.optional_ffmpeg_dirs(), target_dir=str(_target().parent), url=DEFAULT_URL,
                state=owned, version=VERSION, download_size=ZIP_SIZE)


def _require_https(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("组件仅接受 HTTPS 下载地址，且不能包含账号信息")


def _fetch(url, archive, timeout, progress_cb):
    _require_https(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        _require_https(resp.geturl())
        length = resp.headers.get("Content-Length")
        if resp.status != 200 or (length is not None and int(length) != ZIP_SIZE):
            raise ValueError("下载响应或 ZIP 声明长度不符")
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > ZIP_SIZE:
                raise ValueError("ZIP 超过固定版本的长度")
            digest.update(chunk)
            archive.write(chunk)
            if progress_cb:
                progress_cb(total)
    if total != ZIP_SIZE:
        raise ValueError("下载不完整，ZIP 长度不符")
    if digest.hexdigest() != ZIP_SHA256:
        raise ValueError("ZIP 的 SHA-256 不匹配，拒绝解压")
    archive.seek(0)


def _extract(archive, out):
    """ZIP 摘要已覆盖中央目录中的长度。再比对实际写入字节、CRC 及落盘摘要。"""
    with zipfile.ZipFile(archive) as z:
        members = [m for m in z.infolist() if m.filename == MEMBER]
        if len(members) != 1:
            raise ValueError("压缩包中指定 bin/ffmpeg.exe 不唯一或不存在")
        entry = members[0]
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if (mode not in (0, stat.S_IFREG) or entry.flag_bits & 1 or entry.is_dir()
                or not MIN_EXE <= entry.file_size <= MAX_EXE):
            raise ValueError("组件类型或大小不符")
        total, digest = 0, hashlib.sha256()
        with z.open(entry) as src, out.open("xb") as dst:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                if not total and not chunk.startswith(b"MZ"):
                    raise ValueError("不是 Windows 可执行文件")
                total += len(chunk)
                if total > entry.file_size:
                    raise ValueError("组件超过声明长度")
                digest.update(chunk)
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
    st = out.stat()
    if total != entry.file_size or total != st.st_size or _hash(out) != digest.hexdigest():
        raise ValueError("解压后长度或摘要不符")
    return dict(sha256=digest.hexdigest(), size=total, file_id=st.st_ino, mtime_ns=st.st_mtime_ns)


def _private_base():
    if not _safe(_base()):
        raise OSError("托管目录不能是符号链接或目录联接")
    _base().mkdir(parents=True, exist_ok=True)


def download(progress_cb=None, timeout=60):
    if os.environ.get("RINGTONE_FFMPEG_OFFLINE", "").strip().lower() in ("1", "true", "yes", "on"):
        return {"ok": False, "error": "已设置 RINGTONE_FFMPEG_OFFLINE，禁止联网下载"}
    if not _LOCK.acquire(blocking=False):
        return {"ok": False, "error": "组件正在操作中"}
    try:
        _private_base()
        if _dir().exists() or _dir().is_symlink():
            if _load_state():
                return {"ok": True, "path": str(_target()), "already": True}
            raise ValueError("托管目录已有未核验文件，保留原件，拒绝覆盖")
        url = os.environ.get("RINGTONE_FFMPEG_URL") or DEFAULT_URL
        with tempfile.TemporaryDirectory(dir=_base(), prefix="stage-") as temp:
            staged = Path(temp) / VERSION
            (staged / "bin").mkdir(parents=True)
            with tempfile.TemporaryFile(dir=temp) as archive:
                _fetch(url, archive, timeout, progress_cb)
                receipt = _extract(archive, staged / "bin" / "ffmpeg.exe")
            receipt.update(owner=OWNER, version=VERSION, path=str(_target()), downloaded_at=int(time.time()),
                           archive_size=ZIP_SIZE, archive_sha256=ZIP_SHA256, url=DEFAULT_URL)
            access.write_record(str(staged / STATE_NAME), receipt)
            # 收据和组件一起提交。目标已存在时绝不覆盖整个目录内的用户文件。
            if _dir().exists() or _dir().is_symlink() or not _safe(_base()):
                raise FileExistsError("托管目录已变化，拒绝覆盖")
            os.rename(staged, _dir())
        return {"ok": True, "path": str(_target()), "size": receipt["size"]}
    except Exception as exc:
        return {"ok": False, "error": "下载或校验失败：" + str(exc)}
    finally:
        _LOCK.release()


def _set_manual(disabled):
    _private_base()
    prefs = _preference()
    if prefs.exists() and (not _regular(prefs) or paths.read_json(prefs).get("owner") != OWNER):
        raise ValueError("偏好文件归属不明，保留原件")
    access.write_record(str(prefs), dict(owner=OWNER, manual_disabled=disabled))
    return {"ok": True, "disabled": disabled, "removed": []}


def enable():
    try:
        with _LOCK:
            return _set_manual(False)
    except (OSError, ValueError, AttributeError) as exc:
        return {"ok": False, "error": str(exc)}


def remove():
    """仅删除本应用安装且身份、内容仍相符的文件。手动安装只解除使用。"""
    if not _LOCK.acquire(blocking=False):
        return {"ok": False, "removed": [], "error": "组件正在操作中"}
    try:
        info = _load_state()
        if not info:
            if _dir().exists() or _dir().is_symlink():
                return {"ok": False, "removed": [], "error": "收据或文件校验不符，已保留原件"}
            return _set_manual(True)
        target = _target()
        if not _regular(target) or target.stat().st_ino != info["file_id"] or _hash(target) != info["sha256"]:
            raise ValueError("文件已替换，拒绝删除")
        target.unlink()
        _state_file().unlink()
        for directory in (target.parent, _dir()):
            try:
                directory.rmdir()  # 只允许空目录；永不递归删除用户文件。
            except OSError:
                pass
        return {"ok": True, "removed": [str(target)], "disabled": False}
    except (OSError, ValueError, RuntimeError) as exc:
        return {"ok": False, "removed": [], "error": str(exc)}
    finally:
        _LOCK.release()


def main(argv=None):
    ap = argparse.ArgumentParser(description="按需下载 ffmpeg（可选组件；约 114 MiB，需联网）")
    ap.add_argument("cmd", nargs="?", default="status", choices=["status", "download", "remove", "enable"])
    ap.add_argument("--url", help="覆盖下载地址")
    args = paths.add_arguments(ap).parse_args(argv)
    if args.url:
        os.environ["RINGTONE_FFMPEG_URL"] = args.url
    if args.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd in ("remove", "enable"):
        r = remove() if args.cmd == "remove" else enable()
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    last = [0]

    def cb(n):
        if n - last[0] >= 10 * 1024 * 1024:
            last[0] = n
            sys.stdout.write("\r已下载 %.0f MB ..." % (n / 1024 / 1024))
            sys.stdout.flush()

    r = download(progress_cb=cb)
    print()
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
