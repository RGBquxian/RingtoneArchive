# -*- coding: utf-8 -*-
"""系统托盘图标（Windows，仅 Python 标准库 + ctypes，无第三方依赖）。

用法：
  python tools/catalog_tray.py            # 托盘常驻，并确保本地服务已启动（仅本机模式）
  python tools/catalog_tray.py --lan      # 若服务未运行，则以局域网模式启动
  pythonw tools/catalog_tray.py           # 开机自启用：无控制台窗口

右键托盘图标：打开目录页 / 状态 / 开启或关闭局域网模式 / 重启 / 停止 / 查看手机访问二维码 /
复制手机访问地址 / 开机自启开关 / 退出。左键单击或双击打开目录页。
图标颜色：蓝 = 仅本机运行，橙 = 局域网模式，灰 = 服务未运行。
托盘脚本只负责界面与转发动作，服务的启停/切换复用 catalog_service.py 与页面同一套 HTTP 接口。
第 27 项起「打开目录页」优先在进程内的 WebView2 应用窗口（tools/app_window.py）里打开：
窗口关闭（X）＝收起到托盘，托盘左键/「打开目录页」还原并导航；RINGTONE_WEBVIEW2=0 或无 WebView2 支持时
回退第 26 项的 --app 独立窗口/默认浏览器。"""
import ctypes
import os
import subprocess
import sys
import urllib.request
from ctypes import wintypes

FROZEN = bool(getattr(sys, "frozen", False))
_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import catalog_paths as _paths  # noqa: E402
# 第 16/28 项（EXE 打包）：站点根目录是 _MEIPASS（onedir 的 _internal）；状态与日志写数据目录（svc.DATA_DIR）
HERE = _paths.SITE_ROOT
TOOLS = os.path.join(HERE, "tools")
if not FROZEN and TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import catalog_service as svc  # noqa: E402

# 必须在创建任何 Win32 窗口之前声明 DPI 感知：否则 125%/150% 缩放下整个窗口被系统位图拉伸，字体与页面发虚。
try:
    import app_window as _app_window
    _app_window.enable_dpi_awareness()
except Exception:
    pass

def _log_dir():
    d = svc.DATA_DIR
    os.makedirs(d, exist_ok=True)
    return d

if os.name != "nt":
    print("托盘图标仅支持 Windows。")
    sys.exit(2)

# pythonw 下没有控制台：把 stdout/stderr 指到服务日志，避免 print 报错
if sys.stdout is None or sys.stderr is None:
    _log = open(os.path.join(_log_dir(), "catalog_service.log"), "a", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = _log
    if sys.stderr is None:
        sys.stderr = _log

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
HANDLE_P = ctypes.c_void_p

user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.RegisterClassExW.argtypes = [ctypes.c_void_p]
user32.LoadIconW.restype = wintypes.HICON
user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.GetMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.TranslateMessage.argtypes = [ctypes.c_void_p]
user32.DispatchMessageW.argtypes = [ctypes.c_void_p]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.TrackPopupMenuEx.restype = ctypes.c_int
user32.TrackPopupMenuEx.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                    wintypes.HWND, ctypes.c_void_p]
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.GetCursorPos.argtypes = [ctypes.c_void_p]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.CreateIconIndirect.restype = wintypes.HICON
user32.CreateIconIndirect.argtypes = [ctypes.c_void_p]
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.EmptyClipboard.argtypes = []
user32.SetClipboardData.restype = ctypes.c_void_p
user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
user32.CloseClipboard.argtypes = []
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.SendMessageW.restype = LRESULT
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DestroyWindow.argtypes = [wintypes.HWND]
kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = HANDLE_P
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.GlobalAlloc.restype = HANDLE_P
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [HANDLE_P]
kernel32.GlobalUnlock.argtypes = [HANDLE_P]
kernel32.GlobalFree.argtypes = [HANDLE_P]
gdi32.CreateDIBSection.restype = HANDLE_P
gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), HANDLE_P, wintypes.DWORD]
gdi32.CreateBitmap.restype = HANDLE_P
gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
gdi32.DeleteObject.argtypes = [HANDLE_P]

