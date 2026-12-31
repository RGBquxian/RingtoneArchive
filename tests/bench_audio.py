"""大文件试听基准。运行 python tests/bench_audio.py --runs 5 [--output <项目内 JSON>]。

仅使用临时站点、合成 PCM 和 127.0.0.1。每轮启动全新服务。峰值只计服务子进程，
首字节从建立 HTTP 请求前开始计时。计数器只注入临时服务副本，不改变正式接口。
"""
import argparse
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import platform
import random
from statistics import median
import struct
import tempfile
import time
from urllib.parse import urlencode
import zipfile

from fixtures.service import ENTRY, HOST, ROOT, make_site, start_site

CASES = {"small-deflate": (65536, zipfile.ZIP_DEFLATED),
         "large-deflate": (129755916, zipfile.ZIP_DEFLATED),
         "large-stored": (129755916, zipfile.ZIP_STORED)}
OFFSETS = (3, 77, 22, 91, 51, 87, 14, 65)
# 仅计交给应用的未压缩字节，包括拖动时主动丢弃的前缀，不当成物理磁盘 I/O。
OBSERVER = r"""
import atexit, threading
_observed = {}
_active = threading.local()
_read_member = zipfile.ZipExtFile.read
_original = Handler.serve_audio

def _peak():
    if sys.platform != "win32":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    import ctypes as c
    from ctypes import wintypes as w
    class Counters(c.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), ("peak", c.c_size_t),
                    ("working", c.c_size_t), ("other", c.c_size_t * 6)]
    process = c.windll.kernel32.GetCurrentProcess
    process.restype = w.HANDLE
    get = c.windll.psapi.GetProcessMemoryInfo
    get.argtypes = [w.HANDLE, c.POINTER(Counters), w.DWORD]
    get.restype = w.BOOL
    stats = Counters()
    stats.cb = c.sizeof(stats)
    if not get(process(), c.byref(stats), stats.cb):
        raise c.WinError()
    return stats.peak

_initial = _peak()
def _read(self, *args, **kwargs):
    data = _read_member(self, *args, **kwargs)
    if data and hasattr(_active, "stats"):
        if not getattr(self, "_measured", False):
            _active.stats["members"] += 1
            self._measured = True
        _active.stats["decoded"] += len(data)
    return data

def _serve(self, query):
    _active.stats = dict(members=0, decoded=0)
    try:
        return _original(self, query)
    finally:
        _active.stats["peak"] = _peak()
        _observed[int(query["seq"][0])] = _active.stats
        del _active.stats

def _save():
    with open("observed.json", "w", encoding="utf8") as stream:
        json.dump(dict(initial=_initial, events=_observed), stream)

atexit.register(_save)
zipfile.ZipExtFile.read = _read
Handler.serve_audio = _serve
Handler.log_message = lambda *args: None
"""


def wave_data(size):
    """44 字节 RIFF 头，每块为确定性噪声与静音的组合，拖到相邻块也能识别错位。"""
    signal = random.Random(20261229)
    buf = bytearray(size)
    struct.pack_into("<4sI4s4sIHHIIHH4sI", buf, 0, b"RIFF", size - 8, b"WAVE", b"fmt ",
                     16, 1, 1, 44100, 88200, 2, 16, b"data", size - 44)
    for pos in range(44, size, 16384):
        length = min(8192, size - pos)
        buf[pos:pos + length] = signal.randbytes(length)
    return buf


def prepare(site, data, compression):
    make_site(site, missing=True)
    tools = site / "tools"
    src = tools / "serve_catalog.py"
    raw = src.read_text(encoding="utf-8")
    anchor = 'if __name__ == "__main__":'
    assert raw.count(anchor) == 1
    src.write_text(raw.replace(anchor, OBSERVER + "\n" + anchor), encoding="utf-8")
    archive = site / "library" / "sample.zip"
    archive.parent.mkdir()
    name = ENTRY["d"] + "/" + ENTRY["n"]
    with zipfile.ZipFile(archive, "w", compression=compression, compresslevel=1) as out:
        out.writestr(name, data)
    target = site / "index" / "files" / (ENTRY["p"] + ".js")
    header = target.read_text(encoding="utf-8").split("]=", 1)[0] + "]="
    target.write_text(header + json.dumps([dict(ENTRY, e="wav", s=len(data))]) + ";", encoding="utf-8")
    return archive.stat().st_size


