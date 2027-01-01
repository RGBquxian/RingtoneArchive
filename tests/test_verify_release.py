"""发布成品回验脚本：清单、ZIP 摘要、onedir 双向一致、篡改拒绝与线上回读。"""
import hashlib
import io
import json
import tempfile
import warnings
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from tools import release_manifest, verify_release


def sha(data):
    return hashlib.sha256(data).hexdigest()


APP_FILES = {
    "RingtoneArchive.exe": b"exe",
    "_internal/runtime.dll": b"dll",
    "_internal/index/catalog.html": b"<html></html>",
    "_internal/index/catalog_data.js": b"window.CATALOG = {};",
    "_internal/index/embed_index.json": b"{}",
    "_internal/index/files/p0026.js": b"window.CATALOG_FILES = {};",
}
SHOT_ARCS = [arc for _src, arc in verify_release.portable.SHOTS]
EXTRAS = {verify_release.portable.README_NAME: b"readme", **{arc: b"png" for arc in SHOT_ARCS}}


class VerifyReleaseTests(TestCase):
    def make_dist(self, tamper=None, with_onedir=True, empty_onedir=False, *, app_files=None):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        version = "9.9.9"
        top = "RingtoneArchive-v%s-win64" % version

        app_files = APP_FILES if app_files is None else app_files
        payload = dict(app_files)
        extras = dict(EXTRAS)
        if tamper == "zip_extra_member":
            extras["extra.txt"] = b"extra"
        if tamper == "zip_case_conflict":
            payload["_internal/RUNTIME.dll"] = b"dll2"
        if tamper == "zip_missing_from_onedir":
            payload.pop("_internal/runtime.dll")

        lines = ["%s  %s" % (sha(data), name) for name, data in list(payload.items()) + list(extras.items())]
        if tamper == "zip_missing_sum":
            lines = lines[:-1]
        if tamper == "zip_wrong_payload_hash":
            lines[0] = "0" * 64 + lines[0][64:]
        zip_path = root / ("RingtoneArchive-v%s-win64.zip" % version)
        with zipfile.ZipFile(zip_path, "w") as archive:
            for name, data in list(payload.items()) + list(extras.items()):
                archive.writestr(top + "/" + name, data)
            if tamper != "zip_no_sums":
                archive.writestr(top + "/SHA256SUMS.txt", "\n".join(lines) + "\n")
            if tamper == "zip_symlink":
                link = zipfile.ZipInfo(top + "/link")
                link.external_attr = 0o120777 << 16
                archive.writestr(link, b"target")
        if tamper == "zip_duplicate":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with zipfile.ZipFile(zip_path, "a") as archive:
                    archive.writestr(top + "/RingtoneArchive.exe", b"exe")

        onedir = root / "RingtoneArchive"
        if with_onedir:
            onedir.mkdir()
            if not empty_onedir:
                for name, data in app_files.items():
                    target = onedir / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                if tamper == "onedir_mismatch":
                    (onedir / "_internal/runtime.dll").write_bytes(b"DLL")
                if tamper == "onedir_extra":
                    (onedir / "_internal/extra.dll").write_bytes(b"x")

        setup = root / "RingtoneArchiveSetup.exe"
        setup.write_bytes(b"setup")
        files = [
            {"name": setup.name, "bytes": setup.stat().st_size, "sha256": sha(b"setup")},
            {"name": zip_path.name, "bytes": zip_path.stat().st_size, "sha256": sha(zip_path.read_bytes())},
        ]
        manifest = {"version": version, "files": files}
        (root / "release-manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
        (root / "release-notes.md").write_bytes(release_manifest.render(manifest).encode("utf-8"))
        for item in files:
            (root / (item["name"] + ".sha256")).write_bytes(
                ("%s  %s\r\n" % (item["sha256"], item["name"])).encode("utf-8"))
        if tamper == "sha_file_wrong":
            (root / "RingtoneArchiveSetup.exe.sha256").write_bytes(
                ("%s  RingtoneArchiveSetup.exe\r\n" % ("0" * 64)).encode("utf-8"))
        if tamper == "sha_file_lf":
            (root / "RingtoneArchiveSetup.exe.sha256").write_bytes(
                ("%s  %s\n" % (files[0]["sha256"], files[0]["name"])).encode("utf-8"))
        if tamper == "sha_file_no_newline":
            (root / "RingtoneArchiveSetup.exe.sha256").write_bytes(
                ("%s  %s" % (files[0]["sha256"], files[0]["name"])).encode("utf-8"))
        if tamper == "notes_crlf":
            (root / "release-notes.md").write_bytes(
                release_manifest.render(manifest).replace("\n", "\r\n").encode("utf-8"))
        if tamper == "setup_size":
            setup.write_bytes(b"setup!")
        if tamper == "notes_wrong":
            (root / "release-notes.md").write_text("wrong", encoding="utf-8")
        return temp, root

    def test_valid_release_passes(self):
        temp, root = self.make_dist()
        with temp:
            out = verify_release.verify_dist(root)
        self.assertTrue(out["ok"])
        self.assertEqual(out["mode"], "local")
        self.assertEqual(out["version"], "9.9.9")
        self.assertEqual(out["onedir"], "通过")
        self.assertEqual(out["onedir_checked"], len(APP_FILES))
        self.assertEqual(out["sha256sums"], len(APP_FILES) + len(EXTRAS))
        self.assertEqual(out["zip_entries"], len(APP_FILES) + len(EXTRAS) + 1)
        self.assertEqual(out["extra_entries"], sorted(EXTRAS))

    def assert_release_checks(self, root, valid):
        args = ["--dist", str(root), "--check"]
        with patch.object(release_manifest.portable, "app_version", return_value="9.9.9"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(release_manifest.main(args), 0 if valid else 1)
        if valid:
            self.assertTrue(verify_release.verify_dist(root, require_onedir=True)["ok"])
        else:
            with self.assertRaises(ValueError):
                verify_release.verify_dist(root, require_onedir=True)

    def test_both_checks_require_exact_release_text_and_nonempty_files(self):
        temp, root = self.make_dist()
        with temp:
            self.assert_release_checks(root, True)
            for name in ("release-manifest.json", "release-notes.md", "RingtoneArchiveSetup.exe.sha256",
                         "RingtoneArchive-v9.9.9-win64.zip.sha256"):
                path = root / name
                original = path.read_bytes()
                changed = original.replace(b"\r\n", b"\n") if name.endswith(".sha256") else original.replace(b"\n", b"\r\n")
                for kind, content in (("empty", b""), ("newline", changed), ("extra", original + b"\n"),
                                      ("truncated", original.rstrip(b"\r\n"))):
                    with self.subTest(name=name, kind=kind):
                        path.write_bytes(content)
                        self.assert_release_checks(root, False)
                        self.assertEqual(path.read_bytes(), content)
                path.write_bytes(original)
            self.assert_release_checks(root, True)

    def test_both_checks_reject_linked_release_text_with_matching_bytes(self):
        temp, root = self.make_dist()
        with temp:
            for name in ("release-manifest.json", "release-notes.md", "RingtoneArchiveSetup.exe.sha256"):
                with self.subTest(name=name):
                    path = root / name
                    target = path.rename(root / ("original-" + name))
                    try:
                        path.symlink_to(target)
                    except OSError as exc:
                        if getattr(exc, "winerror", None) == 1314:
                            self.skipTest("此 Windows 账户无法创建符号链接")
                        raise
                    self.assert_release_checks(root, False)
                    path.unlink()
                    target.rename(path)
            self.assert_release_checks(root, True)

    def test_manifest_rejects_reordered_fields_or_extra_keys_even_with_valid_artifacts(self):
        temp, root = self.make_dist()
        with temp:
            path = root / "release-manifest.json"
            original = json.loads(path.read_bytes())
            for data in (dict(reversed(original.items())), dict(original, extra=True)):
                path.write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))
                self.assert_release_checks(root, False)

    def test_tampering_is_rejected(self):
        cases = ["sha_file_wrong", "sha_file_lf", "sha_file_no_newline", "setup_size",
                 "onedir_mismatch", "onedir_extra", "zip_missing_sum", "zip_extra_member",
                 "zip_duplicate", "zip_case_conflict", "zip_symlink", "zip_missing_from_onedir",
                 "zip_no_sums", "zip_wrong_payload_hash", "notes_wrong", "notes_crlf"]
        for name in cases:
            temp, root = self.make_dist(name)
            with temp, self.subTest(case=name):
                with self.assertRaises(ValueError):
                    verify_release.verify_dist(root)

    def test_matching_but_incomplete_programs_are_rejected(self):
        # 夹具根据残缺的共同输入重新生成 ZIP、目录、SUMS、外层清单和摘要。
        for name in ("RingtoneArchive.exe", "_internal/index/catalog.html",
                     "_internal/index/catalog_data.js", "_internal/index/embed_index.json",
                     "_internal/index/files/p0026.js"):
            for defect in ("missing", "empty"):
                app = dict(APP_FILES)
                if defect == "missing":
                    del app[name]
                else:
                    app[name] = b""
                for paired in (True, False):
                    with self.subTest(name=name, defect=defect, paired=paired):
                        temp, root = self.make_dist(app_files=app, with_onedir=paired)
                        with temp, self.assertRaisesRegex(ValueError, "缺少|站点不完整|关键程序文件为空"):
                            verify_release.verify_dist(root, require_onedir=paired)

    def test_case_conflict_message_is_specific(self):
        temp, root = self.make_dist("zip_case_conflict")
        with temp, self.assertRaisesRegex(ValueError, "大小写冲突"):
            verify_release.verify_dist(root)

    def test_missing_or_empty_onedir_is_marked_unverified_unless_required(self):
        for options in ({"with_onedir": False}, {"with_onedir": True, "empty_onedir": True}):
            temp, root = self.make_dist(**options)
            with temp, self.subTest(options=options):
                out = verify_release.verify_dist(root)
                self.assertTrue(out["ok"])
                self.assertEqual(out["onedir"], "未验")
                self.assertEqual(out["onedir_checked"], 0)
                with self.assertRaises(ValueError):
                    verify_release.verify_dist(root, require_onedir=True)

    def test_require_onedir_cli_accepts_valid_and_rejects_missing(self):
        temp, root = self.make_dist()
        with temp:
            self.assertEqual(verify_release.main(["--dist", str(root), "--require-onedir"]), 0)
        temp, root = self.make_dist(with_onedir=False)
        with temp:
            self.assertEqual(verify_release.main(["--dist", str(root), "--require-onedir"]), 1)

    def test_skip_notes_allows_missing_release_notes(self):
        temp, root = self.make_dist("notes_wrong")
        with temp:
            out = verify_release.verify_dist(root, check_notes=False)
        self.assertTrue(out["ok"])

    def test_cli_reports_failure(self):
        temp, root = self.make_dist("setup_size")
        with temp:
            self.assertEqual(verify_release.main(["--dist", str(root)]), 1)

    # ---------- 线上回读模式 ----------
    def make_online(self, tamper=None):
        version = "9.9.9"
        setup, zip_bytes = b"setup", b"zipdata"
        files = [
            {"name": "RingtoneArchiveSetup.exe", "bytes": len(setup), "sha256": sha(setup)},
            {"name": "RingtoneArchive-v%s-win64.zip" % version, "bytes": len(zip_bytes), "sha256": sha(zip_bytes)},
        ]
        manifest = {"version": version, "files": files}
        sums = {item["name"] + ".sha256":
                ("%s  %s\r\n" % (item["sha256"], item["name"])).encode("utf-8") for item in files}
        assets = []

        def add(name, data, digest=True):
            entry = {"name": name, "size": len(data), "state": "uploaded"}
            if digest:
                entry["digest"] = "sha256:" + sha(data)
            assets.append(entry)

        add("RingtoneArchiveSetup.exe", setup)
        add(files[1]["name"], zip_bytes)
        for name, data in sums.items():
            add(name, data)
        body = release_manifest.render(manifest)
        pages = "\n".join(["v%s" % version] + [item["sha256"][:8] for item in files]
                          + [format(item["bytes"], ",") for item in files])
        release = {"tagName": "v" + version, "body": body, "assets": assets}
        downloaded = {"RingtoneArchiveSetup.exe": setup, files[1]["name"]: zip_bytes, **sums}
        if tamper == "tag":
            release["tagName"] = "v1.0.0"
        elif tamper == "body":
            release["body"] = "# v9.9.9\n\n旧摘要 00000000\n"
        elif tamper == "asset_size":
            assets[0]["size"] = 1
        elif tamper == "asset_digest":
            assets[0]["digest"] = "sha256:" + "0" * 64
        elif tamper == "asset_no_digest":
            assets[0].pop("digest")
        elif tamper == "missing_asset":
            assets.pop(0)
        elif tamper == "checksum_size":
            assets[2]["size"] = 1
        elif tamper == "checksum_missing":
            assets.pop(2)
        elif tamper == "download":
            downloaded["RingtoneArchiveSetup.exe"] = b"SETUP"
        elif tamper == "checksum_content":
            name = "RingtoneArchiveSetup.exe.sha256"
            downloaded[name] = downloaded[name].decode("utf-8").replace("  ", " ").encode("utf-8")
        elif tamper == "pages":
            pages = "<html>v9.9.9 " + files[0]["sha256"][:8] + " 1</html>"
        return manifest, release, pages, downloaded

    def test_online_snapshot_passes_when_all_items_present(self):
        manifest, release, pages, downloaded = self.make_online()
        out = verify_release.verify_online(release, manifest, pages_html=pages, assets=downloaded)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["mode"], "online")
        self.assertEqual(out["issues"], [])
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["checks"]["pages"], "通过")

    def test_online_marks_missing_evidence_instead_of_passing(self):
        manifest, release, pages, downloaded = self.make_online()
        out = verify_release.verify_online(release, manifest)
        self.assertFalse(out["ok"])
        self.assertEqual(out["issues"], [])
        self.assertEqual(out["checks"]["pages"], "未核验")
        self.assertTrue(any("Pages 页面未核验" in msg for msg in out["missing"]))
        self.assertTrue(any("下载内容未核验" in msg for msg in out["missing"]))
        self.assertTrue(any("校验文件内容未核验" in msg for msg in out["missing"]))

        out = verify_release.verify_online(release, manifest, pages_html=pages)
        self.assertFalse(out["ok"])
        self.assertEqual(out["checks"]["pages"], "通过")
        self.assertTrue(any("下载内容未核验" in msg for msg in out["missing"]))

    def test_online_missing_checksum_downloads_are_recorded_as_missing(self):
        manifest, release, pages, downloaded = self.make_online()
        partial = {name: data for name, data in downloaded.items() if not name.endswith(".sha256")}
        out = verify_release.verify_online(release, manifest, pages_html=pages, assets=partial)
        self.assertFalse(out["ok"])
        self.assertEqual(out["issues"], [])
        for item in manifest["files"]:
            sums_name = item["name"] + ".sha256"
            self.assertTrue(any(sums_name in msg and "校验文件内容未核验" in msg for msg in out["missing"]),
                            (sums_name, out["missing"]))
        # 只缺一个校验文件同样不能通过
        one_missing = dict(downloaded)
        one_missing.pop("RingtoneArchiveSetup.exe.sha256")
        out = verify_release.verify_online(release, manifest, pages_html=pages, assets=one_missing)
        self.assertFalse(out["ok"])
        self.assertTrue(any("RingtoneArchiveSetup.exe.sha256" in msg for msg in out["missing"]))
        self.assertFalse(any("RingtoneArchive-v9.9.9-win64.zip.sha256" in msg for msg in out["missing"]))

    def test_online_rejects_mismatches(self):
        cases = ["tag", "body", "asset_size", "asset_digest", "checksum_size", "checksum_missing",
                 "download", "checksum_content", "pages"]
        for name in cases:
            manifest, release, pages, downloaded = self.make_online(name)
            with self.subTest(case=name):
                out = verify_release.verify_online(release, manifest, pages_html=pages, assets=downloaded)
                self.assertFalse(out["ok"])
                self.assertTrue(out["issues"], name)

    def test_online_missing_digest_is_reported_as_missing(self):
        manifest, release, pages, downloaded = self.make_online("asset_no_digest")
        out = verify_release.verify_online(release, manifest, pages_html=pages, assets=downloaded)
        self.assertFalse(out["ok"])
        self.assertTrue(any("附件摘要" in msg for msg in out["missing"]))

    def test_online_cli_round_trip(self):
        manifest, release, pages, downloaded = self.make_online()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "release-manifest.json"
            release_path = root / "release.json"
            pages_path = root / "pages.html"
            assets_dir = root / "assets"
            assets_dir.mkdir()
            manifest_path.write_bytes((json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
            release_path.write_text(json.dumps(release), encoding="utf-8")
            pages_path.write_text(pages, encoding="utf-8")
            for name, data in downloaded.items():
                (assets_dir / name).write_bytes(data)
            args = ["--online", "--manifest", str(manifest_path), "--release-json", str(release_path),
                    "--pages-html", str(pages_path), "--assets-dir", str(assets_dir)]
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(verify_release.main(args), 0)
            self.assertTrue(json.loads(out.getvalue())["ok"])
            # 下载目录缺少校验文件时不得返回成功，且须记入 missing
            checksum_path = assets_dir / "RingtoneArchiveSetup.exe.sha256"
            saved = checksum_path.read_bytes()
            checksum_path.unlink()
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(verify_release.main(args), 1)
            partial = json.loads(out.getvalue())
            self.assertFalse(partial["ok"])
            self.assertTrue(any("校验文件内容未核验" in msg and "RingtoneArchiveSetup.exe.sha256" in msg
                                for msg in partial["missing"]), partial["missing"])
            checksum_path.write_bytes(saved)
            # 缺页面快照时不得返回成功
            args = ["--online", "--manifest", str(manifest_path), "--release-json", str(release_path),
                    "--assets-dir", str(assets_dir)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(verify_release.main(args), 1)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(verify_release.main(["--dist", str(root)]), 1)
