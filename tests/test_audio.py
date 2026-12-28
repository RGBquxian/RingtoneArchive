"""通过真实 HTTP 接口区分参数错误、未知包、资源缺失和素材库不可用。"""
import json
import unittest
from contextlib import ExitStack

from fixtures.service import running_service


class AudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.client = stack.enter_context(running_service())

    def test_range_bytes_and_headers(self):
        audio = self.client.audio
        size = len(audio)
        for spec, start, end in (("45-80", 45, 80), ("199-", 199, size - 1),
                                 ("-12", size - 12, size - 1), ("290-999", 290, size - 1)):
            with self.subTest(spec=spec):
                status, headers, body = self.client.get_audio({"Range": "bytes=" + spec})
                self.assertEqual(status, 206)
                self.assertEqual(headers["Accept-Ranges"], "bytes")
                self.assertEqual(headers["Content-Range"], f"bytes {start}-{end}/{size}")
                self.assertEqual(int(headers["Content-Length"]), end - start + 1)
                self.assertEqual(body, audio[start:end + 1])

    def test_unsatisfiable_range(self):
        status, _, _ = self.client.get_audio({"Range": f"bytes={len(self.client.audio)}-"})
        self.assertEqual(status, 416)

    def test_unknown_package_returns_404(self):
        self.assertEqual(self.client.get_audio(p="not-registered")[0], 404)

    def test_missing_parameters_return_400(self):
        for params in ({"p": ""}, {"n": ""}, {"p": "not-registered", "n": ""}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get_audio(**params)[0], 400)

    def test_missing_archive_and_member_return_404(self):
        self.assertEqual(self.client.get_audio(p="p0065")[0], 404)
        self.assertEqual(self.client.get_audio(n="missing.wav")[0], 404)

    def test_missing_library_returns_structured_error(self):
        with running_service(missing=True) as client:
            status, headers, body = client.get_audio()
            self.assertEqual(status, 409)
            self.assertEqual(headers.get_content_type(), "application/json")
            error = json.loads(body)
            self.assertIs(error["ok"], False)
            self.assertIs(error["root_ok"], False)
            self.assertEqual(error["source_root"], str(client.site / "library"))
            self.assertTrue(error["root_error"])
            self.assertEqual(error["error"], error["root_error"])

    def test_audio_must_match_shard_and_archive(self):
        import zipfile
        from fixtures.service import ENTRY
        from tools import catalog_audio
        with running_service() as c:
            archive = c.site / "library" / "sample.zip"
            with zipfile.ZipFile(archive, "a") as handle:
                handle.writestr("Alarm tones/extra.wav", c.audio)
                handle.writestr("Alarm tones/report.txt", b"private")
            for params in ({"n": "extra.wav"}, {"n": "report.txt"},
                           {"d": ""}, {"d": "unrelated/../Alarm tones"},
                           {"d": "", "n": "Alarm tones/" + ENTRY["n"]}):
                with self.subTest(params=params):
                    self.assertEqual(c.get_audio(**params)[0], 404)
            with zipfile.ZipFile(archive, "w") as handle:
                handle.writestr(ENTRY["d"] + "/" + ENTRY["n"], b"wrong size")
            self.assertEqual(c.get_audio()[0], 404)
            self.assertIsNone(catalog_audio.archive_path(str(c.site), "../other.zip"))
            self.assertIsNone(catalog_audio.archive_path(str(c.site), "C:/other.zip"))
