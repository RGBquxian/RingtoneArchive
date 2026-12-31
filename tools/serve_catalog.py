# -*- coding: utf-8 -*-
"""本地目录页与按需音频试听服务（Python 标准库）。

启动：python tools/serve_catalog.py
浏览器：http://127.0.0.1:8765/index/catalog.html
原始 zip 只读；音频只在播放请求时从 zip 解压到内存，不写入磁盘。
老式手机铃声：MIDI / iMelody / MXMF（及 MMF）由内置合成器转为 WAV；
amr / wma / aiff / ape / qcp 等由可选的 ffmpeg 管道转码为 MP3（未安装时回退原始字节）。
"""
import argparse
from contextlib import closing
import hashlib
import json
import lzma
import mimetypes
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
import zlib
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

# 直接运行、模块调用与 onedir 共用路径解析。推迟加载索引，使空目录也能查看 --help。
_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import catalog_paths as _paths
import catalog_access as access
import catalog_audio as audio
import catalog_process as process
import catalog_qr, catalog_library as lib, catalog_synth

HERE = _paths.SITE_ROOT
INDEX_DIR = _paths.index_dir()
PACKAGES = {}
DEFAULT_ROOT = _paths.DEFAULT_SOURCE_ROOT
SOURCE_ROOT = DEFAULT_ROOT
ROOT_IS_CUSTOM = False
ROOT_OK = False
ROOT_ERROR = ""
_LIB_SIGNATURE = None  # library.json 的 (ino, mtime_ns, size)，用于发现托盘/命令行/手工的外部改动
AUDIO_TYPES = {
    ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav",
    ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
    ".amr": "audio/amr", ".opus": "audio/ogg; codecs=opus",
    ".oga": "audio/ogg", ".m4r": "audio/mp4", ".3gp": "audio/3gpp",
    ".aif": "audio/aiff", ".aiff": "audio/aiff", ".wma": "audio/x-ms-wma",
}
# 浏览器不能直接解码、需要服务端在内存中转换的扩展名（不带点）。
# 合成：内置 catalog_synth（不依赖第三方包）；转码：可选 ffmpeg 管道（缺失时回退原始字节）。
SYNTH_EXTS = {"mid", "midi", "imy", "mxmf", "mmf"}
FFMPEG_EXTS = {"amr", "wma", "aiff", "aif", "ape", "qcp"}


def find_ffmpeg():
    import catalog_ffmpeg
    return catalog_ffmpeg.detect()[0] or None


FFMPEG = find_ffmpeg()
FFMPEG_LOCK = threading.Lock()
FFMPEG_ACTION_LOCK = threading.Lock()
# 第 30 项延伸（按需下载 ffmpeg）：后台下载状态，供 /__ffmpeg 轮询与前端提示。
# status: idle | downloading | done | error
FFMPEG_DL = {"status": "idle", "bytes": 0, "error": "", "path": ""}


def refresh_ffmpeg():
    """第 30 项延伸：重新探测 ffmpeg（下载完成 / 移除之后调用），更新模块全局 FFMPEG。"""
    global FFMPEG
    with FFMPEG_LOCK:
        FFMPEG = find_ffmpeg()
    return FFMPEG


def _ffmpeg_download_worker():
    """后台线程：下载 ffmpeg.exe 到可选组件目录；完成后刷新 FFMPEG 全局并清空音频缓存。"""
    global FFMPEG_DL
    try:
        import catalog_ffmpeg
        def cb(n):
            FFMPEG_DL["bytes"] = int(n)
        r = catalog_ffmpeg.download(progress_cb=cb)
        if r.get("ok"):
            refresh_ffmpeg()
            AUDIO_CACHE.clear()
            FFMPEG_DL.update({"status": "done", "path": r.get("path", ""), "error": ""})
        else:
            FFMPEG_DL.update({"status": "error", "error": r.get("error", "下载失败")})
    except Exception as exc:
        FFMPEG_DL.update({"status": "error", "error": str(exc)})

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 只保护库路径与代号的快照。解压、转码和写入客户端时不占用库锁或缓存锁。
LIBRARY_LOCK = threading.Lock()
AUDIO_CACHE = audio.AudioCache()
AUDIO_ERRORS = (OSError, zipfile.BadZipFile, KeyError, RuntimeError, ValueError, EOFError,
                zlib.error, lzma.LZMAError)


