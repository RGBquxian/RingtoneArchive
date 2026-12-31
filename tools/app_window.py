# -*- coding: utf-8 -*-
"""第 27 项（独立应用窗口 WebView2）：Win32 顶层窗口 + WebView2 控件加载现有目录页。

纯标准库 + ctypes（不依赖 pywebview / pythonnet / comtypes）；唯一外部文件是微软 WebView2 SDK 的
x64 WebView2Loader.dll（tools/webview2/，随项目分发，见同目录 LICENSE.txt / NOTICE.txt）。
WebView2 运行时（Evergreen Runtime，Win10/11 通常已随 Edge 安装）由 Loader 自动定位。

接入方式：
  WindowHost（托盘进程内嵌，catalog_tray.py 使用）：
      在托盘自己的消息循环里按需创建窗口（主线程必须一致，WebView2 要求 STA 线程）；
      host.show(url) 创建或还原窗口并导航；关闭窗口（X）= 隐藏到托盘；托盘「退出」时 host.close()。
      初始化失败（运行时缺失/被策略禁用）时置 failed 并写状态文件，由托盘回退第 26 项的 --app 窗口/默认浏览器。
  AppWindow 独立进程模式（调试/自测）：python tools/app_window.py --url <url> [--exit-on-close]
      自己跑 GetMessage 循环，退出码 0 正常、3 表示 WebView2 不可用（调用方可回退）。
  跨进程控制：exe_entry / 再次双击 用 find_window() / activate_existing(url) / send_open_to_tray(url)；
      窗口侧在 WM_COPYDATA 里收到 URL → 还原并导航。

行为（与 task_plan 第 27 项一致）：
  · 窗口标题跟随页面标题（add_DocumentTitleChanged → get_DocumentTitle → SetWindowTextW），
    初始标题「系统铃声合集 · 目录浏览」；
  · 图标：冻结 exe 用随包打包的多尺寸 .ico；源码运行从 index/icon-512.png 生成缓存 .ico（有 Pillow 时）；
  · 窗口位置/大小/最大化记忆：<数据目录>\\app_window.json（打包版 %LOCALAPPDATA%\\RingtoneArchive\\，源码运行 .workbuddy\\），启动时校验是否还在屏内；
  · 关闭窗口（X）＝隐藏到托盘（不销毁 WebView2，页面状态保留、再打开瞬间恢复）；
  · 单实例：窗口类名 RingtoneArchiveAppWnd；
  · 状态栏、右键菜单、Ctrl+滚轮缩放、F12 开发者工具默认关闭；页面外部链接交给系统默认浏览器；
  · 环境变量：RINGTONE_WEBVIEW2=0/off/false/no 或 RINGTONE_APP_WINDOW=0 禁用本模块（调用方回退第 26 项）；
    RINGTONE_NO_BROWSER=1 不创建窗口（只打印地址）；RINGTONE_APP_DEBUG=1 写调试日志并保留 F12；
    RINGTONE_WEBVIEW2_DATA=<目录> 改 WebView2 用户数据目录（自测用）；RINGTONE_APP_GEOM=<文件> 改几何记忆文件。
"""
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes

FROZEN = bool(getattr(sys, "frozen", False))
_TOOLS_SELF = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_SELF not in sys.path:
    sys.path.insert(0, _TOOLS_SELF)
import catalog_paths as _paths  # noqa: E402
HERE = _paths.SITE_ROOT
DATA_ROOT = _paths.DATA_ROOT
DATA_DIR = _paths.DATA_DIR
TOOLS = os.path.join(HERE, "tools")
if not FROZEN and TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

WINDOW_CLASS = "RingtoneArchiveAppWnd"
TRAY_WINDOW_CLASS = "RingtoneArchiveTrayWnd"
WINDOW_TITLE = "系统铃声合集 · 目录浏览"
APP_TITLE = "系统铃声档案馆"
WM_APP = 0x8000
WM_APP_ACTIVATE = WM_APP + 0x27      # 显示/还原窗口并置前
WM_APP_HIDE = WM_APP + 0x28          # 隐藏到托盘
WM_APP_EXIT = WM_APP + 0x29          # 真正退出（销毁窗口）
WM_COPYDATA = 0x004A
CDS_WINDOW_NAV = 0x2701              # WM_COPYDATA.dwData：窗口导航到 lpData（UTF-16 URL）
CDS_TRAY_OPEN = 0x2702               # WM_COPYDATA.dwData：发给托盘窗口，请打开（创建/还原）应用窗口并导航

DEFAULT_W = 1120
DEFAULT_H = 760
MIN_W = 640
MIN_H = 440


def _env_flag(name):
    return (os.environ.get(name) or "").strip().lower() in ("1", "on", "true", "yes")


def _env_off(name):
    return (os.environ.get(name) or "").strip().lower() in ("0", "off", "false", "no")


def _log(msg):
    """调试日志写到 <数据目录>\\app_window.log（只在 RINGTONE_APP_DEBUG 时启用，失败忽略）。"""
    if not _env_flag("RINGTONE_APP_DEBUG"):
        return
    try:
        d = DATA_DIR
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "app_window.log"), "a", encoding="utf-8") as fh:
            fh.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
    except Exception:
        pass


def _out(text):
    """往 stdout 写一行（--window 缺省无控制台/被重定向时静默忽略）。"""
    try:
        if sys.stdout is None:
            return
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def webview2_enabled():
    """RINGTONE_WEBVIEW2=0 或 RINGTONE_APP_WINDOW=0 时禁用 WebView2 应用窗口（回退第 26 项的 --app / 默认浏览器）。"""
    return not (_env_off("RINGTONE_WEBVIEW2") or _env_off("RINGTONE_APP_WINDOW"))


def no_browser():
    """RINGTONE_NO_BROWSER=1：不打开任何窗口/浏览器（只由调用方打印地址）。"""
    return _env_flag("RINGTONE_NO_BROWSER")


def enable_dpi_awareness():
    """在创建任何窗口前声明按显示器 DPI 感知，避免 125% / 150% 等系统缩放下整个窗口被位图拉伸导致字体和页面模糊。
    优先 PerMonitorV2，其次 PerMonitor，最后 System DPI Aware；重复调用或已设置时返回 False，不影响运行。"""
    if os.name != "nt":
        return False
    try:
        fn = ctypes.windll.user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_bool
        bits = ctypes.sizeof(ctypes.c_void_p) * 8
        if fn(ctypes.c_void_p((-4) & ((1 << bits) - 1))):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return True
    except Exception:
        pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:  # PROCESS_PER_MONITOR_DPI_AWARE
            return True
    except Exception:
        pass
    try:
        return bool(ctypes.windll.user32.SetProcessDPIAware())
    except Exception:
        return False


def _dpi_scale():
    """主屏缩放倍率（96 DPI = 1.0）。几何文件与窗口尺寸按 96 DPI 逻辑像素保存，创建/读取窗口时再换算为物理像素。"""
    if os.name != "nt" or user32 is None:
        return 1.0
    dpi = 0
    try:
        fn = user32.GetDpiForSystem  # Win10 1607+
        fn.restype = wintypes.UINT
        fn.argtypes = []
        dpi = int(fn())
    except Exception:
        dpi = 0
    if not dpi:
        try:
            gdi32 = ctypes.WinDLL("gdi32")
            gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
            gdi32.GetDeviceCaps.restype = ctypes.c_int
            user32.GetDC.restype = wintypes.HDC
            user32.GetDC.argtypes = [wintypes.HWND]
            user32.ReleaseDC.restype = ctypes.c_int
            user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
            dc = user32.GetDC(None)
            if dc:
                dpi = int(gdi32.GetDeviceCaps(dc, 88))  # LOGPIXELSX
                user32.ReleaseDC(None, dc)
        except Exception:
            dpi = 0
    try:
        return max(1.0, min(4.0, (dpi or 96) / 96.0))
    except Exception:
        return 1.0


# ---------------------------------------------------------------------------
# Win32 / COM 基础声明
# ---------------------------------------------------------------------------
if os.name == "nt":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
else:  # 仅 Windows；占位避免导入时报错（调用 run/start 会返回失败）
    user32 = kernel32 = shell32 = ole32 = None

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
HANDLE_P = ctypes.c_void_p
HRESULT = ctypes.c_long

