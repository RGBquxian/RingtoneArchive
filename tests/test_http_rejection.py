"""拒绝管理请求时保留 HTTP 状态，不能靠自动重试通过。"""
from email.message import Message
from http.client import HTTPConnection
import json
import socket
import time
import unittest
from unittest.mock import Mock, patch

from fixtures.service import Client, HOST, ROOT, running_service


class RejectionTests(unittest.TestCase):
    def test_separate_post_writes_preserve_error_status(self):
        with running_service() as client:
            token = json.loads(client.state.read_text(encoding="utf8"))["token"]
            for credentials, mime, size, expected in (
                    (False, "application/json", 17, 403),
                    (True, "text/plain", 17, 415),
                    (True, "application/json", 4200, 400)):
                with self.subTest(status=expected):
                    conn = HTTPConnection(HOST, client.port, timeout=3)
                    try:
                        conn.putrequest("POST", "/__service")
                        conn.putheader("Content-Length", str(size))
                        conn.putheader("Content-Type", mime)
                        if credentials:
                            conn.putheader("X-Ringtone-Token", token)
                        conn.endheaders()
                        time.sleep(.01)
                        conn.send(b'{"action":"stop"}'.ljust(size))
                        with conn.getresponse() as reply:
                            self.assertEqual(reply.status, expected)
                            self.assertFalse(json.loads(reply.read())["ok"])
                    finally:
                        conn.close()
            self.assertEqual(client.request("/__status")[0], 200)

    def test_headers_alone_get_a_rejection_before_body(self):
        with running_service() as c:
            with socket.create_connection((HOST, c.port), timeout=2) as sock:
                sock.sendall((f"POST /__service HTTP/1.1\r\nHost: {HOST}:{c.port}\r\n"
                              "Content-Length: 17\r\nContent-Type: application/json\r\n\r\n").encode())
                with sock.makefile("rb") as reader:
                    self.assertIn(b" 403 ", reader.readline())
                    self.assertLess(len(reader.read()), 4096)

    def test_rejection_discard_is_bounded_and_requires_unambiguous_framing(self):
        from tools import serve_catalog as server

        handler = Mock()
        handler.headers = Message()
        handler.headers["Content-Length"] = "99999"
        handler.rfile.read1.side_effect = lambda n: bytes(n)
        server.Handler._discard_rejected_body(handler)
        handler.rfile.read1.assert_called_once_with(8192)
        self.assertTrue(handler.close_connection)

        handler.rfile.read1.reset_mock()
        handler.rfile.read1.side_effect = lambda n: b"x"
        with patch.object(server.time, "monotonic", side_effect=[1, 1.1, 1.3]):
            server.Handler._discard_rejected_body(handler)
        handler.rfile.read1.assert_called_once()

        handler.rfile.read1.reset_mock()
        handler.headers["Transfer-Encoding"] = "chunked"
        server.Handler._discard_rejected_body(handler)
        del handler.headers["Transfer-Encoding"]
        handler.headers["Content-Length"] = "2"
        server.Handler._discard_rejected_body(handler)
        handler.rfile.read1.assert_not_called()

    def test_failure_notes_exclude_url_headers_and_body(self):
        proc = Mock()
        proc.poll.return_value = 13
        client = Client(ROOT, 1, b"", proc)
        for action, stage in (("request", "send"), ("getresponse", "response"), ("read", "body")):
            with self.subTest(stage=stage), patch("fixtures.service.HTTPConnection") as cls:
                conn = cls.return_value
                conn.getresponse.return_value.status = 403
                call = conn.getresponse.return_value.read if action == "read" else getattr(conn, action)
                call.side_effect = ConnectionAbortedError(10053, "aborted")
                with self.assertRaises(ConnectionAbortedError) as caught:
                    client.request("/__pair?code=private", {"Cookie": "secret"}, b"payload")
                info = caught.exception.request_diagnostic
                self.assertEqual(info["phase"], stage)
                self.assertEqual(info["server_exit"], 13)
                self.assertEqual(info["http"], 403 if stage == "body" else None)
                self.assertFalse(any(x in str(info) for x in ("private", "secret", "payload")))
                self.assertEqual(conn.request.call_count, 1)
                conn.close.assert_called_once()
