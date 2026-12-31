"""从本地成品和各自的校验文件生成候选清单与说明，不上传或更新发布页。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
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


def describe(path):
    checksum = path.with_name(path.name + ".sha256")
    for file in (path, checksum):
        if not file.is_file() or file.resolve() != file.absolute():
            raise ValueError(f"缺失或链接文件：{file.name}")
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as f:
        if not os.path.samestat(stat, os.fstat(f.fileno())):
            raise ValueError(f"读取前成品已替换：{path.name}")
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    expected = checksum.read_text(encoding="utf8").strip()
    if _artifact_state(stat) != _artifact_state(path.stat()):
        raise ValueError(f"校验期间成品已变化：{path.name}")
    if not stat.st_size or expected != f"{digest.hexdigest()}  {path.name}":
        raise ValueError(f"成品为空或校验文件不匹配：{path.name}")
    return dict(name=path.name, bytes=stat.st_size, sha256=digest.hexdigest())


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
    for name, text in (("release-notes.md", render(manifest)),
                       ("release-manifest.json", json.dumps(manifest, indent=2) + "\n")):
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
            f.write(text.encode("utf8"))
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
            saved = json.loads((directory / "release-manifest.json").read_text(encoding="utf8"))
            if data != saved or (directory / "release-notes.md").read_text(encoding="utf8") != render(data):
                raise ValueError("候选清单或发布说明与成品不一致")
        else:
            write(directory, data)
    except (ValueError, OSError) as exc:
        print(f"候选清单检查失败：{exc}", file=sys.stderr)
        return 1
    print(f"Verified v{data['version']} / {len(data['files'])} files / SHA-256 OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
