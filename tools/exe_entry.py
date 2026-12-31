# -*- coding: utf-8 -*-
"""第 16 项（Windows EXE 打包）：RingtoneArchive.exe 的统一入口。

打包形态：PyInstaller 目录版（onedir，--windowed，无控制台窗口；第 28 项起由 onefile 改为 onedir，
不再每次启动把 ~176 MB 解压到 %TEMP%\\_MEI*，冷启动明显加快）。运行方式（内部参数由 catalog_service 拉起子进程时使用）：
  RingtoneArchive.exe                    默认动作：启动托盘（服务未运行会自动拉起）+ 打开目录页（双击即用，不弹黑框）
  RingtoneArchive.exe --tray [--lan]     托盘常驻（catalog_service.start_tray 拉起；开机自启启动项）
  RingtoneArchive.exe --serve <host> <port>  本地目录/试听服务主循环（catalog_service.start 拉起）
  RingtoneArchive.exe --qr [--text T]    输出手机访问二维码 SVG 到 stdout（单独调用；qr 子命令已改为进程内生成）
  RingtoneArchive.exe start|stop|restart|status|lan on|off|tray|autostart on|off|status|qr [--open]
  RingtoneArchive.exe library [status] | library "<素材库目录>" | library auto
                                         等价于 `python tools/catalog_service.py <子命令>`（原样转交）
                                         library：查看 / 设置 / 恢复默认试听素材库目录（第 22 项）
  RingtoneArchive.exe diag [--open]      导出诊断 / 反馈报告到数据目录 catalog_diag_*.txt（第 23 项；只读采集）
  RingtoneArchive.exe --help             显示用法
  RingtoneArchive.exe --version          显示版本

控制台行为：双击（无父控制台）时是纯 GUI 程序，不出现黑色命令行窗口；在 cmd / PowerShell 里执行时自动
AttachConsole 附着父控制台，子命令的输出照常可见（管道/重定向场景 Windows 本身就会传入标准句柄）。
服务命令支持 --index-dir <索引目录> 和 --source-root <素材库目录>。\n默认动作启动失败时弹 Windows 消息框提示，并把错误写到数据目录 catalog_service.log。

打包运行（onedir）时 sys._MEIPASS 是程序目录下的 _internal 文件夹：index/（目录页、数据、文件清单分片、
图标、service-worker.js）与 index/embed_index.json（由选定目录的 index.json 暂存生成，供试听按包 id 取 zip 路径）
都在里面；状态、日志、配置、诊断报告、应用窗口记录等写用户数据目录 %LOCALAPPDATA%\\RingtoneArchive\\（第 28 项，
见 tools/catalog_paths.py）；试听音频从素材库目录只读解压（默认 D:\\铃声音效合集，可在页面服务面板 /
托盘菜单 / library 子命令里改成自己的目录，配置存数据目录的 library.json）。

第 26 项（--app 独立窗口）：默认动作打开目录页时优先找 Chrome / Edge，用 --app=<url> 开无地址栏的
独立窗口（沿用默认浏览器配置与 localStorage 数据，有自己的任务栏按钮）；找不到 Chromium 时回退系统
默认浏览器。环境变量：RINGTONE_NO_BROWSER=1 只打印地址不开；RINGTONE_APP_WINDOW=0 禁用 --app 窗口；
RINGTONE_BROWSER=chrome|edge|<exe 完整路径>|default 指定用哪个浏览器（default = 强制系统默认浏览器）。

第 27 项（独立应用窗口 WebView2）：默认动作改为启动托盘后，请托盘在进程内创建 WebView2 应用窗口
（tools/app_window.py，窗口类 RingtoneArchiveAppWnd，独立任务栏按钮、自带图标、关窗=收起到托盘）并加载
目录页；托盘已运行时（再次双击）发 WM_COPYDATA 把已有窗口还原/置前。WebView2 不可用（运行时未装、
RINGTONE_WEBVIEW2=0 / RINGTONE_APP_WINDOW=0 禁用、或初始化失败且托盘已用浏览器兜底）时回退第 26 项的
--app 独立窗口 / 默认浏览器。RINGTONE_WEBVIEW2=0 禁用应用窗口；RINGTONE_WEBVIEW2_ARGS 自定义 WebView2
浏览器参数；RINGTONE_APP_DEBUG=1 写 app_window.log。
"""
import os
import sys
import time
import traceback
import urllib.request

VERSION = "1.1.1"
APP_TITLE = "系统铃声档案馆"