WM_DESTROY = 0x0002
WM_TIMER = 0x0113
WM_NULL = 0x0000
WM_COPYDATA = 0x004A
WM_TRAY = 0x8001
WM_APP_UPDATE = 0x8000 + 31   # 第 31 项：后台更新检查完成 → 顶层消息循环弹气泡
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 16
WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_CONTEXTMENU = 0x0202, 0x0203, 0x0205, 0x007B
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x0002, 0x0100, 0x0080
MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0000, 0x0001, 0x0008, 0x0800

ID_OPEN, ID_OPEN_LAN, ID_LAN, ID_RESTART, ID_STOP = 1, 2, 3, 4, 5
ID_QR, ID_COPY, ID_AUTOSTART, ID_EXIT = 6, 7, 8, 9
# 第 22 项（素材库路径可配置）：托盘菜单里的素材库入口
ID_LIBRARY, ID_LIBRARY_RESET = 10, 11
# 第 23 项（一键诊断 / 反馈报告）：托盘菜单「导出诊断报告…」
ID_DIAG = 12
# 第 31 项（自动更新检查）：托盘菜单「检查更新…」/「有新版本 vX → 打开下载页」
ID_UPDATE = 13

ICON_SIZE = 32
COLORS = {
    "local": (37, 99, 235),     # 蓝：仅本机运行
    "lan": (217, 119, 6),       # 橙：局域网模式
    "off": (100, 116, 139),     # 灰：服务未运行
}


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID), ("hBalloonIcon", wintypes.HICON),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", HANDLE_P), ("hbrBackground", HANDLE_P),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
    ]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                ("hbmMask", HANDLE_P), ("hbmColor", HANDLE_P)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


def _make_icon_bits(color):
    """按 build_icons.py 的「圆角方块 + 唱片圈 + 三根声波条」在 32px 上做 4x 超采样绘制，返回 BGRA 字节。"""
    S = ICON_SIZE
    ss = 4
    W = S * ss
    r_acc, g_acc, b_acc = color[:3]
    a_acc = 255.0
    ax, ay = W / 2.0, W / 2.0
    rad = W * 0.22
    ring_r = W * 0.27
    ring_w = max(1.0, W * 0.035)
    bars = [(-0.13, 0.09), (0.0, 0.17), (0.13, 0.11)]
    bw = W * 0.045
    out = bytearray(S * S * 4)
    for y in range(S):
        for x in range(S):
            cr = cg = cb = ca = 0.0
            for sy in range(ss):
                for sx in range(ss):
                    px = x * ss + sx + 0.5
                    py = y * ss + sy + 0.5
                    # 圆角矩形判定
                    dx = max(abs(px - ax) - (W / 2.0 - rad), 0.0)
                    dy = max(abs(py - ay) - (W / 2.0 - rad), 0.0)
                    inside = (dx * dx + dy * dy) <= rad * rad
                    if not inside:
                        continue
                    r_, g_, b_, a_ = r_acc, g_acc, b_acc, 255.0
                    # 白色唱片圈
                    d = ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
                    if abs(d - ring_r) <= ring_w / 2.0:
                        r_, g_, b_ = 255.0, 255.0, 255.0
                    # 白色声波条
                    for bx, bh in bars:
                        cx = ax + W * bx
                        half_w = bw / 2.0
                        top, bot = ay - W * bh, ay + W * bh
                        if top <= py <= bot and abs(px - cx) <= half_w:
                            r_, g_, b_ = 255.0, 255.0, 255.0
                            break
                    cr += r_ * a_
                    cg += g_ * a_
                    cb += b_ * a_
                    ca += a_
            n = ss * ss
            alpha = ca / n
            idx = (y * S + x) * 4
            if alpha > 0:
                out[idx] = int(cb / ca + 0.5)
                out[idx + 1] = int(cg / ca + 0.5)
                out[idx + 2] = int(cr / ca + 0.5)
                out[idx + 3] = int(alpha + 0.5)
    return bytes(out)


