"""核验已登记的 ZIP 音频条目，并按需提供有界的 Range 数据。"""
from collections import OrderedDict
from contextlib import ExitStack
import functools
import json
import os
import re
import threading
import zipfile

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


# 单请求不按 Range 长度分配内存。缓存只留每次定位的起始窗口，长播放不挤走旧位置。
BLOCK_BYTES = 64 * 1024
SKIP_BYTES = 256 * 1024
WINDOW_BLOCKS = 4


def byte_span(header, size):
    """返回半开区间 (start, stop, partial)，不可满足返回 None。

    仅实现单段，和旧播放器一样取第一段；未知单位或语法无效时回退完整 200。
    """
    full = (0, size, False)
    if not header or header[:6].lower() != "bytes=":
        return full
    match = re.fullmatch(r"([0-9]*)-([0-9]*)", header[6:].partition(",")[0].strip())
    if not match or not any(match.groups()):
        return full

    def number(value):
        # 不给 int() 传超长字符串。大于文件大小的值截到 size 已足够区分所有边界。
        digits = value.lstrip("0") or "0"
        return size if len(digits) > len(str(size)) else min(size, int(digits))

    left, right = match.groups()
    if left:
        start = number(left)
        stop = min(size, number(right) + 1) if right else size
    else:
        start, stop = size - number(right), size
    return (start, stop, True) if start < stop else None


class AudioCache:
    """原生分块与转换成品共用的内存 LRU。切库后在途请求不能回填旧代数据。"""

    def __init__(self, max_entries=64, max_bytes=32 * 1024 * 1024):
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._items = OrderedDict()
        self._lock = threading.Lock()
        self._used = 0
        self._generation = 0

    @property
    def generation(self):
        with self._lock:
            return self._generation

    def clear(self):
        with self._lock:
            self._generation += 1
            self._items.clear()
            self._used = 0

    def get(self, generation, key):
        with self._lock:
            if generation != self._generation:
                return None
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def put(self, generation, key, value):
        with self._lock:
            if generation != self._generation or len(value) > self.max_bytes:
                return
            self._used -= len(self._items.pop(key, b""))
            self._items[key] = value
            self._used += len(value)
            while self._used > self.max_bytes or len(self._items) > self.max_entries:
                self._used -= len(self._items.popitem(last=False)[1])


def member_key(archive, info, pid, path):
    """用已打开的文件身份区分原位更新和同路径 ZIP 替换；不把句柄存入缓存。"""
    st = os.fstat(archive.fp.fileno())
    return (pid, path, st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size, info.filename,
            info.header_offset, info.CRC, info.file_size, info.compress_size, info.compress_type)


def _skip_prefix(src, info, offset):
    if not offset:
        return
    if info.compress_type == zipfile.ZIP_STORED:
        if src.seek(offset) != offset:
            raise zipfile.BadZipFile("incomplete stored entry")
        return
    # 压缩成员只能从头解码。限制单次丢弃量，避免大步 seek 分配一个完整前缀。
    while offset:
        chunk = src.read(min(SKIP_BYTES, offset))
        if not chunk:
            raise zipfile.BadZipFile("incomplete compressed entry")
        offset -= len(chunk)


def native_chunks(archive, info, start, stop, cache, generation, identity):
    """只在首个未缓存位置打开成员，按顺序产出目标区间，断开时立即关闭。"""
    first = start // BLOCK_BYTES * BLOCK_BYTES
    window_end = first + WINDOW_BLOCKS * BLOCK_BYTES
    # 完整的大请求从头读到 EOF，让 zipfile 连续校验 CRC；小文件一次读完即可缓存。
    verify_full = start == 0 and stop == info.file_size and stop > BLOCK_BYTES
    with ExitStack() as stack:
        src = None
        for pos in range(first, stop, BLOCK_BYTES):
            key = (identity, pos)
            block = None
            if src is None and not verify_full and pos < window_end:
                block = cache.get(generation, key)
            if block is None:
                if src is None:
                    src = stack.enter_context(archive.open(info))
                    _skip_prefix(src, info, pos)
                length = min(BLOCK_BYTES, info.file_size - pos)
                block = src.read(length)
                if len(block) != length:
                    raise zipfile.BadZipFile("incomplete audio block")
                if pos < window_end:
                    cache.put(generation, key, block)
            yield memoryview(block)[max(0, start - pos):stop - pos]


def memory_chunks(data, start, stop):
    """已合成或转码的字节只建立视图，不再复制整个响应。"""
    view = memoryview(data)
    for pos in range(start, stop, BLOCK_BYTES):
        yield view[pos:min(stop, pos + BLOCK_BYTES)]
