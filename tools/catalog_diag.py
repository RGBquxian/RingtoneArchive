# -*- coding: utf-8 -*-
"""第 23 项（一键诊断 / 反馈报告）：只读采集本机运行环境，生成一份纯文本诊断报告。

用法（两个入口，共用本模块）：
  命令行：python tools/catalog_service.py diag [--open]
          RingtoneArchive.exe diag [--open]
  托盘：  右键菜单「导出诊断报告…」（导出后自动用系统默认程序打开）
  页面：  顶部状态灯 → 服务面板 →「导出诊断报告」（POST /__service {"action":"diag"}）
产物：<数据目录>\\catalog_diag_YYYYMMDD-HHMM.txt（UTF-8 文本，CRLF；同分钟重名自动加 -2、-3…）
      数据目录：打包版（第 28 项起）是 %LOCALAPPDATA%\\RingtoneArchive\\，源码运行是工作区 .workbuddy\\。

采集内容（全部只读，不联网、不上传、不修改任何文件）：
  关键状态 / 运行环境 / 服务状态（含 /__status 全文）/ 素材库目录 / 试听能力（内置合成器与 ffmpeg）/
  索引摘要 / 浏览器与 WebView2 版本 / 最近 50 行服务日志 / 最近 EXE 错误日志 / 相关环境变量。
唯一的外部访问是本机 http://127.0.0.1:<端口>/__status（读服务状态，2 秒超时）。
"""
import ctypes
import datetime
import json
import os
import shutil
import sys
import time
import urllib.request

FROZEN = bool(getattr(sys, "frozen", False))
_TOOLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.append(_TOOLS_DIR)
import catalog_paths as _paths  # noqa: E402
HERE = _paths.SITE_ROOT
DATA_ROOT = _paths.DATA_ROOT
DATA_DIR = _paths.DATA_DIR
import catalog_library as lib  # noqa: E402

LOG_TAIL_LINES = 50
ERR_TAIL_LINES = 20
STATUS_TIMEOUT = 2.0
_ENV_PREFIX = "RINGTONE_"


def app_version():
    """程序版本：源码运行读 exe_entry.VERSION；打包 exe 里入口脚本是 __main__，从那里读。"""
    try:
        import exe_entry
        v = getattr(exe_entry, "VERSION", "")
        if v:
            return str(v)
    except Exception:
        pass
    try:
        import __main__
        v = getattr(__main__, "VERSION", "")
        if v:
            return str(v)
    except Exception:
        pass
    return ""


