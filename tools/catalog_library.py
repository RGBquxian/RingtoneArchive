# -*- coding: utf-8 -*-
"""第 22 项（素材库路径可配置）：铃声素材库根目录的读取、校验、保存与目录选择。

背景：试听音频从原始素材库 zip 只读解压；早期版本硬编码 D:\\铃声音效合集，别人机器上没有这个盘
就只能看不能听。现在把「素材库根目录」做成用户可配置项：

  - 配置文件：<数据目录>\\library.json
      {"source_root": "E:\\\\我的素材库", "updated_at": "2026-12-25 10:00:00"}
    数据目录：第 28 项起打包版是 %LOCALAPPDATA%\\RingtoneArchive\\，源码运行是工作区 .workbuddy\\
    （与 catalog_paths.DATA_DIR 一致）。
    没有配置文件或 source_root 为空 = 使用默认目录（索引 meta.source_root，通常 D:\\铃声音效合集）。
  - 三处入口共用本模块：页面「本地服务状态」面板（HTTP /__service）、托盘右键菜单、命令行
    （catalog_service.py library ... / RingtoneArchive.exe library ...）。
  - 不写 localStorage：exe 换浏览器、清缓存都仍然生效；局域网手机访问也读同一份服务端配置。
  - 校验：目录必须存在，且能对照索引找到至少一个铃声包 zip，避免误选品牌子目录或空目录。
"""
import json
import os
import sys
import time

FROZEN = bool(getattr(sys, "frozen", False))
_TOOLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.append(_TOOLS_DIR)
import catalog_paths as _paths  # noqa: E402
HERE = _paths.SITE_ROOT
DATA_ROOT = _paths.DATA_ROOT
DATA_DIR = _paths.DATA_DIR

LIBRARY_FILE = os.path.join(DATA_DIR, "library.json")
DEFAULT_ROOT = r"D:\铃声音效合集"
OLD_INDEX_JSON = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\index\index.json"
_INDEX_SAMPLE_CACHE = {}


