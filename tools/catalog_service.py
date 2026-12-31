# -*- coding: utf-8 -*-
"""管理本地目录试听服务。

用法：
  python tools/catalog_service.py start            # 仅本机（默认）
  python tools/catalog_service.py start --lan      # 局域网模式（手机同 Wi-Fi 可访问）
  python tools/catalog_service.py lan on|off       # 随时切换局域网模式
  python tools/catalog_service.py stop
  python tools/catalog_service.py restart [--lan]
  python tools/catalog_service.py status
  python tools/catalog_service.py tray [--lan]      # 启动托盘图标（Windows 系统托盘，右键菜单）
  python tools/catalog_service.py autostart on|off|status  # 开机自启（登录后托盘常驻 + 自动启动服务）
  python tools/catalog_service.py qr [--open]       # 输出/打开局域网访问二维码（SVG）
  python tools/catalog_service.py library [status]  # 查看素材库目录（试听音频来源）
  python tools/catalog_service.py library "E:\\我的素材库"  # 设置素材库目录（校验通过后保存到 .workbuddy/library.json）
  python tools/catalog_service.py library auto      # 恢复默认素材库目录
  python tools/catalog_service.py diag [--open]     # 第 23 项：导出诊断 / 反馈报告（catalog_diag_*.txt，只读采集）

只管理本脚本启动并记录的服务进程；默认端口 8765 被其他程序占用时自动改用空闲端口（实际端口记在
状态文件 catalog_service.json 的 port 字段，服务 / 托盘 / 页面 / 二维码统一使用它），不强制结束未知进程。
局域网模式默认关闭；开启后同一 Wi-Fi 下的设备需扫码配对，用完请执行 `lan off` 或 `stop`。
第 28 项：打包版（onedir）的数据目录是 %LOCALAPPDATA%\\RingtoneArchive\\（源码运行仍是工作区 .workbuddy\\）。
托盘与开机自启仅支持 Windows；开机自启写入当前用户注册表 Run（HKCU，无需管理员权限），
卸载时执行 `autostart off` 即可恢复干净。
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import time

FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    # 第 16/28 项（EXE 打包 onedir）：只有一个 exe，子进程用自身 + 内部参数拉起：
    #   --serve <host> <port>  → serve_catalog 主循环
    #   --tray [--lan]         → 托盘主循环
    #   --qr --text <text>     → catalog_qr 命令行（输出 SVG 到 stdout）
    # 站点根目录是 _MEIPASS（onedir 的 _internal）；状态、日志、配置写 %LOCALAPPDATA%\RingtoneArchive\（见 catalog_paths）。
    SELF = os.path.abspath(sys.executable)
else:
    SELF = sys.executable
_TOOLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.append(_TOOLS_DIR)
import catalog_process as process
import catalog_paths as paths  # noqa: E402
HERE = paths.SITE_ROOT
DATA_ROOT = paths.DATA_ROOT
DATA_DIR = paths.DATA_DIR
SERVER = os.path.join(HERE, "tools", "serve_catalog.py")
TRAY = os.path.join(HERE, "tools", "catalog_tray.py")
QRTOOL = os.path.join(HERE, "tools", "catalog_qr.py")
# 第 22 项：素材库目录配置（<数据目录>/library.json）。打包后 tools 是顶层模块，源码运行在 tools/ 目录内（脚本目录已在 sys.path）。
import catalog_library as lib  # noqa: E402
PID_FILE = os.path.join(DATA_DIR, "catalog_service.json")
TRAY_PID_FILE = os.path.join(DATA_DIR, "catalog_tray.json")
LOG_FILE = os.path.join(DATA_DIR, "catalog_service.log")
AUTOSTART_NAME = "RingtoneArchiveCatalog"
# 命令行提示里显示的程序名：源码运行是 python tools/catalog_service.py，打包后是 exe 自身
CLI = "RingtoneArchive.exe" if FROZEN else "python tools/catalog_service.py"


def child_env():
    """第 16 项（EXE 打包）：单文件 exe 拉起自身子进程时清掉 PyInstaller 的 _PYI_* 环境变量。
    不清的话子进程会复用父进程的 _MEIPASS 临时解压目录；父进程一退出该目录即被删除，
    服务子进程就再也读不到 index/（页面 404）。清掉后子进程会独立解压到自己的临时目录。
    源码运行（非冻结）返回 None，原样继承环境。"""
    if not FROZEN:
        return None
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI_") or k == "PYINSTALLER_RESET_ENVIRONMENT":
            env.pop(k, None)
    return env
HOST = "127.0.0.1"
LAN_HOST = "0.0.0.0"
PORT = 8765          # 默认端口（首选）；实际端口见 current_port()（8765 被占用时自动改用空闲端口，第 28 项）
PORT_TRIES = 40      # 8765 被占用时向后尝试的端口个数


def current_port():
    """当前服务实际使用的端口：优先读状态文件里的 port（服务启动时写入），没有则用默认 8765。"""
    port = read_state().get("port")
    if isinstance(port, int) and 1024 <= port <= 65535:
        return port
    return PORT


def pick_port(host=None, start=None, tries=None):
    """选一个可绑定的端口：优先默认 8765；被占用就从 8765 起向后找空闲端口（第 28 项）。"""
    host = host or HOST
    start = PORT if start is None else int(start)
    tries = PORT_TRIES if tries is None else int(tries)
    for port in range(start, min(start + tries, 65536)):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.3)
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                except (AttributeError, OSError):
                    pass
                sock.bind((host, port))
                return port
        except OSError:
            continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def local_url(port=None):
    return "http://%s:%d/index/catalog.html" % (HOST, current_port() if port is None else int(port))


def lan_ip():
    """取本机局域网 IP；不实际发包。"""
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


def lan_url(port=None):
    """只从本机服务获取当前一次性地址，不生成无认证的静态链接。"""
    from http.client import HTTPConnection
    conn = HTTPConnection(HOST, port or current_port(), timeout=2)
    try:
        conn.request("GET", "/__status")
        return json.loads(conn.getresponse().read()).get("lan_url", "")
    except (OSError, ValueError):
        return ""
    finally:
        conn.close()


def port_open(port=None):
    """探测端口是否在监听（默认探测状态文件记录的当前端口）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((HOST, current_port() if port is None else int(port))) == 0