def make_hicon(color):
    S = ICON_SIZE
    bits = _make_icon_bits(color)
    bih = BITMAPINFOHEADER()
    bih.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bih.biWidth = S
    bih.biHeight = -S  # top-down
    bih.biPlanes = 1
    bih.biBitCount = 32
    bih.biCompression = 0  # BI_RGB
    ppv = ctypes.c_void_p()
    hbm_color = gdi32.CreateDIBSection(None, ctypes.byref(bih), 0, ctypes.byref(ppv), None, 0)
    if not hbm_color or not ppv.value:
        return None
    ctypes.memmove(ppv.value, bits, len(bits))
    mask_buf = (ctypes.c_ubyte * (S * 4))()  # 1bpp 掩码全 0：用 alpha 通道
    hbm_mask = gdi32.CreateBitmap(S, S, 1, 1, ctypes.byref(mask_buf))
    ii = ICONINFO()
    ii.fIcon = True
    ii.hbmMask = hbm_mask
    ii.hbmColor = hbm_color
    hicon = user32.CreateIconIndirect(ctypes.byref(ii))
    gdi32.DeleteObject(hbm_color)
    gdi32.DeleteObject(hbm_mask)
    return hicon


def clipboard_set(text):
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        data = (text + "\0").encode("utf-16-le")
        handle = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        if not handle:
            return False
        ptr = kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(13, handle):  # CF_UNICODETEXT
            kernel32.GlobalFree(handle)
            return False
        return True
    finally:
        user32.CloseClipboard()


def open_url(url):
    """打开目录页：第 26 项起优先用 exe_entry 的 --app 独立窗口（与双击默认动作一致），找不到 Chromium 回退系统默认浏览器。
    环境变量 RINGTONE_NO_BROWSER=1 时不打开任何程序只打印地址（无人值守/自测用）；RINGTONE_APP_WINDOW=0 时禁用 --app 窗口。"""
    if (os.environ.get("RINGTONE_NO_BROWSER") or "").strip():
        print("目录页：%s（RINGTONE_NO_BROWSER 已设置，未打开浏览器）" % url)
        return
    try:
        import exe_entry
        if exe_entry._find_chromium() and (os.environ.get("RINGTONE_APP_WINDOW") or "").strip().lower() not in ("0", "off", "false", "no"):
            exe_entry._browser(url)
            return
    except Exception:
        pass
    try:
        os.startfile(url)
    except OSError:
        pass


def post_service(action, timeout=4.0):
    """调用页面同一套本地服务接口（/__service），随后等端口重新可用（第 28 项：用状态文件里的实际端口）。"""
    import time
    port = svc.current_port()
    if not svc.post_action(action, port, timeout):
        return False
    if action == "stop":
        deadline = time.time() + 4
        while time.time() < deadline and svc.port_open(port):
            time.sleep(0.15)
        return True
    deadline = time.time() + 5
    while time.time() < deadline:
        if svc.port_open(svc.current_port()):
            return True
        time.sleep(0.15)
    return False


