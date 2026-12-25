# -*- coding: utf-8 -*-
"""本地目录页与按需音频试听服务（Python 标准库）。

启动：python tools/serve_catalog.py
浏览器：http://127.0.0.1:8765/index/catalog.html
原始 zip 只读；音频只在播放请求时从 zip 解压到内存，不写入磁盘。
老式手机铃声：MIDI / iMelody / MXMF（及 MMF）由内置合成器转为 WAV；
amr / wma / aiff / ape / qcp 等由可选的 ffmpeg 管道转码为 MP3（未安装时回退原始字节）。
"""
import argparse
import collections
import hashlib
import json
import mimetypes
import os
import posixpath
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

# 第 16/28 项（EXE 打包）：打包运行（sys.frozen）时，站点根目录是 sys._MEIPASS（onedir 的 _internal）；
# 源码运行时仍是项目根目录，行为不变。EXE 里 index/ 与 index/embed_index.json 都打进 _MEIPASS，
# 服务是短生命周期进程，不依赖外部工作区；状态文件写 %LOCALAPPDATA%\RingtoneArchive\（见 catalog_paths）。
FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
else:
    HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if FROZEN:
    # tools 目录已打包为顶层模块（打包脚本 --paths tools），直接按模块导入
    import catalog_qr, catalog_library as lib, catalog_synth
else:
    from tools import catalog_qr, catalog_synth
    _TOOLS_DIR = os.path.join(HERE, "tools")
    if _TOOLS_DIR not in sys.path:
        sys.path.append(_TOOLS_DIR)
    import catalog_library as lib

ICON_PATH = os.path.join(HERE, "index", "icon-192.png")
OLD_INDEX = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\index\index.json"
OLD_DIR = os.path.dirname(OLD_INDEX)
# 第 16 项：打包时把旧工作区的 index.json（约 1.7 MB，只读）压进 index/embed_index.json，EXE 脱离旧工作区也能试听。
EMBED_INDEX = os.path.join(HERE, "index", "embed_index.json")
if os.path.isfile(OLD_INDEX):
    with open(OLD_INDEX, encoding="utf-8") as f:
        INDEX = json.load(f)
else:
    with open(EMBED_INDEX, encoding="utf-8") as f:
        INDEX = json.load(f)
PACKAGES = {p["id"]: p for p in INDEX["packages"]}
# 第 22 项（素材库路径可配置）：素材库根目录不再硬编码。默认根来自索引 meta.source_root
# （通常 D:\铃声音效合集），用户可在页面服务面板 / 托盘菜单 / 命令行设置自定义目录，
# 持久化在 <数据目录>\library.json（catalog_library 读写，数据目录见 catalog_paths）。SOURCE_ROOT 是运行时生效值，
# apply_library_root() 在启动、设置、恢复默认时更新它并清空音频缓存。
DEFAULT_ROOT = INDEX.get("meta", {}).get("source_root") or lib.DEFAULT_ROOT
SOURCE_ROOT = DEFAULT_ROOT
ROOT_IS_CUSTOM = False
ROOT_OK = False
ROOT_ERROR = ""
_LIB_SIGNATURE = None  # library.json 的 (mtime_ns, size)，用于发现托盘/命令行/手工的外部改动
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
    """探测可用的 ffmpeg：环境变量 RINGTONE_FFMPEG → PATH → 可选组件目录 → 已安装的 imageio_ffmpeg（可选）。

    第 30 项起打包版不再自带 ffmpeg（imageio_ffmpeg 约 100 MB 移出主包），用户把 ffmpeg.exe 放到
    可选组件目录（<程序目录>\\ffmpeg\\ 或 <数据目录>\\ffmpeg\\，见 catalog_paths.optional_ffmpeg_dirs）
    即可恢复 amr / wma / aiff / ape / qcp 转码；都没有时这 6 类降级，其余 97% 照常试听。"""
    env = os.environ.get("RINGTONE_FFMPEG") or ""
    if env.strip().lower() in ("0", "off", "none"):
        return None  # 显式禁用：用于排查或不希望启用转码时（如 RINGTONE_FFMPEG=off）
    if env and os.path.isfile(env):
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import catalog_paths as _cp
        opt = _cp.find_optional_ffmpeg()
        if opt:
            return opt
    except Exception:
        pass
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return None