def _record(filename):
    try:
        with open(filename, encoding="utf-8") as fh:
            value = json.load(fh)
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def read_state():
    return _record(PID_FILE)


def _clear_record(filename, expected):
    # 等待退出期间，新的实例可能已接管同一份状态文件。
    if _record(filename) != expected:
        return
    try:
        os.remove(filename)
    except FileNotFoundError:
        pass


def own_process(state=None):
    state = read_state() if state is None else state
    return state["pid"] if process.matches(state, SERVER, "service") else None


def post_action(action, port=None, timeout=4.0, expected=None):
    """直连本机，核对端口上的实例后才发送管理令牌。"""
    from http.client import HTTPConnection, HTTPException
    state = read_state()
    port = port or current_port()
    if (not state.get("token") or state.get("port") != port or not own_process(state)
            or (expected is not None and state.get("instance_id") != expected.get("instance_id"))):
        return False
    conn = HTTPConnection(HOST, port, timeout=timeout)
    try:
        conn.request("GET", "/__status")
        resp = conn.getresponse()
        if resp.status != 200:
            return False
        info = json.loads(resp.read())
        if (not isinstance(info, dict) or info.get("instance_id") != state["instance_id"]
                or info.get("pid") != state["pid"]):
            return False
        conn.request("POST", "/__service", json.dumps({"action": action}),
                     {"Content-Type": "application/json", "X-Ringtone-Token": state["token"]})
        result = conn.getresponse()
        return result.status == 200 and bool(json.loads(result.read()).get("accepted"))
    except (OSError, ValueError, HTTPException):
        return False
    finally:
        conn.close()


def graceful_stop_service(state, timeout=4.0):
    return (post_action("stop", state.get("port"), timeout, expected=state)
            and process.wait_exit(state, SERVER, "service", timeout))