def input_path(path):
    """清洗用户输入：去首尾空白与成对引号、展开 %VAR% / ~。不做绝对路径转换（用于判断是否完整路径）。"""
    s = str(path or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    if not s:
        return ""
    try:
        s = os.path.expandvars(os.path.expanduser(s))
    except Exception:
        pass
    return s


def normalize(path):
    """规范化用户给的目录：清洗输入后转绝对路径 + 规范分隔符。空值返回 ""。"""
    s = input_path(path)
    if not s:
        return ""
    try:
        s = os.path.normpath(os.path.abspath(s))
    except Exception:
        pass
    return s


def load_config():
    """读取 library.json；不存在/损坏返回 {}。"""
    try:
        with open(LIBRARY_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def configured_root(default=DEFAULT_ROOT):
    """返回 (素材库根目录, 是否自定义)。没有有效配置时用 default（默认目录）。"""
    root = normalize(load_config().get("source_root") or "")
    if root:
        return root, True
    base = normalize(default) if default else ""
    return (base or DEFAULT_ROOT), False


def configured_or_none():
    """只返回用户明确配置的素材库目录（没有配置返回 None）；供开发脚本（验证 / 导入 / 指纹）使用：
    配置了就用配置覆盖索引 meta.source_root，没配置就沿用原来的默认行为。"""
    root = normalize(load_config().get("source_root") or "")
    return root or None


def save_root(path):
    """保存自定义素材库根目录（原子替换写 library.json）；返回规范化后的路径。"""
    norm = normalize(path)
    os.makedirs(os.path.dirname(LIBRARY_FILE), exist_ok=True)
    data = {"source_root": norm, "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    tmp = LIBRARY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, LIBRARY_FILE)
    return norm


def reset_root():
    """清除自定义配置（恢复默认素材库目录）。"""
    try:
        os.remove(LIBRARY_FILE)
    except FileNotFoundError:
        pass


def index_samples(here=None):
    """从索引读取全部包的相对路径（形如 360/360 F4（360OS 1）.zip），用于校验目录。
    打包后读 _MEIPASS/index/embed_index.json；源码运行读旧工作区 index.json；结果按路径缓存。"""
    here = here or HERE
    candidates = [
        os.path.join(here, "index", "embed_index.json"),
        OLD_INDEX_JSON,
        os.path.join(here, "index", "index.json"),
    ]
    for path in candidates:
        if not path or not os.path.isfile(path):
            continue
        key = os.path.normcase(path)
        cached = _INDEX_SAMPLE_CACHE.get(key)
        if cached is not None:
            return cached
        try:
            with open(path, encoding="utf-8") as fh:
                idx = json.load(fh)
            paths = [p.get("path") for p in idx.get("packages", []) if isinstance(p, dict) and p.get("path")]
            _INDEX_SAMPLE_CACHE[key] = paths
            return paths
        except Exception:
            continue
    return []


def check_root(root, here=None, samples=None):
    """检查素材库目录是否可用，返回 (ok, 中文错误说明)。ok=True 时说明为空。
    samples 为索引里的包相对路径列表（调用方可直接传内存中的 PACKAGES）；省略时从索引文件读取。"""
    given = input_path(root)
    if not given:
        return False, "还没有设置素材库目录。"
    if not os.path.isabs(given):
        return False, "请使用完整路径（例如 %s）：%s" % (DEFAULT_ROOT, given)
    root = normalize(given)
    if not os.path.exists(root):
        return False, "目录不存在：%s" % root
    if not os.path.isdir(root):
        return False, "这不是一个文件夹：%s" % root
    if samples is None:
        samples = index_samples(here)
    if samples:
        for rel in samples:
            try:
                if os.path.isfile(os.path.join(root, rel)):
                    return True, ""
            except (OSError, ValueError):
                continue
        return False, "这个目录里没有找到索引中的铃声包（请选择包含各品牌子文件夹的素材库根目录）：%s" % root
    # 没有索引可用时退化为：目录下能否找到任意 zip（上限遍历 5000 个目录项，避免误选整块磁盘卡住）
    seen = 0
    for _cur, _dirs, files in os.walk(root):
        seen += 1
        if any(f.lower().endswith(".zip") for f in files):
            return True, ""
        if seen >= 5000:
            break
    return False, "这个目录里没有找到铃声 zip 包：%s" % root


# ---------- Windows 文件夹选择对话框（纯 ctypes，不依赖 tkinter） ----------
def pick_folder(title="选择铃声素材库根目录", initial=None):
    """弹出 Windows 文件夹选择框（支持在编辑框里直接粘贴路径）。
    返回 (path, error)：选中 → (路径, None)；用户取消 → (None, None)；无法弹出 → (None, 中文错误)。
    环境变量 RINGTONE_NO_FOLDER_DIALOG=1 时直接返回错误（自动化/无桌面环境用）。
    注意：文件夹对话框只选目录、不检查目录内容；目录是否像素材库由调用方 check_root 校验并提示。"""
    if os.name != "nt":
        return None, "当前系统不支持图形化选择文件夹，请手动输入目录路径"
    if (os.environ.get("RINGTONE_NO_FOLDER_DIALOG") or "").strip().lower() in ("1", "on", "true", "yes"):
        return None, "当前环境已禁用文件夹选择窗口，请手动输入目录路径"
    try:
        import ctypes
        from ctypes import wintypes
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        user32 = ctypes.WinDLL("user32", use_last_error=True)

        BIF_RETURNONLYFSDIRS = 0x0001
        BIF_EDITBOX = 0x0010
        BIF_NEWDIALOGSTYLE = 0x0040
        BFFM_INITIALIZED = 1
        BFFM_SETSELECTIONW = 0x0400 + 103  # WM_USER + 103

        class BROWSEINFOW(ctypes.Structure):
            _fields_ = [
                ("hwndOwner", wintypes.HWND),
                ("pidlRoot", ctypes.c_void_p),
                ("pszDisplayName", wintypes.LPWSTR),
                ("lpszTitle", wintypes.LPCWSTR),
                ("ulFlags", wintypes.UINT),
                ("lpfn", ctypes.c_void_p),
                ("lParam", wintypes.LPARAM),
                ("iImage", ctypes.c_int),
            ]

        BFFCALLBACK = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT,
                                         wintypes.LPARAM, wintypes.LPARAM)
        user32.SendMessageW.restype = ctypes.c_ssize_t
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

        start_dir = normalize(initial) if initial else ""
        if start_dir and not os.path.isdir(start_dir):
            start_dir = ""

        def _cb(hwnd, msg, _lparam, _data):
            if msg == BFFM_INITIALIZED and start_dir:
                try:
                    text = ctypes.c_wchar_p(start_dir)
                    user32.SendMessageW(hwnd, BFFM_SETSELECTIONW, 1,
                                        ctypes.cast(text, ctypes.c_void_p).value)
                except Exception:
                    pass
            return 0

        callback = BFFCALLBACK(_cb)
        shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
        shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
        shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
        shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoTaskMemFree.restype = None
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

        hr = ole32.CoInitializeEx(None, 0x00000002)  # COINIT_APARTMENTTHREADED
        need_uninit = hr in (0, 1)  # S_OK / S_FALSE
        try:
            display = ctypes.create_unicode_buffer(1024)
            info = BROWSEINFOW()
            info.hwndOwner = None
            info.pidlRoot = None
            info.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
            info.lpszTitle = title
            info.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
            info.lpfn = ctypes.cast(callback, ctypes.c_void_p)
            info.lParam = 0
            pidl = shell32.SHBrowseForFolderW(ctypes.byref(info))
            if not pidl:
                return None, None  # 用户取消
            try:
                path_buf = ctypes.create_unicode_buffer(32768)
                ok = shell32.SHGetPathFromIDListW(pidl, path_buf)
                path = path_buf.value if ok else ""
            finally:
                ole32.CoTaskMemFree(pidl)
            if not path:
                return None, None
            return path, None
        finally:
            if need_uninit:
                ole32.CoUninitialize()
    except Exception as exc:
        return None, "打开文件夹选择窗口失败：%s" % exc
