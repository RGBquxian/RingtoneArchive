"""不创建托盘、不改剪贴板、不启动服务。仅检查通知与用户主动打开的面板。"""
import os
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(os.name == "nt", "Windows tray")
class TrayPrivacyTests(unittest.TestCase):
    def setUp(self):
        from tools import catalog_tray as tray
        self.module = tray
        self.tray = tray.Tray.__new__(tray.Tray)
        self.tray.refresh = Mock()
        self.tray.open_app = Mock()
        state = {"host": "192.0.2.44", "port": 18765, "mode": "lan",
                 "url": "http://127.0.0.1:18765/index/catalog.html",
                 "lan_url": "http://192.0.2.44:18765/__pair?code=FIXTURE"}
        self.snap = dict(state=state, mode="lan", owned=True, running=True, port=18765)
        self.tray.snapshot = Mock(return_value=self.snap)
        self.enterContext(patch.object(tray.svc, "lan_url", side_effect=AssertionError("unexpected invite")))

    def test_tray_displays_only_listener_and_opens_local_panel(self):
        text = self.tray.tooltip(self.snap)
        self.assertIn("192.0.2.44:18765", text)
        self.assertNotIn("FIXTURE", text)
        self.tray.do_action(self.module.ID_QR)
        self.tray.open_app.assert_called_once_with(self.snap["state"]["url"] + "#svc=1")
        self.snap["state"]["host"] = self.snap["state"]["lan_url"]
        self.assertNotIn("FIXTURE", self.tray.tooltip(self.snap))

    def test_enabling_lan_never_displays_an_invite(self):
        with patch.object(self.module.svc, "start", return_value=0), patch.object(
                self.module, "post_service", return_value=True):
            for owned in (False, True):
                self.tray.snapshot.return_value = dict(self.snap, mode="local", owned=owned)
                self.tray.refresh.reset_mock()
                self.tray.do_action(self.module.ID_LAN)
                self.tray.refresh.assert_called_once_with("局域网模式已开启")
