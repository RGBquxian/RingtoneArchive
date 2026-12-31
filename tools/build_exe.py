# -*- coding: utf-8 -*-
"""第 16/28 项（Windows EXE 打包）：把目录页 + 本地试听服务 + 系统托盘打成一个 onedir 目录版 RingtoneArchive。

产物（第 28 项起由 onefile 改为 onedir）：
  dist/RingtoneArchive/RingtoneArchive.exe   主程序（--windowed）
  dist/RingtoneArchive/_internal/           运行库、站点 index/、webview2/、图标等（sys._MEIPASS 指向这里）
构建中间文件在 build/exe_work 与 build/exe_spec，不污染 index/ 与 .workbuddy/。
当成 onefile 时每次启动都要把整包（旧版含 ffmpeg 时 ~176 MB，现约 81 MB）解压到 %TEMP%\\_MEI*（冷启动约 7 秒），改 onedir 后直接加载，冷启动 1–3 秒；
状态/日志/配置/WebView2 用户数据改放 %LOCALAPPDATA%\\RingtoneArchive\\（见 tools/catalog_paths.py），程序目录可只读。

用法：
  python tools/build_exe.py            # 打包（要求已 pip install pyinstaller）
  python tools/build_exe.py --check    # 只检查依赖与输入是否齐全，不打包
  默认生成可发行目录和 build/ 下的输入、成品摘要。显式 --source-root 生成仅供个人使用的目录。

打包内容（全部只读放进 _internal/，即 sys._MEIPASS）：
  index/                  目录页、catalog_data.js、catalog.html、files/*.js、图标、manifest、service-worker.js 等
  index/embed_index.json  所选索引的运行时副本，供试听按包 id 取 zip 路径
  tools/exe_entry.py      入口：默认 → 托盘 + WebView2 应用窗口（回退浏览器）；内部参数 --serve / --tray / --qr 供子进程拉起；直接子命令转交 catalog_service
  tools/app_window.py     第 27 项：Win32 窗口 + WebView2 控件（纯 ctypes）加载目录页；托盘进程内按需创建
  tools/catalog_paths.py  第 28 项：站点根目录 / 数据目录（%LOCALAPPDATA%\\RingtoneArchive\\）的统一来源
  tools/webview2/WebView2Loader.dll   微软 WebView2 SDK 1.0.4402.50（x64）的 Loader，放进 _internal/webview2/
  build/ringtone_archive.ico          窗口/任务栏图标（多尺寸），放进 _internal/ 根目录
打包形态：PyInstaller 目录版 --onedir --windowed（双击无黑色控制台窗口；在 cmd / PowerShell 里执行子命令时入口自行 AttachConsole 附着父控制台，输出照常可见）。
运行时（sys.frozen）：
  站点根目录 = _MEIPASS（= _internal）；数据目录 = %LOCALAPPDATA%\\RingtoneArchive\\（服务状态/日志/素材库配置/诊断报告/
  应用窗口几何与 WebView2 用户数据）；试听音频从素材库目录只读解压（公开版无配置时默认使用程序目录下的“铃声音效合集”，可在页面服务面板 /
  托盘菜单 / library 子命令里改成自己的目录，配置存数据目录的 library.json）。
  第 30 项起不再自带 ffmpeg：imageio_ffmpeg（约 100 MB）被 --exclude-module 排除，主包从约 181 MB 降到约 81 MB（实测 80.7 MB）；
  需要 amr / wma / aiff / ape / qcp 转码时，把 ffmpeg.exe 放到 <程序目录>\ffmpeg\（可选组件目录，见
  catalog_paths.optional_ffmpeg_dirs）或系统 PATH / RINGTONE_FFMPEG；缺 ffmpeg 时这 6 类降级，其余 97% 照常。
  numpy（合成加速）仍在包内。
图标：index/icon-512.png → 多尺寸 .ico（16/24/32/48/64/128/256）；没有 Pillow 时跳过图标。
"""
import argparse
from contextlib import nullcontext
import os
import shutil
import subprocess
import sys

import json
import tempfile

if __package__:
    from . import catalog_paths as paths, release_guard as guard, release_build
else:
    import catalog_paths as paths
    import release_guard as guard
    import release_build

HERE = paths.SITE_ROOT
TOOLS = os.path.join(HERE, "tools")
BUILD = os.path.join(HERE, "build")
WORK = os.path.join(BUILD, "exe_work")
SPEC = os.path.join(BUILD, "exe_spec")
DIST = os.path.join(HERE, "dist")
NAME = "RingtoneArchive"
ICO = os.path.join(BUILD, "ringtone_archive.ico")
APP_DIR = os.path.join(DIST, NAME)                 # onedir 产物目录：dist/RingtoneArchive/
OLD_ONEFILE = os.path.join(DIST, NAME + ".exe")    # 旧的单文件产物（第 28 项起不再生成，打包成功后清理）