def _stop_registered(filename, script, role, graceful, quiet=False):
    label = "本地目录服务" if role == "service" else "托盘图标"
    try:
        state = _record(filename)
        if not process.matches(state, script, role):
            _clear_record(filename, state)
            if not quiet:
                print(label + ("记录失效，未终止任何进程。" if state else "未运行。"))
            return 0
        if not graceful(state) and process.matches(state, script, role):
            # 仅在状态仍指向同一实例时进入强停，失败保留记录供重试。
            if (_record(filename).get("instance_id") != state["instance_id"]
                    or not process.force_stop(state, script, role)):
                print(label + "强制停止失败，未清除状态。")
                return 1
        if process.matches(state, script, role):
            print(label + "仍在运行，未清除状态。")
            return 1
        _clear_record(filename, state)
    except OSError as exc:
        print("%s停止失败：%s" % (label, exc))
        return 1
    if not quiet:
        print(("已停止" if role == "service" else "已关闭") + label + "（PID %d）。" % state["pid"])
    return 0


def stop(close_tray=False):
    rc = _stop_registered(PID_FILE, SERVER, "service", graceful_stop_service)
    if close_tray and not rc:
        return stop_tray()
    return rc


def start(lan=False):
    # 第 28 项：8765 被占或上次服务记录的端口对不上时，自动选空闲端口（服务 / 状态文件 / 托盘 / 页面统一用实际端口）
    host = LAN_HOST if lan else HOST
    port = current_port()
    state = read_state()
    pid = own_process(state)
    if pid:
        if not port_open(port):
            print("服务实例仍在运行但端口未就绪，请先检查或停止该实例。")
            return 1
        current = state.get("mode", "local")
        print("本地目录服务已运行（PID %d，模式：%s）：%s" % (
            pid, "局域网" if current == "lan" else "仅本机", local_url(port)))
        if (current == "lan") != lan:
            print("如需切换模式，请执行：%s lan %s" % (CLI, "on" if lan else "off"))
        return 2
    _clear_record(PID_FILE, state)
    port = pick_port(host)
    if FROZEN:
        cmd = [SELF, "--serve", host, str(port)]
    else:
        cmd = [SELF, SERVER, "--host", host, "--port", str(port)]
    # 子进程输出写入日志文件：不能接 PIPE（父进程退出后管道关闭，
    # 服务写日志会触发 BrokenPipeError 导致音频连接被直接断开）。
    log_path = LOG_FILE
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    log_fh = open(log_path, "ab")
    flags = 0
    if os.name == "nt":
        # 脱离调用者的控制台与作业对象：关闭终端或父进程退出时服务不被连带结束，
        # 也保证网页内“重启/切换模式”拉起的服务不会随旧进程一起被杀。
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                 | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0))
    try:
        try:
            proc = subprocess.Popen(cmd, cwd=DATA_ROOT, stdout=log_fh, stderr=log_fh,
                                    stdin=subprocess.DEVNULL, creationflags=flags,
                                    env=child_env(), close_fds=True)
        except OSError:
            # 部分受限作业不允许 breakaway：退回普通启动，仍可用。
            proc = subprocess.Popen(cmd, cwd=HERE, stdout=log_fh, stderr=log_fh,
                                    stdin=subprocess.DEVNULL, env=child_env())
    finally:
        log_fh.close()
    # onedir 子进程无需解压；仍留足余量（机器忙时 WebView2 / 索引加载可能稍慢）
    deadline = time.time() + (15 if FROZEN else 3)
    while time.time() < deadline:
        if proc.poll() is not None:
            print("本地目录服务启动失败，退出码：%s" % proc.returncode)
            return 1
        state = read_state()
        if own_process(state) == proc.pid and state.get("token") and port_open(state["port"]):
            port = state["port"]
            if port != PORT:
                print("端口 %d 已被其他程序占用，已自动改用端口 %d。" % (PORT, port))
            print("本地目录服务已启动（PID %d）：%s" % (proc.pid, local_url(port)))
            if lan and state["mode"] != "lan":
                print("局域网监听失败，原本机服务仍可用。")
                return 1
            if lan:
                print("局域网模式已开启，手机一次性访问地址 %s" % lan_url(port))
                print("用完请执行：%s lan off" % CLI)
            _print_library_hint()
            return 0
        time.sleep(0.1)
    print("启动超时，请检查端口 %d 和服务日志：%s" % (port, LOG_FILE))
    return 1


