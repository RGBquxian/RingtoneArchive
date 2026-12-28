"""真实子进程只在夹具目录运行。强停失败用替身，不向其他 PID 发送终止信号。"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fixtures.service import ROOT, running_service
from tools import catalog_service as svc


class ProcessIdentityTests(unittest.TestCase):
    def test_mismatch_never_stops_process(self):
        with running_service() as c, patch.object(svc, "SERVER", c.site / "tools/serve_catalog.py"):
            state = json.loads(c.state.read_text(encoding="utf-8"))
            self.assertEqual(svc.own_process(state), c.process.pid)
            stale = c.site / "stale.json"
            bad = [{"pid": state["pid"]}, {"pid": True}, {}, [], dict(state, exe="other.exe"),
                   dict(state, program="other.py"), dict(state, created=state["created"] + 1),
                   dict(state, instance_id="0" * 32), dict(state, role="tray")]
            with patch.object(svc, "PID_FILE", stale), patch.object(svc, "graceful_stop_service") as grace, \
                    patch.object(svc.process, "force_stop") as force, redirect_stdout(io.StringIO()):
                for item in bad:
                    stale.write_text(json.dumps(item), encoding="utf-8")
                    self.assertEqual(svc.stop(), 0)
                    self.assertFalse(stale.exists())
                grace.assert_not_called()
                force.assert_not_called()
                self.assertIsNone(c.process.poll())

    def test_failed_forced_stop_returns_nonzero_and_preserves_record(self):
        with running_service() as c, patch.object(svc, "SERVER", c.site / "tools/serve_catalog.py"), \
                patch.object(svc, "PID_FILE", c.state), patch.object(svc, "graceful_stop_service", return_value=False):
            before = c.state.read_bytes()
            for error in (None, PermissionError("test denied")):
                with patch.object(svc.process, "force_stop", return_value=False, side_effect=error) as force:
                    self.assertEqual(svc.stop(), 1)
                    force.assert_called_once()
                    self.assertTrue(before == c.state.read_bytes())
                    self.assertIsNone(c.process.poll())

    def test_tray_failure_and_concurrent_state_change(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            p = Path(tmp) / "test.json"
            old = {"pid": 1, "instance_id": "old"}
            p.write_text(json.dumps(old), encoding="utf-8")
            with patch.object(svc, "TRAY_PID_FILE", p), patch.object(svc.process, "matches", return_value=True), \
                    patch.object(svc, "close_tray_window", return_value=False), \
                    patch.object(svc.process, "force_stop", return_value=False):
                self.assertEqual(svc.stop_tray(), 1)
                self.assertTrue(p.exists())
                p.write_text('{"pid":2}', encoding="utf-8")
                svc._clear_record(p, old)
                self.assertTrue(p.exists())

    def test_installer_does_not_kill_by_name(self):
        text = (ROOT / "tools/installer.iss").read_text(encoding="utf-8-sig").lower()
        self.assertNotIn("taskkill", text)
        self.assertIn("if not stopappin(olddir)", text)
        self.assertIn("result := stopappin(expandconstant('{app}'))", text)
        self.assertIn("result := resultcode = 0", text)
