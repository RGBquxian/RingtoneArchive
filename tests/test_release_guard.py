"""只审计临时目录和内存中的测试清单，不调用打包器。"""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout

from fixtures.service import ROOT
from tools import build_exe, build_installer, build_release_zip, release_guard as guard


def archive(data):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, content in data.items():
            z.writestr(name, content)
    buf.seek(0)
    return buf


class ReleaseGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.source = self.home / "index"
        self.app = self.home / "app"
        (self.source / "files").mkdir(parents=True)
        for name in ("index.json", "catalog.html", "catalog_data.js", "files/p0001.js"):
            (self.source / name).write_bytes(b"{}")
        self.app.mkdir()
        (self.app / guard.EXE).write_bytes(b"placeholder")
        self.site = self.app / "_internal/index"
        build_exe.stage_site(self.source, self.site)
        (self.app / guard.RUNTIME_ZIP).write_bytes(archive({"abc.pyc": b"fixture"}).getvalue())

    def test_zip_in_input_stops_all_builders(self):
        self.assertEqual(build_exe.check_inputs(False, self.source), [])
        zip_path = self.source / "files" / "private.ZIP"
        zip_path.write_bytes(b"private")
        for issues in (build_exe.check_inputs(False, self.source),
                       build_installer.check_inputs(False, self.source),
                       build_release_zip.check_inputs(self.source)):
            self.assertTrue(any("private.ZIP" in error for error in issues))
        with self.assertRaisesRegex(guard.UnsafeRelease, "private.ZIP"):
            build_exe.stage_site(self.source, self.home / "unsafe")
        self.assertFalse((self.home / "unsafe").exists())

    def test_staged_site_and_application_are_reaudited(self):
        allowed = guard.app_files(self.app)
        self.assertIn(guard.RUNTIME_ZIP, allowed)
        manifest = build_installer.installer_files(self.app)
        self.assertIn(r"{#AppSrcDir}\_internal\index\files\p0001.js", manifest)
        self.assertNotIn("*", manifest)
        self.assertEqual(len(manifest.splitlines()), len(allowed))
        iss = (ROOT / "tools/installer.iss").read_text(encoding="utf-8-sig")
        self.assertIn("#include AppFileList", iss)
        self.assertNotIn("recursesubdirs", iss)
        for rel in ("index/data.zip", "index/track.WAV", "index/extra.js", "index/files.jsonl",
                    "index/library.json", "index/import_reports/info.txt", "profile/config.json",
                    "catalog_service.json", "track.flac", ".workbuddy/settings.json", "other.zip"):
            with self.subTest(rel=rel):
                p = self.app / "_internal" / rel
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_bytes(b"private")
                with self.assertRaises(guard.UnsafeRelease):
                    build_installer.installer_files(self.app)
                with patch.object(build_release_zip, "APP_DIR", str(self.app)), \
                        self.assertRaises(guard.UnsafeRelease):
                    build_release_zip._internal_files()
                p.unlink()
                if p.parent not in (self.site, self.app / "_internal"):
                    p.parent.rmdir()
        (self.app / guard.RUNTIME_ZIP).write_bytes(archive({"track.wav": b"private"}).getvalue())
        with self.assertRaises(guard.UnsafeRelease):
            guard.app_files(self.app)

    def test_final_zip_names_and_nested_runtime(self):
        names = guard.app_files(self.app)
        data = {"demo/" + n: (self.app / n).read_bytes() for n in names}
        guard.check_archive(archive(data), "demo", names, set())
        for path in ("demo/_internal/index/backup.zip", "demo/_internal/new.mp3",
                     "demo/../catalog.html", "other/file", "demo/_internal/new.pyd"):
            with self.subTest(path=path), self.assertRaises(guard.UnsafeRelease):
                guard.check_archive(archive({**data, path: b"private"}), "demo", names, set())
        data["demo/" + guard.RUNTIME_ZIP] = archive({"config.json": b"private"}).getvalue()
        with self.assertRaises(guard.UnsafeRelease):
            guard.check_archive(archive(data), "demo", names, set())

    def test_hidden_imports_and_freshness_share_runtime_list(self):
        release = build_release_zip
        expected = {"exe_entry.py"} | {m + ".py" for m in build_exe.HIDDEN_IMPORTS}
        self.assertEqual(set(release.BUNDLED_SOURCES), expected)
        self.assertTrue({"catalog_update.py", "catalog_ffmpeg.py", "catalog_access.py",
                         "catalog_audio.py", "catalog_process.py"} <= expected)
        self.assertTrue({"catalog_fp.py", "build_exe.py", "release_guard.py"}.isdisjoint(expected))
        for module in ("catalog_update.py", "catalog_ffmpeg.py"):
            def mtime(p):
                return 20 if Path(p).name == module else 10
            buffer = io.StringIO()
            with patch.object(release, "EXE", str(self.app / guard.EXE)), \
                    patch.object(release.os.path, "getmtime", side_effect=mtime), \
                    patch.object(release, "check_inputs", return_value=[]), redirect_stdout(buffer):
                self.assertEqual(release.main(["--check", "--index-dir", str(self.source)]), 0)
            self.assertIn(module, buffer.getvalue())
            self.assertIn("exe 比部分源码旧", buffer.getvalue())