def _print_library_hint():
    """第 22 项：启动服务后顺带说明试听素材来自哪个目录；目录不可用时给出中文提示和设置命令。"""
    root, custom = lib.configured_root()
    ok, err = lib.check_root(root)
    if ok:
        print("素材库目录：%s%s" % (root, "（自定义）" if custom else "（默认）"))
    else:
        print("提示：素材库目录不可用（%s）" % err)
        print("      目录页仍可浏览，但试听会失败。设置方法：%s library \"你的素材库路径\"" % CLI)


def status():
    pid = own_process()
    state = read_state()
    port = current_port()
    root, custom = lib.configured_root()
    ok, err = lib.check_root(root)
    if port_open(port):
        mode = state.get("mode", "local") if pid else "unknown"
        mode_text = {"lan": "局域网模式", "local": "仅本机", "unknown": "非本脚本记录"}.get(mode, mode)
        print("服务状态：端口 %d 正在监听（%s）%s。" % (port, mode_text, "，PID %d" % pid if pid else ""))
        if mode != "unknown":
            print("目录页地址：%s" % (state.get("url") or local_url(port)))
        if mode == "lan":
            print("手机访问地址：%s" % (lan_url(port)))
        print("素材库目录：%s（%s，%s）" % (root, "自定义" if custom else "默认", "可用" if ok else "不可用：" + err))
        return 0
    print("服务状态：未运行。")
    print("素材库目录：%s（%s，%s）" % (root, "自定义" if custom else "默认", "可用" if ok else "不可用：" + err))
    return 1


def tray_process():
    state = _record(TRAY_PID_FILE)
    return state["pid"] if process.matches(state, TRAY, "tray") else None


def tray_python():
    """优先用 pythonw.exe 启动托盘，避免常驻时弹出黑色控制台。"""
    if FROZEN:
        return SELF
    exe = sys.executable
    if os.name == "nt":
        cand = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(cand):
            return cand
    return exe


def start_tray(lan=False, quiet=False):
    if os.name != "nt":
        print("托盘图标仅支持 Windows。")
        return 2
    pid = tray_process()
    if pid:
        if not quiet:
            print("托盘图标已在运行（PID %d）。右键任务栏托盘图标即可操作。" % pid)
        return 0
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    if FROZEN:
        cmd = [SELF, "--tray"] + (["--lan"] if lan else [])
    else:
        cmd = [tray_python(), TRAY] + (["--lan"] if lan else [])
    log_path = LOG_FILE
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    log_fh = open(log_path, "ab")
    try:
        proc = subprocess.Popen(cmd, cwd=DATA_ROOT, stdout=log_fh, stderr=log_fh,
                                stdin=subprocess.DEVNULL, creationflags=flags, env=child_env(),
                                close_fds=True)
    except OSError as exc:
        if not quiet:
            print("托盘启动失败：%s" % exc)
        return 1
    finally:
        log_fh.close()
    deadline = time.monotonic() + (15 if FROZEN else 5)
    while proc.poll() is None and time.monotonic() < deadline:
        if tray_process() == proc.pid:
            break
        time.sleep(0.1)
    else:
        if not quiet:
            print("托盘启动失败或未登记（退出码 %s），请查看日志：%s" % (proc.returncode, LOG_FILE))
        return 1
    if not quiet:
        print("托盘图标已启动（PID %d）。右键任务栏托盘图标可切换局域网 / 重启 / 停止 / 退出。" % proc.pid)
    return 0


def close_tray_window(state, timeout=8.0):
    """只向已核验实例自己的隐藏窗口投递 WM_CLOSE。"""
    if os.name != "nt":
        return False
    import ctypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    hwnd = user32.FindWindowW("RingtoneArchiveTrayWnd", None)
    owner = ctypes.c_ulong()
    if (not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            or owner.value != state["pid"] or not process.matches(state, TRAY, "tray")):
        return False
    return (bool(user32.PostMessageW(hwnd, 0x0010, 0, 0))
            and process.wait_exit(state, TRAY, "tray", timeout))


def stop_tray(quiet=False):
    return _stop_registered(TRAY_PID_FILE, TRAY, "tray", close_tray_window, quiet)


def autostart_command(lan=False):
    exe = tray_python()
    if FROZEN:
        return '"%s" --tray%s' % (exe, " --lan" if lan else "")
    args = '"%s" "%s"%s' % (exe, TRAY, " --lan" if lan else "")
    return args


AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_status_text():
    if os.name != "nt":
        return "（非 Windows 系统不支持开机自启）", False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_READ) as key:
            try:
                val, _ = winreg.QueryValueEx(key, AUTOSTART_NAME)
                return val, True
            except FileNotFoundError:
                return "", False
    except OSError:
        return "", False


def autostart(switch):
    if os.name != "nt":
        print("开机自启仅支持 Windows。")
        return 2
    if switch == "status":
        val, on = autostart_status_text()
        print("开机自启：%s" % ("已开启" if on else "未开启"))
        if on:
            print("启动项：%s" % val)
        if tray_process():
            print("托盘状态：运行中（PID %d）" % tray_process())
        else:
            print("托盘状态：未运行")
        return 0
    try:
        import winreg
    except ImportError:
        print("当前 Python 缺少 winreg 模块，无法设置开机自启。")
        return 1
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if switch == "on":
                cmd = autostart_command(lan=False)
                winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, cmd)
                print("已开启开机自启：登录 Windows 后自动启动托盘图标并拉起本地服务（仅本机模式）。")
                print("启动项：%s" % cmd)
                print("说明：开机时不会自动开启局域网模式；需要手机访问请在托盘菜单里点「开启局域网模式」。")
                print("卸载或关闭：%s autostart off" % CLI)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_NAME)
                    print("已关闭开机自启。")
                except FileNotFoundError:
                    print("开机自启本来就没有开启。")
        return 0
    except OSError as exc:
        print("设置开机自启失败：%s" % exc)
        return 1


def qr_command(open_it=False):
    """在命令行生成局域网访问二维码（SVG）并可选打开。"""
    if os.name == "nt":
        print("提示：也可以在页面顶部状态灯面板里直接看到二维码（局域网模式）。")
    target = lan_url()
    if not target:
        print("请先开启局域网模式并确认本机有可用的局域网地址。")
        return 1
    import catalog_qr
    svg = catalog_qr.to_svg(catalog_qr.encode(target), title="一次性访问二维码")
    if open_it:
        out = os.path.join(DATA_DIR, "lan_qr.svg")
        import catalog_access
        catalog_access.private_write(out, svg)
        print("二维码已保存：%s" % out)
        try:
            os.startfile(out)
        except OSError:
            pass
    print("手机访问地址（同 Wi-Fi）：%s" % target)
    print(svg)
    return 0


def library_command(value):
    """第 22 项：查看 / 设置 / 恢复默认素材库目录。
    value 为空或 status → 查看；auto / default / reset → 恢复默认；其余按目录路径处理。"""
    if value in (None, "", "status"):
        root, custom = lib.configured_root()
        ok, err = lib.check_root(root)
        print("素材库目录：%s（%s）" % (root, "自定义" if custom else "默认"))
        print("默认目录：%s" % paths.default_source())
        if ok:
            print("目录状态：可用")
        else:
            print("目录状态：不可用 —— %s" % err)
            print("设置方法：%s library \"你的素材库路径\"" % CLI)
        return 0 if ok else 1
    if os.environ.get("RINGTONE_SOURCE_ROOT"):
        print("请去掉 --source-root 或 RINGTONE_SOURCE_ROOT 后再修改持久设置。")
        return 1
    if value in ("auto", "default", "reset", "默认"):
        lib.reset_root()
        root, custom = lib.configured_root()
        print("已恢复默认素材库目录：%s" % root)
        ok, err = lib.check_root(root)
        if not ok:
            print("提示：默认目录当前不可用 —— %s" % err)
        else:
            print("提示：本地服务若正在运行，会自动读取新配置，无需重启（下次试听即生效）。")
        return 0
    # 先按用户原始输入校验（相对路径要报「请使用完整路径」，不能先被 normalize 转成工作区下的绝对路径）
    ok, err = lib.check_root(value)
    if not ok:
        print("无法设置素材库目录：%s" % err)
        return 1
    root = lib.normalize(value)
    try:
        saved = lib.save_root(root)
    except OSError as exc:
        print("保存素材库目录失败：%s" % exc)
        return 1
    print("已设置素材库目录：%s" % saved)
    print("提示：本地服务若正在运行，会自动读取新配置，无需重启（下次试听即生效）。")
    return 0