FFMPEG = find_ffmpeg()
FFMPEG_LOCK = threading.Lock()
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
            with AUDIO_CACHE_LOCK:
                AUDIO_CACHE.clear()
            FFMPEG_DL.update({"status": "done", "path": r.get("path", ""), "error": ""})
        else:
            FFMPEG_DL.update({"status": "error", "error": r.get("error", "下载失败")})
    except Exception as exc:
        FFMPEG_DL.update({"status": "error", "error": str(exc)})

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 转码/合成结果的内存 LRU 缓存（不落盘）：重复播放与 Range 分段请求直接命中。
AUDIO_CACHE = collections.OrderedDict()
AUDIO_CACHE_LOCK = threading.Lock()
AUDIO_CACHE_MAX = 64


def cache_get(pid, entry):
    with AUDIO_CACHE_LOCK:
        hit = AUDIO_CACHE.get((pid, entry))
        if hit is not None:
            AUDIO_CACHE.move_to_end((pid, entry))
        return hit


def cache_put(pid, entry, value):
    with AUDIO_CACHE_LOCK:
        AUDIO_CACHE[(pid, entry)] = value
        AUDIO_CACHE.move_to_end((pid, entry))
        while len(AUDIO_CACHE) > AUDIO_CACHE_MAX:
            AUDIO_CACHE.popitem(last=False)


def transcode_mp3(data):
    """用 ffmpeg 管道把内存中的音频转成单声道 MP3；未安装 ffmpeg 或转换失败返回 None。"""
    if not FFMPEG or not data:
        return None
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", "pipe:0",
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
PENDING_ACTION = None
if FROZEN:
    # 打包版（第 28 项起 onedir）：状态文件写 %LOCALAPPDATA%\RingtoneArchive\（见 catalog_paths），
    # 不写进程序目录 / _internal（可能只读，且升级/删除目录时会被清掉）
    import catalog_paths as _paths
else:
    _TOOLS = os.path.join(HERE, "tools")
    if _TOOLS not in sys.path:
        sys.path.append(_TOOLS)
    import catalog_paths as _paths
DATA_ROOT = _paths.DATA_ROOT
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
        if state.get("pid") == os.getpid():
            os.remove(STATE_FILE)
    except (OSError, ValueError):
        pass


