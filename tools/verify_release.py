# -*- coding: utf-8 -*-
"""核对已构建或已下载的发布成品（只读，不修改任何文件）。

本地模式（默认，核对 dist 目录）：
  - release-manifest.json 的版本、文件名、字节数、SHA-256；
  - 每个成品旁的 .sha256 文件逐字节比对（要求 “<sha256>  <文件名>” + CRLF，不忽略换行差异）；
  - 绿色 ZIP 复用 release_guard.check_archive：成员白名单、重复成员、链接/越界/隐藏路径、
    SHA256SUMS.txt 覆盖全部成员并逐项流式复算摘要；
  - 额外检测 ZIP 成员的 Windows 大小写冲突；
  - 若存在 RingtoneArchive/ onedir，则程序文件集合与 ZIP 双向相等，并逐个成员流式比对摘要；
    缺失或为空时标记 onedir="未验"，加 --require-onedir 则直接失败；
  - ZIP 内的附加文件只允许 使用说明.txt、4 张截图与 SHA256SUMS.txt；
  - release-notes.md 与 release_manifest.py 的渲染结果一致。

线上回读模式（--online，不替代本地核验）：
  必须显式提供独立留存的清单（--manifest），并读取 Release JSON（--release-json）、
  可选的落地页快照（--pages-html）与已下载附件（--assets-dir）：
  - Release 标签、附件元数据（名称 / 字节数 / digest）与清单一致；
  - .sha256 附件存在且字节数等于 “<sha256>  <文件名>” + CRLF 的字节长度；
  - Release 正文包含与清单一致的摘要行（文件名 / 千分位字节数 / SHA-256）；
  - 提供下载文件时逐个复算内容摘要并核对 .sha256 附件逐字节一致（含 CRLF）；
    提供页面时核对版本号、摘要前缀与字节数；
  - 未提供的项目记入 missing，区分“未核验”与“通过”，不会把本地通过当作线上正文已校准。

用法：
  python tools/verify_release.py [--dist <目录>] [--skip-notes] [--require-onedir]
  python tools/verify_release.py --online --manifest <release-manifest.json> --release-json <release.json>
                                 [--pages-html <页面.html>] [--assets-dir <附件目录>]

退出码 0 通过、1 失败；结果输出为一行 JSON 摘要。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path

if __package__:
    from . import build_release_zip as portable
    from . import release_guard as guard
    from . import release_manifest as manifest_tool
else:
    import build_release_zip as portable
    import release_guard as guard
    import release_manifest as manifest_tool

CHUNK = 1024 * 1024
FORMAT_VERSION = re.compile(r"\d+\.\d+\.\d+")
SHA256_TEXT = re.compile(r"[0-9a-f]{64}")


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _digest_stream(stream):
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(CHUNK), b""):
        digest.update(block)
    return digest.hexdigest()


def _file_info(path):
    # Windows 临时目录可能通过 8.3 短路径（RUNNER~1）访问，resolve() 会展开为长路径，
    # 因此用 is_symlink() 判断链接，不再比较 resolve() 与 absolute()。
    if not path.is_file() or path.is_symlink():
        raise ValueError("缺失或链接文件：" + path.name)
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def _load_manifest(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("缺少 release-manifest.json")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError("release-manifest.json 不是有效 JSON") from exc
    if not isinstance(manifest, dict):
        raise ValueError("清单结构无效")
    version = manifest.get("version")
    if not isinstance(version, str) or not FORMAT_VERSION.fullmatch(version):
        raise ValueError("清单版本号无效")
    files = manifest.get("files")
    expected_names = ["RingtoneArchiveSetup.exe", "RingtoneArchive-v%s-win64.zip" % version]
    if (not isinstance(files, list) or not all(isinstance(item, dict) for item in files)
            or [item.get("name") for item in files] != expected_names):
        raise ValueError("清单文件列表不符合预期")
    for item in files:
        size = item.get("bytes")
        digest = item.get("sha256")
        if (not isinstance(size, int) or isinstance(size, bool) or size <= 0
                or not isinstance(digest, str) or not SHA256_TEXT.fullmatch(digest)):
            raise ValueError("清单条目无效：" + str(item.get("name")))
    return manifest, version, files


def _check_case_conflicts(names):
    seen = {}
    for name in names:
        key = name.rstrip("/").casefold()
        if key in seen and seen[key] != name:
            raise ValueError("ZIP 成员存在 Windows 大小写冲突：%s ↔ %s" % (seen[key], name))
        seen[key] = name


def _read_onedir(onedir):
    if not onedir.is_dir() or onedir.is_symlink():
        return {}
    files = {}
    for folder, dirs, names in os.walk(onedir, followlinks=False):
        base = Path(folder)
        for name in list(dirs):
            path = base / name
            if path.is_symlink():
                raise ValueError("onedir 含链接目录：" + path.relative_to(onedir).as_posix())
        for name in names:
            path = base / name
            relative = path.relative_to(onedir).as_posix()
            if path.is_symlink() or not path.is_file():
                raise ValueError("onedir 含链接或非常规文件：" + relative)
            files[relative] = path
    return files


def verify_dist(directory, *, check_notes=True, require_onedir=False):
    directory = Path(directory).absolute()
    manifest, version, files = _load_manifest(directory / "release-manifest.json")
    summary = {"ok": True, "mode": "local", "version": version, "files": [], "onedir": "未验"}
    for item in files:
        path = directory / item["name"]
        size, digest = _file_info(path)
        if size != item["bytes"] or digest != item["sha256"]:
            raise ValueError("成品与清单不一致：" + item["name"])
        checksum = directory / (item["name"] + ".sha256")
        if checksum.is_symlink() or not checksum.is_file():
            raise ValueError("缺少或链接校验文件：" + checksum.name)
        expected_line = "%s  %s" % (digest, item["name"])
        expected_checksum = (expected_line + "\r\n").encode("utf-8")
        if checksum.read_bytes() != expected_checksum:
            raise ValueError("校验文件与成品不一致：" + checksum.name)
        summary["files"].append({"name": item["name"], "bytes": size, "sha256": digest})

    zip_name = files[1]["name"]
    top = "RingtoneArchive-v%s-win64" % version
    extras = {portable.README_NAME, portable.SUMS_NAME} | {arc for _src, arc in portable.SHOTS}
    onedir_files = _read_onedir(directory / "RingtoneArchive")
    if require_onedir and not onedir_files:
        raise ValueError("缺少或为空的 onedir 目录版：RingtoneArchive")

    zip_path = directory / zip_name
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        _check_case_conflicts([info.filename for info in infos])
        file_members = {info.filename for info in infos if not info.is_dir()}
        if not file_members:
            raise ValueError("ZIP 为空")
        if (top + "/" + portable.SUMS_NAME) not in file_members:
            raise ValueError("ZIP 缺少 SHA256SUMS.txt")
        if onedir_files:
            expected_app = set(onedir_files)
        else:
            expected_app = set()
            for member in file_members:
                relative = member[len(top) + 1:] if member.startswith(top + "/") else member
                if relative in extras or relative == portable.SUMS_NAME:
                    continue
                expected_app.add(relative)
        # 复用构建期的发布准入：白名单、重复/链接/越界、SUMS 全量流式复算。
        guard.check_archive(str(zip_path), top, expected_app, extras)
        payload = set()
        for member in file_members:
            if not member.startswith(top + "/"):
                continue
            relative = member[len(top) + 1:]
            if relative in extras or relative == portable.SUMS_NAME:
                continue
            payload.add(relative)
        if onedir_files:
            if payload != set(onedir_files):
                missing = sorted(set(onedir_files) - payload)[:3]
                extra = sorted(payload - set(onedir_files))[:3]
                raise ValueError("ZIP 与 onedir 文件集合不一致：缺 %s 多 %s" % (missing, extra))
            checked = 0
            for relative in sorted(onedir_files):
                with archive.open(top + "/" + relative) as stream:
                    zip_digest = _digest_stream(stream)
                _size, dir_digest = _file_info(onedir_files[relative])
                if zip_digest != dir_digest:
                    raise ValueError("ZIP 与 onedir 不一致：" + relative)
                checked += 1
            summary["onedir"] = "通过"
            summary["onedir_checked"] = checked
        else:
            summary["onedir_checked"] = 0
        summary["zip_entries"] = len(file_members)
        summary["sha256sums"] = len(file_members) - 1
        summary["extra_entries"] = sorted(item for item in extras if item != portable.SUMS_NAME)

    if check_notes:
        notes = directory / "release-notes.md"
        if (not notes.is_file() or notes.is_symlink()
                or notes.read_bytes() != manifest_tool.render(manifest).encode("utf-8")):
            raise ValueError("release-notes.md 与清单不一致")
    return summary


def _release_assets(release):
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    mapping = {}
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        if not isinstance(name, str) or not name:
            continue
        if name in mapping:
            raise ValueError("Release 附件重名：" + name)
        mapping[name] = asset
    return mapping


def verify_online(release, manifest, *, pages_html=None, assets=None):
    """线上回读核验。release 为 Release API / gh release view --json 的对象。

    assets 提供 {文件名: bytes} 时逐个复算下载内容；未提供或缺少某项会记入 missing。
    pages_html 为 None 时 Pages 记入 missing。只有 issues 与 missing 都为空时 ok 才为真。
    """
    if not isinstance(release, dict):
        raise ValueError("Release JSON 结构无效")
    version = manifest["version"]
    tag = release.get("tag_name") or release.get("tagName") or ""
    issues = []
    missing = []
    checks = {}
    if tag != "v" + version:
        issues.append("Release 标签与清单版本不一致：%r" % (tag,))
    checks["tag"] = tag
    try:
        asset_map = _release_assets(release)
    except ValueError as exc:
        asset_map = {}
        issues.append(str(exc))
    if asset_map is None:
        asset_map = {}
        issues.append("Release JSON 缺少 assets 列表")
    body = release.get("body") if isinstance(release.get("body"), str) else ""
    lines = body.splitlines()
    downloaded = assets if isinstance(assets, dict) else {}
    meta_ok, sums_ok, rows_ok, content_ok = [], [], [], []
    for item in manifest["files"]:
        name = item["name"]
        expected_sha = item["sha256"]
        expected_bytes = item["bytes"]
        expected_text = "%s  %s" % (expected_sha, name)
        expected_checksum = (expected_text + "\r\n").encode("utf-8")
        asset = asset_map.get(name)
        if asset is None:
            issues.append("Release 缺少附件：" + name)
        else:
            problems = []
            if asset.get("size") != expected_bytes:
                problems.append("字节数 %r≠%d" % (asset.get("size"), expected_bytes))
            digest = asset.get("digest")
            if not digest:
                missing.append("附件摘要（Release 元数据未提供）：" + name)
            elif digest != "sha256:" + expected_sha:
                problems.append("digest 不一致")
            if problems:
                issues.append("附件元数据不符：" + name + "（" + "，".join(problems) + "）")
            else:
                meta_ok.append(name)
        sums_name = name + ".sha256"
        sums_asset = asset_map.get(sums_name)
        if sums_asset is None:
            issues.append("Release 缺少校验附件：" + sums_name)
        elif sums_asset.get("size") != len(expected_checksum):
            issues.append("校验附件字节数不符：" + sums_name)
        else:
            sums_ok.append(sums_name)
        if any(name in line and format(expected_bytes, ",") in line and expected_sha in line
               for line in lines):
            rows_ok.append(name)
        else:
            issues.append("Release 正文未找到与清单一致的摘要行：" + name)
        if name in downloaded:
            content = downloaded[name]
            if len(content) != expected_bytes or _sha256(content) != expected_sha:
                issues.append("下载内容与清单不一致：" + name)
            else:
                content_ok.append(name)
        else:
            missing.append("下载内容未核验：" + name)
        if sums_name in downloaded:
            if downloaded[sums_name] != expected_checksum:
                issues.append("下载的校验文件内容不一致：" + sums_name)
        else:
            missing.append("校验文件内容未核验：" + sums_name)
    checks["attachments"] = meta_ok
    checks["checksumAssets"] = sums_ok
    checks["releaseBodyRows"] = rows_ok
    checks["downloaded"] = content_ok
    if pages_html is None:
        checks["pages"] = "未核验"
        missing.append("Pages 页面未核验（--pages-html）")
    else:
        problems = []
        if "v" + version not in pages_html:
            problems.append("未出现 v" + version)
        for item in manifest["files"]:
            if item["sha256"][:8] not in pages_html:
                problems.append("未出现摘要前缀 " + item["sha256"][:8])
            if format(item["bytes"], ",") not in pages_html:
                problems.append("未出现字节数 " + format(item["bytes"], ","))
        if problems:
            checks["pages"] = "失败"
            issues.append("Pages 页面与清单不一致：" + "；".join(problems))
        else:
            checks["pages"] = "通过"
    return {"ok": not issues and not missing, "mode": "online", "version": version, "tag": tag,
            "checks": checks, "issues": issues, "missing": missing}


def _read_bytes(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("缺失或链接文件：" + path.name)
    return path.read_bytes()


def main(argv=None):
    parser = argparse.ArgumentParser(description="核对发布成品（清单、SHA-256、ZIP 与 onedir；或线上回读）")
    parser.add_argument("--dist", default=portable.DIST, help="本地成品目录（默认项目 dist/）")
    parser.add_argument("--skip-notes", action="store_true", help="本地模式：不核对 release-notes.md")
    parser.add_argument("--require-onedir", action="store_true", help="本地模式：缺少或空的 onedir 目录版即失败")
    parser.add_argument("--online", action="store_true", help="线上回读模式（不替代本地核验）")
    parser.add_argument("--manifest", help="线上模式：独立留存的 release-manifest.json")
    parser.add_argument("--release-json", help="线上模式：Release API 或 gh release view 输出的 JSON 文件")
    parser.add_argument("--pages-html", help="线上模式：Pages 落地页 HTML 快照")
    parser.add_argument("--assets-dir", help="线上模式：已下载附件的目录（按文件名读取）")
    args = parser.parse_args(argv)
    try:
        if args.online:
            if not args.manifest or not args.release_json:
                raise ValueError("线上模式需要 --manifest 与 --release-json")
            manifest, _version, files = _load_manifest(args.manifest)
            try:
                release = json.loads(_read_bytes(args.release_json).decode("utf-8"))
            except ValueError as exc:
                raise ValueError("Release JSON 无法解析") from exc
            pages = _read_bytes(args.pages_html).decode("utf-8") if args.pages_html else None
            assets = {}
            if args.assets_dir:
                folder = Path(args.assets_dir)
                for item in files:
                    for name in (item["name"], item["name"] + ".sha256"):
                        candidate = folder / name
                        if candidate.is_file() and not candidate.is_symlink():
                            assets[name] = candidate.read_bytes()
            summary = verify_online(release, manifest, pages_html=pages, assets=assets)
            print(json.dumps(summary, ensure_ascii=False))
            return 0 if summary["ok"] else 1
        if args.manifest or args.release_json or args.pages_html or args.assets_dir:
            raise ValueError("--manifest / --release-json / --pages-html / --assets-dir 仅用于 --online 模式")
        summary = verify_dist(args.dist, check_notes=not args.skip_notes, require_onedir=args.require_onedir)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print("发布成品核对失败：%s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