def playback_data(archive, info, ext, ctype, generation, identity):
    """原生格式按需流式读取；需转换时先查已验证成员的成品，失败回退原始字节。"""
    key = ext.lstrip(".")
    if key in SYNTH_EXTS:
        mode, target, engine = "synth", "audio/wav", key
    elif key in FFMPEG_EXTS and FFMPEG:
        mode, target, engine = "transcode", "audio/mpeg", FFMPEG
    else:
        return None, ctype, "native"
    cache_key = (identity, mode, engine)
    cached = AUDIO_CACHE.get(generation, cache_key)
    if cached is not None:
        return cached, target, mode
    data = archive.read(info)
    out = catalog_synth.synth_wav(data, key) if mode == "synth" else transcode_mp3(data)
    if out:
        AUDIO_CACHE.put(generation, cache_key, out)
        return out, target, mode
    return data, ctype, "native"


def transcode_mp3(data):
    """用 ffmpeg 管道把内存中的音频转成单声道 MP3；未安装 ffmpeg 或转换失败返回 None。"""
    if not data:
        return None
    # 不能仅信任服务启动时缓存的路径。转码前重新校验收据与文件摘要。
    executable = refresh_ffmpeg()
    if not executable:
        return None
    cmd = [
        executable, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", "pipe:0",
        "-vn", "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "96k",
        "-ac", "1", "-ar", "44100", "-f", "mp3", "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or len(proc.stdout) < 128:
        return None
    return proc.stdout


STARTED_AT = time.time()
BIND_HOST = "127.0.0.1"
BIND_PORT = 8765
LAN_MODE = False
HTTPD = None
LAN_HTTPD = None
MODE_LOCK = threading.RLock()
STOPPING = False
ACCESS = access.Access()
DATA_DIR = _paths.DATA_DIR
STATE_FILE = os.path.join(DATA_DIR, "catalog_service.json")


def lan_ip():
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def clear_state_if_self():
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            state = json.load(fh)
        if state.get("instance_id") == process.identity(__file__, "service")["instance_id"]:
            os.remove(STATE_FILE)
    except (OSError, ValueError):
        pass


def write_state(lan, address="127.0.0.1"):
    """只有服务进程写状态，避免启动器覆盖随机管理令牌。"""
    state = {
        **process.identity(__file__, "service"), "token": ACCESS.admin,
        "url": "http://127.0.0.1:%d/index/catalog.html" % BIND_PORT,
        "mode": "lan" if lan else "local",
        "host": address, "port": BIND_PORT, **_paths.runtime_options(),
    }
    access.write_record(STATE_FILE, state)


def _check_root(root):
    return lib.check_root(root, here=HERE, samples=[p.get("path") for p in PACKAGES.values() if p.get("path")])


def _library_signature():
    try:
        st = os.stat(lib.LIBRARY_FILE)
        return (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _refresh_root_state(root, custom):
    """更新运行时素材库状态（SOURCE_ROOT / ROOT_IS_CUSTOM / ROOT_OK / ROOT_ERROR）。
    素材库换了（并且不是同一路径）就清空内存音频缓存，避免把旧素材库的转码结果给新目录用。"""
    global SOURCE_ROOT, ROOT_IS_CUSTOM, ROOT_OK, ROOT_ERROR
    if root != SOURCE_ROOT:
        AUDIO_CACHE.clear()
    SOURCE_ROOT = root
    ROOT_IS_CUSTOM = bool(custom)
    ROOT_OK, ROOT_ERROR = _check_root(root)
    return ROOT_OK, ROOT_ERROR


def refresh_root_check():
    """重新核对当前素材库目录是否可用（目录被删除/恢复后，状态灯与试听错误要立即反映）。"""
    global ROOT_OK, ROOT_ERROR
    ROOT_OK, ROOT_ERROR = _check_root(SOURCE_ROOT)
    return ROOT_OK, ROOT_ERROR


def apply_library_root():
    """启动时应用 library.json 中的素材库目录（没有配置则用默认目录）。"""
    global _LIB_SIGNATURE
    signature = _library_signature()
    root, custom = lib.configured_root(DEFAULT_ROOT)
    _refresh_root_state(root, custom)
    _LIB_SIGNATURE = signature
    return SOURCE_ROOT, ROOT_OK, ROOT_ERROR


def sync_library_root():
    """library.json 被外部改动（托盘菜单 / 命令行 library 子命令 / 手工编辑）时重新加载，无需重启服务。"""
    if _library_signature() != _LIB_SIGNATURE:
        apply_library_root()
    return SOURCE_ROOT


def set_library_root(path):
    """设置自定义素材库目录：校验通过才保存并立即生效；失败返回 (False, 中文错误)。"""
    given = lib.input_path(path)
    if not given:
        return False, "请输入素材库目录。"
    if not os.path.isabs(given):
        return False, "请使用完整路径（例如 %s）：%s" % (DEFAULT_ROOT, given)
    root = lib.normalize(given)
    if not os.path.exists(root):
        return False, "目录不存在：%s" % root
    if not os.path.isdir(root):
        return False, "这不是一个文件夹：%s" % root
    ok, err = _check_root(root)
    if not ok:
        return False, err
    with LIBRARY_LOCK:
        try:
            lib.save_root(root)
        except OSError as exc:
            return False, "保存素材库目录失败：%s" % exc
        apply_library_root()
    return True, ""


def reset_library_root():
    """清除自定义素材库目录，恢复默认目录（索引 meta.source_root）。"""
    with LIBRARY_LOCK:
        try:
            lib.reset_root()
        except OSError as exc:
            return False, "恢复默认素材库目录失败：%s" % exc
        apply_library_root()
    return True, ""


def library_info():
    """供 /__status 输出的素材库信息（每次重新核对目录可用性，并同步 library.json 的外部改动）。
    root_rev：素材库配置版本（目录 + library.json 的时间戳），前端把它拼进 /__audio URL 的 v 参数，
    切换素材库后 URL 变化，浏览器不会命中上一个素材库缓存过的音频响应。"""
    with LIBRARY_LOCK:
        sync_library_root()
        refresh_root_check()
        stamp = str(lib.load_config().get("updated_at") or "")
        rev = hashlib.md5((SOURCE_ROOT + "|" + stamp).encode("utf-8")).hexdigest()[:8]
        return {
            "source_root": SOURCE_ROOT,
            "default_root": DEFAULT_ROOT,
            "root_ok": ROOT_OK,
            "root_custom": ROOT_IS_CUSTOM,
            "root_error": ROOT_ERROR,
            "root_rev": rev,
        }


def zip_path(pid):
    p = PACKAGES.get(pid)
    if not p:
        return None
    return audio.archive_path(SOURCE_ROOT, p["path"])


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=INDEX_DIR, **kwargs)

    def send_head(self):
        # GET 与 HEAD 都只开放 /index/ 下的站点资源，禁止列出工作区或原始输入。
        try:
            path = urllib.parse.unquote(self.path.partition("?")[0], errors="strict")
        except UnicodeDecodeError:
            self.send_error(400, "Invalid request path")
            return None
        if ("\\" in path or "\x00" in path or "%" in path
                or any(part.startswith(".") for part in path.split("/"))):
            self.send_error(404, "File not found")
            return None
        if path in ("/", "/index", "/index/"):
            self.send_response(302)
            self.send_header("Location", "/index/catalog.html")
            self.end_headers()
            return None
        self.asset = (_paths.public_asset(self.directory, path[len("/index/"):])
                      if path.startswith("/index/") else None)
        if not self.asset:
            self.send_error(404, "File not found")
            return None
        if not self.local and path == "/index/catalog_data.js":
            # 兼容本批前生成的目录。旧版会把绝对素材路径写入 meta。
            return self.public_catalog()
        if not self.local and path == "/index/name_index.js":
            if not self.public_index_matches():
                return None
        return super().send_head()

    def public_index_matches(self):
        """局域网页面携带的 v 必须等于当前目录版本；旧页面不能取到新索引。"""
        try:
            with open(os.path.join(self.directory, "catalog_data.js"), encoding="utf-8") as fh:
                text = fh.read().strip()
            prefix = "window.CATALOG = "
            if not text.startswith(prefix) or not text.endswith(";"):
                raise ValueError
            version = json.loads(text[len(prefix):-1]).get("cache_version")
        except (OSError, ValueError, AttributeError, TypeError):
            version = None
        supplied = urllib.parse.parse_qs(self.path.partition("?")[2]).get("v", [])
        if not version or len(supplied) != 1 or supplied[0] != version:
            self.send_error(409, "Catalog updated")
            return False
        return True

    def public_catalog(self):
        import io
        prefix = "window.CATALOG = "
        try:
            with open(self.asset, "rb") as inp:
                raw = inp.read()
            original = raw.decode("utf-8").strip()
            if not (original.startswith(prefix) and original.endswith(";")):
                raise ValueError
            data = json.loads(original[len(prefix):-1])
            if not isinstance(data, dict) or not isinstance(data.get("meta"), dict):
                raise ValueError
            extra = data.get("dup_migration")
            private = "source_root" in data["meta"] or (isinstance(extra, dict) and "error" in extra)
            if private:
                # 旧目录或含私有字段的开发目录继续脱敏重写；其摘要按本响应重新计算。
                data["meta"].pop("source_root", None)
                if isinstance(extra, dict):
                    extra.pop("error", None)
                body = (prefix + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";").encode()
            else:
                # 已脱敏的受管文件沿用原始字节（含结尾换行），与离线摘要保持一致。
                body = raw
        except (OSError, ValueError, TypeError, AttributeError, UnicodeDecodeError):
            return self.send_error(404, "Catalog unavailable")
        self.send_response(200)
        self.send_header("Content-Type", "application/javascript; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def list_directory(self, path):
        self.send_error(404, "File not found")
        return None

    def translate_path(self, path):
        return self.asset

    def end_headers(self):
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def denied(self):
        self.send_json({"ok": False, "error": "访问未授权，请从本机打开目录或重新扫码。"}, 403)
        return False

    def check_access(self, *, write=False):
        if not self.path.startswith("/"):
            return self.denied()
        scope = access.same_site(self.headers, BIND_PORT, ACCESS.address, write=write)
        self.local = (self.server is HTTPD and scope == "local"
                      and self.client_address[0] in ("127.0.0.1", "::1"))
        if self.local:
            return True
        if self.server is not LAN_HTTPD or scope != "lan" or not LAN_MODE or write:
            return self.denied()
        if self.command == "GET" and self.path.startswith("/__pair?"):
            codes = urllib.parse.parse_qs(self.path.partition("?")[2]).get("code", [])
            sid = ACCESS.pair(codes[0]) if len(codes) == 1 else None
            if not sid:
                return self.denied()
            self.send_response(303)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", "ringtone_session=%s; HttpOnly; SameSite=Lax; Path=/; Max-Age=%s"
                             % (sid, access.SESSION_SECONDS))
            self.send_header("Location", "/index/catalog.html")
            self.end_headers()
            return False
        if not ACCESS.authorized(self.headers):
            return self.denied()
        return True

    def do_OPTIONS(self):
        self.denied()

    def do_HEAD(self):
        if self.check_access():
            super().do_HEAD()

    def do_GET(self):
        if not self.check_access():
            return
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/__service/token":
            if not self.local or access.header(self.headers, "X-Ringtone-Bootstrap") != "1":
                return self.denied()
            return self.send_json({"token": ACCESS.admin})
        if not self.local and parsed.path.startswith("/__") and parsed.path not in ("/__audio", "/__status"):
            return self.denied()
        if parsed.path == "/__audio":
            self.serve_audio(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/__status":
            self.serve_status()
            return
        if parsed.path == "/__update":
            self.serve_update(urllib.parse.parse_qs(parsed.query, keep_blank_values=True))
            return
        if parsed.path == "/__qr":
            self.serve_qr(urllib.parse.parse_qs(parsed.query, keep_blank_values=True))
            return
        if parsed.path == "/__icon":
            self.serve_icon()
            return
        if parsed.path == "/__ffmpeg":
            self.serve_ffmpeg(urllib.parse.parse_qs(parsed.query, keep_blank_values=True))
            return
        super().do_GET()

    def _service_body_length(self):
        """已返回拒绝响应时返回 None，只有通过授权和长度检查才允许解析正文。"""
        if not self.check_access(write=True):
            return None
        if not ACCESS.manages(self.headers):
            self.denied()
            return None
        content_type = (access.header(self.headers, "Content-Type") or "").partition(";")[0]
        if content_type.strip().lower() != "application/json":
            self.send_json({"ok": False, "error": "需要 application/json"}, 415)
            return None
        length = access.header(self.headers, "Content-Length") or ""
        if ("Transfer-Encoding" in self.headers or not length.isascii() or not length.isdecimal()
                or len(length) > 5 or not 0 < int(length) <= 4096):
            self.send_json({"ok": False, "error": "无效的请求长度"}, 400)
            return None
        return int(length)

    def _discard_rejected_body(self):
        """Windows 上带未读正文关闭连接会丢失已发出的 403/415/400。只丢弃，不解析。"""
        self.close_connection = True
        length = access.header(self.headers, "Content-Length") or ""
        if ("Transfer-Encoding" in self.headers or len(length) > 5
                or not length.isascii() or not length.isdecimal()):
            return
        # 响应已经发出。给分开发送的小正文留出收尾时间，慢速分块不能延长总期限。
        remaining = min(int(length), 8192)
        deadline = time.monotonic() + 0.25
        try:
            self.wfile.flush()
            while remaining:
                wait = deadline - time.monotonic()
                if wait <= 0:
                    break
                self.connection.settimeout(wait)
                chunk = self.rfile.read1(remaining)
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            # 已关闭或超时，无第二次响应。
            pass

    def do_POST(self):
        if self.path != "/__service":
            self.send_error(404, "not found")
            return
        length = self._service_body_length()
        if length is None:
            return self._discard_rejected_body()
        try:
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            if len(raw) != length or not isinstance(payload, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.send_json({"ok": False, "error": "无效的请求内容"}, 400)
        action = str(payload.get("action") or "").strip()
        if action in ("library_set", "library_reset", "library_pick"):
            # 第 22 项：素材库目录设置/恢复默认/服务器端浏览——同步完成，不重启监听
            self.serve_library_action(action, payload)
            return
        if action == "diag":
            # 第 23 项：导出诊断 / 反馈报告（只读采集，写 <数据目录>\catalog_diag_*.txt）——同步完成
            self.serve_diag_action()
            return
        if action in ("ffmpeg_download", "ffmpeg_remove", "ffmpeg_enable"):
            # 同一时刻仅受理一次组件操作。
            with FFMPEG_ACTION_LOCK:
                self.serve_ffmpeg_action(action)
            return
        self.serve_service_action(action)

    def serve_library_action(self, action, payload):
        if os.environ.get("RINGTONE_SOURCE_ROOT"):
            self.send_json({"ok": False, "error": "本次启动指定了素材库，请去掉 --source-root 或环境变量后重启再设置。",
                            "library": library_info()}, 400)
            return
        if action == "library_set":
            ok, err = set_library_root(payload.get("path"))
            if not ok:
                self.send_json({"ok": False, "error": err, "library": library_info()}, 400)
                return
            self.send_json({"ok": True, "action": action, "library": library_info()})
            return
        if action == "library_pick":
            # 文件夹选择器只允许在本机管理面板触发。
            initial = SOURCE_ROOT if ROOT_OK else (DEFAULT_ROOT if os.path.isdir(DEFAULT_ROOT) else "")
            path, dlg_err = lib.pick_folder(initial=initial)
            if dlg_err:
                self.send_json({"ok": False, "error": dlg_err, "library": library_info()}, 400)
                return
            if not path:
                self.send_json({"ok": True, "action": action, "cancelled": True, "library": library_info()})
                return
            ok, err = set_library_root(path)
            if not ok:
                self.send_json({"ok": False, "error": err, "picked": path, "library": library_info()}, 400)
                return
            self.send_json({"ok": True, "action": action, "picked": path, "library": library_info()})
            return
        ok, err = reset_library_root()
        if not ok:
            self.send_json({"ok": False, "error": err, "library": library_info()}, 400)
            return
        self.send_json({"ok": True, "action": action, "library": library_info()})

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def serve_diag_action(self):
        """第 23 项（一键诊断 / 反馈报告）：在运行服务的这台电脑上生成诊断报告，返回文件名与路径。
        报告写在该服务的数据目录（源码运行 = 工作区 .workbuddy/；打包运行 = %LOCALAPPDATA%\\RingtoneArchive\\）。"""
        try:
            import catalog_diag as diag
            import catalog_service as service
            path, summary = diag.export_report(snapshot=service.diag_snapshot())
            # 文件名回归相对（只给 catalog_diag_YYYYMMDD-HHMM[-n].txt），避免局域网手机端拿到整条本机路径以外的东西
            self.send_json({"ok": True, "action": "diag", "file": os.path.basename(path), "path": path,
                            "summary": summary,
                            "hint": "诊断报告已导出到电脑上的数据目录（%s）；需要反馈时请从电脑上取该文件附上。" % os.path.basename(path)})
        except Exception as exc:
            self.send_json({"ok": False, "action": "diag", "error": "导出诊断报告失败：%s" % exc}, 500)

    def serve_service_action(self, action):
        global STOPPING, STARTED_AT
        if action not in ("lan_on", "lan_off", "restart", "stop"):
            return self.send_json({"ok": False, "error": "unknown action"}, 400)
        with MODE_LOCK:
            if STOPPING:
                return self.send_json({"ok": False, "error": "服务正在停止"}, 409)
            try:
                if action in ("lan_on", "lan_off"):
                    switch_listener(action == "lan_on")
                elif action == "restart":
                    # 重载服务数据，保留监听与浏览器使用的端口，撤销旧手机会话。
                    reload_index()
                    ACCESS.reset(BIND_HOST if LAN_MODE else None)
                    STARTED_AT = time.time()
                else:
                    STOPPING = True
            except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
                return self.send_json({"ok": False, "action": action, "accepted": False,
                                       "error": "操作失败，原服务仍在运行：" + str(exc)}, 503)
        try:
            self.send_json({"ok": True, "action": action, "accepted": True,
                            "mode": "lan" if LAN_MODE else "local"})
        finally:
            if action == "stop":
                # 请求由单独线程处理，主线程负责最终关闭监听并清理本实例的状态。
                HTTPD.shutdown()

    def serve_status(self):
        data = {
            "ok": True,
            "mode": "lan" if LAN_MODE else "local",
            "host": BIND_HOST,
            "port": BIND_PORT,
            "pid": os.getpid(),
            "started_at": int(STARTED_AT),
            "uptime": int(time.time() - STARTED_AT),
            "packages": len(PACKAGES),
            "ffmpeg": bool(FFMPEG),
            "synth": True,
        }
        if not self.local:
            info = library_info()
            return self.send_json({k: data[k] for k in ("ok", "mode", "packages", "ffmpeg", "synth")} |
                                  {"root_ok": info["root_ok"], "root_rev": info["root_rev"], "read_only": True})
        data["instance_id"] = process.identity(__file__, "service")["instance_id"]
        data.update(library_info())
        # 本机入库向导导出命令时沿用自定义索引目录，打包版不能把安装目录当作写入目标。
        if not _paths.FROZEN and self.client_address[0] in ("127.0.0.1", "::1"):
            data["index_dir"] = INDEX_DIR if INDEX_DIR != os.path.join(HERE, "index") else "index"
        if LAN_MODE:
            data["lan_url"] = ACCESS.url(BIND_PORT)
        self.send_json(data)

    def serve_update(self, query):
        """第 31 项：GitHub Releases 自动更新检查（服务端带缓存；离线/失败静默返回 ok=False，不报错）。"""
        import catalog_update
        force = (query.get("force") or [""])[0].strip().lower() in ("1", "true", "yes")
        try:
            info = catalog_update.check_update(force=force)
        except Exception as exc:
            info = {"ok": False, "has_update": False, "error": str(exc)}
        self.send_json(info)

    def send_bytes(self, body, ctype, cache="no-store"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def serve_ffmpeg(self, query):
        """第 30 项延伸：ffmpeg 状态（是否安装、路径、来源、可选组件目录、后台下载进度）。"""
        try:
            import catalog_ffmpeg
            st = catalog_ffmpeg.status()
        except Exception as exc:
            st = {"installed": bool(FFMPEG), "path": FFMPEG or "", "source": "", "dirs": [], "target_dir": "", "error": str(exc)}
        st = dict(st)
        st["ok"] = True
        st["ffmpeg"] = st.get("installed", False)
        st["download"] = dict(FFMPEG_DL)
        self.send_json(st)

    def serve_ffmpeg_action(self, action):
        """组件操作限本机。手动副本只停用，下载中不允许交叉启停。"""
        global FFMPEG_DL
        if FFMPEG_DL.get("status") == "downloading":
            if action != "ffmpeg_download":
                return self.send_json({"ok": False, "error": "正在下载，请稍后重试"}, 409)
            return self.send_json({"ok": True, "action": action, "started": False, "already": True,
                                   "download": dict(FFMPEG_DL)})
        if action in ("ffmpeg_remove", "ffmpeg_enable"):
            import catalog_ffmpeg
            result = catalog_ffmpeg.remove() if action == "ffmpeg_remove" else catalog_ffmpeg.enable()
            refresh_ffmpeg()
            AUDIO_CACHE.clear()
            FFMPEG_DL.update({"status": "idle", "error": "", "bytes": 0, "path": ""})
            return self.send_json(dict(result, action=action, ffmpeg=bool(FFMPEG)), 200 if result["ok"] else 400)
        FFMPEG_DL.update({"status": "downloading", "bytes": 0, "error": "", "path": ""})
        try:
            threading.Thread(target=_ffmpeg_download_worker, daemon=True).start()
        except RuntimeError as exc:
            FFMPEG_DL.update(status="error", error=str(exc))
            return self.send_json({"ok": False, "error": str(exc)}, 503)
        self.send_json({"ok": True, "action": "ffmpeg_download", "started": True, "download": dict(FFMPEG_DL)})

    def serve_qr(self, query):
        """局域网手机访问二维码（SVG）：?text=... 缺省用当前局域网地址；?download=1 作为附件下载。"""
        if "text" in query:
            text = (query.get("text") or [""])[0]
            if not text or len(text) > 120:
                self.send_json({"ok": False, "error": "invalid text"}, 400)
                return
        else:
            if not LAN_MODE:
                self.send_json({"ok": False, "error": "lan mode is off"}, 409)
                return
            text = ACCESS.url(BIND_PORT)
        try:
            data = catalog_qr.to_svg(catalog_qr.encode(text), title=text).encode("utf-8")
        except ValueError:
            self.send_json({"ok": False, "error": "text too long"}, 400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if (query.get("download") or [""])[0] in ("1", "true", "yes"):
            self.send_header("Content-Disposition", 'attachment; filename="ringtone-lan-qr.svg"')
        self.end_headers()
        self.wfile.write(data)

    def serve_icon(self):
        """托盘图标用 PNG（index/icon-192.png 只读返回）。"""
        try:
            icon = _paths.public_asset(INDEX_DIR, "icon-192.png")
            if not icon:
                raise FileNotFoundError
            with open(icon, "rb") as fh:
                data = fh.read()
        except OSError:
            self.send_json({"ok": False, "error": "icon missing"}, 404)
            return
        self.send_bytes(data, "image/png", "public, max-age=3600")

    def serve_audio(self, query):
        pid = (query.get("p") or [""])[0]
        directory = (query.get("d") or [""])[0]
        name = (query.get("n") or [""])[0]
        if not pid or not name:
            self.send_error(400, "missing or invalid package/file")
            return
        if pid not in PACKAGES:
            self.send_error(404, "package not found")
            return
        rel = audio.member_path(directory, name)
        if not rel:
            self.send_error(404, "unknown audio file")
            return
        expected_size = audio.registered_size(INDEX_DIR, pid, rel)
        if expected_size is None:
            self.send_error(404, "unregistered audio file")
            return
        ext = os.path.splitext(name.lower())[1]
        ctype = AUDIO_TYPES.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        with LIBRARY_LOCK:
            root = sync_library_root()
            zpath = zip_path(pid)
            generation = AUDIO_CACHE.generation
        root_ok, root_error = _check_root(root)
        if not root_ok:
            # 第 22 项：素材库目录不可用（未设置/目录不存在/没有索引中的 zip）→ 409，
            # 响应体里带中文原因，页面据此提示「设置素材库目录」，不和「单个文件缺失」混为一谈。
            msg = (root_error or "素材库目录不可用") if self.local else "素材库目录不可用，请在电脑上检查"
            result = {"ok": False, "error": msg, "root_ok": False, "root_error": msg}
            if self.local:
                result["source_root"] = root
            return self.send_json(result, 409)
        if not zpath:
            return self.send_error(404, "archive unavailable")
        try:
            with zipfile.ZipFile(zpath) as zf:
                info = audio.find_entry(zf, rel, expected_size)
                if info is None:
                    return self.send_error(404, "registered audio not found")
                identity = audio.member_key(zf, info, pid, zpath)
                data, ctype, mode = playback_data(zf, info, ext, ctype, generation, identity)
                # 转换格式的长度以实际输出为准；原生格式在解压前就能拒绝越界请求。
                size = info.file_size if data is None else len(data)
                span = audio.byte_span(self.headers.get("Range"), size)
                if span is None:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Cache-Control", "private, no-store")
                    self.end_headers()
                    return
                start, stop, _ = span
                if data is None:
                    chunks = audio.native_chunks(zf, info, start, stop, AUDIO_CACHE, generation, identity)
                else:
                    chunks = audio.memory_chunks(data, start, stop)
                with closing(chunks):
                    self._send_audio(chunks, size, span, ctype, mode)
        except ConnectionError:
            self.close_connection = True
        except FileNotFoundError:
            self.send_error(404, "archive not found in library")
        except AUDIO_ERRORS:
            self.send_error(404, "archive unavailable")

    def _send_audio(self, chunks, size, span, ctype, mode):
        # 先尝试读首块；损坏的本地文件头、首块错误等仍可在发响应头前返回 404。
        first = next(chunks, b"")
        start, stop, partial = span
        self.send_response(206 if partial else 200)
        if partial:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, stop - 1, size))
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(stop - start))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Audio-Mode", mode)
        try:
            self.end_headers()
            self.wfile.write(first)
            for chunk in chunks:
                self.wfile.write(chunk)
        except ConnectionError:
            # 浏览器拖动时会取消旧请求。退出迭代，让外层立即释放 ZIP 句柄。
            self.close_connection = True
        except AUDIO_ERRORS as exc:
            # 已发出头部，不能拼入第二条 HTTP 响应。长度不足使客户端能识别截断。
            self.close_connection = True
            self.log_error("audio stream interrupted: %s", type(exc).__name__)

    def log_message(self, fmt, *args):
        if getattr(self, "path", "").startswith("/__audio"):
            super().log_message(fmt, *args)


class CatalogServer(ThreadingHTTPServer):
    # Windows 上 SO_REUSEADDR 可接管已有监听，冲突必须报告失败。
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # HTTPServer 默认对绑定地址反查 DNS，离线时会阻塞局域网切换。
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def bind_local(port):
    """只在首次启动时尝试后续端口。构造函数已完成 bind 和 listen。"""
    if not 0 <= port <= 65535:
        raise ValueError("端口不合法")
    for candidate in range(port, min(port + 40, 65536)):
        try:
            return CatalogServer(("127.0.0.1", candidate), Handler)
        except OSError:
            if candidate + 1 == min(port + 40, 65536):
                raise


def switch_listener(enabled, address=None):
    """本机管理监听始终保留。单独在当前局域网网卡的同一端口增减只读监听。"""
    global BIND_HOST, LAN_MODE, LAN_HTTPD
    with MODE_LOCK:
        if enabled == LAN_MODE:
            return
        previous = LAN_HTTPD
        new = None
        host = "127.0.0.1"
        if enabled:
            host = address or lan_ip()
            if not host or host in ("127.0.0.1", "localhost", "0.0.0.0", "::1"):
                raise OSError("没有可用的局域网地址")
            new = CatalogServer((host, BIND_PORT), Handler)
            try:
                threading.Thread(target=new.serve_forever, args=(0.1,), daemon=True).start()
            except Exception:
                new.server_close()
                raise
        try:
            write_state(enabled, host)
        except Exception:
            if new is not None:
                new.shutdown()
                new.server_close()
            raise
        ACCESS.reset(host if enabled else None)
        BIND_HOST, LAN_MODE, LAN_HTTPD = host, enabled, new
        if previous is not None:
            previous.shutdown()
            previous.server_close()


def reload_index():
    global PACKAGES, DEFAULT_ROOT
    index = _paths.load_index(INDEX_DIR, runtime=True)
    packages = {p["id"]: p for p in index["packages"]}
    default = _paths.default_source(meta=index.get("meta", {}))
    with LIBRARY_LOCK:
        PACKAGES, DEFAULT_ROOT = packages, default
        apply_library_root()
        AUDIO_CACHE.clear()


def main(argv=None):
    """保留本机监听直至退出，局域网模式只增减受保护的第二个监听。"""
    global BIND_HOST, BIND_PORT, LAN_MODE, HTTPD, LAN_HTTPD, STOPPING, INDEX_DIR, ACCESS
    parser = argparse.ArgumentParser(description="本地目录页与按需音频试听服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址；默认仅本机，传 0.0.0.0 开启局域网访问")
    parser.add_argument("--port", type=int, default=8765)
    ns = _paths.add_arguments(parser).parse_args(argv)
    _paths.apply_environment(ns)
    INDEX_DIR = ns.index_dir
    try:
        reload_index()
        HTTPD = bind_local(ns.port)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error("无法启动目录服务：%s" % exc)
    BIND_HOST, BIND_PORT = HTTPD.server_address[:2]
    LAN_MODE, STOPPING = False, False
    ACCESS = access.Access()
    if ns.port != BIND_PORT:
        print("实际监听端口为 %d" % BIND_PORT)
    try:
        if ns.host not in ("127.0.0.1", "localhost", "::1"):
            try:
                switch_listener(True, None if ns.host == "0.0.0.0" else ns.host)
            except (OSError, RuntimeError, ValueError) as exc:
                print("局域网监听失败，继续仅本机模式：%s" % exc)
        if not LAN_MODE:
            write_state(False)
        print_startup()
        HTTPD.serve_forever(poll_interval=0.1)
    finally:
        with MODE_LOCK:
            if LAN_HTTPD:
                LAN_HTTPD.shutdown()
                LAN_HTTPD.server_close()
                LAN_HTTPD = None
            HTTPD.server_close()
            clear_state_if_self()


def print_startup():
    print("目录页：http://127.0.0.1:%d/index/catalog.html" % BIND_PORT)
    if LAN_MODE:
        print("局域网模式已开启：手机请使用本机面板提供的一次性二维码；用完请关闭。")
    else:
        print("仅本机模式：只有这台电脑能访问。")
    print("音频：按需从原始 zip 读取到内存，原始目录只读")
    if ROOT_OK:
        print("素材库：%s%s" % (SOURCE_ROOT, "（自定义）" if ROOT_IS_CUSTOM else "（默认）"))
    else:
        print("素材库不可用：%s（可在页面服务面板或命令行 library 里设置）" % ROOT_ERROR)


if __name__ == "__main__":
    main()
