"""管理接口的本机授权与局域网只读会话。全部请求发往隔离的测试服务。"""
import json
import os
import socket
from pathlib import Path
import tempfile
import unittest
from email.message import Message
from urllib.parse import urlsplit
from unittest.mock import patch

from fixtures.service import ROOT, running_service
from tools import catalog_access
from tools.catalog_access import Access


class LanAddressTests(unittest.TestCase):
    def test_virtual_addresses_never_win(self):
        for ip in ("198.18.0.0", "198.19.255.255", "169.254.0.1", "169.254.255.254"):
            with self.subTest(ip=ip), self.assertRaisesRegex(OSError, "手动指定"):
                catalog_access.select_lan_ip([ip])

    def test_mixed_addresses_prefer_lan_and_preserve_route_order(self):
        choose = catalog_access.select_lan_ip
        self.assertEqual(choose(["198.19.1.2", "169.254.2.3", "8.8.8.8", "192.168.1.2"]), "192.168.1.2")
        self.assertEqual(choose(["172.31.1.3", "10.0.0.2"]), "172.31.1.3")
        self.assertEqual(choose(["127.0.0.1", "8.8.8.8"]), "8.8.8.8")
        with patch.object(socket, "socket") as udp, patch.object(socket, "getaddrinfo", return_value=[
                (2, 2, 17, "", ("169.254.3.4", 0)), (2, 2, 17, "", ("10.1.1.5", 0))]):
            udp.return_value.__enter__.return_value.getsockname.return_value = ("198.18.1.2", 1)
            self.assertEqual(catalog_access.lan_ip(), "10.1.1.5")

    def test_no_unicast_does_not_fall_back_to_loopback_or_wildcard(self):
        for values in ([], ["bad", "::1", "0.0.0.0", "127.0.0.1", "224.0.0.1", "255.255.255.255"]):
            with self.subTest(values=values), self.assertRaisesRegex(OSError, "--host"):
                catalog_access.select_lan_ip(values)
        with patch.object(socket, "socket", side_effect=OSError), patch.object(
                socket, "getaddrinfo", side_effect=OSError), self.assertRaisesRegex(OSError, "--host"):
            catalog_access.lan_ip()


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


class PrivateStateTests(unittest.TestCase):
    def test_replacement_is_private_and_removable(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            state = Path(temp) / "service.json"
            for value in ("first", "second"):
                catalog_access.private_write(state, value)
                self.assertEqual(state.read_text(encoding="utf-8"), value)
                self.assertEqual(list(state.parent.iterdir()), [state])
                if os.name == "nt":
                    self._check_windows_acl(state)
                else:
                    self.assertEqual(state.stat().st_mode & 0o777, 0o600)
            state.unlink()

    def _check_windows_acl(self, state):
        import ctypes as c
        adv = c.WinDLL("advapi32", use_last_error=True)
        size, text = c.c_ulong(), c.c_wchar_p()
        adv.GetFileSecurityW(str(state), 4, None, 0, c.byref(size))
        self.assertGreater(size.value, 0)
        descriptor = c.create_string_buffer(size.value)
        self.assertTrue(adv.GetFileSecurityW(str(state), 4, descriptor, len(descriptor), c.byref(size)))
        self.assertTrue(adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, 1, 4, c.byref(text), None))
        try:
            # 只有一个受保护的当前账户 ACE，不能退回继承目录权限或 OWNER RIGHTS 别名。
            # 部分 Windows 版本会为受保护 DACL 附带 AI（Auto-Inherited）标志，语义不变。
            import re
            match = re.fullmatch(r"D:P(?:AI)?\(A;;FA;;;([^)]+)\)", text.value or "")
            self.assertIsNotNone(match, text.value)
            sid = catalog_access._user_sid()
            # 内置管理员账户（RID 500）在部分 Windows 上以 SDDL 别名 LA 表示。
            allowed = {sid, "LA"} if sid.endswith("-500") else {sid}
            self.assertIn(match.group(1), allowed, text.value)
        finally:
            c.WinDLL("kernel32").LocalFree(text)

    def test_acl_failure_never_commits_credentials(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            state = Path(temp) / "service.json"
            state.write_bytes(b"previous")

            def refuse(filename):
                self.assertEqual(Path(filename).read_bytes(), b"")
                raise PermissionError("seal denied")

            with patch.object(catalog_access, "_owner_only", side_effect=refuse):
                with self.assertRaisesRegex(PermissionError, "seal denied"):
                    catalog_access.private_write(state, "sensitive")
            self.assertEqual(state.read_bytes(), b"previous")
            self.assertEqual(list(state.parent.iterdir()), [state])