WM_DESTROY = 0x0002
WM_SIZE = 0x0005
WM_SETFOCUS = 0x0007
WM_CLOSE = 0x0010
WM_TIMER = 0x0113
WM_GETMINMAXINFO = 0x0024
WM_SETICON = 0x0080
WM_KEYDOWN = 0x0100
WM_DESTROY_LAST = 0x0082
SW_SHOW, SW_SHOWNA, SW_RESTORE, SW_SHOWMAXIMIZED, SW_HIDE = 5, 8, 9, 3, 0
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_CLIPCHILDREN = 0x02000000
WS_EX_APPWINDOW = 0x00040000
CS_HREDRAW, CS_VREDRAW = 0x0002, 0x0001
COLOR_WINDOW = 5
ICON_SMALL, ICON_BIG = 0, 1
SPI_GETWORKAREA = 0x0030
VK_F5 = 0x74
VK_F12 = 0x7B
SM_CXICON, SM_CYICON, SM_CXSMICON, SM_CYSMICON = 11, 12, 49, 50
IDI_APPLICATION = 32512

if os.name == "nt":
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
    user32.LoadCursorW.restype = HANDLE_P
    user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadImageW.restype = HANDLE_P
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int,
                                  ctypes.c_int, wintypes.UINT]
    user32.SendMessageW.restype = LRESULT
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.c_void_p]
    user32.DispatchMessageW.argtypes = [ctypes.c_void_p]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.AllowSetForegroundWindow.restype = wintypes.BOOL
    user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    user32.IsIconic.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsZoomed.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowPlacement.restype = wintypes.BOOL
    user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.SetWindowTextW.restype = wintypes.BOOL
    user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.SetFocus.restype = wintypes.HWND
    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD
    user32.MsgWaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.c_void_p, wintypes.BOOL,
                                                 wintypes.DWORD, wintypes.DWORD]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    ole32.OleInitialize.restype = HRESULT
    ole32.OleInitialize.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", HANDLE_P), ("hbrBackground", HANDLE_P),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
    ]


class MINMAXINFO(ctypes.Structure):
    _fields_ = [("ptReserved", wintypes.POINT), ("ptMaxSize", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("ptMinTrackSize", wintypes.POINT), ("ptMaxTrackSize", wintypes.POINT)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wintypes.DWORD), ("lpData", ctypes.c_void_p)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_str(cls, s):
        s = s.strip().strip("{}")
        parts = s.split("-")
        g = cls()
        g.Data1 = int(parts[0], 16)
        g.Data2 = int(parts[1], 16)
        g.Data3 = int(parts[2], 16)
        b = bytes.fromhex(parts[3] + parts[4])
        for i in range(8):
            g.Data4[i] = b[i]
        return g

    def same(self, other):
        return (self.Data1 == other.Data1 and self.Data2 == other.Data2 and self.Data3 == other.Data3
                and bytes(self.Data4) == bytes(other.Data4))


GUID_IUNKNOWN = GUID.from_str("{00000000-0000-0000-C000-000000000046}")

# WebView2 接口 IID（WebView2 SDK 1.0.4402.50 的 WebView2.h）
IID_ENV = "{b96d755e-0319-4e92-a296-23436f46a1fc}"                  # ICoreWebView2Environment
IID_CONTROLLER = "{4d00c0d1-9434-4eb6-8078-8697a560334f}"           # ICoreWebView2Controller
IID_WEBVIEW = "{76eceacb-0462-4d94-ac83-423a6793775e}"              # ICoreWebView2
IID_ENV_HANDLER = "{4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d}"          # CreateCoreWebView2EnvironmentCompletedHandler
IID_CTRL_HANDLER = "{6c4819f3-c9b7-4260-8127-c9f5bde7f68c}"         # CreateCoreWebView2ControllerCompletedHandler
IID_NEWWIN_HANDLER = "{d4c185fe-c81c-4989-97af-2d3fa7ab5651}"       # NewWindowRequestedEventHandler
IID_TITLE_HANDLER = "{f5f2b923-953e-4042-9f95-f3a118e1afd4}"        # DocumentTitleChangedEventHandler
IID_NAVSTART_HANDLER = "{9adbe429-f36d-432b-9ddc-f8881fbd76e3}"     # NavigationStartingEventHandler
IID_NAVCOMPLETE_HANDLER = "{d33a35bf-1c49-4f98-93ab-006e0533fe1c}"  # NavigationCompletedEventHandler
IID_PROCESSFAILED_HANDLER = "{79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1}"  # ProcessFailedEventHandler
IID_WINDOWCLOSE_HANDLER = "{5c19e9e0-092f-486b-affa-ca8231913039}"  # WindowCloseRequestedEventHandler
IID_SCRIPT_HANDLER = "{49511172-cc67-4bca-9923-137112f4c4cc}"      # ExecuteScriptCompletedHandler

# 接口方法 vtable 索引（0-2 为 IUnknown 的 QueryInterface/AddRef/Release，索引 = 3 + 头文件里的方法序号）
ENV_CREATE_CONTROLLER = 3
CTRL_PUT_ISVISIBLE = 4
CTRL_PUT_BOUNDS = 6
CTRL_PUT_ZOOM = 8
CTRL_MOVE_FOCUS = 12
CTRL_CLOSE = 24
CTRL_GET_WEBVIEW = 25
WV_GET_SETTINGS = 3
WV_NAVIGATE = 5
WV_ADD_NAV_STARTING = 7
WV_ADD_NAV_COMPLETED = 15
WV_ADD_PROCESS_FAILED = 25
WV_EXECUTE_SCRIPT = 29
WV_RELOAD = 31
WV_ADD_NEW_WINDOW = 44
WV_ADD_DOC_TITLE = 46
WV_GET_DOC_TITLE = 48
WV_OPEN_DEVTOOLS = 51
WV_ADD_WINDOW_CLOSE = 59
SET_PUT_STATUS_BAR = 10
SET_PUT_DEVTOOLS = 12
SET_PUT_CONTEXT_MENUS = 14
SET_PUT_ZOOM_CONTROL = 18
SET_PUT_BUILTIN_ERROR = 20
NW_GET_URI = 3
NW_PUT_HANDLED = 6
CTRL_MOVE_FOCUS_PROGRAMMATIC = 0
SERVICE_PORT = 8765   # 默认端口（第 28 项起本机服务可能改用空闲端口；判定见 _is_local_service_url）


# ---------------------------------------------------------------------------
# 最小 COM 辅助：按 vtable 索引调用方法 / 实现回调接口
# ---------------------------------------------------------------------------
class _ComObj(ctypes.Structure):
    """COM 对象头：第一个机器字是 vtable 指针。"""
    _fields_ = [("lpVtbl", ctypes.c_void_p)]


class ComHandler(object):
    """实现一个 COM 回调接口（IUnknown + 单个 Invoke）。

    handler = ComHandler(IID_xxx, invoke_fn, extra_argtypes=[...])
    invoke_fn(handler, *args) 接收去掉 this 后的 Invoke 参数，返回 HRESULT。
    把这个对象传进 COM 方法时用 handler.ptr()；对象须存活到回调结束（WebView2 回调通过
    AddRef 持有引用，Python 侧在 self._handlers 里同时保留）。Release 不会释放本对象（由 Python 持有）。
    """
    INVOKE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def __init__(self, iid, invoke_fn, extra_argtypes=()):
        self.iid = GUID.from_str(iid)
        self._invoke_fn = invoke_fn
        self._invoke_proto = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *list(extra_argtypes))
        self._invoke_cb = self._invoke_proto(self._invoke_trampoline)
        self._qi_type = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        self._ref_type = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
        self._qi_cb = self._qi_type(self._qi)
        self._addref_cb = self._ref_type(self._addref)
        self._release_cb = self._ref_type(self._release)
        self._refcount = 1
        self._vtable = (ctypes.c_void_p * 4)(
            ctypes.cast(self._qi_cb, ctypes.c_void_p).value,
            ctypes.cast(self._addref_cb, ctypes.c_void_p).value,
            ctypes.cast(self._release_cb, ctypes.c_void_p).value,
            ctypes.cast(self._invoke_cb, ctypes.c_void_p).value,
        )
        self._obj = _ComObj()
        self._obj.lpVtbl = ctypes.cast(self._vtable, ctypes.c_void_p)

    def ptr(self):
        return ctypes.byref(self._obj)

    def addr(self):
        return ctypes.addressof(self._obj)

    def _qi(self, this, riid, ppv):
        try:
            got = ctypes.cast(riid, ctypes.POINTER(GUID)).contents
            if got.same(self.iid) or got.same(GUID_IUNKNOWN):
                ppv[0] = this
                self._refcount += 1
                return 0
            ppv[0] = None
            return -2147467262  # E_NOINTERFACE
        except Exception:
            return -2147467259  # E_FAIL

    def _addref(self, this):
        self._refcount += 1
        return self._refcount

    def _release(self, this):
        self._refcount -= 1
        return self._refcount if self._refcount > 0 else 0

    def _invoke_trampoline(self, this, *args):
        try:
            return int(self._invoke_fn(self, *args))
        except Exception as exc:
            _log("handler exception: %r" % (exc,))
            return -2147467259  # E_FAIL


