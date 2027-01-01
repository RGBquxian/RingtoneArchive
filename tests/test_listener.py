"""使用第二个回环地址模拟局域网网卡，不把测试服务暴露到真实网络。"""
import json
import socket
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from fixtures.service import ROOT, make_site, start_site, HTML

LAN = "127.0.0.2"


def action(client, name):
    state = json.loads(client.state.read_text(encoding="utf-8"))
    status, _, data = client.request("/__service", {
        "Content-Type": "application/json", "X-Ringtone-Token": state["token"]
    }, json.dumps({"action": name}).encode())
    return status, json.loads(data)


def paired(client):
    url = urlsplit(json.loads(client.request("/__status")[2])["lan_url"])
    path = url.path + "?" + url.query
    code, headers, _ = client.request(path, host=LAN)
    if code != 303 or headers["Location"] != "/index/catalog.html":
        raise AssertionError("pairing failed")
    return path, {"Cookie": headers["Set-Cookie"].split(";")[0]}


class ListenerTests(unittest.TestCase):
    def test_bind_error_keeps_original_listener_and_state(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            site = Path(tmp)
            audio = make_site(site, False)
            with start_site(site, audio, adapter=LAN) as client:
                before = client.state.read_bytes()
                with socket.socket() as other:
                    other.bind((LAN, client.port))
                    other.listen()
                    status, result = action(client, "lan_on")
                    self.assertEqual(status, 503)
                    self.assertFalse(result["ok"])
                    self.assertTrue(result["error"])
                    self.assertTrue(before == client.state.read_bytes())
                    status = json.loads(client.request("/__status")[2])
                    self.assertEqual((status["mode"], status["pid"]), ("local", client.process.pid))
                    self.assertEqual(client.request("/index/catalog.html")[2], HTML)
                self.assertEqual(action(client, "lan_on")[0], 200)
                self.assertEqual(client.request("/index/catalog.html", host=LAN)[0], 403)
                _, cookie = paired(client)
                self.assertEqual(client.request("/index/catalog.html", cookie, host=LAN)[2], HTML)
                self.assertEqual(action(client, "lan_off")[0], 200)
                self.assertEqual(json.loads(client.request("/__status")[2])["mode"], "local")
                self.assertEqual(client.request("/index/catalog.html")[2], HTML)
                self.assertEqual(action(client, "lan_on")[0], 200)
                self.assertEqual(client.request("/index/catalog.html", cookie, host=LAN)[0], 403)
                self.assertEqual(action(client, "restart")[0], 200)
                self.assertEqual(client.process.pid, json.loads(client.request("/__status")[2])["pid"])

    def test_initial_port_conflict_chooses_another_port(self):
        from tools import serve_catalog as server
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            port = other.getsockname()[1]
            with server.bind_local(port) as httpd:
                self.assertGreater(httpd.server_address[1], port)

    def test_private_assets_require_a_live_pairing_and_never_revalidate_cached_bytes(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            site = Path(tmp)
            audio = make_site(site, False)
            (site / "index/catalog_data.js").write_text(
                'window.CATALOG = {"cache_version":"current","meta":{}};', encoding="utf-8")
            (site / "index/name_index.js").write_bytes(b"window.CATALOG_NAME_INDEX = {};")
            paths = ("/index/files/p0026.js", "/index/files/p0026.js?v=current",
                     "/index/name_index.js?v=current")
            with start_site(site, audio, "--host", "0.0.0.0", adapter=LAN) as client:
                _, cookie = paired(client)
                self.assertEqual(client.request("/index/name_index.js?v=old", cookie, host=LAN)[0], 409)
                for path in paths:
                    with self.subTest(path=path):
                        code, headers, body = client.request(path)
                        self.assertEqual(code, 200)
                        self.assertNotIn("no-store", headers.get("Cache-Control", ""))
                        conditional = {**cookie, "If-Modified-Since": headers["Last-Modified"]}
                        for method in ("GET", "HEAD"):
                            code, headers, data = client.request(path, conditional, method=method, host=LAN)
                            self.assertEqual(code, 200)
                            self.assertEqual(headers["Cache-Control"], "private, no-store")
                            self.assertEqual(data, body if method == "GET" else b"")
                for operation in ("lan_off", "lan_on"):
                    self.assertEqual(action(client, operation)[0], 200)
                for path in paths:
                    self.assertEqual(client.request(path, cookie, host=LAN)[0], 403)
                _, renewed = paired(client)
                for path in paths:
                    self.assertEqual(client.request(path, renewed, host=LAN)[0], 200)

    def test_paired_lan_is_read_only_even_with_local_admin_token(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            site = Path(tmp)
            audio = make_site(site, False)
            (site / "index/catalog_data.js").write_text(
                'window.CATALOG = {"meta":{"source_root":"private"},"dup_migration":{"error":"private"}};',
                encoding="utf-8")
            with start_site(site, audio, "--host", "0.0.0.0", adapter=LAN) as client:
                state = json.loads(client.state.read_text(encoding="utf-8"))
                self.assertEqual(state["mode"], "lan")
                self.assertEqual(client.request("/__status", host=LAN)[0], 403)
                invitation, cookie = paired(client)
                self.assertEqual(client.request(invitation, host=LAN)[0], 403)
                code, _, body = client.request("/__status", cookie, host=LAN)
                self.assertEqual(code, 200)
                self.assertTrue(json.loads(body)["read_only"])
                for key in ("token", "pid", "index_dir", "source_root", "default_root", "lan_url"):
                    self.assertNotIn(key, json.loads(body))
                code, _, body = client.request("/index/catalog_data.js", cookie, host=LAN)
                self.assertEqual(code, 200)
                self.assertNotIn(b"private", body)
                for target in ("/__qr", "/__ffmpeg", "/__update", "/__service/token"):
                    self.assertEqual(client.request(target, cookie, host=LAN)[0], 403)
                headers = dict(cookie, **{"Content-Type": "application/json", "X-Ringtone-Token": state["token"]})
                for command in ("library_set", "library_pick", "library_reset", "ffmpeg_download",
                                "ffmpeg_remove", "ffmpeg_enable", "diag", "restart", "lan_off", "lan_on", "stop"):
                    with self.subTest(command=command):
                        data = json.dumps({"action": command}).encode()
                        self.assertEqual(client.request("/__service", headers, data, host=LAN)[0], 403)
                headers["Host"] = "127.0.0.1:" + str(client.port)
                self.assertEqual(client.request("/__service", headers, b'{"action":"stop"}', host=LAN)[0], 403)
                from fixtures.service import ENTRY
                from urllib.parse import urlencode
                path = "/__audio?" + urlencode(ENTRY)
                self.assertEqual(client.request(path, cookie, host=LAN)[2], audio)
                (site / "library").rename(site / "moved")
                code, _, body = client.request(path, cookie, host=LAN)
                self.assertEqual(code, 409)
                self.assertNotIn("source_root", json.loads(body))
                self.assertNotIn(str(site), json.loads(body)["error"])
