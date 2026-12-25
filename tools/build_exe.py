# -*- coding: utf-8 -*-
"""第 16/28 项（Windows EXE 打包）：把目录页 + 本地试听服务 + 系统托盘打成一个 onedir 目录版 RingtoneArchive。

产物（第 28 项起由 onefile 改为 onedir）：
  dist/RingtoneArchive/RingtoneArchive.exe   主程序（--windowed）
  dist/RingtoneArchive/_internal/           运行库、站点 index/、webview2/、图标、ffmpeg 等（sys._MEIPASS 指向这里）
构建中间文件在 build/exe_work 与 build/exe_spec，不污染 index/ 与 .workbuddy/。
当成 onefile 时每次启动都要把整包（旧版含 ffmpeg 时 ~176 MB，现约 81 MB）解压到 %TEMP%\\_MEI*（冷启动约 7 秒），改 onedir 后直接加载，冷启动 1–3 秒；
状态/日志/配置/WebView2 用户数据改放 %LOCALAPPDATA%\\RingtoneArchive\\（见 tools/catalog_paths.py），程序目录可只读。

用法：
  python tools/build_exe.py            # 打包（要求已 pip install pyinstaller）
  python tools/build_exe.py --check    # 只检查依赖与输入是否齐全，不打包

打包内容（全部只读放进 _internal/，即 sys._MEIPASS）：
  index/                  目录页、catalog_data.js、catalog.html、files/*.js（1110 个分片）、图标、manifest、service-worker.js 等
  index/embed_index.json  旧工作区 index.json 的只读拷贝（1.7 MB；试听时按包 id 取 zip 路径，EXE 不再依赖旧工作区）
  tools/exe_entry.py      入口：默认 → 托盘 + WebView2 应用窗口（回退浏览器）；内部参数 --serve / --tray / --qr 供子进程拉起；直接子命令转交 catalog_service
  tools/app_window.py     第 27 项：Win32 窗口 + WebView2 控件（纯 ctypes）加载目录页；托盘进程内按需创建
  tools/catalog_paths.py  第 28 项：站点根目录 / 数据目录（%LOCALAPPDATA%\\RingtoneArchive\\）的统一来源
  tools/webview2/WebView2Loader.dll   微软 WebView2 SDK 1.0.4402.50（x64）的 Loader，放进 _internal/webview2/
  build/ringtone_archive.ico          窗口/任务栏图标（多尺寸），放进 _internal/ 根目录
打包形态：PyInstaller 目录版 --onedir --windowed（双击无黑色控制台窗口；在 cmd / PowerShell 里执行子命令时入口自行 AttachConsole 附着父控制台，输出照常可见）。
运行时（sys.frozen）：
  站点根目录 = _MEIPASS（= _internal）；数据目录 = %LOCALAPPDATA%\\RingtoneArchive\\（服务状态/日志/素材库配置/诊断报告/
  应用窗口几何与 WebView2 用户数据）；试听音频从素材库目录只读解压（默认 D:\\铃声音效合集，可在页面服务面板 /
  托盘菜单 / library 子命令里改成自己的目录，配置存数据目录的 library.json）。
  第 30 项起不再自带 ffmpeg：imageio_ffmpeg（约 100 MB）被 --exclude-module 排除，主包从约 181 MB 降到约 81 MB（实测 80.7 MB）；
  需要 amr / wma / aiff / ape / qcp 转码时，把 ffmpeg.exe 放到 <程序目录>\ffmpeg\（可选组件目录，见
  catalog_paths.optional_ffmpeg_dirs）或系统 PATH / RINGTONE_FFMPEG；缺 ffmpeg 时这 6 类降级，其余 97% 照常。
  numpy（合成加速）仍在包内。
图标：index/icon-512.png → 多尺寸 .ico（16/24/32/48/64/128/256）；没有 Pillow 时跳过图标。
"""
import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(HERE, "tools")
INDEX = os.path.join(HERE, "index")
OLD_INDEX = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\index\index.json"
ENTRY = os.path.join(TOOLS, "exe_entry.py")
ICON_PNG = os.path.join(INDEX, "icon-512.png")
BUILD = os.path.join(HERE, "build")
WORK = os.path.join(BUILD, "exe_work")
SPEC = os.path.join(BUILD, "exe_spec")
DIST = os.path.join(HERE, "dist")
NAME = "RingtoneArchive"
ICO = os.path.join(BUILD, "ringtone_archive.ico")
APP_DIR = os.path.join(DIST, NAME)                 # onedir 产物目录：dist/RingtoneArchive/
OLD_ONEFILE = os.path.join(DIST, NAME + ".exe")    # 旧的单文件产物（第 28 项起不再生成，打包成功后清理）