def _fmt_bytes(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "未知"
    if n < 1024:
        return "%d 字节" % int(n)
    if n < 1024 * 1024:
        return "%.1f KB" % (n / 1024.0)
    if n < 1024 * 1024 * 1024:
        return "%.1f MB" % (n / 1048576.0)
    return "%.2f GB" % (n / 1073741824.0)


def _tail_lines(path, n):
    """读文本文件最后 n 行：只读末尾 64 KB；逐行先按 UTF-8、再按 GB18030 解码（服务日志可能两种编码混写）。
    返回 (lines, error)；error 非空表示文件读不了。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - 65536))
            raw = fh.read()
    except OSError as exc:
        return [], str(exc)
    parts = raw.split(b"\n")
    if size > 65536 and parts:
        parts = parts[1:]  # 第一段可能是被截断的半行，丢掉
    lines = []
    for b in parts[-n:]:
        b = b.rstrip(b"\r")
        if not b.strip():
            continue
        for enc in ("utf-8", "gb18030"):
            try:
                lines.append(b.decode(enc))
                break
            except Exception:
                continue
        else:
            lines.append(b.decode("utf-8", "replace"))
    return lines, ""


def _file_version(path):
    """读 Windows exe 的 FileVersion（VS_FIXEDFILEINFO）；失败返回 ""。"""
    if os.name != "nt" or not path or not os.path.isfile(path):
        return ""
    try:
        from ctypes import wintypes
        ver = ctypes.WinDLL("version")
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        dummy = wintypes.DWORD()
        size = ver.GetFileVersionInfoSizeW(path, ctypes.byref(dummy))
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return ""
        ptr = ctypes.c_void_p()
        ln = wintypes.UINT()
        ver.VerQueryValueW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                       ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(ln)):
            return ""

        class _FFI(ctypes.Structure):
            _fields_ = [("dwSignature", wintypes.DWORD), ("dwStrucVersion", wintypes.DWORD),
                        ("dwFileVersionMS", wintypes.DWORD), ("dwFileVersionLS", wintypes.DWORD)] + \
                       [("dwReserved%d" % i, wintypes.DWORD) for i in range(9)]

        ffi = ctypes.cast(ptr, ctypes.POINTER(_FFI)).contents
        ms, ls = ffi.dwFileVersionMS, ffi.dwFileVersionLS
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:
        return ""


def _reg_value(hive_name, path, name):
    if os.name != "nt":
        return ""
    try:
        import winreg
        hive = getattr(winreg, hive_name)
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, name)
            return str(val)
    except Exception:
        return ""


def _browser_lines():
    """浏览器（Chrome / Edge）与 WebView2 运行时版本、默认浏览器关联（只读注册表与文件版本）。"""
    if os.name != "nt":
        return ["（非 Windows 系统，跳过浏览器版本探测）"]
    lines = []
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    chrome_paths = [os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe")]
    if local:
        chrome_paths.append(os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"))
    edge_paths = [os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                  os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe")]
    for label, paths, reg_keys in (
        ("Chrome", chrome_paths, [
            ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Google\Update\Clients\{8A69D345-D564-463c-AFF1-A69D9E530F96}"),
            ("HKEY_CURRENT_USER", r"Software\Google\Update\Clients\{8A69D345-D564-463c-AFF1-A69D9E530F96}"),
        ]),
        ("Edge", edge_paths, [
            ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{56EB18F8-B008-4CBD-B6D2-8C97FE7E9062}"),
            ("HKEY_CURRENT_USER", r"Software\Microsoft\EdgeUpdate\Clients\{56EB18F8-B008-4CBD-B6D2-8C97FE7E9062}"),
        ]),
    ):
        found = ""
        for p in paths:
            if os.path.isfile(p):
                found = "%s（%s）" % (_file_version(p) or "版本未知", p)
                break
        if not found:
            for hive, rpath in reg_keys:
                v = _reg_value(hive, rpath, "pv")
                if v:
                    found = "%s（注册表记录，未找到可执行文件）" % v
                    break
        lines.append("%s：%s" % (label, found or "未安装 / 未找到"))
    wv2 = ""
    for hive, rpath in (
        ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
        ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
        ("HKEY_CURRENT_USER", r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
    ):
        v = _reg_value(hive, rpath, "pv")
        if v:
            wv2 = v
            break
    lines.append("WebView2 运行时：%s" % (wv2 or "未安装"))
    prog = _reg_value("HKEY_CURRENT_USER",
                      r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice", "ProgId")
    lines.append("默认浏览器（http 关联）：%s" % (prog or "未知"))
    return lines


def _detect_ffmpeg():
    """与 serve_catalog.find_ffmpeg 同一优先级：RINGTONE_FFMPEG → PATH → 可选组件目录（第 30 项）→ imageio_ffmpeg。
    返回 (路径或 None, 来源 / 禁用说明)。"""
    env = (os.environ.get("RINGTONE_FFMPEG") or "").strip()
    if env.lower() in ("0", "off", "none"):
        return None, "RINGTONE_FFMPEG=%s（已禁用）" % env
    if env and os.path.isfile(env):
        return env, "环境变量 RINGTONE_FFMPEG"
    found = shutil.which("ffmpeg")
    if found:
        return found, "PATH"
    try:
        import catalog_paths as _cp
        opt = _cp.find_optional_ffmpeg()
        if opt:
            return opt, "可选组件目录"
    except Exception:
        pass
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe, "imageio_ffmpeg"
    except Exception:
        pass
    return None, ""


def _synth_info():
    """内置合成器（MIDI / iMelody / MXMF / MMF → WAV）是否可用、是否带 numpy 加速。"""
    try:
        import catalog_synth
        accel = getattr(catalog_synth, "_np", None) is not None
        return True, ("numpy 加速" if accel else "纯 Python"), ""
    except Exception as exc:
        return False, "", "%s: %s" % (type(exc).__name__, exc)


def _load_catalog_data():
    """读 index/catalog_data.js（window.CATALOG = {...};）解析为 dict；失败返回 None。"""
    path = os.path.join(HERE, "index", "catalog_data.js")
    try:
        with open(path, encoding="utf-8") as fh:
            txt = fh.read()
        i = txt.find("=")
        if i < 0:
            return None
        body = txt[i + 1:].strip()
        if body.endswith(";"):
            body = body[:-1]
        return json.loads(body)
    except Exception:
        return None


def _fetch_status(port):
    """本机 GET /__status（唯一的外部访问，仅 127.0.0.1）。返回 (dict 或 None, 错误说明)。"""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/__status" % port, timeout=STATUS_TIMEOUT) as resp:
            raw = resp.read()
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return None, "返回内容不是 JSON 对象"
        return data, ""
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


def _os_text():
    try:
        import platform
        if os.name == "nt":
            v = sys.getwindowsversion()
            return "%s %s，build %s" % (platform.system() or "Windows", platform.release() or "", v.build)
        return "%s %s" % (platform.system(), platform.release())
    except Exception:
        return "未知"


def gather():
    """采集诊断所需的全部信息（只读），返回 dict。build_report / quick_summary 共用。"""
    info = {}
    info["now"] = datetime.datetime.now()
    svc = None
    try:
        import catalog_service as svc  # 延迟导入：复用端口探测 / 状态文件 / 托盘 / 自启判断
    except Exception:
        svc = None
    info["svc"] = svc
    port = svc.current_port() if svc is not None else 8765
    info["port"] = port
    state = svc.read_state() if svc is not None else {}
    info["state"] = state or {}
    listening = bool(svc.port_open(port)) if svc is not None else False
    info["listening"] = listening
    info["owned"] = bool((state or {}).get("pid")) and listening
    info["tray_pid"] = svc.tray_process() if svc is not None else None
    auto_val, auto_on = svc.autostart_status_text() if svc is not None else ("", False)
    info["auto_val"], info["auto_on"] = auto_val, auto_on
    root, custom = lib.configured_root()
    root_ok, root_err = lib.check_root(root)
    info.update({"root": root, "root_custom": custom, "root_ok": root_ok, "root_err": root_err})
    ff_path, ff_src = _detect_ffmpeg()
    info.update({"ff_path": ff_path, "ff_src": ff_src})
    synth_ok, synth_mode, synth_err = _synth_info()
    info.update({"synth_ok": synth_ok, "synth_mode": synth_mode, "synth_err": synth_err})
    data = _load_catalog_data()
    info["data"] = data
    info["stats"] = (data or {}).get("stats") or {}
    info["meta"] = (data or {}).get("meta") or {}
    info["gen_at"] = (data or {}).get("generated_at") or ""
    status_data, status_err = _fetch_status(port)
    info["status_data"], info["status_err"] = status_data, status_err
    return info


def quick_summary(info=None):
    """关键状态的中文单行列表（命令行 / 托盘气泡用）。"""
    info = info or gather()
    lines = []
    state = info["state"]
    if info["owned"]:
        mode = "局域网模式" if state.get("mode") == "lan" else "仅本机"
        lines.append("本地服务：运行中（%s，端口 %d）" % (mode, info["port"]))
    elif info["listening"]:
        lines.append("本地服务：端口 %d 被其他程序占用" % info["port"])
    else:
        lines.append("本地服务：未运行")
    lines.append("素材库目录：%s（%s，%s）" % (
        info["root"], "自定义" if info["root_custom"] else "默认",
        "可用" if info["root_ok"] else "不可用：" + info["root_err"]))
    lines.append("ffmpeg 转码：%s" % ("可用" if info["ff_path"] else "未检测到（6 类转码格式暂不可试听）"))
    lines.append("内置合成器：%s" % ("可用（%s）" % info["synth_mode"] if info["synth_ok"] else "不可用：" + info["synth_err"]))
    return lines


def build_report(info=None):
    """采集并返回诊断报告全文（str，行尾 \\n）。"""
    info = info or gather()
    now = info["now"]
    lines = []
    add = lines.append

    add("系统铃声档案馆 · 一键诊断 / 反馈报告")
    add("=" * 56)
    add("生成时间：%s" % now.strftime("%Y-%m-%d %H:%M:%S"))
    add("程序版本：%s（%s）" % (app_version() or "未知", "打包 exe 运行" if FROZEN else "源码运行"))
    add("说明：本报告只在本机只读采集（运行环境、服务状态、素材库目录、试听能力、索引摘要、浏览器版本、")
    add("      最近服务日志），不联网、不上传、不修改任何文件。发送给他人前，可自行检查其中是否含")
    add("      不想公开的本机路径。")
    add("")

    state = info["state"]
    port = info["port"]
    listening = info["listening"]
    data = info["data"]
    st = info["stats"]
    meta = info["meta"]

    # ---------- 1. 关键状态一览 ----------
    add("-------------------- 1. 关键状态一览 --------------------")
    for ln in quick_summary(info):
        add("- " + ln)
    if data:
        add("- 索引：%s 个包 / %s 条音频（生成于 %s）" % (st.get("packages", "?"), st.get("audio", "?"), info["gen_at"] or "未知"))
    else:
        add("- 索引：无法读取 index/catalog_data.js")
    add("")

    # ---------- 2. 运行环境 ----------
    add("-------------------- 2. 运行环境 --------------------")
    add("程序版本：%s" % (app_version() or "未知"))
    add("运行形态：%s" % ("打包 exe（PyInstaller onedir 目录版）" if FROZEN else "源码运行（python tools/...）"))
    add("程序路径：%s" % (os.path.abspath(sys.executable) if FROZEN else os.path.abspath(__file__)))
    add("站点根目录（HERE）：%s" % HERE)
    add("数据目录（DATA_ROOT）：%s" % DATA_ROOT)
    add("数据目录（DATA_DIR，状态/日志/配置所在）：%s" % DATA_DIR)
    add("操作系统：%s（%s）" % (sys.platform, _os_text()))
    add("Python：%s（%s 位）" % (sys.version.split()[0], "64" if sys.maxsize > 2 ** 32 else "32"))
    add("")

    # ---------- 3. 服务状态 ----------
    add("-------------------- 3. 服务状态 --------------------")
    add("监听端口：%d（%s）" % (port, "正在监听" if listening else "未监听"))
    add("catalog_service.json：%s" % (json.dumps(state, ensure_ascii=False) if state else "（无 / 无法读取）"))
    add("托盘图标：%s" % ("运行中（PID %s）" % info["tray_pid"] if info["tray_pid"] else "未运行"))
    add("开机自启：%s" % ("已开启（启动项：%s）" % info["auto_val"] if info["auto_on"] else "未开启"))
    add("服务地址：%s" % ("http://127.0.0.1:%d/index/catalog.html" % port))
    if state.get("mode") == "lan" and state.get("lan_url"):
        add("手机访问地址：%s" % state.get("lan_url"))
    add("")
    add("/__status 全文：")
    if info["status_data"] is not None:
        add(json.dumps(info["status_data"], ensure_ascii=False, indent=2))
    else:
        add("（无法获取：%s；本地服务可能未运行）" % (info["status_err"] or "未知错误"))
    add("")

    # ---------- 4. 素材库目录 ----------
    add("-------------------- 4. 素材库目录（试听来源） --------------------")
    add("当前目录：%s" % info["root"])
    add("来源：%s" % ("自定义（library.json）" if info["root_custom"] else "默认（索引 meta.source_root）"))
    add("目录状态：%s" % ("可用" if info["root_ok"] else "不可用 —— " + info["root_err"]))
    add("library.json：%s（%s）" % ("存在" if os.path.isfile(lib.LIBRARY_FILE) else "不存在", lib.LIBRARY_FILE))
    add("默认目录：%s（%s）" % (lib.DEFAULT_ROOT, "存在" if os.path.isdir(lib.DEFAULT_ROOT) else "不存在"))
    add("")

    # ---------- 5. 试听能力 ----------
    add("-------------------- 5. 试听能力（内置合成器 / ffmpeg 转码） --------------------")
    if info["synth_ok"]:
        add("内置合成器：可用（%s；支持 MIDI / iMelody / MXMF / MMF → WAV）" % info["synth_mode"])
    else:
        add("内置合成器：不可用 —— %s" % (info["synth_err"] or "导入失败"))
    if info["ff_path"]:
        add("ffmpeg 转码：可用（%s；来源：%s）" % (info["ff_path"], info["ff_src"]))
    else:
        add("ffmpeg 转码：未检测到%s" % ("（%s）" % info["ff_src"] if info["ff_src"] else ""))
        add("  说明：仅 amr / wma / aiff / aif / ape / qcp 6 类（约 3%）需要 ffmpeg 转码；其余 97% 仍可试听。")
        add("  处理：安装 ffmpeg 并加入 PATH，或设环境变量 RINGTONE_FFMPEG=<ffmpeg.exe 路径>，")
        add("        或把 ffmpeg.exe 放到程序目录的 ffmpeg\\ 下（可选组件目录，第 30 项起主包不再自带 ffmpeg），或 pip install imageio-ffmpeg。")
    if info["status_data"] is not None:
        add("服务端自报：ffmpeg=%s，synth=%s" % (info["status_data"].get("ffmpeg"), info["status_data"].get("synth")))
    add("")

    # ---------- 6. 索引摘要 ----------
    add("-------------------- 6. 索引摘要 --------------------")
    if data:
        add("索引生成时间：%s" % (info["gen_at"] or "未知"))
        add("合集名：%s；schema_version：%s" % (meta.get("collection", "?"), meta.get("schema_version", "?")))
        add("包数：%s（其中子包 %s）；品牌：%s" % (st.get("packages", "?"), st.get("subpackages", "?"), st.get("brands", "?")))
        add("音频条目：%s；压缩包合计：%s（%s 字节）" % (st.get("audio", "?"), _fmt_bytes(st.get("size_bytes")), st.get("size_bytes", "?")))
        add("年份范围：%s – %s；有年份提示 %s 个包 / 无 %s 个包" % (
            st.get("year_min", "?"), st.get("year_max", "?"), st.get("with_hint", "?"), st.get("no_hint", "?")))
    else:
        add("（无法读取 index/catalog_data.js）")
    files_dir = os.path.join(HERE, "index", "files")
    try:
        parts = len([n for n in os.listdir(files_dir) if n.endswith(".js")])
    except OSError:
        parts = 0
    add("文件清单分片：%d 个（index/files/）" % parts)
    for name in ("catalog.html", "catalog_data.js", "service-worker.js", "manifest.json"):
        p = os.path.join(HERE, "index", name)
        add("%s：%s" % (name, _fmt_bytes(os.path.getsize(p)) if os.path.isfile(p) else "缺失"))
    add("")

    # ---------- 7. 浏览器 / WebView2 ----------
    add("-------------------- 7. 浏览器 / WebView2 版本 --------------------")
    for ln in _browser_lines():
        add(ln)
    add("")

    # ---------- 8. 最近服务日志 ----------
    add("-------------------- 8. 最近 %d 行服务日志（catalog_service.log） --------------------" % LOG_TAIL_LINES)
    log_path = os.path.join(DATA_DIR, "catalog_service.log")
    add("日志文件：%s" % log_path)
    tail, terr = _tail_lines(log_path, LOG_TAIL_LINES)
    if terr:
        add("（无法读取日志：%s）" % terr)
    elif not tail:
        add("（日志为空）")
    else:
        lines.extend(tail)
    add("")

    # ---------- 9. EXE 错误日志 ----------
    add("-------------------- 9. 最近 %d 行 EXE 错误日志（exe_error.log） --------------------" % ERR_TAIL_LINES)
    err_path = os.path.join(DATA_DIR, "exe_error.log")
    if os.path.isfile(err_path):
        add("日志文件：%s" % err_path)
        etail, eerr = _tail_lines(err_path, ERR_TAIL_LINES)
        if eerr:
            add("（无法读取：%s）" % eerr)
        elif not etail:
            add("（日志为空）")
        else:
            lines.extend(etail)
    else:
        add("（无 exe_error.log，说明没有记录到未捕获的 EXE 错误）")
    add("")

    # ---------- 10. 相关环境变量 ----------
    add("-------------------- 10. 相关环境变量（RINGTONE_*） --------------------")
    env_lines = ["%s=%s" % (k, os.environ.get(k)) for k in sorted(os.environ) if k.startswith(_ENV_PREFIX)]
    if env_lines:
        lines.extend(env_lines)
    else:
        add("（未设置 RINGTONE_* 环境变量）")
    add("")
    add("（报告结束）")
    return "\n".join(lines) + "\n"


def export_report(out_dir=None):
    """生成并写入诊断报告，返回 (文件绝对路径, 关键状态行列表)。
    默认写到 <数据目录>；同一分钟内重复导出时自动追加 -2、-3… 不覆盖旧报告。"""
    d = out_dir or DATA_DIR
    os.makedirs(d, exist_ok=True)
    info = gather()
    stamp = info["now"].strftime("%Y%m%d-%H%M")
    base = "catalog_diag_%s" % stamp
    path = os.path.join(d, base + ".txt")
    n = 2
    while os.path.exists(path):
        path = os.path.join(d, "%s-%d.txt" % (base, n))
        n += 1
    text = build_report(info)
    with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(text)
    return path, quick_summary(info)