def write_state(lan):
    """把当前进程的服务信息写回状态文件（切换模式/重启后 PID 不变）。"""
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        state = {
            "pid": os.getpid(),
            "url": "http://127.0.0.1:%d/index/catalog.html" % BIND_PORT,
            "mode": "lan" if lan else "local",
            "host": "0.0.0.0" if lan else "127.0.0.1",
            "port": BIND_PORT,
        }
        if lan:
            state["lan_url"] = "http://%s:%d/index/catalog.html" % (lan_ip(), BIND_PORT)
        with open(STATE_FILE, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _check_root(root):
    return lib.check_root(root, here=HERE, samples=[p.get("path") for p in PACKAGES.values() if p.get("path")])


def _library_signature():
    try:
        st = os.stat(lib.LIBRARY_FILE)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _refresh_root_state(root, custom):
    """更新运行时素材库状态（SOURCE_ROOT / ROOT_IS_CUSTOM / ROOT_OK / ROOT_ERROR）。
    素材库换了（并且不是同一路径）就清空内存音频缓存，避免把旧素材库的转码结果给新目录用。"""
    global SOURCE_ROOT, ROOT_IS_CUSTOM, ROOT_OK, ROOT_ERROR
    if root != SOURCE_ROOT:
        with AUDIO_CACHE_LOCK:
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
    root, custom = lib.configured_root(DEFAULT_ROOT)
    _refresh_root_state(root, custom)
    _LIB_SIGNATURE = _library_signature()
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
    try:
        lib.save_root(root)
    except OSError as exc:
        return False, "保存素材库目录失败：%s" % exc
    apply_library_root()
    return True, ""


def reset_library_root():
    """清除自定义素材库目录，恢复默认目录（索引 meta.source_root）。"""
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
    return os.path.join(SOURCE_ROOT, p["path"])


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=HERE, **kwargs)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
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

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/__service":
            self.send_error(404, "not found")
            return
        length = 0
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        raw = self.rfile.read(min(length, 4096)) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            payload = {}
        action = str(payload.get("action") or "").strip()
        if action in ("library_set", "library_reset", "library_pick"):
            # 第 22 项：素材库目录设置/恢复默认/服务器端浏览——同步完成，不重启监听
            self.serve_library_action(action, payload)
            return
        if action == "diag":
            # 第 23 项：导出诊断 / 反馈报告（只读采集，写 <数据目录>\catalog_diag_*.txt）——同步完成
            self.serve_diag_action()
            return
        if action in ("ffmpeg_download", "ffmpeg_remove"):
            # 第 30 项延伸：按需下载 ffmpeg（后台线程）/ 移除可选组件目录里的 ffmpeg.exe
            self.serve_ffmpeg_action(action)
            return
        self.serve_service_action(action)

    def serve_library_action(self, action, payload):
        if action == "library_set":
            ok, err = set_library_root(payload.get("path"))
            if not ok:
                self.send_json({"ok": False, "error": err, "library": library_info()}, 400)
                return
            self.send_json({"ok": True, "action": action, "library": library_info()})
            return
        if action == "library_pick":
            # 在运行服务的这台电脑上弹出文件夹选择窗口（页面点「浏览…」时用；局域网手机点也会弹在电脑上）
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
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def serve_diag_action(self):
        """第 23 项（一键诊断 / 反馈报告）：在运行服务的这台电脑上生成诊断报告，返回文件名与路径。
        报告写在该服务的数据目录（源码运行 = 工作区 .workbuddy/；打包运行 = %LOCALAPPDATA%\\RingtoneArchive\\）。"""
        try:
            import catalog_diag as diag
            path, summary = diag.export_report()
            # 文件名回归相对（只给 catalog_diag_YYYYMMDD-HHMM[-n].txt），避免局域网手机端拿到整条本机路径以外的东西
            self.send_json({"ok": True, "action": "diag", "file": os.path.basename(path), "path": path,
                            "summary": summary,
                            "hint": "诊断报告已导出到电脑上的数据目录（%s）；需要反馈时请从电脑上取该文件附上。" % os.path.basename(path)})
        except Exception as exc:
            self.send_json({"ok": False, "action": "diag", "error": "导出诊断报告失败：%s" % exc}, 500)

    def serve_service_action(self, action):
        global PENDING_ACTION
        if action not in ("lan_on", "lan_off", "restart", "stop"):
            self.send_json({"ok": False, "error": "unknown action"}, 400)
            return
        self.send_json({"ok": True, "action": action, "accepted": True})
        PENDING_ACTION = action
        # 由 serve_forever() 所在的线程统一处理：关闭旧监听、切换模式后重新绑定，
        # 全程在同一进程内完成，避免依赖子进程拉起导致服务丢失。
        threading.Thread(target=lambda: HTTPD.shutdown(), daemon=True).start()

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
        data.update(library_info())
        if LAN_MODE:
            data["lan_url"] = "http://%s:%d/index/catalog.html" % (lan_ip(), BIND_PORT)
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
        st["ffmpeg"] = bool(FFMPEG)
        st["download"] = dict(FFMPEG_DL)
        self.send_json(st)

    def serve_ffmpeg_action(self, action):
        """第 30 项延伸：ffmpeg_download 启动后台下载（立即返回，前端轮询 /__ffmpeg）；ffmpeg_remove 删除。"""
        global FFMPEG_DL
        if action == "ffmpeg_remove":
            try:
                import catalog_ffmpeg
                r = catalog_ffmpeg.remove()
            except Exception as exc:
                r = {"ok": False, "error": str(exc)}
            refresh_ffmpeg()
            with AUDIO_CACHE_LOCK:
                AUDIO_CACHE.clear()
            FFMPEG_DL.update({"status": "idle", "error": "", "bytes": 0, "path": ""})
            out = {"ok": bool(r.get("ok")), "action": "ffmpeg_remove", "removed": r.get("removed", []), "ffmpeg": bool(FFMPEG)}
            if not r.get("ok"):
                out["error"] = r.get("error", "删除失败")
            self.send_json(out, 200 if out["ok"] else 400)
            return
        # 已有下载在跑：直接告知进行中，不重复起线程
        if FFMPEG_DL.get("status") == "downloading":
            self.send_json({"ok": True, "action": "ffmpeg_download", "started": False, "already": True, "download": dict(FFMPEG_DL)})
            return
        FFMPEG_DL.update({"status": "downloading", "bytes": 0, "error": "", "path": ""})
        threading.Thread(target=_ffmpeg_download_worker, daemon=True).start()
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
            text = "http://%s:%d/index/catalog.html" % (lan_ip(), BIND_PORT)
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
            with open(ICON_PATH, "rb") as fh:
                data = fh.read()
        except OSError:
            self.send_json({"ok": False, "error": "icon missing"}, 404)
            return
        self.send_bytes(data, "image/png", "public, max-age=3600")

    def serve_audio(self, query):
        pid = (query.get("p") or [""])[0]
        directory = (query.get("d") or [""])[0]
        name = (query.get("n") or [""])[0]
        if pid not in PACKAGES or not name:
            self.send_error(400, "missing or invalid package/file")
            return
        # files.jsonl uses the display marker `(root)` for files at the zip root;
        # it is not a real directory and must not participate in zip path joining.
        if directory.strip().lower() in ("(root)", "root", "."):
            directory = ""
        rel = "/".join(x for x in (directory, name) if x).replace("\\", "/")
        rel = posixpath.normpath(rel).lstrip("/")
        if rel.startswith("../") or rel == "..":
            self.send_error(400, "invalid path")
            return
        ext = os.path.splitext(name.lower())[1]
        ctype = AUDIO_TYPES.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        # 先同步外部改动（托盘/命令行可能刚改了 library.json），再核对目录可用性
        sync_library_root()
        refresh_root_check()
        zpath = zip_path(pid)
        if not ROOT_OK:
            # 第 22 项：素材库目录不可用（未设置/目录不存在/没有索引中的 zip）→ 409，
            # 响应体里带中文原因，页面据此提示「设置素材库目录」，不和「单个文件缺失」混为一谈。
            msg = ROOT_ERROR or "素材库目录不可用"
            self.send_json({"ok": False, "error": msg, "root_ok": False,
                            "source_root": SOURCE_ROOT, "root_error": msg}, 409)
            return
        try:
            with zipfile.ZipFile(zpath) as zf:
                # zip entries may use a leading directory; match exact normalized path.
                candidates = {posixpath.normpath(x).lstrip("/"): x for x in zf.namelist()}
                entry = candidates.get(rel)
                if entry is None:
                    # Metadata paths can omit a package root; allow unique suffix match.
                    hits = [x for k, x in candidates.items() if k.endswith("/" + rel) or k == rel]
                    if len(hits) != 1:
                        self.send_error(404, "audio file not found in archive")
                        return
                    entry = hits[0]
                info = zf.getinfo(entry)
                if info.is_dir():
                    self.send_error(404, "not an audio file")
                    return
                data = zf.read(entry)
        except FileNotFoundError:
            self.send_error(404, "archive not found in library")
            return
        except (OSError, zipfile.BadZipFile, KeyError) as e:
            self.send_error(404, "archive unavailable")
            return
        # 非原生格式：内置合成器生成 WAV，或 ffmpeg 管道转 MP3（均在内存中完成，不写磁盘）。
        # 缺少 ffmpeg 或文件损坏时保持原样返回，由前端提示不可试听。
        mode = "native"
        key = ext.lstrip(".")
        if key in SYNTH_EXTS or (key in FFMPEG_EXTS and FFMPEG):
            cached = cache_get(pid, entry)
            if cached:
                data, ctype, mode = cached
            elif key in SYNTH_EXTS:
                out = catalog_synth.synth_wav(data, key)
                if out:
                    data, ctype, mode = out, "audio/wav", "synth"
                    cache_put(pid, entry, (data, ctype, mode))
            else:
                out = transcode_mp3(data)
                if out:
                    data, ctype, mode = out, "audio/mpeg", "transcode"
                    cache_put(pid, entry, (data, ctype, mode))
        # 音频播放器可能发起 Range 请求；同时允许目录页预览域跨源读取。
        range_header = self.headers.get("Range", "")
        start, end = 0, len(data) - 1
        if range_header.startswith("bytes="):
            try:
                spec = range_header[6:].split(",", 1)[0].strip()
                left, right = spec.split("-", 1)
                if left:
                    start = int(left)
                    if right:
                        end = int(right)
                else:
                    count = int(right)
                    start = max(0, len(data) - count)
                end = min(end, len(data) - 1)
                if start < 0 or start > end or start >= len(data):
                    self.send_error(416, "invalid range")
                    return
                self.send_response(206)
                body = data[start:end + 1]
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, len(data)))
            except (ValueError, IndexError):
                self.send_response(200)
                body = data
        else:
            self.send_response(200)
            body = data
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Audio-Mode", mode)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if self.path.startswith("/__audio"):
            super().log_message(fmt, *args)