def diag_snapshot():
    """诊断模块所需的服务状态快照（诊断通过它获取状态，不再反向导入本模块）。"""
    port = current_port()
    state = read_state()
    listening = bool(port_open(port))
    auto_val, auto_on = autostart_status_text()
    return {"port": port, "state": state, "listening": listening,
            "owned": bool((state or {}).get("pid")) and listening,
            "tray_pid": tray_process(), "auto_val": auto_val, "auto_on": auto_on}


def diag_command(open_it=False):
    """第 23 项（一键诊断 / 反馈报告）：导出诊断报告并打印关键状态与文件路径。
    `--open` 用系统默认程序打开报告；只读采集，不改配置、不联网、不重启服务。"""
    import catalog_diag as diag
    try:
        path, summary = diag.export_report(snapshot=diag_snapshot())
    except OSError as exc:
        print("导出诊断报告失败：%s" % exc)
        return 1
    print("诊断报告已导出：%s" % path)
    for ln in summary:
        print("  " + ln)
    print("报告为纯文本（UTF-8），发反馈时可直接附上；其中含本机路径，公开前请自行检查。")
    if open_it:
        try:
            os.startfile(path)
        except OSError:
            print("（无法自动打开报告，请手动查看上面的路径）")
    return 0


def main():
    parser = argparse.ArgumentParser(description="启动、停止、重启或查看本地目录试听服务")
    parser.add_argument("action", choices=("start", "stop", "restart", "status", "lan", "tray", "autostart", "qr", "library", "diag"), nargs="?", default="start")
    parser.add_argument("switch", nargs="?", help="配合 lan / autostart 使用：on 开启，off 关闭；autostart 缺省或 status 查看状态；library 后接目录路径 / auto / status")
    parser.add_argument("--lan", action="store_true", help="以局域网模式启动（等价于 lan on）")
    parser.add_argument("--open", action="store_true", help="配合 qr：保存并打开生成的二维码 SVG；配合 diag：导出后用默认程序打开报告")
    paths.add_arguments(parser)
    parser.set_defaults(index_dir=None)
    args = parser.parse_args()
    # 后续命令通常不再传目录，查询、切换模式和重启都沿用当前会话的目录。
    if args.action in ("status", "restart", "lan", "library", "diag", "tray"):
        state = read_state()
        if own_process(state) and port_open():
            if not args.index_dir and not os.environ.get("RINGTONE_INDEX_DIR"):
                args.index_dir = state.get("index_dir")
            if not args.source_root and not os.environ.get("RINGTONE_SOURCE_ROOT"):
                args.source_root = state.get("source_override")
    paths.apply_environment(args)
    if args.action == "start":
        return start(lan=args.lan)
    if args.action == "stop":
        return stop(close_tray=True)
    if args.action == "restart":
        return stop() or start(lan=args.lan)
    if args.action == "lan":
        if args.switch in ("on", "off"):
            if not own_process() or not port_open():
                return start(lan=args.switch == "on")
            if not post_action("lan_" + args.switch):
                print("切换失败，请检查服务状态与日志。")
                return 1
            print("局域网模式已开启，手机一次性访问地址 %s" % lan_url()
                  if args.switch == "on" else "局域网模式已关闭，仅本机可访问。")
            return 0
        if args.switch == "status":
            print("switch 参数 status 仅用于 autostart；lan 请用 on / off。")
            return 2
        state = read_state()
        print("局域网模式：%s" % ("已开启" if state.get("mode") == "lan" else "已关闭"))
        return 0
    if args.action == "tray":
        return start_tray(lan=args.lan)
    if args.action == "autostart":
        if args.switch not in (None, "on", "off", "status"):
            print("autostart 只接受 on / off / status。")
            return 2
        return autostart(args.switch or "status")
    if args.action == "qr":
        return qr_command(open_it=bool(getattr(args, "open", False)))
    if args.action == "library":
        return library_command(args.switch)
    if args.action == "diag":
        return diag_command(open_it=bool(getattr(args, "open", False)))
    return status()


if __name__ == "__main__":
    sys.exit(main())
