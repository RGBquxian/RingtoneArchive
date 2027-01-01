"""从本地成品和各自的校验文件生成候选清单与说明，不上传或更新发布页。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from stat import S_ISREG
import sys
import tempfile

if __package__:
    from . import build_release_zip as portable
else:
    import build_release_zip as portable


def _artifact_state(stat):
    # 读取大文件本身会刷新访问时间。仍核对文件身份、长度和纳秒级修改时间。
    return (stat.st_dev, stat.st_ino, stat.st_mode, stat.st_nlink,
            stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def _regular_stat(path):
    # lstat 不跟随末端链接，也不会把 Windows 的 8.3 短路径当作链接。
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise ValueError(f"文件缺失：{path.name}") from exc
    if not S_ISREG(info.st_mode) or info.st_nlink > 1:
        raise ValueError(f"不是独立的常规文件或存在链接：{path.name}")
    if not info.st_size:
        raise ValueError(f"文件为空：{path.name}")
    return info


def read_regular(path):
    """读取发布文本的原始字节，不折叠换行或裁掉末尾空白。"""
    before = _regular_stat(path)
    with path.open("rb") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError(f"读取前文件已替换：{path.name}")
        raw = stream.read()
    if len(raw) != before.st_size or _artifact_state(before) != _artifact_state(_regular_stat(path)):
        raise ValueError(f"读取期间文件已变化：{path.name}")
    return raw


def checksum_bytes(item):
    return f"{item['sha256']}  {item['name']}\r\n".encode("utf-8")


def manifest_bytes(manifest):
    # 固定字段及顺序，不能按待验 JSON 自身的键顺序重新序列化后放行。
    files = [{key: item[key] for key in ("name", "bytes", "sha256")} for item in manifest["files"]]
    data = {"version": manifest["version"], "files": files}
    return (json.dumps(data, indent=2) + "\n").encode("utf-8")


def describe(path):
    checksum = path.with_name(path.name + ".sha256")
    stat = _regular_stat(path)
    digest = hashlib.sha256()
    with path.open("rb") as f:
        if not os.path.samestat(stat, os.fstat(f.fileno())):
            raise ValueError(f"读取前成品已替换：{path.name}")
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    entry = dict(name=path.name, bytes=stat.st_size, sha256=digest.hexdigest())
    if read_regular(checksum) != checksum_bytes(entry):
        raise ValueError(f"校验文件与成品不一致：{checksum.name}")
    if _artifact_state(stat) != _artifact_state(_regular_stat(path)):
        raise ValueError(f"校验期间成品已变化：{path.name}")
    return entry


def collect(directory):
    version = portable.app_version()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or ""):
        raise ValueError("无法读取入口版本")
    files = [describe(directory / name) for name in
             ("RingtoneArchiveSetup.exe", f"RingtoneArchive-v{version}-win64.zip")]
    return {"version": version, "files": files}


def render(manifest):
    lines = [f"# 系统铃声档案馆 v{manifest['version']} · Windows x64", "",
             "安装版按当前用户安装。绿色版需解压整个文件夹。两个版本均不含铃声音频。", "",
             "程序沿用已保存的素材库目录。未配置时，公开版从程序旁的“铃声音效合集”文件夹读取。"
             "如果过去依赖旧版的默认位置，请在服务面板选择原素材库，无需移动文件。", "",
             "| 文件 | 字节数 | SHA-256 |", "| --- | ---: | --- |"]
    for item in manifest["files"]:
        lines.append(f"| {item['name']} | {item['bytes']:,} | " + f"`{item['sha256']}` |")
    lines.extend(["", "手机请在可信局域网中扫码配对。配对码 10 分钟内有效，只能使用一次。"
                  "手机会话最长 8 小时，仅可浏览和试听。服务管理仅限本机。", ""])
    return "\n".join(lines)


def write(directory, manifest):
    for name, content in (("release-notes.md", render(manifest).encode("utf-8")),
                          ("release-manifest.json", manifest_bytes(manifest))):
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
            f.write(content)
        try:
            os.replace(f.name, directory / name)
        finally:
            Path(f.name).unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path(portable.DIST))
    parser.add_argument("--check", action="store_true", help="仅核对已有候选清单及说明")
    args = parser.parse_args(argv)
    directory = args.dist.absolute()
    try:
        data = collect(directory)
        if args.check:
            if read_regular(directory / "release-manifest.json") != manifest_bytes(data):
                raise ValueError("release-manifest.json 与成品不一致")
            if read_regular(directory / "release-notes.md") != render(data).encode("utf-8"):
                raise ValueError("release-notes.md 与成品不一致")
        else:
            write(directory, data)
    except (ValueError, OSError) as exc:
        print(f"候选清单检查失败：{exc}", file=sys.stderr)
        return 1
    print(f"Verified v{data['version']} / {len(data['files'])} files / SHA-256 OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