# 所有按需加载的本地模块都在此登记。构建、缺件检查和发布前新旧检查共用。
HIDDEN_IMPORTS = release_build.HIDDEN_IMPORTS
RUNTIME_SOURCES = release_build.RUNTIME_SOURCES


def check_inputs(need_pyinstaller=True, directory=None):
    INDEX = paths.index_dir(directory)
    missing = []
    for p in (*(os.path.join(TOOLS, name) for name in RUNTIME_SOURCES),
              os.path.join(TOOLS, "webview2", "WebView2Loader.dll"), os.path.join(INDEX, "catalog.html"),
              os.path.join(INDEX, "catalog_data.js"), os.path.join(INDEX, "files")):
        if not os.path.exists(p):
            missing.append(p)
    raw = os.path.join(INDEX, "index.json")
    if not os.path.isfile(raw):
        missing.append(raw + "（请先生成原始索引或指定 --index-dir）")
    guard.append_errors(missing, guard.check_source, INDEX)
    if need_pyinstaller:
        try:
            import PyInstaller  # noqa: F401
        except Exception:
            missing.append("PyInstaller（pip install pyinstaller）")
    return missing


def make_ico(directory=None):
    """用 Pillow 把 icon-512.png 转成多尺寸 .ico；Pillow 不可用或失败返回 None（打包照常进行，只是没有图标）。"""
    ICON_PNG = os.path.join(paths.index_dir(directory), "icon-512.png")
    if not os.path.isfile(ICON_PNG):
        return None
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        os.makedirs(BUILD, exist_ok=True)
        img = Image.open(ICON_PNG).convert("RGBA")
        sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        img.save(ICO, format="ICO", sizes=sizes)
        return ICO
    except Exception as exc:
        print("图标生成失败（忽略）：%s" % exc)
        return None


def _add_data(src, dest):
    """PyInstaller 6（Windows）--add-data 语法：SOURCE;DEST（= 号连接参数名；分隔符是分号；DEST 视为目录）。
    SOURCE 必须是绝对路径（相对路径按 specpath 解析，会找不到）；路径含空格时整体作为一个 argv 传给 PyInstaller 没问题。"""
    src = os.path.abspath(src)
    assert os.path.exists(src), src
    return "--add-data=" + src + os.pathsep + dest


def stage_site(directory, destination, source_root=None, *, public=False):
    """只暂存站点资源和运行时索引。原始清单、导入日志、备份均不进入安装包。"""
    # 旧目录可独立抽取白名单站点。正式构建的 check_inputs 对遗留导入报告严格报错。
    guard.check_source(directory, skip_legacy=True)
    replacements = release_build.public_site(directory) if public else {}
    os.makedirs(destination, exist_ok=True)
    assets = list(paths.SITE_FILES) + list(paths.OPTIONAL_SITE_FILES)
    for folder in paths.SITE_SUBDIRS:
        source = os.path.join(directory, folder)
        if os.path.isdir(source):
            assets.extend(folder + "/" + name for name in sorted(os.listdir(source)))
    for relative in assets:
        source = paths.public_asset(directory, relative)
        if source:
            target = os.path.join(destination, relative)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if relative in replacements:
                with open(target, "wb") as stream:
                    stream.write(replacements[relative])
            else:
                shutil.copyfile(source, target)
    embed = os.path.join(destination, "embed_index.json")
    override = source_root or os.environ.get("RINGTONE_SOURCE_ROOT")
    if public:
        with open(embed, "wb") as stream:
            stream.write(replacements["embed_index.json"])
    elif override:
        index = paths.load_index(directory)
        index.setdefault("meta", {})["source_root"] = paths.absolute(override)
        with open(embed, "w", encoding="utf-8") as fh:
            json.dump(index, fh, ensure_ascii=False)
    else:
        shutil.copyfile(os.path.join(directory, "index.json"), embed)
    guard.check_site(destination)