def check_inputs(need_pyinstaller=True):
    missing = []
    for p in (ENTRY, os.path.join(TOOLS, "catalog_service.py"), os.path.join(TOOLS, "serve_catalog.py"),
              os.path.join(TOOLS, "catalog_tray.py"), os.path.join(TOOLS, "catalog_qr.py"),
              os.path.join(TOOLS, "catalog_library.py"), os.path.join(TOOLS, "catalog_diag.py"),
              os.path.join(TOOLS, "catalog_synth.py"), os.path.join(TOOLS, "app_window.py"),
              os.path.join(TOOLS, "catalog_ffmpeg.py"),
              os.path.join(TOOLS, "catalog_paths.py"),
              os.path.join(TOOLS, "webview2", "WebView2Loader.dll"), os.path.join(INDEX, "catalog.html"),
              os.path.join(INDEX, "catalog_data.js"), os.path.join(INDEX, "files")):
        if not os.path.exists(p):
            missing.append(p)
    if not os.path.isfile(OLD_INDEX):
        missing.append(OLD_INDEX + "（旧工作区 index.json，试听按包 id 取 zip 用）")
    if need_pyinstaller:
        try:
            import PyInstaller  # noqa: F401
        except Exception:
            missing.append("PyInstaller（pip install pyinstaller）")
    return missing


def make_ico():
    """用 Pillow 把 icon-512.png 转成多尺寸 .ico；Pillow 不可用或失败返回 None（打包照常进行，只是没有图标）。"""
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


def prepare_embed():
    """把旧工作区 index.json 复制为 index/embed_index.json —— 注意：这是 index/ 下唯一由本脚本临时写入的文件，
    打包完立即删除（不留在 index/ 产物里；serve_catalog 源码运行仍读旧工作区路径，EXE 运行时读 _MEIPASS 里的拷贝）。"""
    dst = os.path.join(INDEX, "embed_index.json")
    shutil.copyfile(OLD_INDEX, dst)
    return dst


def build():
    missing = check_inputs(need_pyinstaller=True)
    if missing:
        print("缺少打包依赖/输入：")
        for m in missing:
            print("  -", m)
        print("请先执行：python -m pip install pyinstaller")
        return 1
    for d in (WORK, SPEC):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(SPEC, exist_ok=True)
    os.makedirs(DIST, exist_ok=True)
    embed = prepare_embed()
    ico = make_ico()
    # 第 28 项：--onefile → --onedir。PyInstaller 6 的 onedir 产物是 dist/RingtoneArchive/（exe + _internal/），
    # 运行时 sys._MEIPASS 指向 _internal（本脚本的 _add_data 都放进 _internal/）。
    shutil.rmtree(APP_DIR, ignore_errors=True)
    try:
        cmd = [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
            "--name", NAME,
            "--distpath", DIST, "--workpath", WORK, "--specpath", SPEC,
            "--paths", TOOLS,
            # 整个 index/ 目录（含 prepare_embed 刚放进去的 embed_index.json）以 "index" 为 DEST 打进 _internal/index/
            _add_data(INDEX, "index"),
            # 可选/懒加载依赖：catalog_* 由入口函数内延迟 import，这里显式声明避免被裁剪
            "--hidden-import", "catalog_qr",
            "--hidden-import", "catalog_synth",
            "--hidden-import", "catalog_service",
            "--hidden-import", "catalog_tray",
            "--hidden-import", "serve_catalog",
            "--hidden-import", "catalog_library",
            "--hidden-import", "catalog_diag",
            "--hidden-import", "catalog_paths",
            "--hidden-import", "app_window",
            "--hidden-import", "catalog_ffmpeg",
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
        cmd.append(ENTRY)
        print("PyInstaller:", " ".join(cmd))
        r = subprocess.run(cmd, cwd=HERE)
        if r.returncode != 0:
            print("PyInstaller 失败，退出码 %s" % r.returncode)
            return r.returncode
    finally:
        try:
            os.remove(embed)
        except OSError:
            pass
    exe = os.path.join(APP_DIR, NAME + ".exe")
    if not os.path.isfile(exe):
        print("未找到产物：%s" % exe)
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


def main():
    parser = argparse.ArgumentParser(description="打包 RingtoneArchive（PyInstaller onedir 目录版）")
    parser.add_argument("--check", action="store_true", help="只检查依赖与输入，不打包")
    ns = parser.parse_args()
    if ns.check:
        missing = check_inputs(need_pyinstaller=True)
        if missing:
            print("缺少：")
            for m in missing:
                print("  -", m)
            return 1
        print("依赖与输入齐全：PyInstaller / index / catalog_*.py / 旧工作区 index.json 均可读。")
        return 0
    return build()


if __name__ == "__main__":
    sys.exit(main())
