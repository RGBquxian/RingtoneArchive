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
局域网模式默认关闭；开启后同一 Wi-Fi 下的设备都能访问，用完请执行 `lan off` 或 `stop`。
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
    return "http://%s:%d/index/catalog.html" % (lan_ip(), current_port() if port is None else int(port))


def port_open(port=None):
    """探测端口是否在监听（默认探测状态文件记录的当前端口）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((HOST, current_port() if port is None else int(port))) == 0


def read_state():
    try:
        with open(PID_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def write_state(proc, lan, port=None):
    port = current_port() if port is None else int(port)
    os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
    state = {
        "pid": proc.pid,
        "url": local_url(port),
        "mode": "lan" if lan else "local",
        "host": LAN_HOST if lan else HOST,
        "port": port,
    }
    if lan:
        state["lan_url"] = lan_url(port)
    with open(PID_FILE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)


def clear_state():
    try:
        os.remove(PID_FILE)
    except FileNotFoundError:
        pass


def own_process():
    state = read_state()
    pid = state.get("pid")
    if not isinstance(pid, int) or pid <= 0:
        return None
    return pid


def graceful_stop_service(timeout=4.0, port=None):
    """请服务主循环自行退出（POST /__service stop）。成功返回 True。
    打包版（onedir）也应走这条路：被 taskkill /F 强杀时服务来不及清理状态文件/子进程。"""
    import urllib.request
    port = current_port() if port is None else int(port)
    req = urllib.request.Request(
        "http://127.0.0.1:%d/__service" % port,
        data=json.dumps({"action": "stop"}).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
    except Exception:
        return False
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not port_open(port):
            return True
        time.sleep(0.1)
    return not port_open(port)


def stop(close_tray=False):
    """停止本地目录服务。close_tray=True 时顺带关闭托盘图标（命令行 `stop` 即“整个退出”）；
    restart / lan 切换只停服务，不动托盘。"""
    pid = own_process()
    port = current_port()
    if not pid:
        if port_open(port):
            print("端口 %d 已被其他程序占用；未强制结束未知进程。" % port)
        else:
            print("本地目录服务未运行。")
        clear_state()
    else:
        try:
            # 第 16 项（EXE 打包）：优先让对方自己退出（正常收尾才会清理 _MEI/状态），
            # 无响应再 taskkill /F。taskkill 是异步生效的，端口要等几百毫秒才释放；
            # 不等它释放的话，紧接着的 start/restart 会误判端口仍被占用。
            if not graceful_stop_service(port=port):
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                deadline = time.time() + 4.0
                while time.time() < deadline and port_open(port):
                    time.sleep(0.1)
        finally:
            clear_state()
        print("已停止本地目录服务（PID %d）。" % pid)
    if close_tray:
        had_tray = bool(tray_process())
        if had_tray:
            stop_tray(quiet=True)
            print("已关闭托盘图标。")
    return 0


def start(lan=False):
    # 第 28 项：8765 被占或上次服务记录的端口对不上时，自动选空闲端口（服务 / 状态文件 / 托盘 / 页面统一用实际端口）
    host = LAN_HOST if lan else HOST
    port = current_port()
    if port_open(port):
        pid = own_process()
        state = read_state()
        if pid:
            current = state.get("mode", "local")
            print("本地目录服务已运行（PID %d，模式：%s）：%s" % (
                pid, "局域网" if current == "lan" else "仅本机", local_url(port)))
            if (current == "lan") != lan:
                print("如需切换模式，请执行：%s lan %s" % (CLI, "on" if lan else "off"))
            return 2
    if port_open(port) or read_state():
        # 端口被其他程序占用，或残留状态文件指向的服务已不在：重新选一个空闲端口
        clear_state()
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
    write_state(proc, lan, port)
    # onedir 子进程无需解压；仍留足余量（机器忙时 WebView2 / 索引加载可能稍慢）
    deadline = time.time() + (15 if FROZEN else 3)
    while time.time() < deadline:
        if proc.poll() is not None:
            clear_state()
            print("本地目录服务启动失败，退出码：%s" % proc.returncode)
            return 1
        if port_open(port):
            if port != PORT:
                print("端口 %d 已被其他程序占用，已自动改用端口 %d。" % (PORT, port))
            print("本地目录服务已启动（PID %d）：%s" % (proc.pid, local_url(port)))
            if lan:
                print("局域网模式已开启：手机连同一 Wi-Fi 后访问 %s" % lan_url(port))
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
            print("手机访问地址：%s" % (state.get("lan_url") or lan_url(port)))
        print("素材库目录：%s（%s，%s）" % (root, "自定义" if custom else "默认", "可用" if ok else "不可用：" + err))
        return 0
    print("服务状态：未运行。")
    print("素材库目录：%s（%s，%s）" % (root, "自定义" if custom else "默认", "可用" if ok else "不可用：" + err))
    return 1


def tray_process():
    try:
        with open(TRAY_PID_FILE, encoding="utf-8") as fh:
            pid = json.load(fh).get("pid")
    except (OSError, ValueError):
        return None
    if not isinstance(pid, int) or pid <= 0:
        return None
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                                 capture_output=True, text=True, check=False).stdout
            if str(pid) not in out:
                return None
        except OSError:
            return None
    return pid


def write_tray_pid(proc):
    os.makedirs(os.path.dirname(TRAY_PID_FILE), exist_ok=True)
    with open(TRAY_PID_FILE, "w", encoding="utf-8") as fh:
        json.dump({"pid": proc.pid}, fh)


def clear_tray_pid():
    try:
        os.remove(TRAY_PID_FILE)
    except FileNotFoundError:
        pass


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
    write_tray_pid(proc)
    time.sleep(0.6)
    if proc.poll() is not None:
        clear_tray_pid()
        if not quiet:
            print("托盘启动失败（退出码 %s），请查看日志：%s" % (proc.returncode, LOG_FILE))
        return 1
    if not quiet:
        print("托盘图标已启动（PID %d）。右键任务栏托盘图标可切换局域网 / 重启 / 停止 / 退出。" % proc.pid)
    return 0


def _pid_alive(pid):
    try:
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                             capture_output=True, check=False).stdout.decode("mbcs", "replace")
    except (OSError, ValueError):
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                             capture_output=True, check=False).stdout.decode("utf-8", "replace")
    return str(pid) in out


def close_tray_window(pid=None, timeout=8.0):
    """请托盘窗口关闭（WM_CLOSE → WM_DESTROY 移除图标、PostQuitMessage 正常退出）。
    单文件 exe 必须走正常退出：taskkill /F 会留下约 176 MB 的 _MEI 解压目录。成功返回 True。"""
    if os.name != "nt":
        return False
    if not pid:
        pid = tray_process()
    try:
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        hwnd = user32.FindWindowW("RingtoneArchiveTrayWnd", None)
        if not hwnd:
            return False
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not _pid_alive(pid):
                return True
            time.sleep(0.1)
    except Exception:
        return False
    return False


def stop_tray(quiet=False):
    pid = tray_process()
    if not pid:
        clear_tray_pid()
        if not quiet:
            print("托盘图标未运行。")
        return 0
    try:
        if not close_tray_window(pid):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        clear_tray_pid()
    if not quiet:
        print("已关闭托盘图标（PID %d）。" % pid)
    return 0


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
    if not port_open():
        print("本地服务未运行；以下二维码按当前局域网 IP 生成，服务启动并开启局域网模式后即可扫码访问。")
    if FROZEN:
        # 打包后模块已内置：直接调用，不必再起一个进程
        import catalog_qr
        try:
            svg = catalog_qr.to_svg(catalog_qr.encode(target), title=target)
        except ValueError:
            print("二维码生成失败：文本过长（Byte 模式上限 120 字节）")
            return 1
    else:
        child = [SELF, QRTOOL, "--text", target]
        proc = subprocess.run(child, capture_output=True, check=False)
        if proc.returncode != 0:
            print("二维码生成失败：%s" % proc.stderr.decode("utf-8", "replace"))
            return 1
        svg = proc.stdout.decode("utf-8", "replace")
    if open_it:
        out = os.path.join(DATA_DIR, "lan_qr.svg")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(svg)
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
        print("默认目录：%s" % lib.DEFAULT_ROOT)
        if ok:
            print("目录状态：可用")
        else:
            print("目录状态：不可用 —— %s" % err)
            print("设置方法：%s library \"你的素材库路径\"" % CLI)
        return 0 if ok else 1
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


def diag_command(open_it=False):
    """第 23 项（一键诊断 / 反馈报告）：导出诊断报告并打印关键状态与文件路径。
    `--open` 用系统默认程序打开报告；只读采集，不改配置、不联网、不重启服务。"""
    import catalog_diag as diag
    try:
        path, summary = diag.export_report()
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
    args = parser.parse_args()
    if args.action == "start":
        return start(lan=args.lan)
    if args.action == "stop":
        return stop(close_tray=True)
    if args.action == "restart":
        stop()
        return start(lan=args.lan)
    if args.action == "lan":
        if args.switch == "on":
            stop()
            return start(lan=True)
        if args.switch == "off":
            stop()
            return start(lan=False)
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
