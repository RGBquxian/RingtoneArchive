"""所有部署与回滚断言都只用临时合成库。"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fixtures.mini_catalog import write_sample_zip
from fixtures.service import ROOT
from tools import import_package as intake


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class ImportTransactionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.library = self.home / "测试素材"
        self.dest = self.library / "Z" / "Test.zip"
        self.incoming = self.home / "Test.zip"
        write_sample_zip(self.dest, "old.wav")
        write_sample_zip(self.incoming, "new.wav")
        self.index = self.home / "索引"
        (self.index / "files").mkdir(parents=True)
        (self.index / "files/p9999.js").write_bytes(b"stale")
        (self.index / "index.json").write_text(json.dumps({
            "meta": {"next_package_id": 80}, "packages": [{"path": "Z/Test.zip", "id": "p0041"}]
        }), encoding="utf-8")
        self.data = self.home / "private"
        self.enterContext(patch.object(intake.paths, "DATA_DIR", str(self.data)))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))
        self.args = ["--zip", str(self.incoming), "--brand", "Z", "--replace",
                     "--source-root", str(self.library), "--index-dir", str(self.index)]

    def reports(self):
        return [json.loads(f.read_text(encoding="utf-8"))
                for f in self.data.glob("import_reports/*/report.json")]

    def test_replacement_checked_beyond_first_twenty_and_ids_preserved(self):
        for i in range(20):
            write_sample_zip(self.library / "A" / ("%02d.zip" % i))
        old = self.dest.read_bytes()
        write_sample_zip(self.index / "import_reports/old.zip")
        src = self.incoming.read_bytes()
        self.assertEqual(intake.main(self.args), 0, self.errors.getvalue())
        report, = self.reports()
        self.assertEqual(report["status"], "success")
        backup = Path(report["backup_file"])
        self.assertTrue(backup.is_relative_to(self.data))
        self.assertEqual(backup.read_bytes(), old)
        self.assertTrue((backup.parent.parent / "legacy_import_reports/old.zip").is_file())
        self.assertFalse((self.index / "import_reports").exists())
        self.assertEqual(src, self.dest.read_bytes())
        self.assertEqual(src, self.incoming.read_bytes())
        self.assertFalse((self.index / "files/p9999.js").exists())
        info = json.loads((self.index / "index.json").read_text(encoding="utf-8"))
        ids = {p["path"]: p["id"] for p in info["packages"]}
        self.assertEqual(ids.pop("Z/Test.zip"), "p0041")
        self.assertEqual(sorted(ids.values()), ["p%04d" % n for n in range(80, 100)])
        self.assertEqual(Path(info["meta"]["source_root"]), self.library)
        self.assertIn("new.wav", (self.index / "files/p0041.js").read_text(encoding="utf-8"))
        for name in ("index.json", "catalog_data.js", "split_supplement.json"):
            self.assertNotIn(".ringtone-stage-", (self.index / name).read_text(encoding="utf-8"))
        log = Path(report["log"]).read_text(encoding="utf-8")
        self.assertIn('"zips_checked": 21', log)
        self.assertFalse(list(self.home.rglob(".ringtone-stage-*")))

    def test_reference_failure_retains_review_candidate_without_committing(self):
        charts = {"entries": [{"id": "demo", "versions": [
            {"p": "p0041", "d": "", "n": "old.wav", "e": "wav", "s": 42}]}]}
        (self.index / "charts.json").write_text(json.dumps(charts), encoding="utf-8")
        before = snapshot(self.index), snapshot(self.library)
        self.assertEqual(intake.main(self.args), 1)
        self.assertEqual(before, (snapshot(self.index), snapshot(self.library)))
        report, = self.reports()
        self.assertEqual(report["status"], "failed")
        review = Path(report["review_index"])
        self.assertTrue(review.is_relative_to(self.data))
        self.assertIn("new.wav", (review / "files.jsonl").read_text(encoding="utf-8"))
        self.assertIn("old.wav", (review / "charts.json").read_text(encoding="utf-8"))
        self.assertIn("charts.json", Path(report["log"]).read_text(encoding="utf-8"))
        self.assertFalse(list(self.home.rglob(".ringtone-stage-*")))

    def test_failures_restore_both_resources(self):
        original = snapshot(self.index), snapshot(self.library), self.incoming.read_bytes()
        original_replace = os.replace
        write_report = intake._report
        for fault in ("build_index.py", "build_catalog.py", "validate_catalog.py",
                      "zip_commit", "index_commit", "success_report"):
            happened = []
            with self.subTest(fault=fault):
                def fail():
                    happened.append(fault)
                    raise OSError("injected " + fault)

                def run(cmd, cwd, log):
                    folder = Path(cmd[cmd.index("--index-dir") + 1])
                    self.assertNotEqual(folder, self.index)
                    self.assertEqual(Path(cmd[cmd.index("--source-root") + 1]), self.library)
                    self.assertEqual(snapshot(self.index), original[0])
                    self.assertEqual(self.dest.read_bytes(), original[1][str(self.dest.relative_to(self.library))])
                    (folder / "candidate.txt").write_bytes(b"new candidate")
                    if Path(cmd[1]).name == fault:
                        fail()

                def move(a, b):
                    if ((fault == "zip_commit" and Path(a).name == "incoming.part")
                            or (fault == "index_commit" and Path(a).name == "candidate")):
                        fail()
                    return original_replace(a, b)

                def report(path, data):
                    if fault == "success_report" and data["status"] == "success":
                        self.assertTrue((self.index / "candidate.txt").is_file())
                        self.assertEqual(self.dest.read_bytes(), self.incoming.read_bytes())
                        fail()
                    write_report(path, data)

                with patch.object(intake, "run", run), patch.object(os, "replace", move), \
                        patch.object(intake, "_report", report):
                    self.assertEqual(intake.main(self.args), 1)
                self.assertEqual(happened, [fault], self.errors.getvalue()[-650:])
                self.assertEqual(original, (snapshot(self.index), snapshot(self.library), self.incoming.read_bytes()))
                self.assertFalse(list(self.home.rglob(".ringtone-stage-*")))
        self.assertEqual(len(self.reports()), 6)
        self.assertTrue(all(r["status"] == "failed" for r in self.reports()))

    def test_automatic_undo_failure_keeps_both_locks_for_explicit_recovery(self):
        original = self.dest.read_bytes(), snapshot(self.index)
        save = intake._report

        def reject_success(path, report):
            if report["status"] == "success":
                raise OSError("injected report failure")
            save(path, report)

        with patch.object(intake, "_report", reject_success), \
                patch.object(intake.recovery, "move_without_overwrite", side_effect=PermissionError("busy")):
            self.assertEqual(intake.main(self.args), 1)
        record, = self.reports()
        self.assertEqual(record["status"], "recovery_required")
        locks = intake.recovery.resources(self.library, self.index)
        self.assertTrue(all(p.exists() for p in locks))
        command = ["--recover-import", record["transaction"], "--index-dir", str(self.index),
                   "--source-root", str(self.library)]
        self.assertEqual(intake.main(command), 0, self.errors.getvalue())
        self.assertEqual((self.dest.read_bytes(), snapshot(self.index)), original)
        self.assertFalse(any(p.exists() for p in locks))

    def test_new_import_failure_and_exclusive_lock(self):
        self.args += ["--name", "another"]
        old = snapshot(self.index), snapshot(self.library)
        lock = self.library / ".ringtone-import.lock"
        lock.write_bytes(b"busy")
        self.assertEqual(intake.main(self.args), 1)
        self.assertEqual(lock.read_bytes(), b"busy")
        lock.unlink()
        save = intake._report

        def reject(path, report):
            if report["status"] == "success":
                raise OSError("no space")
            save(path, report)

        with patch.object(intake, "_report", reject):
            self.assertEqual(intake.main(self.args), 1)
        self.assertTrue(any(r.get("error") == "no space" for r in self.reports()))
        self.assertEqual(old, (snapshot(self.index), snapshot(self.library)))

    def test_corrupt_zip_and_missing_replace_are_safe(self):
        before = snapshot(self.index), snapshot(self.library)
        self.assertEqual(intake.main([x for x in self.args if x != "--replace"]), 1)
        self.incoming.write_bytes(b"broken")
        self.assertEqual(intake.main(self.args), 1)
        self.assertEqual(before, (snapshot(self.index), snapshot(self.library)))
        self.assertFalse(list(self.home.rglob(".ringtone-stage-*")))

    def test_transient_rename_busy_and_timeout(self):
        denied = PermissionError("busy")
        denied.winerror = 5
        with patch.object(intake.time, "sleep") as pause, \
                patch.object(os, "replace", side_effect=[denied, None]) as move:
            intake._move("candidate", "index")
            self.assertEqual(move.call_count, 2)
            pause.assert_called_once()
        with patch.object(intake.time, "sleep"), patch.object(os, "replace", side_effect=denied) as move:
            with self.assertRaises(PermissionError):
                intake._move("candidate", "index")
            self.assertEqual(move.call_count, 6)
