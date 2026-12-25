# -*- coding: utf-8 -*-
"""第 30 项延伸：按需下载 ffmpeg（可选组件）——供 amr / wma / aiff / ape / qcp 转码试听。

背景：第 30 项起打包版不再自带 ffmpeg（imageio_ffmpeg 约 100 MB 移出主包），缺 ffmpeg 时这 6 类
（约 3%）降级为不可试听，其余 97% 照常。本模块提供「按需下载」：从 gyan.dev 的稳定 release 地址
下载 Windows essentials 版 zip（约 113 MB，内含 ffmpeg-*/bin/ffmpeg.exe），纯标准库解压出
ffmpeg.exe 放到可选组件目录（见 catalog_paths.optional_ffmpeg_dirs：优先 <数据目录>\\ffmpeg\\），
下载完成后服务无需重启即可使用（serve_catalog 会重新探测，见 refresh_ffmpeg）。

命令行：
  python tools/catalog_ffmpeg.py status      # 是否已检测到 ffmpeg / 路径 / 来源
  python tools/catalog_ffmpeg.py download    # 下载并安装到可选组件目录（约 113 MB，需联网）
  python tools/catalog_ffmpeg.py remove      # 删除可选组件目录里的 ffmpeg.exe（仅删本模块下载的）

环境变量：
  RINGTONE_FFMPEG_URL=<完整 URL>   覆盖下载地址（镜像 / 自测用）
  RINGTONE_FFMPEG_OFFLINE=1        禁止联网下载（只做本地状态检查）

安全：只下载到用户数据目录/程序目录的 ffmpeg 子目录；不执行下载的文件；校验 zip 内条目名不含
绝对路径 / ..；解压后只取 ffmpeg.exe（不落盘其它文件）。
"""
import io
import os
import shutil
import stat
import sys
import tempfile
import urllib.request
import zipfile
import json
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(HERE, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

DEFAULT_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
USER_AGENT = "RingtoneArchive-FFmpegFetch"
MAX_BYTES = 400 * 1024 * 1024  # 防止异常超大响应（正常约 113 MB）
STATE_NAME = "ffmpeg_state.json"


def _paths():
    import catalog_paths
    return catalog_paths


def _state_file():
    try:
        import catalog_paths
        return os.path.join(catalog_paths.DATA_DIR, STATE_NAME)
    except Exception:
        return os.path.join(HERE, ".workbuddy", STATE_NAME)


def _load_state():
    try:
        with open(_state_file(), encoding="utf-8") as fh:
            v = json.load(fh)
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _save_state(state):
    try:
        p = _state_file()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except Exception:
        pass


def status():
    """当前 ffmpeg 探测状态：installed / path / source / dirs（可选组件目录）。

    探测顺序与 serve_catalog.find_ffmpeg() 一致：
      RINGTONE_FFMPEG=off/0/none 显式禁用 → 环境变量指向的文件 → PATH → 可选组件目录 → imageio_ffmpeg。
    """
    import catalog_paths
    opt = catalog_paths.find_optional_ffmpeg()
    env = (os.environ.get("RINGTONE_FFMPEG") or "").strip()
    disabled = env.lower() in ("0", "off", "none")
    path, source = "", ""
    if disabled:
        path, source = "", ""   # 显式禁用：与 serve_catalog.find_ffmpeg 返回 None 一致
    elif env and os.path.isfile(env):
        path, source = env, "环境变量 RINGTONE_FFMPEG"
    else:
        found = shutil.which("ffmpeg")
        if found:
            path, source = found, "系统 PATH"
        elif opt:
            path, source = opt, "可选组件目录"
        else:
            try:
                import imageio_ffmpeg
                exe = imageio_ffmpeg.get_ffmpeg_exe()
                if exe and os.path.isfile(exe):
                    path, source = exe, "imageio_ffmpeg"
            except Exception:
                pass
    dirs = [d for d in catalog_paths.optional_ffmpeg_dirs()]
    return {
        "installed": bool(path),
        "path": path,
        "source": source,
        "dirs": dirs,
        "target_dir": dirs[0] if dirs else "",
        "url": os.environ.get("RINGTONE_FFMPEG_URL") or DEFAULT_URL,
        "state": _load_state(),
    }


def _safe_extract_ffmpeg(data):
    """从 zip 字节里取出 ffmpeg.exe 的原始字节（只看 bin/ 下、文件名 ffmpeg.exe，忽略路径穿越）。"""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                continue
            base = name.rsplit("/", 1)[-1].lower()
            if base == "ffmpeg.exe":
                return zf.read(info)
    raise ValueError("压缩包内未找到 ffmpeg.exe")


def download(progress_cb=None, timeout=60):
    """下载并安装 ffmpeg.exe 到可选组件目录。返回 {ok, path, error?}（不抛异常）。"""
    if (os.environ.get("RINGTONE_FFMPEG_OFFLINE") or "").strip().lower() in ("1", "true", "yes", "on"):
        return {"ok": False, "error": "已设置 RINGTONE_FFMPEG_OFFLINE，禁止联网下载"}
    url = os.environ.get("RINGTONE_FFMPEG_URL") or DEFAULT_URL
    st = status()
    target_dir = st["target_dir"]
    if not target_dir:
        return {"ok": False, "error": "找不到可选组件目录"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = 0
            chunks = []
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_BYTES:
                    return {"ok": False, "error": "下载内容过大（超过 400 MB），已中止"}
                if progress_cb:
                    try:
                        progress_cb(total)
                    except Exception:
                        pass
        data = b"".join(chunks)
    except Exception as exc:
        return {"ok": False, "error": "下载失败：%s" % exc}
    try:
        raw = _safe_extract_ffmpeg(data)
    except Exception as exc:
        return {"ok": False, "error": "解压失败：%s" % exc}
    if len(raw) < 100 * 1024:
        return {"ok": False, "error": "解压出的 ffmpeg.exe 过小，疑似损坏"}
    try:
        os.makedirs(target_dir, exist_ok=True)
        final = os.path.join(target_dir, "ffmpeg.exe")
        tmp = final + ".part"
        with open(tmp, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, final)
        try:
            os.chmod(final, os.stat(final).st_mode | stat.S_IEXEC)
        except Exception:
            pass
    except Exception as exc:
        return {"ok": False, "error": "写入失败：%s" % exc}
    _save_state({"downloaded_at": int(time.time()), "url": url, "size": len(raw), "path": final})
    return {"ok": True, "path": final, "size": len(raw)}


def remove():
    """删除可选组件目录里本模块下载的 ffmpeg.exe（不影响 PATH / 环境变量里的 ffmpeg）。"""
    removed = []
    for d in _paths().optional_ffmpeg_dirs():
        for cand in (os.path.join(d, "ffmpeg.exe"), os.path.join(d, "bin", "ffmpeg.exe")):
            if os.path.isfile(cand):
                try:
                    os.remove(cand)
                    removed.append(cand)
                except Exception as exc:
                    return {"ok": False, "error": "删除失败：%s" % exc, "removed": removed}
    return {"ok": True, "removed": removed}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="按需下载 ffmpeg（可选组件；约 113 MB，需联网）")
    ap.add_argument("cmd", nargs="?", default="status", choices=["status", "download", "remove"])
    ap.add_argument("--url", help="覆盖下载地址")
    args = ap.parse_args(argv)
    if args.url:
        os.environ["RINGTONE_FFMPEG_URL"] = args.url
    if args.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "remove":
        r = remove()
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
