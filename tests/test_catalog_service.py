"""真实子进程、HTTP 请求和退出清理，使用独立的临时站点。"""
import json
import unittest

from fixtures.service import HOST, HTML, running_service


class CatalogServiceTests(unittest.TestCase):
    def test_start_status_and_stop(self):
        with running_service() as client:
            state = json.loads(client.state.read_text(encoding="utf-8"))
            self.assertEqual(state["pid"], client.process.pid)
            self.assertEqual(state["port"], client.port)
            status, headers, body = client.request("/__status")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), "application/json")
            info = json.loads(body)
            expected = {
                "ok": True, "mode": "local", "host": HOST, "port": client.port,
                "pid": client.process.pid, "packages": 2, "ffmpeg": False, "synth": True,
                "source_root": str(client.site / "library"), "root_ok": True,
                "default_root": str(client.site / "library"), "root_custom": False, "root_error": "",
            }
            for key, value in expected.items():
                with self.subTest(key=key):
                    self.assertEqual(info[key], value)
            self.assertGreater(info["started_at"], 0)
            self.assertGreaterEqual(info["uptime"], 0)
            self.assertRegex(info["root_rev"], r"^[a-f0-9]{8}$")
        self.assertEqual(client.process.returncode, 0)
        self.assertFalse(client.state.exists())

    def test_catalog_and_registered_audio(self):
        with running_service() as client:
            status, headers, body = client.request("/index/catalog.html")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), "text/html")
            self.assertEqual(body, HTML)
            status, headers, body = client.get_audio()
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), "audio/wav")
            self.assertEqual(headers["X-Audio-Mode"], "native")
            self.assertEqual(body, client.audio)
