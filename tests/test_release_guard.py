"""只审计临时目录和内存中的测试清单，不调用打包器。"""
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout

from fixtures.service import ROOT
from tools import build_exe, build_installer, build_release_zip, pwa_assets, release_guard as guard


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
        self.app = self.home / "dist" / "RingtoneArchive"
        (self.source / "files").mkdir(parents=True)
        for name in ("index.json", "catalog.html", "catalog_data.js", "files/p0001.js"):
            (self.source / name).write_bytes(b"{}")
        self.app.mkdir(parents=True)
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

    def test_upgrade_cleanup_is_exact_and_excludes_current_payload(self):
        legacy = json.loads(Path(build_installer.LEGACY).read_text(encoding="utf-8"))["files"]
        keep = "_internal/python313.dll"
        self.assertIn(keep, legacy)
        self.assertIn("_internal/index/year_research.json", legacy)
        plan = build_installer.legacy_script([keep])
        self.assertEqual(len(plan.splitlines()), len(legacy) - 1)
        self.assertNotIn(keep.replace("/", "\\"), plan)
        self.assertIn(legacy["_internal/index/year_research.json"], plan)
        self.assertNotIn("*", plan)
        template = (ROOT / "tools/installer.iss").read_text(encoding="utf-8-sig")
        self.assertIn("GetSHA256OfFile", template)
        self.assertIn("CurStep = ssPostInstall", template)

    def test_legacy_manifest_rejects_non_program_paths_and_broken_digests(self):
        manifest = self.home / "legacy-test.json"
        with patch.object(build_installer, "LEGACY", str(manifest)):
            for name, digest in (("unins000.exe", "a"*64), ("_internal/../outside", "a"*64),
                                 ("_internal/other\\etc", "a"*64), ("_internal/z*.dll", "a"*64),
                                 ("_internal/abc.dll", "broken"), ("_internal/dir'/file", "a"*64),
                                 ("_internal/x.json", "0"*64), ("_internal/index/library.json", "1"*64)):
                manifest.write_text(json.dumps({"files": {name: digest}}), encoding="utf-8")
                with self.subTest(name=name), self.assertRaises(guard.UnsafeRelease):
                    build_installer.legacy_script([])

    def test_mixed_site_is_rejected_by_both_builders(self):
        self.assertEqual(guard.app_files(self.app, self.source), guard.app_files(self.app))
        (self.site / "files/p9999.js").write_bytes(b"{}")
        (self.source / "files/p0002.js").write_bytes(b"{}")
        for module in (build_installer, build_release_zip):
            with self.subTest(builder=module.__name__), patch.object(module, "APP_DIR", str(self.app)):
                issues = (module.check_inputs(False, self.source) if module is build_installer
                          else module.check_inputs(self.source))
                self.assertTrue(any("p0002.js" in err and "p9999.js" in err for err in issues), issues)

    def test_same_size_and_timestamp_do_not_hide_stale_site(self):
        for name in ("catalog.html", "catalog_data.js", "files/p0001.js"):
            with self.subTest(name=name):
                current = self.source / name
                stale = self.site / name
                stale.write_bytes(b"[]")
                os.utime(stale, ns=(current.stat().st_atime_ns, current.stat().st_mtime_ns))
                with self.assertRaisesRegex(guard.UnsafeRelease, name):
                    guard.app_files(self.app, self.source)
                stale.write_bytes(current.read_bytes())

    def test_only_runtime_source_root_may_differ(self):
        data = {"meta": {"source_root": "old"}, "packages": [{"id": "p0001"}]}
        (self.source / "index.json").write_text(json.dumps(data), encoding="utf-8")
        build_exe.stage_site(self.source, self.site, str(self.home / "换盘"))
        guard.app_files(self.app, self.source)
        data["packages"][0]["id"] = "p0002"
        (self.site / "embed_index.json").write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(guard.UnsafeRelease, "embed_index.json"):
            guard.app_files(self.app, self.source)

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

    def test_manifest_covers_each_member_exactly_once(self):
        extra = "截图/01 示例.png"
        data = {guard.EXE: b"program", extra: b"preview"}
        lines = [hashlib.sha256(b).hexdigest() + "  " + name for name, b in data.items()]

        def verify(rows):
            entries = {"demo/" + name: b for name, b in data.items()}
            entries["demo/" + guard.SUMS_NAME] = "\r\n".join(rows) + "\r\n"
            guard.check_archive(archive(entries), "demo", {guard.EXE}, {guard.SUMS_NAME, extra})

        verify(lines)
        for case in (lines[:1], [lines[1], lines[1]], [lines[0], "bad"],
                     [lines[0], lines[1].replace(extra, "other")],
                     ["0" * 64 + "  " + guard.EXE, lines[1]]):
            with self.subTest(rows=case), self.assertRaisesRegex(guard.UnsafeRelease, "SHA256SUMS"):
                verify(case)

    def test_change_during_zip_build_preserves_previous_output(self):
        self.prepare_release()
        release = build_release_zip
        out = self.home / "release.zip"
        shots = self.home / "shots"
        shots.mkdir()
        for name, _ in release.SHOTS:
            (shots / name).write_bytes(b"shot")
        original_hash = release.sha256_file
        exe = self.app / guard.EXE

        def hash_then_change(path):
            value = original_hash(path)
            if Path(path) == exe:
                exe.write_bytes(b"changed after checksum")
            return value

        with patch.multiple(release, EXE=str(exe), APP_DIR=str(self.app), SHOTS_DIR=str(shots)), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(release.build(str(out), quiet=True, directory=self.source), 0)
            sidecar = Path(str(out) + ".sha256")
            previous = out.read_bytes(), sidecar.read_bytes()
            with patch.object(release, "sha256_file", side_effect=hash_then_change), \
                    self.assertRaisesRegex(guard.UnsafeRelease, guard.EXE):
                release.build(str(out), quiet=True, directory=self.source)
            self.assertEqual(previous, (out.read_bytes(), sidecar.read_bytes()))
            self.assertFalse(Path(str(out) + ".tmp").exists())

    def test_hidden_imports_and_freshness_share_runtime_list(self):
        release = build_release_zip
        expected = {"exe_entry.py"} | {m + ".py" for m in build_exe.HIDDEN_IMPORTS}
        self.assertEqual(set(release.BUNDLED_SOURCES), expected)
        self.assertTrue({"catalog_update.py", "catalog_ffmpeg.py", "catalog_access.py",
                         "catalog_audio.py", "catalog_process.py"} <= expected)
        self.assertTrue({"catalog_fp.py", "build_exe.py", "release_guard.py"}.isdisjoint(expected))

    def prepare_release(self):
        # 构建、替换、改时戳都只针对独立的小站点和模拟 EXE。
        self.private = r"C:\Users\SampleOnly_71\My Library"
        self.index = {"meta": {"source_root": self.private}, "packages": [{"id": "p0001"}]}
        (self.source / "index.json").write_text(json.dumps(self.index), encoding="utf8")
        templates = ROOT / "templates"
        data = {"generated_at": "fixture", "meta": self.index["meta"].copy()}
        pwa_assets.publish(self.source, templates, data, {"p0001": pwa_assets.integrity(b"{}")},
                           pwa_assets.plan(self.source, templates))
        self.proof = build_exe.release_build
        self.before = self.proof.capture(self.source)
        with patch.dict(os.environ, {"RINGTONE_SOURCE_ROOT": self.private}):
            build_exe.stage_site(self.source, self.site, public=True)
        self.proof.certify(self.app, self.source, self.before)
        self.shots = self.home / "fixture-shots"
        self.shots.mkdir()
        for src, _ in build_release_zip.SHOTS:
            (self.shots / src).write_bytes(b"shot")

    def both_checks(self, expected, detail=None):
        for module in (build_release_zip, build_installer):
            out = io.StringIO()
            with self.subTest(builder=module.__name__), \
                    patch.multiple(module, APP_DIR=str(self.app), EXE=str(self.app / guard.EXE),
                                   INTERNAL=str(self.app / "_internal")), \
                    patch.object(build_installer, "find_iscc", return_value="fake-iscc"), \
                    patch.object(build_release_zip, "SHOTS_DIR", str(self.shots)), redirect_stdout(out):
                rc = module.main(["--check", "--index-dir", str(self.source)])
                self.assertEqual(rc, expected, out.getvalue())
                if detail:
                    self.assertIn(detail, out.getvalue())

    def test_public_build_hides_both_copies_and_recomputes_service_worker(self):
        self.prepare_release()
        self.both_checks(0)
        for name in ("embed_index.json", "catalog_data.js"):
            self.assertNotIn(b"SampleOnly_71", (self.site / name).read_bytes())
        for name in ("index.json", "catalog_data.js"):
            self.assertIn(b"SampleOnly_71", (self.source / name).read_bytes())
        worker = (self.site / "service-worker.js").read_text(encoding="utf8")
        hashes = json.loads(worker.split("const DIGESTS = ", 1)[1].split(";", 1)[0])
        self.assertTrue({"catalog_data.js", "catalog.html", "files/p0001.js"} <= set(hashes))
        for name, value in hashes.items():
            self.assertEqual(pwa_assets.integrity((self.site / name).read_bytes()), value)
        original = (self.site / "embed_index.json").read_bytes()
        (self.site / "embed_index.json").write_text(json.dumps(self.index), encoding="utf8")
        self.both_checks(1, "embed_index.json")
        (self.site / "embed_index.json").write_bytes(original)
        receipt = self.proof.receipt(self.app)
        self.assertNotIn(b"SampleOnly_71", receipt.read_bytes())
        receipt.unlink()
        self.both_checks(1, "构建记录")

    def test_both_builders_block_same_time_changes_and_allow_new_timestamp_only(self):
        self.prepare_release()
        runtime = self.home / "tools"
        runtime.mkdir()
        for source in (ROOT / "tools").glob("*.py"):
            shutil.copy2(source, runtime / source.name)
        shutil.copytree(ROOT / "tools/webview2", runtime / "webview2")
        shutil.copytree(ROOT / "templates", self.home / "templates")
        with patch.object(self.proof, "PROJECT", self.home):
            for name in ("catalog_update.py", "catalog_ffmpeg.py"):
                f = runtime / name
                original = f.read_bytes()
                os.utime(f, (f.stat().st_atime, (self.app / guard.EXE).stat().st_mtime + 15))
                self.both_checks(0)
                prior = f.stat()
                f.write_bytes(b"#" + original[1:] if original[0] != 35 else b" " + original[1:])
                os.utime(f, ns=(prior.st_atime_ns, prior.st_mtime_ns))
                self.both_checks(1, name)
                f.write_bytes(original)
            (self.app / guard.EXE).write_bytes(b"PLACEHOLDER")
            self.both_checks(1, guard.EXE)
            (self.app / guard.EXE).write_bytes(b"placeholder")
            added = self.app / "_internal/unexpected.dll"
            added.write_bytes(b"not in verified output")
            self.both_checks(1, added.name)

    def test_changed_inputs_during_freeze_cannot_be_certified(self):
        self.prepare_release()
        before = self.proof.receipt(self.app).read_bytes()
        changed = self.source / "index.json"
        changed.write_bytes(changed.read_bytes() + b" ")
        with self.assertRaisesRegex(guard.UnsafeRelease, "index.json"):
            self.proof.certify(self.app, self.source, self.before)
        self.assertEqual(self.proof.receipt(self.app).read_bytes(), before)
        self.both_checks(1, "index.json")

    def test_edited_worker_not_replaced_or_accepted_for_release(self):
        self.prepare_release()
        custom = self.source / "service-worker.js"
        custom.write_bytes(b"// private worker")
        with self.assertRaisesRegex(guard.UnsafeRelease, "service-worker.js"):
            build_exe.stage_site(self.source, self.home / "other", public=True)
        self.assertEqual(custom.read_bytes(), b"// private worker")
        self.both_checks(1, "service-worker.js")

    def test_changes_while_compiling_never_replace_previous_installer(self):
        self.prepare_release()
        out = self.home / "prior.exe"
        previous = b"keep previous output"
        out.write_bytes(previous)
        exe = self.app / guard.EXE
        sidecar = self.home / "prior.exe.sha256"
        sidecar.write_bytes(b"keep previous receipt")

        def compile_changed(argv, cwd):
            from subprocess import CompletedProcess
            target = Path(next(v[2:] for v in argv if v.startswith("/O")))
            self.assertTrue(target.is_relative_to(self.home))
            (target / "RingtoneArchiveSetup.exe").write_bytes(b"candidate")
            exe.write_bytes(b"changed")
            return CompletedProcess(argv, 0)

        with patch.multiple(build_installer, APP_DIR=str(self.app), EXE=str(exe),
                            INTERNAL=str(self.app / "_internal")), \
                patch.object(build_installer, "find_iscc", return_value="fake-iscc"), \
                patch.object(build_installer, "_icon_for_build", return_value=None), \
                patch.object(build_installer.subprocess, "run", side_effect=compile_changed), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(build_installer.build(str(out), directory=self.source), 1)
        self.assertEqual(out.read_bytes(), previous)
        self.assertEqual(sidecar.read_bytes(), b"keep previous receipt")
