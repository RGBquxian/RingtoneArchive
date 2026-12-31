# -*- coding: utf-8 -*-
"""核对已构建或已下载的发布成品（只读，不修改任何文件）。

用途：在发布前/发布后核验 dist 目录或从 GitHub Release 下载的附件是否完整一致：
  - release-manifest.json 的版本、文件名、字节数、SHA-256；
  - 每个成品旁的 .sha256 文件内容；
  - 绿色 ZIP：顶层唯一目录、无越界路径、SHA256SUMS.txt 覆盖全部文件且逐项摘要正确；
  - 若同目录存在 RingtoneArchive/ onedir 目录，则逐个程序文件与 ZIP 内对应成员一致；
  - release-notes.md 与 release_manifest.py 的渲染结果一致。

用法：
  python tools/verify_release.py
  python tools/verify_release.py --dist <目录>
  python tools/verify_release.py --dist <目录> --skip-notes

退出码 0 通过、1 失败；成功时输出一行 JSON 摘要。
"""
import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

if __package__:
    from . import build_release_zip as portable
    from . import release_manifest as manifest_tool
else:
    import build_release_zip as portable
    import release_manifest as manifest_tool


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _file_info(path):
    # Windows 临时目录可能通过 8.3 短路径（RUNNER~1）访问，resolve() 会展开为长路径，
    # 因此用 is_symlink() 判断链接，不再比较 resolve() 与 absolute()。
    if not path.is_file() or path.is_symlink():
        raise ValueError("缺失或链接文件：" + path.name)
    content = path.read_bytes()
    return len(content), _sha256(content)


def _check_sums_file(name, content):
    lines = content.decode("utf-8").splitlines()
    if not lines or any(not line.strip() for line in lines):
        raise ValueError(name + " 为空或含空行")
    used = {}
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            raise ValueError(name + " 行格式无效：" + line[:80])
        digest, relative = match.groups()
        if relative in used:
            raise ValueError(name + " 重复条目：" + relative)
        used[relative] = digest
    return used


def verify_dist(directory, *, check_notes=True):
    directory = Path(directory).absolute()
    manifest_path = directory / "release-manifest.json"
    if not manifest_path.is_file():
        raise ValueError("缺少 release-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = manifest.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("清单版本号无效")
    files = manifest.get("files")
    expected_names = ["RingtoneArchiveSetup.exe", "RingtoneArchive-v%s-win64.zip" % version]
    if not isinstance(files, list) or [item.get("name") for item in files] != expected_names:
        raise ValueError("清单文件列表不符合预期")
    summary = {"ok": True, "version": version, "files": []}
    for item in files:
        path = directory / item["name"]
        size, digest = _file_info(path)
        if size != item.get("bytes") or digest != item.get("sha256"):
            raise ValueError("成品与清单不一致：" + item["name"])
        checksum = directory / (item["name"] + ".sha256")
        expected_line = "%s  %s" % (digest, item["name"])
        if not checksum.is_file() or checksum.read_text(encoding="utf-8").strip() != expected_line:
            raise ValueError("校验文件与成品不一致：" + checksum.name)
        summary["files"].append({"name": item["name"], "bytes": size, "sha256": digest})

    zip_name = expected_names[1]
    top = "RingtoneArchive-v%s-win64" % version
    with zipfile.ZipFile(directory / zip_name) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise ValueError("ZIP 内文件损坏：" + bad)
        members = {info.filename: info for info in archive.infolist() if not info.is_dir()}
        if not members:
            raise ValueError("ZIP 为空")
        tops = {name.split("/", 1)[0] for name in members}
        if tops != {top}:
            raise ValueError("ZIP 顶层目录不符合预期：" + repr(sorted(tops)))
        for name in members:
            if name.startswith("/") or "\\" in name or ".." in name.split("/"):
                raise ValueError("ZIP 包含越界路径：" + name)
        sums_name = top + "/SHA256SUMS.txt"
        if sums_name not in members:
            raise ValueError("ZIP 缺少 SHA256SUMS.txt")
        sums = _check_sums_file("SHA256SUMS.txt", archive.read(sums_name))
        payload = {name[len(top) + 1:]: name for name in members if name != sums_name}
        if set(sums) != set(payload):
            missing = sorted(set(sums) - set(payload))[:3]
            extra = sorted(set(payload) - set(sums))[:3]
            raise ValueError("SHA256SUMS 与 ZIP 文件不一致：缺 %s 多 %s" % (missing, extra))
        for relative in sorted(payload):
            if _sha256(archive.read(payload[relative])) != sums[relative]:
                raise ValueError("ZIP 成员摘要不符：" + relative)

        onedir = directory / "RingtoneArchive"
        onedir_checked = 0
        if onedir.is_dir():
            for path in sorted(p for p in onedir.rglob("*") if p.is_file()):
                relative = path.relative_to(onedir).as_posix()
                archive_name = top + "/" + relative
                if archive_name not in members:
                    raise ValueError("ZIP 缺少 onedir 文件：" + relative)
                if _sha256(path.read_bytes()) != _sha256(archive.read(archive_name)):
                    raise ValueError("ZIP 与 onedir 不一致：" + relative)
                onedir_checked += 1
        summary["zip_entries"] = len(members)
        summary["sha256sums"] = len(sums)
        summary["onedir_checked"] = onedir_checked

    if check_notes:
        notes = directory / "release-notes.md"
        if not notes.is_file() or notes.read_text(encoding="utf-8") != manifest_tool.render(manifest):
            raise ValueError("release-notes.md 与清单不一致")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="核对发布成品（清单、SHA-256、ZIP 与 onedir）")
    parser.add_argument("--dist", default=portable.DIST, help="成品目录（默认项目 dist/）")
    parser.add_argument("--skip-notes", action="store_true", help="不核对 release-notes.md")
    args = parser.parse_args(argv)
    try:
        summary = verify_dist(args.dist, check_notes=not args.skip_notes)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print("发布成品核对失败：%s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
