"""用索引器相同的文件名规则，对已登记的单个音频条目授权。"""
import functools
import json
import os
import re

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

AUDIO_EXT = {".ogg", ".wav", ".mp3", ".opus", ".mid", ".midi", ".m4a", ".aac",
             ".flac", ".amr", ".oga", ".wma", ".aif", ".aiff", ".mka", ".imy",
             ".3gp", ".m4r", ".mmf", ".qcp", ".ape", ".pmd", ".mxmf"}


def decode_zip_filename(info):
    """还原未设 UTF-8 标志、被 zipfile 按 cp437 解码的 GBK/UTF-8 文件名。
    只影响索引里的字符串，不动压缩包本身。返回 (文件名, 是否修复)。"""
    name = info.filename
    if info.flag_bits & 0x800:
        return name, False
    try:
        raw = name.encode("cp437")
    except UnicodeEncodeError:
        return name, False
    if all(b < 0x80 for b in raw):
        return name, False

    def plausible(s):
        hi = [c for c in s if ord(c) >= 128]
        if not hi:
            return False
        ok = sum(1 for c in hi
                 if (0x4E00 <= ord(c) <= 0x9FFF) or (0x3400 <= ord(c) <= 0x4DBF)
                 or (0x3000 <= ord(c) <= 0x303F) or (0xFF00 <= ord(c) <= 0xFFEF)
                 or (0x3040 <= ord(c) <= 0x30FF) or (0xAC00 <= ord(c) <= 0xD7AF))
        return ok >= len(hi) * 0.5

    try:
        cand = raw.decode("utf-8")
        if cand != name and not any(ord(c) < 32 for c in cand) and plausible(cand):
            return cand, True
    except UnicodeDecodeError:
        pass
    for enc in ("gb18030", "shift_jis", "euc-kr", "big5"):
        try:
            cand = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if cand != name and plausible(cand):
            return cand, True
    return name, False


def member_path(directory, name):
    """目录与文件名必须逐段匹配，禁止目录穿越、后缀匹配或文件名自带目录。"""
    if not name or "/" in name or "\\" in name or "\x00" in name:
        return None
    if os.path.splitext(name)[1].lower() not in AUDIO_EXT:
        return None
    if directory in ("", "(root)"):
        return name
    if "\\" in directory or "\x00" in directory or any(
            part in ("", ".", "..") for part in directory.split("/")):
        return None
    return directory + "/" + name


def archive_path(root, relative):
    name = relative.replace("\\", "/")
    if (not name.lower().endswith(".zip") or ":" in name or "\x00" in name
            or any(part in ("", ".", "..") for part in name.split("/"))):
        return None
    base = os.path.realpath(root)
    target = os.path.realpath(os.path.join(base, name))
    try:
        if os.path.commonpath([base, target]) == base:
            return target
    except ValueError:
        pass
    return None


@functools.lru_cache(maxsize=32)
def _members(path, pid, signature):
    # 安装版没有 files.jsonl。精确解析生成器的 JSON 数组，不执行 JavaScript。
    prefix = 'window.CATALOG_FILES=window.CATALOG_FILES||{};window.CATALOG_FILES["' + pid + '"]='
    with open(path, encoding="utf-8") as fh:
        script = fh.read().strip()
    if not script.startswith(prefix) or not script.endswith(";"):
        raise ValueError("分片格式错误")
    result = {}
    for row in json.loads(script[len(prefix):-1]):
        key = member_path(row["d"], row["n"])
        if not key or row["p"] != pid or row["s"] < 0:
            continue
        result[key] = None if key in result else row["s"]
    return result


def registered_size(index, pid, member):
    if not re.fullmatch(r"p[0-9]{4,}", pid):
        return None
    shard = paths.public_asset(index, "files/" + pid + ".js")
    if not shard:
        return None
    try:
        st = os.stat(shard)
        return _members(shard, pid, (st.st_ino, st.st_mtime_ns, st.st_size)).get(member)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def find_entry(archive, member, expected_size):
    """按规范化后的完整名称和大小验证，拒绝同名歧义。"""
    found = None
    for info in archive.infolist():
        if info.is_dir():
            continue
        if decode_zip_filename(info)[0].replace("\\", "/") != member:
            continue
        if found is not None or info.file_size != expected_size:
            return None
        found = info
    return found
