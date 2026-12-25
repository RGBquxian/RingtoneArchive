# -*- coding: utf-8 -*-
"""第 28 项（onedir 安装版 + 数据目录）：站点根目录 / 数据目录的统一来源。

各模块（catalog_service / serve_catalog / catalog_library / catalog_diag / catalog_tray /
exe_entry / app_window）都从这里取路径，不再各自推导：

  - 源码运行（非冻结）：站点根目录 = 工作区根；数据目录 = <工作区根>\\.workbuddy
    （与第 28 项之前完全一致，开发/自测行为不变）。
  - 打包运行（sys.frozen，PyInstaller onedir）：站点根目录 = sys._MEIPASS
    （即 dist\\RingtoneArchive\\_internal，随包的只读资源 index/、webview2/、图标）；
    数据目录 = %LOCALAPPDATA%\\RingtoneArchive
    （服务状态 catalog_service.json / 托盘记录 catalog_tray.json / 日志 catalog_service.log /
      局域网二维码 lan_qr.svg / 诊断报告 catalog_diag_*.txt / exe_error.log /
      素材库配置 library.json / 应用窗口几何与兼容记录 / WebView2 用户数据目录）。
    onedir 安装后程序目录可能只读（例如装到 Program Files），状态类文件统一放用户本地数据目录；
    极端环境读不到 LOCALAPPDATA 时回退到 exe 所在目录。
"""
import os
import sys

FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    SITE_ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    _local = (os.environ.get("LOCALAPPDATA") or "").strip()
    DATA_ROOT = os.path.join(_local, "RingtoneArchive") if _local else APP_DIR
    # 冻结版的数据直接放在 %LOCALAPPDATA%\RingtoneArchive\（不再多套一层 .workbuddy）
    DATA_DIR = DATA_ROOT
else:
    SITE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    APP_DIR = SITE_ROOT
    DATA_ROOT = SITE_ROOT
    DATA_DIR = os.path.join(SITE_ROOT, ".workbuddy")


def optional_ffmpeg_dirs():
    """第 30 项：可选组件 ffmpeg 的查找目录（按优先级）。

    主包不再自带 ffmpeg（imageio_ffmpeg 约 100 MB），需要 amr / wma / aiff / ape / qcp 转码时
    由用户自行放置 ffmpeg.exe：
      - 打包版：<exe 所在目录>\\ffmpeg\\、%LOCALAPPDATA%\\RingtoneArchive\\ffmpeg\\、_internal\\ffmpeg\\
      - 源码运行：<工作区根>\\ffmpeg\\、<工作区根>\\.workbuddy\\ffmpeg\\
    每个目录下找 ffmpeg.exe（也接受 bin\\ffmpeg.exe）。serve_catalog.find_ffmpeg 与
    catalog_diag._detect_ffmpeg 都按这里返回的顺序查找（排在 PATH 之后、imageio_ffmpeg 之前）。
    """
    dirs = [os.path.join(APP_DIR, "ffmpeg"), os.path.join(DATA_DIR, "ffmpeg")]
    site_ff = os.path.join(SITE_ROOT, "ffmpeg")
    if os.path.normcase(site_ff) not in [os.path.normcase(d) for d in dirs]:
        dirs.append(site_ff)
    out = []
    seen = set()
    for d in dirs:
        key = os.path.normcase(os.path.abspath(d))
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


def find_optional_ffmpeg():
    """在 optional_ffmpeg_dirs() 里找 ffmpeg.exe，找到返回完整路径，否则返回 ""。"""
    for d in optional_ffmpeg_dirs():
        for cand in (os.path.join(d, "ffmpeg.exe"), os.path.join(d, "bin", "ffmpeg.exe")):
            if os.path.isfile(cand):
                return cand
    return ""
