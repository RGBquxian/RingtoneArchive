"""候选清单只使用临时成品，验证访问时间、并发变更和摘要不匹配。"""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fixtures.service import ROOT
from tools import release_manifest as manifest


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.payload = b"local candidate"
        self.archive = self.folder / f"RingtoneArchive-v{manifest.portable.app_version()}-win64.zip"
        self.installer = self.folder / "RingtoneArchiveSetup.exe"
        for path in (self.archive, self.installer):
            self.save_artifact(path, self.payload)

    def save_artifact(self, path, content):
        path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        path.with_name(path.name + ".sha256").write_bytes(f"{digest}  {path.name}\r\n".encode("utf-8"))

    def test_generator_emits_exact_release_text_and_refuses_empty_artifacts(self):
        data = manifest.collect(self.folder)
        manifest.write(self.folder, data)
        for name in ("release-manifest.json", "release-notes.md"):
            content = (self.folder / name).read_bytes()
            self.assertNotIn(b"\r", content)
            self.assertTrue(content.endswith(b"\n"))
        self.save_artifact(self.installer, b"")
        with self.assertRaisesRegex(ValueError, "为空"):
            manifest.collect(self.folder)

    def test_read_may_refresh_access_time(self):
        # Windows 和 relatime 文件系统在读取旧文件时可自动刷新 atime。
        before = self.archive.stat()
        os.utime(self.archive, ns=(before.st_atime_ns - 86400 * 10**9, before.st_mtime_ns))
        entry = manifest.describe(self.archive)
        self.assertEqual(entry["sha256"], hashlib.sha256(self.payload).hexdigest())
        self.assertEqual(entry["bytes"], len(self.payload))

    def test_change_after_hash_but_before_return_is_rejected(self):
        original_open = Path.open
        for change in ("mtime", "replace"):
            with self.subTest(change=change):
                self.save_artifact(self.archive, self.payload)
                old = self.archive.stat()
                replacement = self.folder / "replacement"
                replacement.write_bytes(self.payload)
                os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))

                @contextmanager
                def changing_open(path, *args, **kwargs):
                    with original_open(path, *args, **kwargs) as f:
                        yield f
                    if path == self.archive:
                        if change == "mtime":
                            os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns + 2 * 10**9))
                        else:
                            os.replace(replacement, path)

                with patch.object(Path, "open", changing_open), self.assertRaises(ValueError):
                    manifest.describe(self.archive)

    def test_checksum_rejects_same_length_rewrite_and_wrong_filename(self):
        old = self.archive.stat()
        self.archive.write_bytes(self.payload.upper())
        os.utime(self.archive, ns=(old.st_atime_ns, old.st_mtime_ns))
        with self.assertRaises(ValueError):
            manifest.describe(self.archive)
        self.save_artifact(self.archive, self.payload)
        self.installer.with_suffix(".exe.sha256").write_bytes(self.archive.with_suffix(".zip.sha256").read_bytes())
        with self.assertRaises(ValueError):
            manifest.describe(self.installer)

    def test_check_never_rewrites_or_accepts_stale_manifest_or_notes(self):
        args = ["--dist", str(self.folder)]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(manifest.main(args), 0)
            self.assertEqual(manifest.main(args + ["--check"]), 0)
            for name in ("release-manifest.json", "release-notes.md"):
                with self.subTest(name=name):
                    path = self.folder / name
                    original = path.read_bytes()
                    path.write_bytes(b"{}")
                    self.assertEqual(manifest.main(args + ["--check"]), 1)
                    self.assertEqual(path.read_bytes(), b"{}")
                    path.write_bytes(original)
            self.save_artifact(self.installer, b"different")
            self.assertEqual(manifest.main(args + ["--check"]), 1)
