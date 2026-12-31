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
import argparse
import json
import re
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


def managed_ffmpeg_dir():
    """独立的托管区。外部安装目录的文件永不由本应用修改。"""
    return os.path.abspath(os.path.join(DATA_DIR, "components", "ffmpeg"))


def optional_ffmpeg_dirs():
    """第 30 项：用户手动提供的 ffmpeg 目录，仅供查找。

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


# 统一入口。仅显式传入 CLI 路径时才覆盖子进程环境，不把临时选择写入 library.json。
DEFAULT_SOURCE_ROOT = r"D:\铃声音效合集"
LIBRARY_FILE = os.path.join(DATA_DIR, "library.json")


def absolute(value):
    return os.path.abspath(os.path.expandvars(os.path.expanduser(os.fspath(value))))


def index_dir(value=None, *, here=None):
    return absolute(value or os.environ.get("RINGTONE_INDEX_DIR") or
                    os.path.join(here or SITE_ROOT, "index"))


def index_candidates(directory=None):
    folder = index_dir(directory)
    names = ("embed_index.json", "index.json") if FROZEN else ("index.json", "embed_index.json")
    return [os.path.join(folder, name) for name in names]


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_index(directory=None, *, runtime=False):
    """开发构建仅使用原始输入，运行时才允许使用打包精简目录。"""
    folder = index_dir(directory)
    candidates = index_candidates(folder) if runtime else [os.path.join(folder, "index.json")]
    for path in candidates:
        if os.path.isfile(path):
            return read_json(path)
    raise FileNotFoundError("找不到索引 %s，请先运行 tools/build_index.py 或指定 --index-dir" %
                            " / ".join(candidates))


def load_library(path=None):
    try:
        config = read_json(path or LIBRARY_FILE)
        if isinstance(config, dict):
            return config
    except (OSError, ValueError):
        pass
    return {}


def default_source(directory=None, meta=None):
    if meta is None:
        try:
            meta = load_index(directory, runtime=True).get("meta", {})
        except FileNotFoundError:
            meta = {}
    return absolute(meta.get("source_root") or DEFAULT_SOURCE_ROOT)


def source_override(value=None, *, library_file=None):
    """返回显式选择的素材库目录，未配置时保留 None 供界面区分默认路径。"""
    root = value or os.environ.get("RINGTONE_SOURCE_ROOT")
    if not root:
        root = str(load_library(library_file).get("source_root") or "").strip().strip('"')
    return absolute(root) if root else None


def source_root(value=None, *, directory=None, meta=None, library_file=None):
    """命令行 > 进程环境 > 个人配置 > 所选索引元数据 > 兼容默认值。"""
    return source_override(value, library_file=library_file) or default_source(directory, meta)


def add_arguments(parser, *, root_alias=False, staging=False):
    parser.add_argument("--index-dir", type=absolute, default=index_dir(),
                        help="原始索引和目录产物所在目录（默认项目内 index/）")
    aliases = ["--root"] if root_alias else []
    parser.add_argument("--source-root", *aliases, type=absolute,
                        help="ZIP 素材库目录（优先于个人设置与索引默认值）")
    if staging:
        # 仅供入库候选构建使用。元数据始终登记最终路径，只有读取该包时才重定向。
        parser.add_argument("--staged-package", nargs=2, type=absolute, help=argparse.SUPPRESS)
    return parser


def parse_paths(description, argv=None, *, staging=False):
    parser = add_arguments(argparse.ArgumentParser(description=description), staging=staging)
    return parser.parse_args(argv)


def package_file(root, relative, staged=None):
    """在只读构建中只映射选定的那个包，正式路径、品牌、包号均按原逻辑计算。"""
    path = os.path.join(root, relative.replace("/", os.sep))
    if staged and os.path.normcase(os.path.abspath(path)) == os.path.normcase(staged[0]):
        return staged[1]
    return path


def apply_environment(args):
    """服务、托盘与诊断模块共用本次启动的绝对路径，避免子进程切换目录后路径失效。"""
    os.environ["RINGTONE_INDEX_DIR"] = index_dir(args.index_dir)
    source = args.source_root or os.environ.get("RINGTONE_SOURCE_ROOT")
    if source:
        os.environ["RINGTONE_SOURCE_ROOT"] = absolute(source)


def runtime_options():
    """状态文件只记录本进程使用的目录和临时覆盖，不将其转成用户的永久设置。"""
    return {"index_dir": index_dir(), "source_override": os.environ.get("RINGTONE_SOURCE_ROOT")}


# 自定义目录还会包含原始索引、导入记录和备份。仅公开与打包浏览器需要的资源。
STATIC_FILES = ("manifest.json", "service-worker.js", "icon.svg", "icon-192.png",
                "icon-512.png", "icon-maskable-512.png")
SITE_FILES = ("catalog.html", "catalog_data.js", "charts.json") + STATIC_FILES
# 可选生成资源：存在时随站点发布并参与离线摘要，不强制旧目录具备。
OPTIONAL_SITE_FILES = ("name_index.js",)
SITE_SUBDIRS = {"files": ".js", "covers": ".webp"}


def is_site_asset(relative):
    """只接受生成器的名称格式。子目录里任意的脚本、日志和隐藏文件一律不公开。"""
    return (relative in SITE_FILES or relative in OPTIONAL_SITE_FILES or
            re.fullmatch(r"files/p[0-9]{4,}\.js", relative) is not None or
            re.fullmatch(r"covers/(brand|family|kind)-[a-z0-9]+(?:-[a-z0-9]+)*\.webp", relative) is not None)


def public_asset(directory, relative):
    """GET、HEAD、图标和打包共用资源白名单，不跟随站点内的链接或目录联接。"""
    if not is_site_asset(relative):
        return None
    base = os.path.realpath(directory)
    path = os.path.normpath(os.path.join(base, relative))
    if os.path.realpath(path) != path or not os.path.isfile(path):
        return None
    return path
