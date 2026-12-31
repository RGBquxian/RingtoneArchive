"""只读试听。用合成条目验证 HTTP 边界、登记、切库、有限缓存和按需读取。"""
import io
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from fixtures.service import ENTRY, ROOT, make_site, running_service, start_site
from tools import catalog_audio as audio


MEMBER = ENTRY["d"] + "/" + ENTRY["n"]


def write_archive(path, data, *, duplicate=False):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as out:
        out.writestr(MEMBER, data)
        if duplicate:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Duplicate name")
                out.writestr(MEMBER, data)


def shard_rows(site, rows):
    path = site / "index" / "files" / (ENTRY["p"] + ".js")
    previous = path.stat().st_mtime_ns
    prefix = path.read_text(encoding="utf-8").split("]=", 1)[0] + "]="
    path.write_text(prefix + json.dumps(rows) + ";", encoding="utf-8")
    # 连续写入可能落在同一时间戳刻度且长度相同（如 s=len 与 s=len+1），
    # 服务端按 (ino, mtime_ns, size) 缓存分片，这里显式推进 mtime 保证失效。
    stamp = max(path.stat().st_mtime_ns, previous + 1_000_000)
    os.utime(path, ns=(stamp, stamp))


def library_request(client, action, **args):
    token = json.loads(client.state.read_text(encoding="utf-8"))["token"]
    headers = {"Content-Type": "application/json", "X-Ringtone-Token": token}
    status, _, body = client.request("/__service", headers, json.dumps(dict(action=action, **args)).encode())
    if status != 200:
        raise AssertionError((status, body))
    return json.loads(body)["library"]