def _ptr(obj):
    """把 COM 接口指针（int 或 c_void_p）取成 int 地址。"""
    if not obj:
        return 0
    return obj if isinstance(obj, int) else int(obj)


def _vtbl_at(this, index):
    """取 this 的 vtable[index] 函数地址（int），供手工调用不同签名的 COM 方法。"""
    vtbl_p = ctypes.c_void_p.from_address(_ptr(this)).value
    return ctypes.c_void_p.from_address(vtbl_p + index * ctypes.sizeof(ctypes.c_void_p)).value


def _com(this, index, restype, argtypes, *args):
    """调用 this->vtable[index](*args)（this 自动作为第一个参数）。"""
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return proto(_vtbl_at(this, index))(this, *args)


def _addref(this):
    if not this:
        return 0
    try:
        return _com(this, 1, wintypes.ULONG, [])
    except Exception:
        return 0


def _release(this):
    if not this:
        return 0
    try:
        return _com(this, 2, wintypes.ULONG, [])
    except Exception:
        return 0


# ---------------------------------------------------------------------------
# 几何记忆：<数据目录>\app_window.json
# ---------------------------------------------------------------------------
def geom_file():
    return (os.environ.get("RINGTONE_APP_GEOM") or "").strip() or os.path.join(DATA_DIR, "app_window.json")


def _work_area():
    """主屏工作区（去掉任务栏）：(left, top, right, bottom)。"""
    rc = wintypes.RECT()
    try:
        if user32 is not None and user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rc), 0):
            return (rc.left, rc.top, rc.right, rc.bottom)
    except Exception:
        pass
    return (0, 0, 1280, 800)


def geom_default():
    """默认几何：主屏工作区居中偏上，取 1120×760 逻辑像素（工作区不够时缩小）。"""
    l, t, r, b = _work_area()
    s = _dpi_scale()
    l, t, r, b = int(round(l / s)), int(round(t / s)), int(round(r / s)), int(round(b / s))
    ww, wh = r - l, b - t
    w = min(DEFAULT_W, max(MIN_W, ww - 120))
    h = min(DEFAULT_H, max(MIN_H, wh - 120))
    return {"x": int(l + max(0, (ww - w) // 2)), "y": int(t + max(0, (wh - h) // 3)), "w": int(w), "h": int(h),
            "maximized": False}


def geom_sanitize(data):
    """校验几何：宽高至少 MIN_*；窗口必须有一部分落在主屏工作区内（防止窗口在已拔掉的显示器上找不到），
    否则回退默认。纯函数，便于单测。"""
    d = geom_default()
    if not isinstance(data, dict):
        return d
    try:
        x = int(data.get("x"))
        y = int(data.get("y"))
        w = int(data.get("w"))
        h = int(data.get("h"))
        maxi = bool(data.get("maximized"))
    except (TypeError, ValueError):
        return d
    if w < MIN_W or h < MIN_H or w > 20000 or h > 20000:
        return d
    # 至少 120×60 的标题栏区域在工作区内（几何与工作区都换算到 96 DPI 逻辑像素比较）
    l, t, r, b = _work_area()
    s = _dpi_scale()
    l, t, r, b = int(round(l / s)), int(round(t / s)), int(round(r / s)), int(round(b / s))
    vis_w = min(x + w, r) - max(x, l)
    vis_h = min(y + h, b) - max(y, t)
    if vis_w < min(120, w) or vis_h < min(60, h):
        return d
    x = max(l - (w - 200), min(x, r - 200))
    y = max(t, min(y, b - 80))
    return {"x": int(x), "y": int(y), "w": int(w), "h": int(h), "maximized": maxi}


def geom_load(path=None):
    """读几何记忆；文件缺失/损坏/越界时回退默认并修正。返回 dict(x,y,w,h,maximized)。"""
    path = path or geom_file()
    data = None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None
    return geom_sanitize(data)


def window_geom(hwnd):
    """取当前窗口的还原态几何（最大化时用 GetWindowPlacement 的 normal 位置）；结果换算为 96 DPI 逻辑像素。"""
    rc = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return geom_default()
    s = _dpi_scale()
    res = {"x": int(round(rc.left / s)), "y": int(round(rc.top / s)),
           "w": max(MIN_W, int(round((rc.right - rc.left) / s))),
           "h": max(MIN_H, int(round((rc.bottom - rc.top) / s))), "maximized": bool(user32.IsZoomed(hwnd))}
    if res["maximized"]:
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        if user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            n = wp.rcNormalPosition
            res["x"], res["y"] = int(round(n.left / s)), int(round(n.top / s))
            res["w"], res["h"] = max(MIN_W, int(round((n.right - n.left) / s))), max(MIN_H, int(round((n.bottom - n.top) / s)))
    return res


def geom_save(hwnd_or_data, path=None):
    """保存窗口几何到 app_window.json（传 hwnd 或 dict）。成功返回写入的 dict，失败返回 None。"""
    path = path or geom_file()
    try:
        data = hwnd_or_data if isinstance(hwnd_or_data, dict) else window_geom(hwnd_or_data)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        return data
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 受限环境兼容：WebView2 沙箱进程起不来时自动改用 --no-sandbox 重试一次（结果记住）
# ---------------------------------------------------------------------------
# 为什么会起不来：部分公司电脑 / 远程桌面 / 虚拟机 / 受作业对象限制的会话里，Chromium 的沙箱子进程
# （GPU、utility、renderer）会被系统拒绝（退出码 5），浏览器进程随后 FATAL 退出，页面永远空白。
# 此时 WebView2 会先连续报 GPU_PROCESS_EXITED / UTILITY_PROCESS_EXITED，最后报 BROWSER_PROCESS_EXITED。
# 应用窗口加载的是本机 127.0.0.1 的静态目录页（不访问外网、不执行外部脚本），在这种环境下用
# --no-sandbox 重启一次是安全且必要的；结果写入 <数据目录>\app_window_compat.json，
# 之后启动直接带这个参数，不再先失败一次。正常环境（绝大多数用户）不会走到这一步。
COMPAT_FALLBACK_ARGS = "--no-sandbox"


def compat_file():
    return os.path.join(DATA_DIR, "app_window_compat.json")


def read_compat_args():
    """读上次探测到的兼容启动参数；没有返回 ""。"""
    try:
        with open(compat_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("args"), str):
            return data["args"].strip()
    except (OSError, ValueError):
        pass
    return ""


def write_compat_args(args):
    try:
        pf = compat_file()
        os.makedirs(os.path.dirname(pf), exist_ok=True)
        with open(pf, "w", encoding="utf-8") as fh:
            json.dump({"args": args, "time": time.time()}, fh)
    except Exception:
        pass


def initial_browser_args():
    """本次启动给 WebView2 的附加参数：RINGTONE_WEBVIEW2_ARGS 显式指定优先；否则用兼容记录；默认空。"""
    env = os.environ.get("RINGTONE_WEBVIEW2_ARGS")
    if env is not None:
        return env.strip()
    return read_compat_args()


# ---------------------------------------------------------------------------
# WebView2 Loader / 运行时定位、状态文件
# ---------------------------------------------------------------------------
def loader_path():
    """找 WebView2Loader.dll：冻结包在 _MEIPASS/webview2/；源码在 tools/webview2/。"""
    cands = []
    if FROZEN:
        cands.append(os.path.join(HERE, "webview2", "WebView2Loader.dll"))
        cands.append(os.path.join(HERE, "tools", "webview2", "WebView2Loader.dll"))
    else:
        cands.append(os.path.join(TOOLS, "webview2", "WebView2Loader.dll"))
        cands.append(os.path.join(HERE, "tools", "webview2", "WebView2Loader.dll"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return ""


def _load_loader():
    p = loader_path()
    if not p:
        return None
    try:
        return ctypes.WinDLL(p)
    except OSError:
        return None


def runtime_version():
    """WebView2 运行时版本号（如 '159.0.4402.78'）；未安装/找不到 Loader 返回 ""。"""
    if os.name != "nt":
        return ""
    d = _load_loader()
    if not d:
        return ""
    try:
        fn = d.GetAvailableCoreWebView2BrowserVersionString
        fn.restype = ctypes.c_long
        fn.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_wchar_p)]
        ver = ctypes.c_wchar_p()
        hr = fn(None, ctypes.byref(ver))
        if hr == 0 and ver.value:
            return ver.value
    except Exception:
        pass
    return ""


def user_data_dir():
    """WebView2 用户数据目录：<数据目录>\\app_window_webview2（RINGTONE_WEBVIEW2_DATA 可覆盖）。"""
    env = (os.environ.get("RINGTONE_WEBVIEW2_DATA") or "").strip()
    if env:
        return env
    return os.path.join(DATA_DIR, "app_window_webview2")


def status_file():
    return os.path.join(DATA_DIR, "app_window_status.json")


def write_status(ok, reason=""):
    """托盘进程写窗口初始化结果（exe_entry.run_default 轮询它决定是否回退浏览器）。"""
    try:
        p = status_file()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"ok": bool(ok), "reason": reason or "", "time": time.time(), "pid": os.getpid()}, fh)
    except Exception:
        pass