def main(argv=None):
    """服务主循环；第 16 项（EXE 打包）由入口脚本以 --serve <host> <port> 调用，源码直接运行时走 __main__。"""
    global BIND_HOST, BIND_PORT, LAN_MODE, HTTPD, PENDING_ACTION, STARTED_AT
    parser = argparse.ArgumentParser(description="本地目录页与按需音频试听服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址；默认仅本机，传 0.0.0.0 开启局域网访问")
    parser.add_argument("--port", type=int, default=8765)
    ns = parser.parse_args(argv)
    BIND_HOST = ns.host
    BIND_PORT = ns.port
    LAN_MODE = BIND_HOST not in ("127.0.0.1", "localhost", "::1")
    apply_library_root()
    print("目录页：http://127.0.0.1:%d/index/catalog.html" % BIND_PORT)
    if LAN_MODE:
        print("局域网模式已开启：同一 Wi-Fi 下的设备可通过电脑局域网 IP 访问；用完请关闭。")
    else:
        print("仅本机模式：只有这台电脑能访问。")
    print("音频：按需从原始 zip 读取到内存，原始目录只读")
    if ROOT_OK:
        print("素材库：%s%s" % (SOURCE_ROOT, "（自定义）" if ROOT_IS_CUSTOM else "（默认）"))
    else:
        print("素材库不可用：%s（可在页面服务面板或命令行 library 里设置）" % ROOT_ERROR)
    first = True
    while True:
        if first:
            first = False
            write_state(LAN_MODE)
        try:
            HTTPD = ThreadingHTTPServer((BIND_HOST, BIND_PORT), Handler)
        except OSError:
            # 第 28 项：首次绑定失败（端口被其他程序占用）时自动向后找空闲端口，并更新状态文件；
            # 模式切换（lan on/off）时沿用已选定的端口，不再换。
            if not first:
                raise
            chosen = None
            for cand in range(BIND_PORT + 1, min(BIND_PORT + 40, 65536)):
                try:
                    HTTPD = ThreadingHTTPServer((BIND_HOST, cand), Handler)
                    chosen = cand
                    break
                except OSError:
                    continue
            if chosen is None:
                raise
            print("端口 %d 已被占用，自动改用端口 %d" % (BIND_PORT, chosen))
            BIND_PORT = chosen
            write_state(LAN_MODE)
        try:
            HTTPD.serve_forever()
        finally:
            HTTPD.server_close()
        action = PENDING_ACTION
        PENDING_ACTION = None
        if action == "stop" or action is None:
            clear_state_if_self()
            break
        if action == "lan_on":
            target_lan = True
        elif action == "lan_off":
            target_lan = False
        else:
            target_lan = LAN_MODE
        BIND_HOST = "0.0.0.0" if target_lan else "127.0.0.1"
        LAN_MODE = target_lan
        STARTED_AT = time.time()
        write_state(LAN_MODE)
        print("已切换模式：%s" % ("局域网模式" if LAN_MODE else "仅本机模式"))


if __name__ == "__main__":
    main()