class StreamHTTPTests(unittest.TestCase):
    def test_range_headers_and_unsatisfiable_responses(self):
        with running_service() as c:
            size = len(c.audio)
            for spec in (f"{size}-", "49-12", "-0", "9" * 5000 + "-"):
                with self.subTest(spec=spec[:20]):
                    code, headers, data = c.get_audio({"Range": "bytes=" + spec})
                    self.assertEqual(code, 416)
                    self.assertEqual(headers["Content-Range"], f"bytes */{size}")
                    self.assertEqual(headers["Content-Length"], "0")
                    self.assertEqual(headers["Accept-Ranges"], "bytes")
                    self.assertEqual(data, b"")
            for header, code, lo, hi in [
                    ("bytes=0-0", 206, 0, 1), ("bytes=1-3,12-16", 206, 1, 4),
                    ("bytes=-999", 206, 0, size), ("bytes=9-999", 206, 9, size),
                    ("bytes=-", 200, 0, size), ("words=4-5", 200, 0, size),
                    ("bytes=bad", 200, 0, size)]:
                with self.subTest(header=header):
                    status, headers, data = c.get_audio({"Range": header})
                    self.assertEqual(status, code)
                    self.assertEqual(data, c.audio[lo:hi])
                    self.assertEqual(headers["Content-Length"], str(hi - lo))
                    self.assertEqual(headers["Cache-Control"], "private, no-store")
                    self.assertEqual(headers["Content-Range"],
                                     f"bytes {lo}-{hi-1}/{size}" if code == 206 else None)

    def test_warm_cache_still_requires_registration_and_unique_exact_entry(self):
        with running_service() as c:
            archive = c.site / "library" / "sample.zip"
            record = dict(ENTRY, e="wav", s=len(c.audio))
            self.assertEqual(c.get_audio()[2], c.audio)
            for rows in ([], [record, record], [dict(record, s=len(c.audio) + 1)]):
                shard_rows(c.site, rows)
                self.assertEqual(c.get_audio({"Range": "bytes=0-19"})[0], 404)
            shard_rows(c.site, [record])
            self.assertEqual(c.get_audio({"Range": "bytes=0-19"})[2], c.audio[:20])
            write_archive(archive, c.audio, duplicate=True)
            self.assertEqual(c.get_audio()[0], 404)
            write_archive(archive, b"x")
            self.assertEqual(c.get_audio()[0], 404)
            changed = c.audio[:-1] + bytes([c.audio[-1] ^ 1])
            write_archive(archive, changed)
            self.assertEqual(c.get_audio({"Range": "bytes=-3"})[2], changed[-3:])
            archive.write_bytes(b"not a ZIP")
            self.assertEqual(c.get_audio()[0], 404)

    def test_library_switch_and_reset_with_same_member(self):
        with running_service() as c:
            original = json.loads(c.request("/__status")[2])["root_rev"]
            other = c.site / "other"
            other.mkdir()
            different = c.audio[:44] + bytes(value ^ 1 for value in c.audio[44:])
            write_archive(other / "sample.zip", different)
            header = {"Range": "bytes=44-68"}
            self.assertEqual(c.get_audio(header)[2], c.audio[44:69])
            switched = library_request(c, "library_set", path=str(other))
            self.assertNotEqual(switched["root_rev"], original)
            self.assertEqual(c.get_audio(header)[2], different[44:69])
            self.assertEqual(c.get_audio()[2], different)
            reset = library_request(c, "library_reset")
            self.assertNotEqual(reset["root_rev"], switched["root_rev"])
            self.assertEqual(c.get_audio(header)[2], c.audio[44:69])

    def test_cross_block_range_and_full_response(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            site = Path(temp)
            make_site(site, missing=True)
            data = random.Random(1043).randbytes(1024 * 1024 + 201)
            (site / "library").mkdir()
            write_archive(site / "library" / "sample.zip", data)
            shard_rows(site, [dict(ENTRY, s=len(data), e="wav")])
            with start_site(site, data) as c:
                for pos, stop in ((65534, 65538), (857814, 996714), (0, len(data)),
                                  (857814, 996714), (len(data) - 51, len(data))):
                    status, headers, body = c.get_audio({"Range": f"bytes={pos}-{stop-1}"})
                    self.assertEqual(status, 206)
                    self.assertEqual(body, data[pos:stop])
                    self.assertEqual(headers["Content-Range"], f"bytes {pos}-{stop-1}/{len(data)}")
                self.assertEqual(c.get_audio()[2], data)


class BlockTests(unittest.TestCase):
    def test_single_byte_seek_uses_bounded_reads_then_no_member_io(self):
        data = random.Random(603).randbytes(15 * audio.BLOCK_BYTES + 319)
        pos = 13 * audio.BLOCK_BYTES - 1
        for compression in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            with self.subTest(compression=compression), zipfile.ZipFile(io.BytesIO(), "w", compression) as z:
                z.writestr(MEMBER, data)
                info = z.getinfo(MEMBER)
                cache = audio.AudioCache()
                reads = []
                actual = zipfile.ZipExtFile.read

                def counted(src, n=-1):
                    reads.append(n)
                    return actual(src, n)

                def get(start, stop):
                    return b"".join(audio.native_chunks(z, info, start, stop, cache, cache.generation, MEMBER))

                with patch.object(zipfile.ZipExtFile, "read", counted):
                    self.assertEqual(get(0, 1), data[:1])
                    self.assertEqual(reads, [audio.BLOCK_BYTES])
                    reads.clear()
                    self.assertEqual(get(pos, pos + 2), data[pos:pos+2])
                    self.assertTrue(reads)
                    if compression == zipfile.ZIP_DEFLATED:
                        self.assertTrue(all(0 < n <= audio.SKIP_BYTES for n in reads))
                with patch.object(z, "open", side_effect=AssertionError("hit reopened a member")):
                    self.assertEqual(get(0, 1), data[:1])
                    self.assertEqual(get(pos, pos + 2), data[pos:pos+2])
                # 命中旧起始块后继续到未命中区域，不能重复或跳过数据。
                self.assertEqual(get(pos, len(data)), data[pos:])
                self.assertEqual(get(0, len(data)), data)

    def test_aborted_open_ended_request_releases_member_and_stops_reading(self):
        with zipfile.ZipFile(io.BytesIO(), "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MEMBER, b"0" * (audio.BLOCK_BYTES * 12))
            info = z.getinfo(MEMBER)
            cache = audio.AudioCache()
            original = z.open(info)
            chunks = audio.native_chunks(z, info, 0, info.file_size, cache, cache.generation, MEMBER)
            with patch.object(z, "open", return_value=original):
                try:
                    self.assertEqual(len(next(chunks)), audio.BLOCK_BYTES)
                    self.assertEqual(original.tell(), audio.BLOCK_BYTES)
                finally:
                    chunks.close()
            self.assertTrue(original.closed)

    def test_lru_limits_replacement_and_stale_writer(self):
        cache = audio.AudioCache(max_entries=2, max_bytes=6)
        gen = cache.generation
        cache.put(gen, "a", b"aa")
        cache.put(gen, "b", b"bb")
        self.assertEqual(cache.get(gen, "a"), b"aa")
        cache.put(gen, "c", b"cc")
        self.assertIsNone(cache.get(gen, "b"))
        cache.put(gen, "a", b"1234")
        self.assertEqual(cache.get(gen, "c"), b"cc")
        cache.put(gen, "d", b"12345")
        self.assertIsNone(cache.get(gen, "a"))
        self.assertIsNone(cache.get(gen, "c"))
        cache.put(gen, "huge", b"1234567")
        self.assertIsNone(cache.get(gen, "huge"))
        self.assertEqual(cache.get(gen, "d"), b"12345")
        cache.clear()
        self.assertIsNone(cache.get(cache.generation, "d"))
        cache.put(cache.generation, "d", b"new")
        cache.put(gen, "d", b"old")
        self.assertIsNone(cache.get(gen, "d"))
        self.assertEqual(cache.get(cache.generation, "d"), b"new")

    def test_empty_entry_and_large_numbers(self):
        self.assertEqual(audio.byte_span("", 0), (0, 0, False))
        self.assertIsNone(audio.byte_span("bytes=0-", 0))
        self.assertIsNone(audio.byte_span("bytes=-1", 0))
        self.assertEqual(audio.byte_span("bytes=2-" + "9" * 5000, 19), (2, 19, True))
        self.assertEqual(audio.byte_span("bytes=-" + "9" * 5000, 19), (0, 19, True))
        self.assertEqual(audio.byte_span("bytes=" + "0" * 5000 + "3-8", 19), (3, 9, True))


class ConvertedAudioTests(unittest.TestCase):
    def test_conversion_hit_skips_zip_read_and_uses_output_range(self):
        from tools import serve_catalog as server
        from unittest.mock import Mock
        archive, info = Mock(), object()
        archive.read.return_value = b"short"
        with patch.object(server, "AUDIO_CACHE", audio.AudioCache()) as cache, \
                patch.object(server, "FFMPEG", "mock"), \
                patch.object(server.catalog_synth, "synth_wav", return_value=b"s" * 321) as synth, \
                patch.object(server, "transcode_mp3", return_value=b"t" * 417) as convert:
            for ext, typ, mode, out in ((".mid", "audio/wav", "synth", b"s" * 321),
                                        (".amr", "audio/mpeg", "transcode", b"t" * 417)):
                for _ in range(2):
                    data, mime, result = server.playback_data(archive, info, ext, "raw", cache.generation, ext)
                    self.assertEqual((data, mime, result), (out, typ, mode))
                    start, stop, _ = audio.byte_span("bytes=252-", len(data))
                    self.assertEqual(b"".join(audio.memory_chunks(data, start, stop)), out[252:])
            self.assertEqual(archive.read.call_count, 2)
            synth.assert_called_once_with(b"short", "mid")
            convert.assert_called_once_with(b"short")
            cache.clear()
            convert.return_value = None
            self.assertEqual(server.playback_data(archive, info, ".amr", "raw", cache.generation, ".amr"),
                             (b"short", "raw", "native"))
            self.assertEqual(archive.read.call_count, 3)