# 源码运行时把 tools/ 加入 sys.path；冻结打包时 --paths tools 已把它们作为顶层模块收进来。
_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)


def _data_dir():
    """数据目录：第 28 项起打包版是 %LOCALAPPDATA%\\RingtoneArchive\\，源码运行是工作区 .workbuddy\\
    （统一由 catalog_paths.DATA_DIR 给出）。"""
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import catalog_paths
    return catalog_paths.DATA_DIR


def _env_flag(name):
    return (os.environ.get(name) or "").strip().lower() in ("1", "on", "true", "yes")


def _msgbox(text, error=True):
    """Windows 消息框（GUI 模式没有控制台时的错误提示）；RINGTONE_NO_MSGBOX=1 时不弹（自动化/自测用）。"""
    if os.name != "nt" or _env_flag("RINGTONE_NO_MSGBOX"):
        return
    try:
        import ctypes
        flags = 0x00000010 | 0x00040000  # MB_ICONERROR | MB_TOPMOST
        ctypes.windll.user32.MessageBoxW(None, str(text), APP_TITLE, flags)
    except Exception:
        pass


def _console_encoding():
    """附着到父控制台时用控制台的输出代码页（chcp 65001 → cp65001，936 → cp936）。"""
    try:
        import ctypes
        cp = ctypes.windll.kernel32.GetConsoleOutputCP()
        if cp:
            return "cp%d" % cp
    except Exception:
        pass
    try:
        import locale
        return locale.getencoding()
    except Exception:
        return "utf-8"


def _parent_pids():
    """父进程 → 祖父 → … 的 PID 列表（最多 8 层）。
    单文件 --windowed 的 bootloader 会再派生一个子进程来跑 Python 代码，我们的父进程是同 exe 的
    bootloader 进程（它自己没有控制台），控制台属于更上层的 cmd / PowerShell，所以 AttachConsole(-1)
    会失败（ERROR_INVALID_HANDLE=6），要沿父进程链逐个尝试。"""
    pids = []
    if os.name != "nt":
        return pids
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        k32.CloseHandle.argtypes = [ctypes.c_void_p]

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32),
                ("th32ProcessID", ctypes.c_uint32), ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", ctypes.c_uint32), ("cntThreads", ctypes.c_uint32),
                ("th32ParentProcessID", ctypes.c_uint32), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_wchar * 260),
            ]

        snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == ctypes.c_void_p(-1).value:
            return pids
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        parents = {}
        ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(entry))
        while ok:
            parents[entry.th32ProcessID] = entry.th32ParentProcessID
            ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(entry))
        k32.CloseHandle(ctypes.c_void_p(snap))
        pid = os.getpid()
        for _ in range(8):
            ppid = parents.get(pid)
            if not ppid or ppid == pid or ppid in pids:
                break
            pids.append(ppid)
            pid = ppid
    except Exception:
        pass
    return pids


def _attach_console():
    """--windowed 打包在 cmd / PowerShell 里直接执行时没有标准句柄：附着父控制台重新打开 stdout/stderr，
    让 start/stop/status/qr/--help 等子命令的输出与以前 --console 版本一致。双击（无父控制台）时附着失败，
    保持 None（print 自动成为空操作），由消息框负责出错提示。"""
    if os.name != "nt":
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        attached = bool(k32.AttachConsole(0xFFFFFFFF))  # ATTACH_PARENT_PROCESS
        if not attached:
            for pid in _parent_pids():
                if k32.AttachConsole(pid):
                    attached = True
                    break
        if not attached:
            return
        enc = _console_encoding()
        if sys.stdout is None:
            sys.stdout = open("CONOUT$", "w", encoding=enc, errors="replace", buffering=1)
        if sys.stderr is None:
            sys.stderr = open("CONOUT$", "w", encoding=enc, errors="replace", buffering=1)
    except Exception:
        pass


def _close_console_handles():
    """附着父控制台后退出前把流关掉，避免 flush 时往已关闭的控制台写。"""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is not None and getattr(stream, "name", "") == "CONOUT$":
            try:
                stream.flush()
            except Exception:
                pass


def _write_stdout(text):
    """往 stdout 写文本：没有控制台（双击带参数等极端情况）时静默忽略。"""
    if sys.stdout is None:
        return
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except Exception:
        pass