def build(directory=None, source_root=None):
    directory = paths.index_dir(directory)
    missing = check_inputs(need_pyinstaller=True, directory=directory)
    if missing:
        print("打包检查未通过：")
        for m in missing:
            print("  -", m)
        if any("PyInstaller" in x for x in missing):
            print("请先执行：python -m pip install pyinstaller")
        return 1
    # 显式 --source-root 只生成个人目录版。普通发行忽略开发机上的环境变量。
    public = not source_root
    try:
        before = release_build.capture(directory) if public else None
        if public:
            release_build.public_site(directory)
    except (OSError, ValueError) as exc:
        print("构建输入检查失败：", exc)
        return 1
    for d in (WORK, SPEC):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(SPEC, exist_ok=True)
    os.makedirs(DIST, exist_ok=True)
    ico = make_ico(directory)
    # 第 28 项：--onefile → --onedir。PyInstaller 6 的 onedir 产物是 dist/RingtoneArchive/（exe + _internal/），
    # 运行时 sys._MEIPASS 指向 _internal（本脚本的 _add_data 都放进 _internal/）。
    runtime = tempfile.TemporaryDirectory(prefix="runtime-", dir=BUILD) if public else nullcontext(TOOLS)
    with runtime as modules, tempfile.TemporaryDirectory(prefix="site-", dir=BUILD) as staged:
        try:
            if public:
                release_build.stage_runtime(modules, before)
            stage_site(directory, staged, source_root, public=public)
        except (OSError, ValueError, SyntaxError) as exc:
            print("构建暂存失败：", exc)
            return 1
        # 输入与暂存均通过后才允许本轮编译。旧记录不能用于重新构建的成品。
        release_build.receipt(APP_DIR).unlink(missing_ok=True)
        cmd = [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
            "--name", NAME,
            "--distpath", DIST, "--workpath", WORK, "--specpath", SPEC,
            "--paths", modules,
            _add_data(staged, "index"),
            *(arg for module in HIDDEN_IMPORTS for arg in ("--hidden-import", module)),
            "--exclude-module", "tkinter",
            "--exclude-module", "unittest",
            "--exclude-module", "xmlrpc",
            # 第 30 项：ffmpeg（imageio_ffmpeg 自带的 ffmpeg-win-x86_64 约 100 MB）移出主包，改为可选组件
            # （<程序目录>\ffmpeg\ffmpeg.exe，见 catalog_paths.optional_ffmpeg_dirs）；缺它时 6 类格式降级
            "--exclude-module", "imageio_ffmpeg",
        ]
        # 第 27 项：WebView2 Loader（x64）与窗口图标作为数据文件打进 _MEIPASS（app_window 按 HERE/webview2/、
        # HERE/ringtone_archive.ico 查找）；Loader 不随 Python 包分发，直接从 tools/webview2/ 打包。
        cmd += [
            _add_data(os.path.join(TOOLS, "webview2", "WebView2Loader.dll"), "webview2"),
            _add_data(os.path.join(TOOLS, "webview2", "LICENSE.txt"), "webview2"),
            _add_data(os.path.join(TOOLS, "webview2", "NOTICE.txt"), "webview2"),
        ]
        if ico:
            cmd += ["--icon", ico]
            cmd += [_add_data(ico, ".")]
        cmd.append(os.path.join(modules, "exe_entry.py"))
        print("PyInstaller:", " ".join(cmd))
        r = subprocess.run(cmd, cwd=HERE)
        if r.returncode != 0:
            print("PyInstaller 失败，退出码 %s" % r.returncode)
            return r.returncode
    exe = os.path.join(APP_DIR, NAME + ".exe")
    if not os.path.isfile(exe):
        print("未找到产物：%s" % exe)
        return 1
    try:
        if public:
            record = release_build.certify(APP_DIR, directory, before)
            print("已记录 SHA-256：%d 项输入，%d 个程序文件。" %
                  (len(record["inputs"]), len(record["outputs"])))
        else:
            guard.app_files(APP_DIR, directory)
            print("个人目录版含指定素材路径，不生成发行记录。对外分享请去掉 --source-root 重建。")
    except (ValueError, OSError) as exc:
        print("构建产物检查失败，禁止发布：", exc)
        return 1
    total = 0
    for root, _dirs, files in os.walk(APP_DIR):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    # 第 28 项：onedir 之后 dist/RingtoneArchive.exe（旧单文件）不再生成；打包成功就清掉，避免误用旧版
    if os.path.isfile(OLD_ONEFILE):
        try:
            os.remove(OLD_ONEFILE)
            print("已清理旧的单文件产物：%s" % OLD_ONEFILE)
        except OSError as exc:
            print("提示：清理旧单文件产物失败（忽略）：%s" % exc)
    print("构建完成：%s（%.1f MB）" % (exe, os.path.getsize(exe) / 1048576.0))
    print("  整个目录：%s（%.1f MB，含 _internal/；onedir 直接加载，不再解压到 %%TEMP%%\\_MEI*）"
          % (APP_DIR, total / 1048576.0))
    has_ff = os.path.exists(os.path.join(APP_DIR, "_internal", "imageio_ffmpeg"))
    print("  ffmpeg：%s" % ("已打进包（imageio_ffmpeg）" if has_ff else
          "未随包（第 30 项起可选组件：把 ffmpeg.exe 放到程序目录\\ffmpeg\\ 即可启用 6 类格式转码）"))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="打包 RingtoneArchive（PyInstaller onedir 目录版）")
    parser.add_argument("--check", action="store_true", help="只检查依赖与输入，不打包")
    ns = paths.add_arguments(parser).parse_args(argv)
    if ns.check:
        missing = check_inputs(need_pyinstaller=True, directory=ns.index_dir)
        if not missing and not ns.source_root:
            guard.append_errors(missing, release_build.public_site, ns.index_dir)
        if missing:
            print("构建检查未通过：")
            for m in missing:
                print("  -", m)
            return 1
        print("依赖与输入齐全：PyInstaller / index / catalog_*.py / 所选目录的 index.json 均可读。")
        return 0
    return build(ns.index_dir, ns.source_root)


if __name__ == "__main__":
    sys.exit(main())
