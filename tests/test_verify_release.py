"""发布成品回验脚本：清单、ZIP 摘要、onedir 一致与篡改拒绝。"""
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path
from unittest import TestCase

from tools import release_manifest, verify_release


def sha(data):
    return hashlib.sha256(data).hexdigest()


class VerifyReleaseTests(TestCase):
    def make_dist(self, tamper=None):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        version = "9.9.9"
        top = "RingtoneArchive-v%s-win64" % version
        onedir = root / "RingtoneArchive"
        (onedir / "_internal").mkdir(parents=True)
        (onedir / "RingtoneArchive.exe").write_bytes(b"exe")
        (onedir / "_internal" / "data.bin").write_bytes(b"data")
        zip_path = root / ("RingtoneArchive-v%s-win64.zip" % version)
        with zipfile.ZipFile(zip_path, "w") as archive:
            archive.writestr(top + "/RingtoneArchive.exe", b"exe")
            archive.writestr(top + "/_internal/data.bin", b"data")
            lines = [
                "%s  RingtoneArchive.exe" % sha(b"exe"),
                "%s  _internal/data.bin" % sha(b"data"),
            ]
            if tamper == "zip_missing_sum":
                lines = lines[:1]
            archive.writestr(top + "/SHA256SUMS.txt", "\n".join(lines) + "\n")
            if tamper == "zip_extra_member":
                archive.writestr(top + "/extra.txt", b"extra")
        setup = root / "RingtoneArchiveSetup.exe"
        setup.write_bytes(b"setup")
        files = [
            {"name": setup.name, "bytes": 5, "sha256": sha(b"setup")},
            {"name": zip_path.name, "bytes": zip_path.stat().st_size, "sha256": sha(zip_path.read_bytes())},
        ]
        manifest = {"version": version, "files": files}
        (root / "release-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (root / "release-notes.md").write_text(release_manifest.render(manifest), encoding="utf-8")
        for item in files:
            (root / (item["name"] + ".sha256")).write_text(
                "%s  %s" % (item["sha256"], item["name"]), encoding="utf-8")
        if tamper == "sha_file_wrong":
            (root / "RingtoneArchiveSetup.exe.sha256").write_text("0" * 64 + "  RingtoneArchiveSetup.exe", encoding="utf-8")
        if tamper == "setup_size":
            setup.write_bytes(b"setup!")
        if tamper == "onedir_mismatch":
            (onedir / "_internal" / "data.bin").write_bytes(b"DATA")
        if tamper == "notes_wrong":
            (root / "release-notes.md").write_text("wrong", encoding="utf-8")
        return temp, root

    def test_valid_release_passes(self):
        temp, root = self.make_dist()
        with temp:
            out = verify_release.verify_dist(root)
        self.assertTrue(out["ok"])
        self.assertEqual(out["version"], "9.9.9")
        self.assertEqual(out["onedir_checked"], 2)
        self.assertEqual(out["sha256sums"], 2)

    def test_tampering_is_rejected(self):
        cases = ["sha_file_wrong", "setup_size", "onedir_mismatch",
                 "zip_missing_sum", "zip_extra_member", "notes_wrong"]
        for name in cases:
            temp, root = self.make_dist(name)
            with temp, self.subTest(case=name):
                with self.assertRaises(ValueError):
                    verify_release.verify_dist(root)

    def test_skip_notes_allows_missing_release_notes(self):
        temp, root = self.make_dist("notes_wrong")
        with temp:
            out = verify_release.verify_dist(root, check_notes=False)
        self.assertTrue(out["ok"])

    def test_cli_reports_failure(self):
        temp, root = self.make_dist("setup_size")
        with temp:
            self.assertEqual(verify_release.main(["--dist", str(root)]), 1)