def steps(size):
    length = min(65536, size // 4)
    positions = [(size - length) * n // 100 for n in OFFSETS]
    yield "first", 0, length
    for pos in positions:
        yield "seek", pos, length
    for _ in range(3):
        yield "replay", 0, length
    for pos in positions:
        yield "repeat_seek", pos, length
    yield "invalid", size, 1
    yield "full", 0, size


def sample(port, seq, data, phase, start, length):
    conn = HTTPConnection(HOST, port, timeout=60)
    end = start + length - 1
    headers = {} if phase == "full" else {"Range": f"bytes={start}-{end}"}
    path = "/__audio?" + urlencode({**ENTRY, "seq": seq})
    try:
        then = time.perf_counter_ns()
        conn.request("GET", path, headers=headers)
        res = conn.getresponse()
        first = res.read(1)
        ttfb = (time.perf_counter_ns() - then) / 1e6
        expected = {"invalid": 416, "full": 200}.get(phase, 206)
        assert res.status == expected, (phase, res.status, expected)
        actual = 0
        if expected == 416:
            res.read()
        else:
            assert res.getheader("X-Audio-Mode") == "native"
            assert int(res.getheader("Content-Length")) == length
            if expected == 206:
                assert res.getheader("Content-Range") == f"bytes {start}-{end}/{len(data)}"
            source = memoryview(data)
            chunk = first
            while chunk:
                assert chunk == source[start + actual:start + actual + len(chunk)]
                actual += len(chunk)
                chunk = res.read(256 * 1024)
            assert actual == length
        return dict(phase=phase, offset=start, returned=actual, status=res.status, ttfb_ms=ttfb)
    finally:
        conn.close()


def measure(site, data):
    log = site / "observed.json"
    with start_site(site, b"") as client:
        samples = [sample(client.port, i, data, *step) for i, step in enumerate(steps(len(data)))]
    observed = json.loads(log.read_text(encoding="utf-8"))
    for i, s in enumerate(samples):
        s.update(observed["events"][str(i)])
    return dict(initial=observed["initial"], samples=samples)


def report(name, trials):
    print(f"{name}  {len(trials)} fresh processes", flush=True)
    for phase in ("first", "seek", "replay", "repeat_seek", "invalid", "full"):
        rows = [row for trial in trials for row in trial["samples"] if row["phase"] == phase]
        times = [row["ttfb_ms"] for row in rows]
        reads, decoded, returned = [sum(s[k] for s in rows) for k in ("members", "decoded", "returned")]
        print(f"{phase:12} n={len(rows):2d} ttfb median/worst={median(times):8.2f}/{max(times):8.2f} ms"
              f"  reads={reads:2d} out-of-zip={decoded:12d} returned={returned:10d} peak={max(s['peak'] for s in rows)/2**20:.1f} MiB")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    if args.output and (args.output.exists() or not args.output.resolve().is_relative_to(ROOT)):
        parser.error("--output requires a new path inside this checkout")
    source = {n: hashlib.sha256((ROOT / "tools" / n).read_bytes()).hexdigest()
              for n in ("serve_catalog.py", "catalog_audio.py")}
    result = dict(python=platform.python_version(), os=platform.system(), code=source, cases={})
    for name, (size, method) in CASES.items():
        if args.case and name != args.case:
            continue
        with tempfile.TemporaryDirectory(dir=ROOT) as work:
            site = Path(work)
            data = wave_data(size)
            archive_bytes = prepare(site, data, method)
            trials = []
            result["cases"][name] = dict(size=size, zip_bytes=archive_bytes, pcm_sha256=hashlib.sha256(data).hexdigest(),
                                         trials=trials)
            for i in range(args.runs):
                trials.append(measure(site, data))
                if args.output:
                    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
            report(name, trials)
            del data


if __name__ == "__main__":
    main()
