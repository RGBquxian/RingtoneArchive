"""管理接口的本机授权与局域网只读会话。全部请求发往隔离的测试服务。"""
import json
import unittest
from email.message import Message
from urllib.parse import urlsplit
from unittest.mock import patch

from fixtures.service import running_service
from tools.catalog_access import Access


class AccessTests(unittest.TestCase):
    def test_local_actions_require_host_origin_token_and_json(self):
        with running_service() as c:
            token = json.loads(c.state.read_text(encoding="utf-8"))["token"]
            self.assertGreaterEqual(len(token), 40)
            self.assertEqual(c.request("/__service/token")[0], 403)
            origin = f"http://127.0.0.1:{c.port}"
            boot = {"X-Ringtone-Bootstrap": "1", "Sec-Fetch-Site": "same-origin"}
            status, hdrs, body = c.request("/__service/token", boot)
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["token"] == token)
            self.assertEqual(hdrs["Cache-Control"], "no-store")
            self.assertIsNone(hdrs.get("Access-Control-Allow-Origin"))
            for change in ({"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"},
                           {"Host": f"other.invalid:{c.port}"}, {"Host": "localhost:1"}):
                self.assertEqual(c.request("/__service/token", boot | change)[0], 403)
            good = {"X-Ringtone-Token": token, "Content-Type": "application/json",
                    "Origin": origin, "Sec-Fetch-Site": "same-origin"}
            for key, val in (("X-Ringtone-Token", ""), ("X-Ringtone-Token", "wrong"),
                             ("Host", "other.invalid"), ("Origin", "https://other.invalid"),
                             ("Origin", "null"), ("Sec-Fetch-Site", "same-site"),
                             ("Sec-Fetch-Site", "cross-site")):
                with self.subTest(header=key):
                    code, headers, _ = c.request("/__service", good | {key: val}, b'{"action":"stop"}')
                    self.assertEqual(code, 403)
                    self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
            self.assertEqual(c.request("/__service", {"Content-Type": "text/plain"}, b"{}")[0], 403)
            self.assertEqual(c.request("/__service", good | {"Content-Type": "text/plain"}, b"{}")[0], 415)
            self.assertEqual(c.request("/__service", good, b"[]")[0], 400)
            self.assertEqual(c.request("/__service", good, b"x" * 4200)[0], 400)
            self.assertEqual(c.request("/__service", method="OPTIONS")[0], 403)
            # 带合法凭据后到达动作派发，测试不触发写操作。夹具退出时另测真实 stop。
            code, _, body = c.request("/__service", good, b'{"action":"invalid"}')
            self.assertEqual((code, json.loads(body)["error"]), (400, "unknown action"))
            for status, headers, body in (c.request("/__status"), c.get_audio()):
                self.assertEqual(status, 200)
                self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
                self.assertFalse(token.encode() in body)

    def test_pairing_one_use_expiry_and_revocation(self):
        with patch("tools.catalog_access.time.monotonic", return_value=10) as clock:
            grants = Access("192.0.2.8")
            url = urlsplit(grants.url(8765))
            self.assertNotIn(grants.admin, url.query)
            code = url.query.split("=")[1]
            session = grants.pair(code)
            self.assertTrue(session)
            self.assertIsNone(grants.pair(code))
            headers = Message()
            headers["Cookie"] = "ringtone_session=" + session
            self.assertTrue(grants.authorized(headers))
            self.assertFalse(grants.manages(headers))
            old = grants.invite
            clock.return_value += 601
            self.assertIsNone(grants.pair(old))
            self.assertNotIn(old, grants.url(8765))
            clock.return_value += 8 * 3600
            self.assertFalse(grants.authorized(headers))
            grants.reset(None)
            self.assertEqual(grants.url(8765), "")
            self.assertFalse(grants.authorized(headers))

    def test_static_get_and_head_only_publish_catalog_assets(self):
        with running_service() as c:
            idx = c.site / "index"
            for name in ("files/debug.js", "files/.private.js", "covers/other.webp",
                         "import_reports/report.json", "files.jsonl", ".env"):
                item = idx / name
                item.parent.mkdir(exist_ok=True)
                item.write_bytes(b"private")
            blocked = ("/tools/serve_catalog.py", "/.workbuddy/", "/.workbuddy/catalog_service.json",
                       "/.workbuddy/scan84.json", "/index/.env", "/index/files.jsonl",
                       "/index/embed_index.json", "/index/import_reports/report.json",
                       "/index/%2e%2e/tools/serve_catalog.py", "/index/..%5ctools%5cserve_catalog.py",
                       "/index/files/", "/index/files/.private.js", "/index/files/debug.js",
                       "/index/covers/other.webp", "/index/files/%252e%252e%252ftools",
                       "/index/catalog.html%00.jsonl")
            for method in ("GET", "HEAD"):
                for path in blocked:
                    with self.subTest(method=method, path=path):
                        status, _, body = c.request(path, method=method)
                        self.assertEqual(status, 404)
                        self.assertNotIn(b"private", body)
                self.assertEqual(c.request("/index/catalog.html?v=1", method=method)[0], 200)
