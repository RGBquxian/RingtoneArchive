"""冒烟脚本的隔离边界。单测不启动 EXE、不联网、不访问注册表。"""
import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import smoke_exe as smoke


class LocalSmokeTests(unittest.TestCase):
    def test_local_environment_is_offline_and_scoped(self):
        with patch.dict(os.environ, {"RINGTONE_UPDATE": "1", "RINGTONE_FFMPEG_OFFLINE": "0",
                                     "_PYI_PARENT_PROCESS_LEVEL": "1", "RINGTONE_BROWSER": "chrome"}):
            env = smoke.build_env("isolated", local_only=True)
            self.assertEqual([env[key] for key in ("TMP", "TEMP", "LOCALAPPDATA")], ["isolated"] * 3)
            self.assertEqual(env["RINGTONE_UPDATE"], "0")
            self.assertEqual(env["RINGTONE_FFMPEG_OFFLINE"], "1")
            self.assertNotIn("_PYI_PARENT_PROCESS_LEVEL", env)
            self.assertNotIn("RINGTONE_BROWSER", env)
            self.assertEqual(os.environ["RINGTONE_UPDATE"], "1")
            self.assertEqual(smoke.build_env("normal")["RINGTONE_UPDATE"], "1")

    def test_local_run_skips_lan_and_registry_even_on_failure(self):
        # 模拟被测程序启动失败，仍须执行最后的 stop，不能进入完整模式的注册表恢复分支。
        with tempfile.TemporaryDirectory() as tmp, patch.object(smoke.paths, "DATA_DIR", tmp), \
                patch.object(smoke, "run_exe", return_value=(1, "", "")) as run, \
                patch.object(smoke, "http_get", return_value=(0, b"")), \
                patch.object(smoke, "port_open", return_value=False), \
                patch.object(smoke, "wait_until", return_value=False), \
                patch.object(smoke, "reg_get_run_value") as read, \
                patch.object(smoke, "reg_set_run_value") as write, \
                patch.object(smoke.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as stop, \
                patch.object(smoke, "RESULTS", []), redirect_stdout(io.StringIO()):
            self.assertEqual(smoke.main(["--local-only"]), 1)
            actions = [call.args[1] for call in run.call_args_list]
            self.assertFalse(any(args[:1] == ["lan"] for args in actions))
            self.assertEqual([a for a in actions if a[:1] == ["autostart"]], [["autostart", "status"]])
            read.assert_not_called()
            write.assert_not_called()
            self.assertEqual(stop.call_args.args[0][-1], "stop")
            self.assertEqual(list(Path(tmp).iterdir()), [])