class Tray(object):
    def __init__(self, lan=False):
        self.lan = lan
        self.hwnd = None
        self.icons = {}
        self.nid = None
        self.class_name = "RingtoneArchiveTrayWnd"
        self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._proc = WNDPROC(self._wndproc)
        # 第 27 项：应用窗口（WebView2）宿主；窗口相关的 COM 调用一律放到消息循环顶层（_pump_app），
        # 不在窗口过程回调里直接调，避免 WebView2 同步回灌消息造成 ctypes 回调重入。
        self._app = None
        self._in_proc = False
        self._pending_app = None
        self._hidden_notice = False
        self._update = None           # 第 31 项：最近一次更新检查结果（有新版本时供菜单/气泡使用）

    # ---------- 状态 ----------
    def snapshot(self):
        state = svc.read_state()
        port = svc.current_port()
        running = svc.port_open(port)
        owned = running and bool(svc.own_process(state))
        mode = state.get("mode", "local") if owned else None
        return {"running": running, "owned": owned, "mode": mode, "state": state, "port": port}

    def tooltip(self, snap):
        if not snap["running"]:
            return "系统铃声档案馆 · 服务未运行"
        if not snap["owned"]:
            return "系统铃声档案馆 · 端口 %d 被其他程序占用" % snap.get("port", svc.PORT)
        if snap["mode"] == "lan":
            url = svc.lan_url(snap.get("port"))
            return "系统铃声档案馆 · 局域网模式 · %s" % url
        return "系统铃声档案馆 · 仅本机运行（端口 %d）" % snap.get("port", svc.PORT)

    def icon_key(self, snap):
        if not snap["running"] or not snap["owned"]:
            return "off"
        return "lan" if snap["mode"] == "lan" else "local"

    # ---------- 托盘图标 ----------
    def add_icon(self):
        snap = self.snapshot()
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self.icons[self.icon_key(snap)]
        nid.szTip = self.tooltip(snap)[:127]
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        self.nid = nid

    def refresh(self, notify_text=None, notify_title="系统铃声档案馆"):
        snap = self.snapshot()
        if self.nid is None:
            return
        self.nid.uFlags = NIF_ICON | NIF_TIP
        self.nid.hIcon = self.icons[self.icon_key(snap)]
        self.nid.szTip = self.tooltip(snap)[:127]
        if notify_text:
            self.nid.uFlags |= NIF_INFO
            self.nid.szInfo = notify_text[:255]
            self.nid.szInfoTitle = notify_title[:63]
            self.nid.dwInfoFlags = 0x00000001  # NIIF_INFO
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self.nid))
        self.nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self.nid.szInfo = ""
        return snap

    # ---------- 第 27 项：应用窗口（WebView2） ----------
    def _app_host(self):
        """懒加载应用窗口宿主（app_window.WindowHost）：与托盘同一线程同一消息循环。"""
        if self._app is None:
            try:
                import app_window as aw
            except Exception:
                return None
            self._app = aw.WindowHost(fallback=open_url, on_hidden=self._on_app_hidden)
        return self._app

    def _on_app_hidden(self):
        # 用户点了窗口右上角 X：窗口隐藏到托盘（在窗口过程回调里，只记标记，气泡在 _pump_app 里弹）
        self._hidden_notice = True

    def _page_url(self):
        snap = self.snapshot()
        if snap["running"]:
            return snap["state"].get("url") or svc.local_url(snap.get("port"))
        return "file:///" + os.path.join(_paths.index_dir(), "catalog.html").replace("\\", "/")

    def open_app(self, url):
        """在应用窗口里打开 url：首次创建窗口，已隐藏则还原并导航；窗口不可用（开关禁用/无运行时/启动失败）回退 open_url。"""
        if self._in_proc:
            # 正处在窗口过程里（左键/菜单）：留给消息循环顶层执行
            self._pending_app = url
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
            return
        self._open_app_now(url)

    def _open_app_now(self, url):
        host = self._app_host()
        if host is not None and host.show(url):
            return
        # 第 26 项路径：RINGTONE_WEBVIEW2=0 / 无 WebView2 运行时 / 同步启动失败
        open_url(url)

    def _pump_app(self):
        """消息循环顶层（DispatchMessage 返回后）调用：处理窗口延迟操作、沙箱兼容重试/回退、挂起请求。"""
        try:
            host = self._app
            if host is not None:
                if host.app is not None:
                    host.app.flush()
                host.poll()
            if self._hidden_notice:
                self._hidden_notice = False
                self.refresh("目录页窗口已收起到托盘：点击托盘图标可重新打开", "系统铃声档案馆")
            if self._pending_app is not None:
                url = self._pending_app
                self._pending_app = None
                self._open_app_now(url)
        except Exception:
            pass

    # ---------- 第 31 项：自动更新检查（GitHub Releases；失败/离线静默） ----------
    def _update_check_bg(self):
        """托盘启动后在后台线程查一次更新；有新版本时 PostMessage 让消息循环弹气泡提示。"""
        try:
            import catalog_update
            info = catalog_update.check_update()
            if info.get("ok") and info.get("has_update"):
                self._update = info
                if self.hwnd:
                    user32.PostMessageW(self.hwnd, WM_APP_UPDATE, 0, 0)
        except Exception:
            pass

    def do_update(self):
        """菜单「检查更新…」/「打开下载页」：已知有新版本直接打开下载页；否则立即重查并反馈。"""
        info = self._update
        if not (info and info.get("ok") and info.get("has_update")):
            try:
                import catalog_update
                info = catalog_update.check_update(force=True)
            except Exception as exc:
                info = {"ok": False, "error": str(exc)}
        if info.get("ok") and info.get("has_update") and info.get("url"):
            self._update = info
            self.refresh("发现新版本 v%s（当前 v%s）：已打开下载页" % (info.get("latest"), info.get("current")), "系统铃声档案馆 · 更新")
            open_url(info.get("url"))
        elif info.get("ok"):
            self.refresh("已是最新版本（v%s）" % info.get("current", ""), "系统铃声档案馆 · 更新")
        else:
            self.refresh("检查更新失败：%s" % (info.get("error") or "网络不可用"), "系统铃声档案馆 · 更新")

    # ---------- 动作 ----------
    def open_page(self):
        self.open_app(self._page_url())

    def open_qr(self):
        snap = self.snapshot()
        if not snap["running"]:
            self.ensure_service()
            snap = self.snapshot()
        self.open_app((snap["state"].get("url") or svc.local_url(snap.get("port"))) + "#svc=1")

    def ensure_service(self):
        snap = self.snapshot()
        if snap["owned"]:
            # 端口上运行的就是我们自己的服务（状态文件里的 PID 对应）：需要时切局域网模式
            if self.lan and snap["mode"] != "lan":
                post_service("lan_on")
            return
        svc.start(lan=self.lan)

    # ---------- 第 22 项：素材库目录 ----------
    def library_status(self):
        """返回 (root, custom, ok, err)：与页面服务面板同一份配置（library.json）。"""
        root, custom = svc.lib.configured_root()
        ok, err = svc.lib.check_root(root)
        return root, custom, ok, err

    def do_library(self):
        root, custom, ok, err = self.library_status()
        if not ok:
            self.refresh("素材库目录不可用：%s\n页面服务面板或右键菜单可重新设置" % err)
        initial = root if ok else ""
        if not initial:
            default_root = _paths.default_source()
            if os.path.isdir(default_root):
                initial = default_root
        path, dlg_err = svc.lib.pick_folder(title="选择铃声素材库根目录（包含各品牌子文件夹）", initial=initial)
        if dlg_err:
            self.refresh("无法打开文件夹选择窗口：%s\n可在页面服务面板或命令行 library 里手动设置" % dlg_err)
            return
        if not path:
            return  # 用户取消
        path = svc.lib.normalize(path)
        nok, nerr = svc.lib.check_root(path)
        if not nok:
            self.refresh("素材库目录无效：%s" % nerr)
            return
        try:
            saved = svc.lib.save_root(path)
        except OSError as exc:
            self.refresh("保存素材库目录失败：%s" % exc)
            return
        # 运行中的服务每次试听都会读取 library.json，无需重启即可生效（下一次试听用新目录）
        self.refresh("素材库目录已设为：%s" % saved)

    # ---------- 第 23 项：一键诊断 / 反馈报告 ----------
    def do_diag(self):
        """导出诊断报告到 <数据目录>\\catalog_diag_YYYYMMDD-HHMM.txt，并尝试用默认程序打开。
        只读采集：不改配置、不重启服务、不联网；失败用气泡提示。"""
        try:
            import catalog_diag as diag
            path, summary = diag.export_report(snapshot=svc.diag_snapshot())
        except Exception as exc:
            self.refresh("导出诊断报告失败：%s" % exc)
            return
        self.refresh("诊断报告已导出：%s\n（关键状态：%s）" % (os.path.basename(path), summary[0] if summary else ""))
        try:
            os.startfile(path)
        except OSError:
            pass

    def do_action(self, cmd):
        snap = self.snapshot()
        if cmd == ID_OPEN:
            self.open_page()
        elif cmd == ID_OPEN_LAN:
            self.open_app(svc.lan_url(snap.get("port")))
        elif cmd == ID_LAN:
            if not snap["owned"]:
                if svc.start(lan=True):
                    self.refresh("局域网切换失败，请检查服务日志")
                    return
                self.refresh("局域网模式已开启：手机同 Wi-Fi 扫码或访问 " + (svc.lan_url()))
            elif snap["mode"] == "lan":
                if post_service("lan_off"):
                    self.refresh("已关闭局域网模式（回到仅本机）")
                else:
                    self.refresh("切换失败，请查看服务日志")
            else:
                if post_service("lan_on"):
                    st = svc.read_state()
                    self.refresh("局域网模式已开启：" + (svc.lan_url(st.get("port"))))
                else:
                    self.refresh("切换失败，请查看服务日志")
        elif cmd == ID_RESTART:
            ok = post_service("restart") if snap["owned"] else not (svc.stop() or svc.start(lan=False))
            self.refresh("服务已重启" if ok else "重启失败，请查看服务日志")
        elif cmd == ID_STOP:
            rc = svc.stop()
            self.refresh("停止失败，请查看服务日志" if rc else "本地服务已停止（托盘仍在，可随时再启动）")
        elif cmd == ID_QR:
            self.open_qr()
        elif cmd == ID_COPY:
            url = svc.lan_url(snap.get("port"))
            if clipboard_set(url):
                self.refresh("已复制手机访问地址：" + url)
            else:
                self.refresh("复制失败，请在页面状态面板里手动复制")
        elif cmd == ID_AUTOSTART:
            _, on = svc.autostart_status_text()
            svc.autostart("off" if on else "on")
            self.refresh("开机自启已%s" % ("关闭" if on else "开启（登录后托盘常驻并自动启动服务）"))
        elif cmd in (ID_LIBRARY, ID_LIBRARY_RESET) and os.environ.get("RINGTONE_SOURCE_ROOT"):
            self.refresh("本次启动已指定素材库，去掉 --source-root 或环境变量后重启即可修改设置。")
        elif cmd == ID_LIBRARY:
            self.do_library()
        elif cmd == ID_LIBRARY_RESET:
            try:
                svc.lib.reset_root()
            except OSError as exc:
                self.refresh("恢复默认素材库目录失败：%s" % exc)
                return
            root, custom, ok, err = self.library_status()
            if ok:
                self.refresh("已恢复默认素材库目录：%s" % root)
            else:
                self.refresh("已恢复默认目录，但当前不可用：%s" % err)
        elif cmd == ID_DIAG:
            self.do_diag()
        elif cmd == ID_UPDATE:
            self.do_update()
        elif cmd == ID_EXIT:
            if svc.stop():
                self.refresh("停止失败，托盘保留，请查看服务日志")
                return
            if self.nid is not None:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.nid))
                self.nid = None
            user32.DestroyWindow(self.hwnd) if self.hwnd else user32.PostQuitMessage(0)

    # ---------- 右键菜单 ----------
    def show_menu(self):
        snap = self.snapshot()
        _, autostart_on = svc.autostart_status_text()
        menu = user32.CreatePopupMenu()
        running, owned, mode = snap["running"], snap["owned"], snap["mode"]
        if not running:
            status = "状态：服务未运行"
        elif not owned:
            status = "状态：端口 %d 被其他程序占用" % snap.get("port", svc.PORT)
        elif mode == "lan":
            status = "状态：运行中 · 局域网模式"
        else:
            status = "状态：运行中 · 仅本机"
        user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, 0, status)
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_OPEN, "打开目录页" + ("" if running else "（离线浏览）"))
        if mode == "lan":
            user32.AppendMenuW(menu, MF_STRING, ID_OPEN_LAN, "打开手机访问地址（本机浏览器）")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        if mode == "lan":
            user32.AppendMenuW(menu, MF_STRING, ID_LAN, "关闭局域网模式")
        else:
            user32.AppendMenuW(menu, MF_STRING, ID_LAN, "开启局域网模式" if running else "以局域网模式启动")
        user32.AppendMenuW(menu, (MF_STRING if owned else MF_STRING | MF_GRAYED), ID_RESTART, "重启服务")
        user32.AppendMenuW(menu, (MF_STRING if owned else MF_STRING | MF_GRAYED), ID_STOP, "停止服务")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_QR, "显示手机访问二维码")
        user32.AppendMenuW(menu, (MF_STRING if mode == "lan" else MF_STRING | MF_GRAYED), ID_COPY, "复制手机访问地址")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        lib_root, lib_custom, lib_ok, lib_err = self.library_status()
        if lib_ok:
            lib_label = "素材库目录：%s%s" % (lib_root if len(lib_root) <= 30 else "…" + lib_root[-29:], "（自定义）" if lib_custom else "（默认）")
        else:
            lib_label = "素材库目录：不可用（%s）" % (lib_err or "目录无效")
        user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, 0, lib_label[:120])
        locked = bool(os.environ.get("RINGTONE_SOURCE_ROOT"))
        user32.AppendMenuW(menu, MF_STRING | (MF_GRAYED if locked else 0), ID_LIBRARY,
                           "本次启动已指定素材库" if locked else "选择素材库目录…")
        user32.AppendMenuW(menu, MF_STRING | (MF_GRAYED if locked or not lib_custom else 0),
                           ID_LIBRARY_RESET, "恢复默认素材库目录")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_DIAG, "导出诊断报告…")
        if self._update and self._update.get("ok") and self._update.get("has_update"):
            update_label = "有新版本 v%s → 打开下载页" % self._update.get("latest")
        else:
            update_label = "检查更新…"
        user32.AppendMenuW(menu, MF_STRING, ID_UPDATE, update_label)
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if autostart_on else 0), ID_AUTOSTART, "开机自启（登录后自动启动）")
        user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "退出托盘并停止服务")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenuEx(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, self.hwnd, None)
        user32.DestroyMenu(menu)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        if cmd:
            try:
                self.do_action(cmd)
            except Exception as exc:  # 托盘不能因为单次动作异常退出
                self.refresh("操作失败：%s" % exc)
            self.refresh()

    # ---------- 窗口过程 ----------
    def _wndproc(self, hwnd, msg, wparam, lparam):
        self._in_proc = True
        try:
            return self._wndproc_inner(hwnd, msg, wparam, lparam)
        finally:
            self._in_proc = False

    def _wndproc_inner(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_COPYDATA:
                # 第 27 项：exe_entry / 再次双击 通过 WM_COPYDATA 请托盘打开（创建/还原）应用窗口并导航
                try:
                    import app_window as aw
                    cds = ctypes.cast(lparam, ctypes.POINTER(aw.COPYDATASTRUCT)).contents
                    if cds.dwData == aw.CDS_TRAY_OPEN:
                        url = aw._read_copy_url(lparam) or self._page_url()
                        self._pending_app = url
                        user32.PostMessageW(hwnd, WM_NULL, 0, 0)
                        return 1
                except Exception:
                    pass
                return 0
            if msg == WM_TRAY:
                ev = lparam & 0xFFFF
                if ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self.show_menu()
                    return 0
                if ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.open_page()
                    return 0
            elif msg == WM_TIMER:
                self.refresh()
                return 0
            elif msg == WM_APP_UPDATE:
                info = self._update
                if info and info.get("ok") and info.get("has_update"):
                    self.refresh("发现新版本 v%s（当前 v%s），右键托盘菜单可打开下载页；目录页顶部也有提示"
                                 % (info.get("latest"), info.get("current")), "系统铃声档案馆 · 有新版本")
                return 0
            elif msg == self.taskbar_created and msg != 0:
                if self.nid is not None:
                    shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.nid))
                return 0
            elif msg == WM_DESTROY:
                if self.nid is not None:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.nid))
                    self.nid = None
                for icon in self.icons.values():
                    if icon:
                        user32.DestroyIcon(icon)
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self):
        hinst = kernel32.GetModuleHandleW(None)
        for key, color in COLORS.items():
            self.icons[key] = make_hicon(color)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = self.class_name
        user32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, self.class_name, "系统铃声档案馆托盘", 0, 0, 0, 0, 0,
                                           None, None, hinst, None)
        if not self.hwnd:
            return 1
        self.add_icon()
        user32.SetTimer(self.hwnd, 1, 1200, None)
        self.ensure_service()
        self.refresh()
        try:
            import threading
            threading.Thread(target=self._update_check_bg, name="ra-update-check", daemon=True).start()
        except Exception:
            pass
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
            self._pump_app()
        # 消息循环结束（退出托盘）：顶层销毁应用窗口与 WebView2
        try:
            if self._app is not None:
                self._app.close()
        except Exception:
            pass
        return 0


def main():
    import argparse
    parser = argparse.ArgumentParser(description="运行铃声目录托盘")
    parser.add_argument("--lan", action="store_true")
    args = _paths.add_arguments(parser).parse_args()
    _paths.apply_environment(args)
    lan = args.lan
    # 单实例：已有托盘在跑就直接退出
    mutex = kernel32.CreateMutexW(None, True, "Local\\RingtoneArchiveTray")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        print("托盘图标已在运行。")
        return 0
    import catalog_access
    app = Tray(lan=lan)
    state = svc.process.identity(__file__, "tray")
    catalog_access.write_record(svc.TRAY_PID_FILE, state)
    try:
        return app.run()
    finally:
        svc._clear_record(svc.TRAY_PID_FILE, state)


if __name__ == "__main__":
    sys.exit(main())