def _write_stdout_utf8(text):
    """输出带中文的机器可读文本（--qr 的 SVG）：重定向到文件/管道时用 UTF-8；
    直接显示在控制台时沿用控制台编码（否则 cmd 里中文会乱码）。"""
    if sys.stdout is None:
        return
    try:
        if not sys.stdout.isatty():
            try:
                sys.stdout.reconfigure(encoding="utf-8")
            except Exception:
                pass
        sys.stdout.write(text)
        sys.stdout.flush()
    except Exception:
        pass


def _reg_app_path(exe_name):
    """从注册表 App Paths 取 chrome.exe / msedge.exe 的完整路径；没有返回 ""。"""
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for sub in ("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe_name,
                        "SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe_name):
                try:
                    with winreg.OpenKey(root, sub) as key:
                        path = str(winreg.QueryValueEx(key, "")[0]).strip().strip('"')
                    if os.path.isfile(path):
                        return path
                except OSError:
                    continue
    except Exception:
        pass
    return ""


def _default_browser_kind():
    """默认浏览器的类型：chrome / edge / ""（其他或读不到）。只看 http 关联的 ProgId。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice") as key:
            prog = str(winreg.QueryValueEx(key, "ProgId")[0]).lower()
    except Exception:
        return ""
    if "chrome" in prog:
        return "chrome"
    if "edge" in prog:
        return "edge"
    return ""


def _find_chromium():
    """第 26 项：找一个可用的 Chromium 内核浏览器（Chrome / Edge），返回 exe 完整路径；找不到返回 ""。
    优先级：RINGTONE_BROWSER（chrome / edge / 完整 exe 路径；default = 不用 --app 窗口）→ 默认浏览器类型
    → Chrome → Edge；每种先查常见安装目录，再查 App Paths 注册表。"""
    if os.name != "nt":
        return ""
    want = (os.environ.get("RINGTONE_BROWSER") or "").strip().strip('"')
    if want.lower() == "default":
        return ""
    if want and want.lower() not in ("chrome", "edge") and os.path.isfile(want):
        return want
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    chrome_paths = [os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe")]
    edge_paths = [os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                  os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe")]
    if local:
        chrome_paths.append(os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"))
        edge_paths.append(os.path.join(local, "Microsoft", "Edge", "Application", "msedge.exe"))
    exes = {"chrome": ("chrome.exe", chrome_paths), "edge": ("msedge.exe", edge_paths)}
    order = []
    for kind in (want.lower() if want.lower() in ("chrome", "edge") else "", _default_browser_kind(), "chrome", "edge"):
        if kind and kind not in order:
            order.append(kind)
    for kind in order:
        exe_name, paths = exes[kind]
        for p in paths:
            if os.path.isfile(p):
                return p
        reg = _reg_app_path(exe_name)
        if reg:
            return reg
    return ""


def _launch_cwd():
    """--app 窗口进程的工作目录：冻结时用 exe 所在目录（解锁 cwd 占用、不继承 _MEIPASS 临时目录），
    源码运行时用工作区根目录；目录不可用返回 None（继承当前目录）。"""
    if getattr(sys, "frozen", False):
        d = os.path.dirname(os.path.abspath(sys.executable))
    else:
        d = os.path.dirname(_here)
    return d if os.path.isdir(d) else None


def _browser(url):
    """默认动作：打开目录页；失败静默（托盘与状态面板仍可打开）。
    第 26 项：优先用 Chrome / Edge 的 --app 模式开无地址栏的独立窗口（沿用默认浏览器配置与 localStorage
    数据，有自己的任务栏按钮）；找不到 Chromium、或 RINGTONE_APP_WINDOW=0 时回退系统默认浏览器。
    环境变量：RINGTONE_NO_BROWSER=1 只打印地址不打开浏览器（无人值守/自测用）；
    RINGTONE_APP_WINDOW=0 禁用 --app 窗口；RINGTONE_BROWSER=chrome|edge|<exe 路径>|default 指定浏览器。"""
    try:
        if _env_flag("RINGTONE_NO_BROWSER"):
            print("目录页：%s（RINGTONE_NO_BROWSER 已设置，未打开浏览器）" % url)
            return
        app_off = (os.environ.get("RINGTONE_APP_WINDOW") or "").strip().lower() in ("0", "off", "false", "no")
        exe = "" if app_off else _find_chromium()
        if exe:
            import subprocess
            try:
                # 只开新窗口、不切换也不接管已有窗口：Chrome 已在运行时由它接收 --app 新开窗口，本进程立即退出
                subprocess.Popen([exe, "--app=" + url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, close_fds=True, cwd=_launch_cwd())
                return
            except OSError:
                pass  # 启动失败 → 回退系统默认浏览器
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass


def _wait_port(timeout=20.0):
    """等服务就绪：托盘进程会拉起服务并写入状态文件（含实际端口，8765 被占时会换成空闲端口，第 28 项），
    轮询状态文件里的实际端口；状态文件还没出现时先探测默认 8765。"""
    import catalog_service as svc
    deadline = time.time() + timeout
    while time.time() < deadline:
        port = svc.current_port()
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/__status" % port, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def _wait_tray_window(timeout=12.0):
    """等托盘窗口（RingtoneArchiveTrayWnd）出现：托盘进程已起来、可以接收 WM_COPYDATA。"""
    try:
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        deadline = time.time() + timeout
        while time.time() < deadline:
            if user32.FindWindowW("RingtoneArchiveTrayWnd", None):
                return True
            time.sleep(0.1)
    except Exception:
        pass
    return False


def _open_app_window(url, since):
    """第 27 项：请托盘打开（创建/还原）WebView2 应用窗口并加载 url。成功返回 True；
    返回 False 表示调用方应回退 _browser(url)（--app 独立窗口 / 默认浏览器）。"""
    try:
        if _env_flag("RINGTONE_NO_BROWSER"):
            return False
        if (os.environ.get("RINGTONE_WEBVIEW2") or "").strip().lower() in ("0", "off", "false", "no"):
            return False
        if (os.environ.get("RINGTONE_APP_WINDOW") or "").strip().lower() in ("0", "off", "false", "no"):
            return False
        if not _wait_tray_window(15.0 if getattr(sys, "frozen", False) else 6.0):
            return False
        import app_window as aw
        if not aw.runtime_version():
            return False
        # 托盘已在运行：已有窗口 → 还原/置前；没有窗口（如开机自启只有托盘）→ 请托盘创建
        if aw.activate_existing(url):
            return True
        if not aw.send_open_to_tray(url):
            return False
        ok, reason = aw.wait_window(30.0, since=since)
        if ok:
            return True
        # 失败：若状态文件是托盘此次写入的 ok=false，说明托盘已自行用浏览器兜底（catalog_tray.open_url → _browser），
        # 不再重复打开第二个浏览器窗口；超时则交回调用方回退。
        st = aw.read_status()
        if st and not st.get("ok", True) and float(st.get("time") or 0) >= since - 0.5:
            return True
        return False
    except Exception:
        return False


def run_default():
    """默认动作：没有托盘在跑就启动托盘（托盘会拉起服务），等服务就绪后打开目录页。
    第 27 项：优先请托盘在进程内创建 WebView2 应用窗口（可关窗到托盘、再次双击还原）；
    托盘不在 / WebView2 不可用 / 被开关禁用 / 失败时回退第 26 项的 --app 独立窗口或默认浏览器。
    双击启动失败时弹消息框（无控制台可看），并写日志路径提示。"""
    import catalog_service as svc

    since = time.time()
    try:
        rc = svc.start_tray(lan=False, quiet=True)
        if rc not in (0,):
            # 托盘启动失败（例如受限环境无法创建窗口）：至少把服务拉起来，仍可浏览器访问
            svc.start(lan=False)
    except Exception:
        tb = traceback.format_exc()
        _write_error_log(tb)
        _msgbox("启动本地服务时出错：\n\n%s\n\n详情见：%s" % (
            tb.strip().splitlines()[-1], os.path.join(_data_dir(), "catalog_service.log")))
        return 1
    if _wait_port(20.0 if rc == 0 else 18.0):
        local = svc.read_state() if hasattr(svc, "read_state") else {}
        url = (local or {}).get("url") or svc.local_url()
        if _open_app_window(url, since):
            return 0
        _browser(url)
        return 0
    msg = "本地服务未在预期时间内就绪。\n\n请查看日志：%s\n（默认端口 8765 被占用时会自动改用空闲端口；若仍失败，请执行 diag 导出诊断报告）" % (
        os.path.join(_data_dir(), "catalog_service.log"))
    print(msg)
    _msgbox(msg)
    return 1


def _write_error_log(text):
    """未捕获异常写到数据目录的 exe_error.log（写不了就忽略，不因日志失败再抛错）。"""
    try:
        d = _data_dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "exe_error.log"), "a", encoding="utf-8") as fh:
            fh.write("[%s] v%s\n%s\n\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), VERSION, text))
        return os.path.join(d, "exe_error.log")
    except Exception:
        return ""


def _parse_argv(argv):
    """剥离 --tray/--serve/--qr 内部参数与直接子命令；返回 (mode, args)。
    未知参数返回 ("badarg", argv)（提示用法、退出码 2），不会误触发默认动作。"""
    if not argv:
        return "default", []
    first = argv[0]
    if first.split("=", 1)[0] in ("--index-dir", "--source-root"):
        return "service", argv
    if first == "--serve":
        return "serve", argv[1:]
    if first == "--tray":
        return "tray", argv[1:]
    if first == "--qr":
        return "qr", argv[1:]
    if first in ("--help", "-h", "/?"):
        return "help", []
    if first in ("--version", "-V", "/version"):
        return "version", []
    if first in ("start", "stop", "restart", "status", "lan", "tray", "autostart", "qr", "library", "diag"):
        return "service", argv
    return "badarg", argv


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    mode, rest = _parse_argv(argv)

    if mode == "serve":
        # --serve <host> <port>：catalog_service.start 以子进程方式拉起
        import serve_catalog
        import catalog_service as _svc
        host = rest[0] if len(rest) > 0 else "127.0.0.1"
        port = int(rest[1]) if len(rest) > 1 else _svc.PORT
        serve_catalog.main(["--host", host, "--port", str(port)] + rest[2:])
        return 0

    if mode == "tray":
        # --tray [--lan]：catalog_service.start_tray 以子进程方式拉起；等价于 catalog_tray.main()
        sys.argv = [sys.argv[0]] + rest
        import catalog_tray
        return catalog_tray.main()

    if mode == "qr":
        # --qr --text <text>：SVG 输出到 stdout（或写入 --svg / --png 指定的文件）
        import catalog_qr
        import catalog_service
        parser_argv = rest if rest else []
        import argparse
        parser = argparse.ArgumentParser(description="生成局域网手机访问地址的二维码（纯标准库）")
        parser.add_argument("--text", default="")
        parser.add_argument("--svg", default="")
        parser.add_argument("--png", default="")
        ns = parser.parse_args(parser_argv)
        text = ns.text or catalog_service.lan_url()
        if len(text.encode("utf-8")) > 120:
            if sys.stderr is not None:
                sys.stderr.write("文本过长（Byte 模式上限 120 字节）\n")
            return 2
        matrix = catalog_qr.encode(text)
        svg = catalog_qr.to_svg(matrix, title=text)
        if ns.svg:
            with open(ns.svg, "w", encoding="utf-8") as fh:
                fh.write(svg)
        elif ns.png:
            with open(ns.png, "wb") as fh:
                fh.write(catalog_qr.to_png_bytes(matrix))
        else:
            _write_stdout_utf8(svg)
        return 0

    if mode == "version":
        _write_stdout("RingtoneArchive %s\n" % VERSION)
        return 0

    if mode == "badarg":
        msg = "未知参数：%s\n\n用法：RingtoneArchive.exe [start|stop|restart|status|lan on|off|tray|autostart on|off|status|qr] [--lan] [--open]\n" \
              "      RingtoneArchive.exe library [status | \"素材库目录\" | auto]\n" \
              "      RingtoneArchive.exe diag [--open]\n" \
              "不带参数运行 = 启动托盘并打开目录页；详细说明见 RingtoneArchive.exe --help" % " ".join(argv)
        if sys.stderr is not None:
            try:
                sys.stderr.write(msg + "\n")
            except Exception:
                pass
        # 带错参数通常是从命令行运行（已附着控制台，控制台里能看到）；不弹消息框，避免干扰
        return 2

    if mode == "help":
        _write_stdout(__doc__ or "RingtoneArchive.exe\n")
        return 0

    if mode == "service":
        import catalog_service
        sys.argv = [sys.argv[0]] + argv
        return catalog_service.main()

    return run_default()


if __name__ == "__main__":
    # 在 cmd / PowerShell 里执行子命令时附着父控制台（双击默认动作时附着失败，保持纯 GUI）
    if sys.argv[1:]:
        _attach_console()
    try:
        rc = main()
    except SystemExit:
        raise
    except BaseException:
        tb = traceback.format_exc()
        log_path = _write_error_log(tb)
        if sys.stderr is not None:
            try:
                sys.stderr.write(tb)
            except Exception:
                pass
        if not sys.argv[1:] or _parse_argv(sys.argv[1:])[0] in ("default", "badarg"):
            _msgbox("程序出错：\n\n%s\n\n%s" % (tb.strip().splitlines()[-1], ("详情见：" + log_path) if log_path else ""))
        rc = 1
    _close_console_handles()
    sys.exit(rc)
