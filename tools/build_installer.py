# -*- coding: utf-8 -*-
"""第 29 项（Inno Setup 安装包）：把 dist/RingtoneArchive/（onedir 程序目录）打成 Windows 安装向导
dist/RingtoneArchiveSetup.exe。

用法：
  python tools/build_installer.py            # 生成 dist/RingtoneArchiveSetup.exe（并写 .sha256）
  python tools/build_installer.py --check    # 只检查 ISCC / 输入是否齐全，不编译
  python tools/build_installer.py --out <路径.exe>   # 指定输出路径（默认 dist/RingtoneArchiveSetup.exe）

依赖：本机需安装 Inno Setup 6（ISCC.exe）。查找顺序：环境变量 INNO_SETUP_ISCC → PATH → 常见安装目录
（%LOCALAPPDATA%\\Programs\\Inno Setup 6、C:\\Program Files (x86)\\Inno Setup 6、C:\\Program Files\\Inno Setup 6）。
未安装时提示（winget install JRSoftware.InnoSetup 或 https://jrsoftware.org/isdl.php）。

安装包内容（tools/installer.iss，UTF-8 BOM + CRLF）：
  - 简体中文向导（tools/inno/ChineseSimplified.isl），modern 风格；按用户安装（PrivilegesRequired=lowest），
    默认装到 %LOCALAPPDATA%\\Programs\\RingtoneArchive，不需要管理员权限。
  - 装 dist/RingtoneArchive/ 整个目录（RingtoneArchive.exe + _internal\\）；程序只读，数据在
    %LOCALAPPDATA%\\RingtoneArchive\\（升级和普通卸载保留，选择删除数据时清理）。
  - 开始菜单（系统铃声档案馆 / 卸载）、可选桌面快捷方式（默认勾选）、可选开机自启（默认不勾，写 HKCU Run
    "RingtoneArchiveCatalog" = "<安装目录>\\RingtoneArchive.exe" --tray，与程序内 autostart on 一致）。
  - 控制面板「应用和功能」卸载项（HKCU\\...\\Uninstall\\{AppId}_is1，Inno 自动写；显示名「系统铃声档案馆 <版本>」）。
  - 升级前停旧进程：PrepareToInstall 读旧 InstallLocation（HKLM/HKCU 卸载项）→ 执行旧程序 `stop`
    （停服务 + 关托盘/窗口）。停止失败则中止安装。
  - 卸载：InitializeUninstall 先停程序；交互卸载询问「是否同时删除个人数据（%LOCALAPPDATA%\\RingtoneArchive）」
    默认「否=保留」；静默卸载默认保留，/DELETEUSERDATA 或环境变量 RINGTONE_UNINSTALL_DELETE_DATA=1 才删；
    卸载后清理指向本程序的 HKCU Run 自启项。
  - 静默安装（测试/批量）：RingtoneArchiveSetup.exe /SILENT /DIR="D:\\Apps\\RingtoneArchive"
    [/TASKS="desktopicon,autostart"] [/LOG="x.log"] [/NORESTART]；静默卸载：<安装目录>\\unins000.exe /SILENT
    [/DELETEUSERDATA]。

版本号读 tools/exe_entry.py 的 VERSION（通过 ISCC 预处理器 /DAppVersion=... 传入），不在脚本里手写；
安装包时间戳由 Inno 取当前时间（Setup 文件头含编译时间），不追求字节级可复现（安装包本身带时间戳）。
不打包 dist/.workbuddy/、dist/RingtoneArchive-v*.zip 与其它文件：只取 dist/RingtoneArchive/ 目录。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import time

if __package__:
    from . import catalog_paths as paths, release_guard as guard, release_build
else:
    import catalog_paths as paths
    import release_guard as guard
    import release_build

HERE = paths.SITE_ROOT
TOOLS = os.path.join(HERE, "tools")
DIST = os.path.join(HERE, "dist")
APP_DIR = os.path.join(DIST, "RingtoneArchive")
EXE = os.path.join(APP_DIR, "RingtoneArchive.exe")
INTERNAL = os.path.join(APP_DIR, "_internal")
ENTRY = os.path.join(TOOLS, "exe_entry.py")
ISS = os.path.join(TOOLS, "installer.iss")
LANG_FILE = os.path.join(TOOLS, "inno", "ChineseSimplified.isl")
LEGACY = os.path.join(TOOLS, "inno", "legacy-files.json")
ICON_FILE = os.path.join(HERE, "build", "ringtone_archive.ico")
OUT_DEFAULT = os.path.join(DIST, "RingtoneArchiveSetup.exe")
# 安装包 AppId（与 tools/installer.iss 默认值一致；改这里要同步改 iss）
APP_ID = "D0D1D7C4-378B-4C7C-A7B4-CEEB9294242D"

ISCC_CANDIDATES = [
    r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe",
    r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    r"C:\Program Files\Inno Setup 6\ISCC.exe",
]


def app_version():
    """从 tools/exe_entry.py 读 VERSION（不 import，避免副作用）。"""
    try:
        with open(ENTRY, "r", encoding="utf-8") as fh:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', fh.read(), re.M)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return ""


def find_iscc():
    """找 ISCC.exe：环境变量 INNO_SETUP_ISCC → PATH → 常见安装目录；找不到返回 ''。"""
    env = (os.environ.get("INNO_SETUP_ISCC") or "").strip().strip('"')
    if env and os.path.isfile(env):
        return env
    w = shutil.which("ISCC.exe") or shutil.which("iscc")
    if w and os.path.isfile(w):
        return w
    for c in ISCC_CANDIDATES:
        p = os.path.expandvars(c)
        if os.path.isfile(p):
            return p
    return ""


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def check_inputs(need_iscc=True, directory=None):
    """检查生成安装包需要的输入；返回缺失项列表（空 = 齐全）。"""
    missing = []
    if not os.path.isfile(EXE):
        missing.append(EXE + "（先执行 python tools/build_exe.py 打包）")
    elif not os.path.isdir(INTERNAL):
        missing.append(INTERNAL + "（onedir 的 _internal/ 缺失，先重新打包）")
    if not os.path.isfile(ISS):
        missing.append(ISS)
    if not os.path.isfile(LANG_FILE):
        missing.append(LANG_FILE + "（简体中文语言文件）")
    if not app_version():
        missing.append(ENTRY + "（读不到 VERSION）")
    if need_iscc and not find_iscc():
        missing.append("ISCC.exe（Inno Setup 6 未安装；可 winget install JRSoftware.InnoSetup，或到 https://jrsoftware.org/isdl.php 下载）")
    source = paths.index_dir(directory)
    guard.append_errors(missing, release_build.verify, APP_DIR, source)
    guard.append_errors(missing, legacy_script, [])
    return missing


def legacy_script(current):
    """仅生成已知旧包中、本次已经不再交付的文件。内容是否仍为原件由安装器判断。"""
    current = {name.casefold() for name in current}
    with open(LEGACY, encoding="utf-8") as stream:
        doc = json.load(stream)
    files = doc.get("files") if isinstance(doc, dict) else None
    if not isinstance(files, dict) or not files:
        raise guard.UnsafeRelease("旧版文件摘要清单无效")
    lines = []
    for rel, digest in sorted(files.items()):
        guard._check_path(rel)
        if not rel.startswith("_internal/") or "'" in rel or not isinstance(digest, str) or not re.fullmatch(
                r"[a-f0-9]{64}", digest):
            raise guard.UnsafeRelease("旧版文件名或 SHA-256 无效：" + rel)
        # 只为已下架的研究元数据开例外，其余均遵守目录版文件类型限制。
        if not re.fullmatch(r"_internal/index/(?:batch/)?[\w-]+\.(?:json|md)", rel):
            guard._app_file(rel)
        if rel.casefold() not in current:
            lines.append("  RetireOriginal('%s', '%s');" % (rel.replace("/", "\\"), digest))
    return "\n".join(lines) + "\n"


def installer_files(directory):
    """生成逐文件 Inno 指令，不递归匹配目录，后加文件也不会自动入包。"""
    lines = []
    for rel in guard.app_files(directory):
        src = rel.replace("/", "\\")
        folder = src.rpartition("\\")[0]
        dest = "{app}" + ("\\" + folder if folder else "")
        lines.append('Source: "{#AppSrcDir}\\%s"; DestDir: "%s"; Flags: ignoreversion' % (src, dest))
    return "\n".join(lines) + "\n"


def _dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def _icon_for_build(directory=None):
    """安装包图标：优先 build/ringtone_archive.ico；没有时用 Pillow 从 index/icon-512.png 现生成；都不行返回 ''（用 Inno 默认图标）。"""
    if os.path.isfile(ICON_FILE):
        return ICON_FILE
    ICON_PNG = os.path.join(paths.index_dir(directory), "icon-512.png")
    if not os.path.isfile(ICON_PNG):
        return ""
    try:
        from PIL import Image
        os.makedirs(os.path.dirname(ICON_FILE), exist_ok=True)
        img = Image.open(ICON_PNG).convert("RGBA")
        img.save(ICON_FILE, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return ICON_FILE
    except Exception as exc:
        print("图标生成失败（忽略，用 Inno 默认图标）：%s" % exc)
        return ""


def build(out_path=None, directory=None):
    t0 = time.time()
    missing = check_inputs(need_iscc=True, directory=directory)
    if missing:
        print("安装包检查未通过：")
        for m in missing:
            print("  -", m)
        if any("ISCC" in m for m in missing):
            print("提示：本机可用 winget install JRSoftware.InnoSetup 安装 Inno Setup 6，")
            print("      或下载 https://jrsoftware.org/isdl.php 安装（装到默认目录即可，脚本自动查找）。")
        return 1
    iscc = find_iscc()
    version = app_version()
    out = os.path.abspath(out_path) if out_path else OUT_DEFAULT
    out_dir = os.path.dirname(out)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    # ISCC 只写本轮临时目录。编译失败或目录版在途中变化，均保留上次安装包。
    with tempfile.TemporaryDirectory(prefix="installer-files-", dir=out_dir) as work:
        manifest = os.path.join(work, "verified-files.iss")
        with open(manifest, "w", encoding="utf-8-sig") as f:
            f.write(installer_files(APP_DIR))
        legacy = os.path.join(work, "obsolete-files.iss")
        with open(legacy, "w", encoding="utf-8-sig") as f:
            f.write(legacy_script(guard.app_files(APP_DIR)))
        cmd = [iscc, "/Q", "/O" + work, "/DAppVersion=" + version,
               "/DAppGuid=" + APP_ID, "/DAppSrcDir=" + APP_DIR, "/DOutputDir=" + work,
               "/DLangFile=" + LANG_FILE, "/DAppFileList=" + manifest, "/DLegacyFileList=" + legacy]
        icon = _icon_for_build(directory)
        if icon:
            cmd.append("/DIconFile=" + icon)
        cmd.append(ISS)
        print("ISCC:", " ".join('"%s"' % c if " " in c else c for c in cmd))
        result = subprocess.run(cmd, cwd=HERE)
        if result.returncode != 0:
            print("ISCC 编译失败，退出码 %s" % result.returncode)
            return result.returncode
        produced = os.path.join(work, "RingtoneArchiveSetup.exe")
        try:
            release_build.verify(APP_DIR, paths.index_dir(directory))
            if not os.path.getsize(produced):
                raise ValueError("安装包为空")
            os.replace(produced, out)
        except (OSError, ValueError) as exc:
            print("拒绝替换安装包：%s" % exc)
            return 1
    size = os.path.getsize(out)
    sha = sha256_file(out)
    sha_file = out + ".sha256"
    try:
        with open(sha_file, "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write("%s  %s\n" % (sha, os.path.basename(out)))
    except OSError as exc:
        print("无法写入校验文件 %s，禁止发布：%s" % (sha_file, exc))
        return 1
    print("安装包已生成：%s" % out)
    print("  大小：%s 字节（%.1f MB）；SHA256：%s" % ("{:,}".format(size), size / 1048576.0, sha))
    print("  校验文件：%s" % sha_file)
    print("  源目录：%s（%.1f MB，%d 个文件）" % (APP_DIR, _dir_size(APP_DIR) / 1048576.0, sum(len(f) for _r, _d, f in os.walk(APP_DIR))))
    print("  版本 v%s；耗时 %.1fs" % (version, time.time() - t0))
    print("安装：双击 %s；静默安装：RingtoneArchiveSetup.exe /SILENT /DIR=\"D:\\Apps\\RingtoneArchive\"" % os.path.basename(out))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 Windows 安装向导（Inno Setup 6；输出 dist/RingtoneArchiveSetup.exe）")
    parser.add_argument("--check", action="store_true", help="只检查 ISCC 与输入是否齐全，不编译")
    parser.add_argument("--out", default=None, help="输出 exe 路径（默认 dist/RingtoneArchiveSetup.exe）")
    ns = paths.add_arguments(parser).parse_args(argv)
    if ns.check:
        missing = check_inputs(need_iscc=True, directory=ns.index_dir)
        if missing:
            print("构建检查未通过：")
            for m in missing:
                print("  -", m)
            return 1
        iscc = find_iscc()
        print("构建输入与目录版 SHA-256 一致，清单外文件 0。")
        print("输入齐全：ISCC = %s；%s（v%s）；_internal/ 存在；语言文件与图标可用。" % (iscc, EXE, app_version()))
        return 0
    return build(out_path=ns.out, directory=ns.index_dir)


if __name__ == "__main__":
    sys.exit(main())
