"""只在项目内的临时合成库强停进程，核对恢复前后两组资源。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fixtures.mini_catalog import write_sample_zip
from fixtures.service import ROOT, isolated_env
from tools import import_package as intake
from tools import import_recovery as recovery


class InterruptedImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.library = self.home / "合成素材"
        self.index = self.home / "独立索引"
        self.site = self.home / "实验站"
        self.site.mkdir()
        self.reports = self.site / ".workbuddy" / "import_reports"
        self.target = self.library / "Demo" / "Test.zip"
        self.source = self.home / "Test.zip"
        self.opts = ["--source-root", str(self.library), "--index-dir", str(self.index)]

    def command(self, *args, code=0):
        run = subprocess.run([sys.executable, "-B", *args], cwd=self.site, env=isolated_env(),
                             capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout if code == 0 else run.stderr

    def test_kill_between_zip_and_index_then_restart_twice(self):
        shutil.copytree(ROOT / "tools", self.site / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "inno", "webview2"))
        shutil.copytree(ROOT / "templates", self.site / "templates")
        write_sample_zip(self.target, "old.wav")
        write_sample_zip(self.source, "new.wav")
        old = self.target.read_bytes()
        self.command("tools/build_index.py", *self.opts)
        self.command("tools/build_catalog.py", *self.opts)
        digest = recovery.fingerprint(self.index)
        # 只有本测试子进程在 ZIP 已切换、阶段日志尚未写入时停下。
        program = """
from tools import import_package as intake
import sys, time
from pathlib import Path
move = intake._move
def pause(a, b):
    move(a, b)
    if Path(a).name == "incoming.part":
        Path("paused").write_text("ready")
        time.sleep(60)