def read_status():
    """读状态文件；没有/损坏返回 {}。"""
    try:
        with open(status_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def find_window():
    """查找已存在的应用窗口（单实例）：没有或已销毁返回 None。"""
    try:
        return user32.FindWindowW(WINDOW_CLASS, None) or None
    except Exception:
        return None


def find_tray_window():
    try:
        return user32.FindWindowW(TRAY_WINDOW_CLASS, None) or None
    except Exception:
        return None


def _copy_data(hwnd, dwdata, text):
    data = (text + "\0").encode("utf-16-le")
    buf = ctypes.create_string_buffer(data, len(data))
    cds = COPYDATASTRUCT()
    cds.dwData = dwdata
    cds.cbData = len(data)
    cds.lpData = ctypes.cast(buf, ctypes.c_void_p)
    return bool(user32.SendMessageW(hwnd, WM_COPYDATA, 0, ctypes.addressof(cds)))


def _read_copy_url(lparam):
    try:
        cds = ctypes.cast(lparam, ctypes.POINTER(COPYDATASTRUCT)).contents
        if cds.cbData and cds.lpData:
            text = ctypes.wstring_at(cds.lpData, cds.cbData // 2)
            return text.split("\x00", 1)[0]  # 发送方按 UTF-16 带结尾 NUL，截掉
    except Exception:
        pass
    return ""


def activate_existing(url=""):
    """已有应用窗口时：还原/置前并可选导航。找到并发出请求返回 True。"""
    hwnd = find_window()
    if not hwnd:
        return False
    try:
        if url:
            return _copy_data(hwnd, CDS_WINDOW_NAV, url)
        user32.PostMessageW(hwnd, WM_APP_ACTIVATE, 0, 0)
        return True
    except Exception:
        return False


def send_open_to_tray(url):
    """请已运行的托盘进程打开（创建/还原）应用窗口并导航到 url（WM_COPYDATA → 托盘窗口过程）。"""
    hwnd = find_tray_window()
    if not hwnd:
        return False
    try:
        return _copy_data(hwnd, CDS_TRAY_OPEN, url)
    except Exception:
        return False


def wait_window(timeout=15.0, since=None):
    """等应用窗口出现并可见；返回 (ok, reason)。托盘刚启动时由 --show 自动建窗；
    托盘已在运行则由调用方先 send_open_to_tray。状态文件出现 ok=false 时提前失败。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnd = find_window()
        if hwnd and user32.IsWindowVisible(hwnd):
            return True, ""
        st = read_status()
        if st and not st.get("ok", True):
            if since is None or float(st.get("time") or 0) >= since - 0.5:
                return False, str(st.get("reason") or "init-failed")
        time.sleep(0.1)
    return False, "timeout"


def close_existing(timeout=3.0):
    """关闭独立进程模式的应用窗口（等窗口消失）。"""
    hwnd = find_window()
    if not hwnd:
        return True
    try:
        user32.PostMessageW(hwnd, WM_APP_EXIT, 0, 0)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not find_window():
                return True
            time.sleep(0.05)
    except Exception:
        pass
    return not find_window()


# ---------------------------------------------------------------------------
# 应用窗口
# ---------------------------------------------------------------------------
# 窗口类 RingtoneArchiveAppWnd 只注册一次（WNDPROC 属于窗口类，不随实例变化）。
# 兼容重试会创建新的 AppWindow 实例；如果每次实例都注册自己的 WNDPROC，类已存在（1410）时
# 新窗口的消息仍会发给旧实例（旧实例已 _failed=True，WM_CLOSE 被当失败退出处理、窗口关不掉）。
# 所以窗口类固定用下面的分发函数，按「当前活动实例」转发。
_ACTIVE_APP = None


def _dispatch_proc(hwnd, msg, wparam, lparam):
    app = _ACTIVE_APP
    if app is None:
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
    try:
        return app._proc(hwnd, msg, wparam, lparam)
    except Exception:
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


_APP_WNDPROC = WNDPROC(_dispatch_proc) if os.name == "nt" else None


class AppWindow(object):
    """Win32 顶层窗口 + WebView2 控件。

    重要：WebView2 要求在 STA 线程创建并接收回调，所以必须在将运行消息循环的那个线程里调用 start()。
    所有 COM 回调里只做轻量操作、不向外抛异常。
    """

    def __init__(self, url="", on_close=None, on_destroy=None, on_ready=None, title=WINDOW_TITLE,
                 icon=None, exit_on_close=False):
        self.url = url or ""
        self.on_close = on_close       # 用户点窗口 X 时调用；返回 True 表示已处理（不再隐藏），否则隐藏到托盘
        self.on_destroy = on_destroy   # 窗口真正销毁时调用（失败/退出）
        self.on_ready = on_ready       # WebView2 初始化完成（窗口即将显示）时调用
        self.title = title or WINDOW_TITLE
        self.icon_path = icon or ""
        self.exit_on_close = bool(exit_on_close)
        self.hwnd = None
        self._wndproc = WNDPROC(self._proc)
        self.env = None                # ICoreWebView2Environment*
        self.controller = None         # ICoreWebView2Controller*
        self.webview = None            # ICoreWebView2*
        self.settings = None
        self._handlers = []            # 保持 COM 回调对象存活
        self._icons = []
        self._geom = geom_load()
        self._maximized = bool(self._geom.get("maximized"))
        self._closing = False
        self._destroyed = False
        self._visible = False
        self._ready = False
        self._failed = False
        self._fatal = ""
        self._pending_url = self.url
        self._debug = _env_flag("RINGTONE_APP_DEBUG")
        self._start_time = time.time()
        # 受限环境兼容：初始参数来自 RINGTONE_WEBVIEW2_ARGS / 兼容记录；失败时置 _compat_needed 由调用方重试
        self._browser_args = initial_browser_args()
        self._compat_needed = False
        self._bad_counts = 0
        self._page_ok = False
        self._shown_first = False       # 首次显示时机：等页面加载成功（或 3 秒兜底定时器）再显示，避免白屏/失败闪一下
        self._pf_logged = set()
        # WNDPROC 里禁止直接调 COM（WebView2 会同步回灌窗口消息，在 ctypes 回调嵌套下触发
        # CPython 3.13 的 _PyThreadState_Attach 致命错误）；一律投递到消息循环顶层（flush）再执行。
        self._deferred = []

    # ---------- 创建 ----------
    def start(self):
        """注册窗口类、创建隐藏的顶层窗口（WebView2 就绪后再显示，避免白屏闪烁）、初始化 WebView2。
        返回是否拿到窗口句柄；WebView2 初始化异步完成（_ready=True 或 _failed=True）。
        调用线程需已 OleInitialize。"""
        if os.name != "nt":
            return False
        hinst = kernel32.GetModuleHandleW(None)
        if not self._register_class(hinst):
            self._fatal = "RegisterClassExW failed: %d" % ctypes.get_last_error()
            return False
        global _ACTIVE_APP
        _ACTIVE_APP = self
        g = self._geom
        style = WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN
        s = _dpi_scale()
        self.hwnd = user32.CreateWindowExW(WS_EX_APPWINDOW, WINDOW_CLASS, self.title, style,
                                           int(round(g["x"] * s)), int(round(g["y"] * s)),
                                           int(round(g["w"] * s)), int(round(g["h"] * s)),
                                           None, None, hinst, None)
        if not self.hwnd:
            self._fatal = "CreateWindowExW failed: %d" % ctypes.get_last_error()
            return False
        self._load_icon()
        self._init_webview()
        return True

    def _register_class(self, hinst):
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_HREDRAW | CS_VREDRAW
        wc.lpfnWndProc = _APP_WNDPROC
        wc.hInstance = hinst
        wc.hIcon = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))  # IDC_ARROW
        wc.hbrBackground = ctypes.c_void_p(COLOR_WINDOW + 1)
        wc.lpszClassName = WINDOW_CLASS
        if user32.RegisterClassExW(ctypes.byref(wc)):
            return True
        # 1410 = 类已注册：同一进程内重建窗口（兼容重试）时类还在，属正常；跨进程同名类不会冲突
        return ctypes.get_last_error() == 1410

    def _load_icon(self):
        """窗口图标：优先 icon 参数；冻结 exe 用随包 .ico；源码用 index/icon-512.png 生成的缓存 .ico；
        都没有就系统默认图标。"""
        ico_path = self.icon_path
        if not ico_path:
            if FROZEN:
                cand = os.path.join(HERE, "ringtone_archive.ico")
                ico_path = cand if os.path.isfile(cand) else ""
            else:
                ico_path = _make_source_ico()
        if ico_path and os.path.isfile(ico_path):
            LR_LOADFROMFILE = 0x0010
            for kind, sm, smdef in ((ICON_BIG, SM_CXICON, 32), (ICON_SMALL, SM_CXSMICON, 16)):
                cx = user32.GetSystemMetrics(sm) or smdef
                h = user32.LoadImageW(None, ico_path, 1, cx, cx, LR_LOADFROMFILE)  # IMAGE_ICON=1
                if h:
                    user32.SendMessageW(self.hwnd, WM_SETICON, kind, h)
                    self._icons.append(h)
        if not self._icons:
            h = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
            if h:
                user32.SendMessageW(self.hwnd, WM_SETICON, ICON_BIG, h)
                user32.SendMessageW(self.hwnd, WM_SETICON, ICON_SMALL, h)

    def _init_webview(self):
        _log("init webview: runtime=%r loader=%r" % (runtime_version(), loader_path()))
        dll = _load_loader()
        if not dll:
            self._fail("WebView2Loader.dll not found")
            return
        try:
            fn = dll.CreateCoreWebView2EnvironmentWithOptions
            fn.restype = HRESULT
            fn.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p]
        except Exception as exc:
            self._fail("loader bind failed: %r" % (exc,))
            return
        self._loader = dll
        try:
            os.makedirs(user_data_dir(), exist_ok=True)
        except OSError:
            pass
        handler = ComHandler(IID_ENV_HANDLER, self._on_env_created, extra_argtypes=[ctypes.c_long, ctypes.c_void_p])
        self._env_handler = handler
        self._handlers.append(handler)
        # 附加浏览器参数走官方环境变量 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS（Loader 原生读取并传给浏览器进程）。
        # 默认不设；只有兼容记录（sandbox-blocked → --no-sandbox）或 RINGTONE_WEBVIEW2_ARGS 指定时才写。
        args = self._browser_args
        if args:
            os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = args
        else:
            os.environ.pop("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", None)
        hr = fn(None, user_data_dir(), None, handler.ptr())
        if hr != 0:
            self._fail("CreateCoreWebView2EnvironmentWithOptions hr=0x%08x" % (hr & 0xFFFFFFFF))

    def _fail(self, reason):
        """初始化失败（同步/异步均可）：记下原因，通知外部并销毁窗口。"""
        if self._failed and self._fatal:
            return
        _log("FAIL: %s" % reason)
        self._fatal = reason or "init-failed"
        self._failed = True
        self._release_com()
        hwnd = self.hwnd
        if hwnd:
            self.hwnd = None
            try:
                user32.DestroyWindow(hwnd)
            except Exception:
                pass
        else:
            self._fire_destroy()

    def _release_com(self):
        """释放持有的 WebView2 COM 接口（失败/退出时）。控制器已由 WebView2 随浏览器退出回收，这里只释放自己 AddRef 的引用。"""
        wv, env = self.webview, self.env
        self.webview = None
        self.settings = None
        self.env = None
        if wv:
            _release(wv)
        if env:
            _release(env)

    def _fire_destroy(self):
        if self.on_destroy:
            try:
                self.on_destroy()
            except Exception as exc:
                _log("on_destroy exc %r" % (exc,))

    # ---------- 回调：Environment 创建完成 ----------
    def _on_env_created(self, handler, hr, env_ptr):
        _log("on_env_created hr=0x%08x env=%r" % (hr & 0xFFFFFFFF, env_ptr))
        try:
            if hr != 0 or not env_ptr:
                self._fail("env create failed hr=0x%08x" % (hr & 0xFFFFFFFF))
                return 0
            self.env = env_ptr
            _addref(self.env)  # 回调返回后 WebView2 会释放它给我们的引用；自己持有一份
            self._create_controller()
        except Exception as exc:
            self._fail("on_env_created exc %r" % (exc,))
        return 0

    def _create_controller(self):
        handler = ComHandler(IID_CTRL_HANDLER, self._on_controller_created,
                             extra_argtypes=[ctypes.c_long, ctypes.c_void_p])
        self._ctrl_handler = handler
        self._handlers.append(handler)
        try:
            hr = _com(self.env, ENV_CREATE_CONTROLLER, HRESULT, [wintypes.HWND, ctypes.c_void_p],
                      self.hwnd, handler.ptr())
        except Exception as exc:
            self._fail("CreateCoreWebView2Controller exc %r" % (exc,))
            return
        if hr != 0:
            self._fail("CreateCoreWebView2Controller hr=0x%08x" % (hr & 0xFFFFFFFF))

    # ---------- 回调：Controller 创建完成 ----------
    def _on_controller_created(self, handler, hr, ctrl_ptr):
        _log("on_controller_created hr=0x%08x ctrl=%r" % (hr & 0xFFFFFFFF, ctrl_ptr))
        try:
            if hr != 0 or not ctrl_ptr:
                self._fail("controller create failed hr=0x%08x" % (hr & 0xFFFFFFFF))
                return 0
            self.controller = ctrl_ptr
            _addref(self.controller)  # 同上：回调参数只在回调期间有效，必须自己 AddRef
            wv = ctypes.c_void_p()
            hr2 = _com(self.controller, CTRL_GET_WEBVIEW, HRESULT, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(wv))
            if hr2 != 0 or not wv.value:
                self._fail("get_CoreWebView2 hr=0x%08x" % (hr2 & 0xFFFFFFFF))
                return 0
            self.webview = wv.value
            self._setup_settings()
            self._setup_events()
            self._ready = True
            # 不在 COM 回调里直接调 show()/Navigate：投递到消息循环顶层（_after_ready）
            self._defer(self._after_ready)
        except Exception as exc:
            self._fail("on_controller_created exc %r" % (exc,))
        return 0

    def _after_ready(self):
        """WebView2 就绪后的收尾（消息循环顶层执行）：显示窗口、设缩放、加载页面、通知外部。"""
        try:
            if not self.hwnd:
                return
            # 窗口先保持隐藏：等页面导航成功（_on_nav_completed）再显示，避免受限环境沙箱失败时闪一下白窗；
            # 3 秒兜底定时器保证导航卡住/失败时窗口照样显示出来。
            _log("after_ready: keep hidden until nav completed (fallback timer 3s)")
            try:
                user32.SetTimer(self.hwnd, 1, 3000, None)
            except Exception as exc:
                _log("settimer exc %r" % (exc,))
            _log("after_ready: zoom")
            try:
                _com(self.controller, CTRL_PUT_ZOOM, HRESULT, [ctypes.c_double], 1.0)
            except Exception as exc:
                _log("zoom exc %r" % (exc,))
            _log("after_ready: navigate %r" % (self._pending_url,))
            if self._pending_url:
                self.navigate(self._pending_url)
            _log("after_ready: done")
            _log("READY hwnd=%r title=%r" % (self.hwnd, self.title))
            if self.on_ready:
                try:
                    self.on_ready()
                except Exception as exc:
                    _log("on_ready exc %r" % (exc,))
        except Exception as exc:
            _log("after_ready exc %r" % (exc,))

    def _setup_settings(self):
        try:
            st = ctypes.c_void_p()
            hr = _com(self.webview, WV_GET_SETTINGS, HRESULT, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(st))
            if hr != 0 or not st.value:
                return
            self.settings = st.value

            def put(idx, val):
                _com(self.settings, idx, HRESULT, [wintypes.BOOL], wintypes.BOOL(val))

            put(SET_PUT_STATUS_BAR, False)
            put(SET_PUT_CONTEXT_MENUS, False)
            put(SET_PUT_ZOOM_CONTROL, False)
            put(SET_PUT_BUILTIN_ERROR, False)
            if not self._debug:
                put(SET_PUT_DEVTOOLS, False)
        except Exception as exc:
            _log("settings exc %r" % (exc,))

    def _add_event(self, idx, iid, fn, argtypes=([ctypes.c_void_p, ctypes.c_void_p])):
        h = ComHandler(iid, fn, extra_argtypes=list(argtypes))
        self._handlers.append(h)
        try:
            hr = _com(self.webview, idx, HRESULT, [ctypes.c_void_p, ctypes.c_void_p], h.ptr(), None)
            if hr != 0:
                _log("add event idx=%d hr=0x%08x" % (idx, hr & 0xFFFFFFFF))
        except Exception as exc:
            _log("add event idx=%d exc %r" % (idx, exc))

    def _setup_events(self):
        self._add_event(WV_ADD_DOC_TITLE, IID_TITLE_HANDLER, self._on_title_changed)
        self._add_event(WV_ADD_NAV_STARTING, IID_NAVSTART_HANDLER, self._on_nav_starting)
        self._add_event(WV_ADD_NAV_COMPLETED, IID_NAVCOMPLETE_HANDLER, self._on_nav_completed)
        self._add_event(WV_ADD_NEW_WINDOW, IID_NEWWIN_HANDLER, self._on_new_window)
        self._add_event(WV_ADD_PROCESS_FAILED, IID_PROCESSFAILED_HANDLER, self._on_process_failed)
        self._add_event(WV_ADD_WINDOW_CLOSE, IID_WINDOWCLOSE_HANDLER, self._on_window_close_requested)

    # ---------- 事件回调 ----------
    def _on_title_changed(self, handler, sender, args):
        self._defer(self._sync_title)
        return 0

    def _sync_title(self):
        if not self.webview:
            return
        try:
            p = ctypes.c_wchar_p()
            hr = _com(self.webview, WV_GET_DOC_TITLE, HRESULT, [ctypes.POINTER(ctypes.c_wchar_p)], ctypes.byref(p))
            if hr == 0 and p.value:
                title = p.value
                # 取完就释放：先复制到 Python 字符串，再按指针值 CoTaskMemFree
                raw = ctypes.cast(p, ctypes.c_void_p).value
                if raw:
                    try:
                        ole32.CoTaskMemFree(ctypes.c_void_p(raw))
                    except Exception:
                        pass
                if title and title != self.title:
                    self.title = title
                    if self.hwnd:
                        user32.SetWindowTextW(self.hwnd, title)
        except Exception:
            pass

    def _get_uri(self, args_ptr):
        try:
            p = ctypes.c_wchar_p()
            hr = _com(args_ptr, NW_GET_URI, HRESULT, [ctypes.POINTER(ctypes.c_wchar_p)], ctypes.byref(p))
            if hr == 0 and p.value:
                uri = p.value
                raw = ctypes.cast(p, ctypes.c_void_p).value
                if raw:
                    try:
                        ole32.CoTaskMemFree(ctypes.c_void_p(raw))
                    except Exception:
                        pass
                return uri
        except Exception:
            pass
        return ""

    @staticmethod
    def _is_internal_scheme(uri):
        low = (uri or "").lower()
        return low.startswith(("about:", "data:", "blob:", "file:", "edge:", "chrome:"))

    def _is_local_service_url(self, uri):
        """是否本机服务地址：本机回环主机（任意端口都算——第 28 项起 8765 被占时会改用空闲端口；
        非回环主机时只有默认端口才当作本机服务）。"""
        try:
            from urllib.parse import urlparse
            u = urlparse(uri)
            if u.scheme not in ("http", "https"):
                return False
            host = (u.hostname or "").lower()
            if host in ("127.0.0.1", "localhost", "::1"):
                return True
            return u.port == SERVICE_PORT
        except Exception:
            return False

    def _on_nav_starting(self, handler, sender, args):
        """外部链接（非本机服务、非页面内部协议）不在应用窗口里打开：取消导航，交给系统默认浏览器。"""
        try:
            uri = self._get_uri(args)
            _log("nav_starting uri=%r" % (uri,))
            if uri and not self._is_local_service_url(uri) and not self._is_internal_scheme(uri):
                _com(args, 8, HRESULT, [wintypes.BOOL], True)  # put_Cancel

                def _open(u=uri):
                    try:
                        import webbrowser
                        webbrowser.open(u)
                    except Exception:
                        pass
                self._defer(_open)
        except Exception as exc:
            _log("nav_starting exc %r" % (exc,))
        return 0

    def _on_nav_completed(self, handler, sender, args):
        try:
            ok = wintypes.BOOL(0)
            _com(args, 3, HRESULT, [ctypes.POINTER(wintypes.BOOL)], ctypes.byref(ok))  # get_IsSuccess
            if ok.value:
                self._page_ok = True
                self._defer(self._show_first)
        except Exception:
            pass
        self._defer(self._sync_title)
        return 0

    def _show_first(self):
        """首次显示（顶层调用）：导航成功或兜底定时器触发后调用一次；之后 show/hide 由 activate/hide 控制。"""
        if self._shown_first or self._failed or self._closing or not self.hwnd:
            return
        self._shown_first = True
        try:
            user32.KillTimer(self.hwnd, 1)
        except Exception:
            pass
        _log("show first: page_ok=%r" % (self._page_ok,))
        self.show(activate=True)

    def _on_new_window(self, handler, sender, args):
        """页面请求新窗口（window.open / target=_blank）：本机服务地址同窗导航，外部地址交给系统浏览器；一律拦截。"""
        try:
            uri = self._get_uri(args)
            _log("new_window uri=%r" % (uri,))
            _com(args, NW_PUT_HANDLED, HRESULT, [wintypes.BOOL], True)
            if uri and self._is_local_service_url(uri):
                self._defer(lambda u=uri: self.navigate(u))
            elif uri and uri.lower().startswith(("http://", "https://")) and not self._is_local_service_url(uri):
                def _open(u=uri):
                    try:
                        import webbrowser
                        webbrowser.open(u)
                    except Exception:
                        pass
                self._defer(_open)
        except Exception as exc:
            _log("new_window exc %r" % (exc,))
        return 0

    def _on_process_failed(self, handler, sender, args):
        """WebView2 子进程退出：0=浏览器进程、1=渲染进程、4=utility、6=GPU 等。
        沙箱被系统拒绝时会先连续报 GPU/utility 退出，紧接着浏览器进程 FATAL 退出（页面永远空白）。"""
        try:
            kind = ctypes.c_int(-1)
            _com(args, 3, HRESULT, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(kind))
            k = kind.value
            if k not in self._pf_logged:
                self._pf_logged.add(k)
                _log("process_failed kind=%r" % k)
            if k == 0:
                self._compat_fail("browser-process-exited")
            elif k in (1, 4, 6) and not self._page_ok:
                self._bad_counts += 1
                if self._bad_counts >= 6:
                    self._compat_fail("child-processes-exited")
        except Exception:
            pass
        return 0

    def _compat_fail(self, why):
        """子进程起不来（多半是沙箱被拒）：没带兼容参数时标记 _compat_needed 让调用方用 --no-sandbox 重试；
        已经带着兼容参数还失败，就是真的起不来，按普通失败处理。"""
        if self._failed or self._closing or self._compat_needed:
            return
        args = self._browser_args or ""
        if "no-sandbox" not in args and "RINGTONE_WEBVIEW2_ARGS" not in os.environ:
            _log("compat needed: %s (args=%r)" % (why, args))
            self._compat_needed = True
            self._defer(lambda: self._fail("sandbox-blocked: " + why))
        else:
            _log("compat retry failed: %s (args=%r)" % (why, args))
            self._defer(lambda: self._fail("webview2-process-failed: " + why))

    def _on_window_close_requested(self, handler, sender, args):
        try:
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
        except Exception:
            pass
        return 0

    # ---------- 页面操作 ----------
    def navigate(self, url):
        """导航到 url；WebView2 未就绪时先记下，就绪后自动加载。"""
        if not url:
            return
        self.url = url
        self._pending_url = url
        if self.webview:
            try:
                _com(self.webview, WV_NAVIGATE, HRESULT, [ctypes.c_wchar_p], url)
            except Exception as exc:
                _log("navigate exc %r" % (exc,))

    def reload(self):
        if self.webview:
            try:
                _com(self.webview, WV_RELOAD, HRESULT, [])
            except Exception:
                pass

    def execute_script(self, script):
        """执行 JS（调试/自测用）；结果写入调试日志。"""
        if not self.webview:
            return False

        def _cb(handler, hr, result):
            _log("script hr=0x%08x result=%r" % (hr & 0xFFFFFFFF, result))
            return 0

        try:
            h = ComHandler(IID_SCRIPT_HANDLER, _cb, extra_argtypes=[ctypes.c_long, ctypes.c_wchar_p])
            self._handlers.append(h)
            hr = _com(self.webview, WV_EXECUTE_SCRIPT, HRESULT, [ctypes.c_wchar_p, ctypes.c_void_p], script, h.ptr())
            return hr == 0
        except Exception:
            return False

    # ---------- 显示/隐藏/关闭 ----------
    def _apply_bounds(self):
        """把 WebView2 控件铺满窗口客户区（窗口可见时才让控件可见，隐藏期间保持不可见）。"""
        if not self.controller or not self.hwnd:
            return
        try:
            rc = wintypes.RECT()
            user32.GetClientRect(self.hwnd, ctypes.byref(rc))
            _log("bounds: client=%r ctrl=%r" % ((rc.left, rc.top, rc.right, rc.bottom), self.controller))
            _com(self.controller, CTRL_PUT_BOUNDS, HRESULT, [wintypes.RECT], rc)
            _log("bounds: put ok")
            vis = bool(user32.IsWindowVisible(self.hwnd))
            _com(self.controller, CTRL_PUT_ISVISIBLE, HRESULT, [wintypes.BOOL], vis)
            _log("bounds: vis ok")
            self._visible = vis
        except Exception as exc:
            _log("bounds exc %r" % (exc,))

    def show(self, activate=True):
        """显示窗口（从托盘还原/首次显示）。"""
        if not self.hwnd:
            return
        try:
            _log("show: visible=%r iconic=%r max=%r" % (user32.IsWindowVisible(self.hwnd), user32.IsIconic(self.hwnd), self._maximized))
            if user32.IsIconic(self.hwnd):
                user32.ShowWindow(self.hwnd, SW_RESTORE)
            elif self._maximized:
                user32.ShowWindow(self.hwnd, SW_SHOWMAXIMIZED)
            else:
                user32.ShowWindow(self.hwnd, SW_SHOW if activate else SW_SHOWNA)
            _log("show: bounds")
            self._apply_bounds()
            _log("show: activate")
            if activate:
                user32.BringWindowToTop(self.hwnd)
                user32.SetForegroundWindow(self.hwnd)
                self._focus_web()
            _log("show: done")
        except Exception as exc:
            _log("show exc %r" % (exc,))

    def _focus_web(self):
        if self.controller:
            try:
                _com(self.controller, CTRL_MOVE_FOCUS, HRESULT, [ctypes.c_int], CTRL_MOVE_FOCUS_PROGRAMMATIC)
            except Exception:
                pass

    def activate(self, url=""):
        """显示并置前（可选同时导航到新 url；相同 url 时只还原）。"""
        self.show(activate=True)
        if url and url != self.url:
            self.navigate(url)

    def hide(self):
        """隐藏到托盘（不销毁 WebView2；再次显示时页面状态还在）。"""
        if not self.hwnd:
            return
        try:
            _log("hide")
            self._save_geom()
            if self.controller:
                try:
                    _com(self.controller, CTRL_PUT_ISVISIBLE, HRESULT, [wintypes.BOOL], False)
                except Exception:
                    pass
                self._visible = False
            user32.ShowWindow(self.hwnd, SW_HIDE)
        except Exception as exc:
            _log("hide exc %r" % (exc,))

    def _save_geom(self):
        try:
            if not self.hwnd or not user32.IsWindow(self.hwnd) or user32.IsIconic(self.hwnd):
                return
            g = window_geom(self.hwnd)
            self._maximized = bool(g.get("maximized"))
            geom_save(g)
        except Exception:
            pass

    def close(self):
        """真正关闭：保存几何 → 关闭 WebView2 控制器 → 销毁窗口（WM_DESTROY 里回调 on_destroy）。"""
        if self._closing or self._destroyed:
            return
        self._closing = True
        try:
            self._save_geom()
        except Exception:
            pass
        ctrl, wv, env = self.controller, self.webview, self.env
        self.controller = None
        self.webview = None
        self.settings = None
        self.env = None
        if ctrl:
            try:
                _com(ctrl, CTRL_CLOSE, HRESULT, [])
            except Exception as exc:
                _log("ctrl close exc %r" % (exc,))
            _release(ctrl)
        if wv:
            _release(wv)
        if env:
            _release(env)
        hwnd = self.hwnd
        self.hwnd = None
        if hwnd and user32.IsWindow(hwnd):
            try:
                user32.DestroyWindow(hwnd)
            except Exception as exc:
                _log("destroy exc %r" % (exc,))
        else:
            self._destroyed = True
        self._closing = False

    def _defer(self, fn):
        self._deferred.append(fn)

    def flush(self):
        """在消息循环顶层执行 WNDPROC 里投递的 COM/窗口操作（避免在 ctypes 回调里调 COM）。"""
        while self._deferred:
            fn = self._deferred.pop(0)
            try:
                fn()
            except Exception as exc:
                _log("flush exc %r" % (exc,))

    # ---------- 窗口过程 ----------
    def _proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_SIZE:
                if wparam != 1:  # SIZE_MINIMIZED
                    self._defer(self._apply_bounds)
                return 0
            if msg == WM_GETMINMAXINFO:
                try:
                    mmi = ctypes.cast(lparam, ctypes.POINTER(MINMAXINFO)).contents
                    s = _dpi_scale()
                    mmi.ptMinTrackSize.x = int(round(MIN_W * s))
                    mmi.ptMinTrackSize.y = int(round(MIN_H * s))
                except Exception:
                    pass
                return 0
            if msg == WM_SETFOCUS:
                self._defer(self._focus_web)
                return 0
            if msg == WM_TIMER:
                if wparam == 1:
                    self._defer(self._show_first)
                return 0
            if msg == WM_CLOSE:
                _log("WM_CLOSE exit_on_close=%r failed=%r" % (self.exit_on_close, self._failed))
                if self.exit_on_close or self._failed:
                    self._defer(self.close)
                    return 0
                handled = False
                if self.on_close:
                    try:
                        handled = bool(self.on_close())
                    except Exception:
                        handled = False
                if not handled:
                    self._defer(self.hide)
                return 0
            if msg == WM_APP_ACTIVATE:
                self._defer(self.activate)
                return 0
            if msg == WM_APP_HIDE:
                self._defer(self.hide)
                return 0
            if msg == WM_APP_EXIT:
                self._defer(self.close)
                return 0
            if msg == WM_COPYDATA:
                try:
                    cds = ctypes.cast(lparam, ctypes.POINTER(COPYDATASTRUCT)).contents
                    if cds.dwData in (CDS_WINDOW_NAV, CDS_TRAY_OPEN):
                        url = _read_copy_url(lparam)
                        self._defer(lambda u=url: self.activate(u))
                        return 1
                except Exception:
                    pass
                return 0
            if msg == WM_KEYDOWN:
                vk = wparam & 0xFFFF
                if vk == VK_F5:
                    self._defer(self.reload)
                    return 0
                if vk == VK_F12 and self._debug and self.webview:
                    self._defer(lambda: _com(self.webview, WV_OPEN_DEVTOOLS, HRESULT, []))
                    return 0
            if msg == WM_DESTROY:
                global _ACTIVE_APP
                self._destroyed = True
                self.hwnd = None
                if _ACTIVE_APP is self:
                    _ACTIVE_APP = None
                self._fire_destroy()
                return 0
        except Exception as exc:
            _log("proc exc msg=0x%x %r" % (msg, exc))
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def pump_once(self, timeout=0.0):
        """处理一条待处理消息（独立进程 main 里等 WebView2 就绪时用）；返回是否处理了消息。"""
        msg = wintypes.MSG()
        if timeout > 0:
            r = user32.MsgWaitForMultipleObjects(0, None, False, int(timeout * 1000), 0x04FF)
            if r != 0:
                return False
        if not user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            self.flush()
            return False
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
        self.flush()
        return True

    def run(self):
        """独立进程模式：当前线程的完整消息循环（WM_QUIT 退出）。"""
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
            self.flush()
        return 0

    def post(self, msg, wparam=0, lparam=0):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, msg, wparam, lparam)


def _make_source_ico():
    """源码运行时的窗口图标：用 Pillow 把 index/icon-512.png 转成 .ico 缓存在数据目录；
    没有 Pillow / 失败时返回 ""（用系统默认图标）。"""
    png = os.path.join(_paths.index_dir(), "icon-512.png")
    out = os.path.join(DATA_DIR, "app_window.ico")
    try:
        if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(png):
            return out
    except OSError:
        pass
    if not os.path.isfile(png):
        return ""
    try:
        from PIL import Image
        os.makedirs(os.path.dirname(out), exist_ok=True)
        img = Image.open(png).convert("RGBA")
        img.save(out, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return out
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# 托盘进程内嵌宿主：按需创建/显示/销毁应用窗口
# ---------------------------------------------------------------------------
class WindowHost(object):
    """catalog_tray.Tray 用它持有应用窗口（与托盘同一线程同一消息循环）。

    show(url)      创建窗口（首次）或还原并导航；返回 True=已交给窗口，False=不可用（调用方回退第 26 项浏览器）
    poll()         托盘消息循环每次迭代调用：处理「沙箱被拒 → 用 --no-sandbox 重试一次」和「彻底失败 → 回退浏览器」
    close()        托盘退出时销毁窗口
    on_hidden      用户点窗口 X 隐藏到托盘时回调（托盘弹气泡提示，可选）
    fallback(url)  最终失败时用浏览器打开原地址（只调一次）
    """

    def __init__(self, fallback=None, on_hidden=None):
        self.app = None
        self.failed = False
        self.reason = ""
        self.fallback = fallback
        self.on_hidden = on_hidden
        self._pending_url = ""
        self._fallback_url = ""
        self._retry_pending = False
        self._retry_done = False

    def available(self):
        """当前环境是否应尝试 WebView2 窗口（开关 + 运行时存在）。"""
        if not webview2_enabled() or no_browser():
            return False
        if self.failed:
            return False
        if not runtime_version():
            self.failed = True
            self.reason = "WebView2 运行时未安装"
            write_status(False, self.reason)
            return False
        return True

    def show(self, url=""):
        if not webview2_enabled() or no_browser():
            return False
        app = self.app
        if app is not None and app.hwnd and not app._failed and not app._destroyed:
            app.activate(url or "")
            return True
        if app is not None:
            self.app = None
        if not self.available():
            return False
        return self._create(url or "")

    def _create(self, url):
        try:
            ole32.OleInitialize(None)
        except Exception:
            pass
        self._pending_url = url
        app = AppWindow(url=url, on_close=self._on_close, on_destroy=self._on_destroy, on_ready=self._on_ready)
        self.app = app
        if not app.start():
            self.app = None
            self.failed = True
            self.reason = app._fatal or "start-failed"
            write_status(False, self.reason)
            return False
        return True

    def _on_close(self):
        if self.on_hidden:
            try:
                self.on_hidden()
            except Exception:
                pass
        return False  # 交回窗口自己 hide()

    def _on_ready(self):
        self.failed = False
        self.reason = ""
        write_status(True, "")

    def _on_destroy(self):
        # 在窗口过程（ctypes 回调）里：只记状态，真正重试/回退放到 poll()
        app = self.app
        if app is None or not getattr(app, "_failed", False):
            return
        if getattr(app, "_compat_needed", False) and not self._retry_done:
            self._retry_pending = True
            return
        self.failed = True
        self.reason = app._fatal or "init-failed"
        write_status(False, self.reason)
        self._fallback_url = self._pending_url
        self.app = None

    def poll(self):
        """托盘消息循环每次迭代调用（顶层，不在窗口过程里）：
        1) 沙箱被拒 → 记录兼容参数并用 --no-sandbox 重试一次；2) 最终失败 → 用浏览器打开一次。"""
        if self._retry_pending:
            self._retry_pending = False
            self._retry_done = True
            url = self._pending_url
            self.app = None
            write_compat_args(COMPAT_FALLBACK_ARGS)
            _log("compat retry with args=%r" % COMPAT_FALLBACK_ARGS)
            # 等上一次失败的浏览器进程把用户数据目录释放干净再重建（否则 controller 创建会报 0x8007139f）；
            # 只用顶层消息泵等待，不阻塞窗口消息。
            _compat_pause(1.5)
            if not self._create(url):
                self._fallback_url = url
        if self._fallback_url:
            url = self._fallback_url
            self._fallback_url = ""
            if self.fallback:
                try:
                    self.fallback(url)
                except Exception:
                    pass

    def close(self):
        app = self.app
        self.app = None
        if app is not None:
            try:
                app.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 独立进程入口：python tools/app_window.py --url <url> [--exit-on-close]
# ---------------------------------------------------------------------------
def _parse(argv):
    import argparse
    parser = argparse.ArgumentParser(description="运行独立应用窗口")
    parser.add_argument("--url", default="")
    parser.add_argument("--exit-on-close", action="store_true")
    args = _paths.add_arguments(parser).parse_args(argv)
    _paths.apply_environment(args)
    return vars(args)


def _compat_pause(seconds):
    """重试前短暂等待，让上一次失败的浏览器进程把用户数据目录/环境释放干净（仍会处理窗口消息）。"""
    msg = wintypes.MSG()
    end = time.time() + seconds
    while time.time() < end:
        if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        time.sleep(0.02)


def main(argv=None):
    """独立进程模式。stdout 输出（供调用方探测）：
    'OK <hwnd>' 窗口已创建（WebView2 初始化中）→ 'READY' 或 'FAIL <reason>'；
    退出码：0 正常/已有窗口；3 WebView2 不可用（调用方回退浏览器）。"""
    if os.name != "nt":
        _out("FAIL not-windows")
        return 2
    enable_dpi_awareness()
    ns = _parse(list(sys.argv[1:] if argv is None else argv))
    if not webview2_enabled():
        _out("FAIL disabled")
        return 3
    if no_browser():
        _out("FAIL no-browser")
        return 3
    if not runtime_version():
        _out("FAIL runtime-missing")
        return 3
    ex = find_window()
    if ex:
        activate_existing(ns["url"])
        _out("OK existing")
        return 0
    try:
        ole32.OleInitialize(None)
    except Exception:
        pass
    retried = False
    while True:
        def _on_destroy():
            try:
                user32.PostQuitMessage(0)
            except Exception:
                pass

        app = AppWindow(url=ns["url"], on_destroy=_on_destroy, exit_on_close=ns["exit_on_close"])
        if not app.start():
            _out("FAIL %s" % (app._fatal or "start-failed"))
            return 3
        _out("OK %d" % (app.hwnd or 0))
        deadline = time.time() + 15.0
        while time.time() < deadline and not app._ready and not app._failed:
            if not app.pump_once(0.05):
                time.sleep(0.01)
        if app._ready:
            _out("READY")
        else:
            reason = app._fatal or "init-timeout"
            # 沙箱被拒：自动用 --no-sandbox 重试一次（并记住，下次直接带参数）
            if getattr(app, "_compat_needed", False) and not retried:
                retried = True
                _log("compat retry with args=%r" % COMPAT_FALLBACK_ARGS)
                write_compat_args(COMPAT_FALLBACK_ARGS)
                try:
                    app.close()
                except Exception:
                    pass
                _compat_pause(1.5)
                continue
            _out("FAIL %s" % reason)
            return 3
        app.run()
        if getattr(app, "_compat_needed", False) and not retried:
            # 就绪后又因沙箱失败退出 → 同样重试一次
            retried = True
            _log("compat retry (after ready) with args=%r" % COMPAT_FALLBACK_ARGS)
            write_compat_args(COMPAT_FALLBACK_ARGS)
            _compat_pause(1.5)
            continue
        return 0


if __name__ == "__main__":
    sys.exit(main())