intake._move = pause
sys.exit(intake.main())
"""
        args = ["-c", program, "--zip", str(self.source), "--brand", "Demo", "--replace", *self.opts]
        with subprocess.Popen([sys.executable, "-B", *args], cwd=self.site, env=isolated_env(),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8") as proc:
            try:
                deadline = time.monotonic() + 25
                while not (self.site / "paused").exists() and time.monotonic() < deadline:
                    if proc.poll() is not None:
                        self.fail(proc.stdout.read())
                    time.sleep(0.05)
                self.assertTrue((self.site / "paused").exists())
                private, = self.reports.iterdir()
                check = ["tools/import_package.py", "--inspect-import", private.name]
                restore = ["tools/import_package.py", "--recover-import", private.name, *self.opts]
                view = json.loads(self.command(*check))
                self.assertEqual(view["owner_pid"], proc.pid)
                self.assertEqual(view["status"], "committing")
                self.assertEqual(view["observed"]["zip"]["live"], view["after"]["zip"])
                self.assertEqual(view["observed"]["index"]["live"], digest)
                self.assertIn("仍在运行", self.command(*restore, code=1))
                self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=10)
        before = recovery.fingerprint(self.home)
        self.assertEqual(json.loads(self.command(*check))["status"], "committing")
        self.assertEqual(recovery.fingerprint(self.home), before, "检查不应写入现场")
        self.assertTrue(json.loads(self.command(*restore))["changed"])
        self.assertEqual(self.target.read_bytes(), old)
        self.assertEqual(recovery.fingerprint(self.index), digest)
        self.assertEqual(json.loads(self.command("tools/validate_catalog.py", *self.opts))["zips_checked"], 1)
        after = recovery.fingerprint(self.home)
        self.assertFalse(json.loads(self.command(*restore))["changed"])
        self.assertEqual(recovery.fingerprint(self.home), after)
        for lock in recovery.resources(self.library, self.index):
            self.assertFalse(lock.exists())

    def prepare(self, *, first=False):
        self.private = self.reports / "import_20261228_090000_1234abcd"
        self.private.mkdir(parents=True)
        self.target.parent.mkdir(parents=True)
        if not first:
            write_sample_zip(self.target, "old.wav")
            self.index.mkdir()
            (self.index / "old.txt").write_bytes(b"old index")
        za, ia = recovery.areas(self.target, self.index, self.private.name)
        za.mkdir()
        ia.mkdir()
        self.new_zip, self.new_index = za / "incoming.part", ia / "candidate"
        self.old_zip, self.old_index = za / "previous", ia / "previous"
        write_sample_zip(self.new_zip, "new.wav")
        self.new_index.mkdir()
        (self.new_index / "new.txt").write_bytes(b"new index")
        self.record = dict(transaction=self.private.name, status="committing", recovery_version=1,
                           source_root=str(self.library), index_dir=str(self.index), target=str(self.target),
                           owner_pid=os.getpid(), brand="Demo", name="Test",
                           before=self.pair(self.target, self.index), after=self.pair(self.new_zip, self.new_index))
        with recovery.active(self.private, create=True):
            self.save()
        self.locks = recovery.resources(self.library, self.index)
        for lock in self.locks:
            lock.write_text(json.dumps(recovery.identity(self.record)), encoding="utf-8")

    @staticmethod
    def pair(archive, directory):
        return {"zip": recovery.fingerprint(archive), "index": recovery.fingerprint(directory)}

    def save(self):
        intake._report(self.private / "report.json", self.record)

    def restore(self):
        return recovery.recover(self.private, self.library, self.index, intake._report, intake._now)

    def install_both(self):
        self.target.rename(self.old_zip)
        self.new_zip.rename(self.target)
        self.index.rename(self.old_index)
        self.new_index.rename(self.index)

    def test_recovery_can_itself_be_interrupted_after_a_rename(self):
        self.prepare()
        self.install_both()
        move = recovery.move_without_overwrite

        def interrupt(*args):
            move(*args)
            raise InterruptedError("power loss")

        with patch.object(recovery, "move_without_overwrite", interrupt), self.assertRaises(InterruptedError):
            self.restore()
        self.assertTrue(all(lock.exists() for lock in self.locks))
        self.assertEqual(self.restore()["status"], "recovered")
        self.assertEqual(self.pair(self.target, self.index), self.record["before"])
        self.assertEqual(self.pair(self.new_zip, self.new_index), self.record["after"])

    def test_persisted_success_keeps_new_pair_and_finishes_unlock(self):
        self.prepare()
        self.install_both()
        self.record["status"] = "success"
        self.save()
        self.locks[0].unlink()
        self.assertTrue(self.restore()["changed"])
        self.assertEqual(self.pair(self.target, self.index), self.record["after"])
        self.assertFalse(self.restore()["changed"])

    def test_unknown_lock_changed_original_and_argument_mismatch_are_read_only(self):
        self.prepare()
        self.install_both()
        self.locks[0].write_bytes(b"external")
        for kind in ("lock", "root", "content"):
            if kind == "root":
                self.locks[0].write_bytes(self.locks[1].read_bytes())
            if kind == "content":
                self.old_zip.write_bytes(b"unknown bytes")
            before = recovery.fingerprint(self.home)
            with self.subTest(conflict=kind), self.assertRaises(ValueError):
                if kind == "root":
                    recovery.recover(self.private, self.site, self.index, intake._report, intake._now)
                else:
                    self.restore()
            self.assertEqual(recovery.fingerprint(self.home), before)

    def test_first_import_can_return_to_absent_originals(self):
        self.prepare(first=True)
        self.new_zip.rename(self.target)
        self.assertTrue(self.restore()["changed"])
        self.assertFalse(self.target.exists())
        self.assertFalse(self.index.exists())
        self.assertEqual(self.pair(self.new_zip, self.new_index), self.record["after"])

    def test_originals_unmoved_during_staging(self):
        self.prepare()
        self.record.update(status="staging")
        self.record.pop("after")
        self.save()
        self.assertEqual(self.restore()["status"], "recovered")
        self.assertEqual(self.pair(self.target, self.index), self.record["before"])
        self.assertTrue(self.new_index.is_dir())
        self.assertTrue(self.new_zip.is_file())

    def test_stale_lock_age_is_never_a_recovery_condition(self):
        self.prepare()
        self.target.rename(self.old_zip)
        for lock in self.locks:
            os.utime(lock, (1000000000, 1000000000))
        self.assertTrue(self.restore()["changed"])
        self.assertEqual(self.pair(self.target, self.index), self.record["before"])

    def test_incomplete_lock_pair_cannot_be_taken_over(self):
        self.prepare()
        self.target.rename(self.old_zip)
        self.locks[1].unlink()
        with self.assertRaisesRegex(ValueError, "锁不完整"):
            self.restore()
        self.assertTrue(self.old_zip.exists())
        self.assertTrue(self.locks[0].exists())
        with self.assertRaises(ValueError):
            recovery.private_dir(self.reports, "../" + self.private.name)
