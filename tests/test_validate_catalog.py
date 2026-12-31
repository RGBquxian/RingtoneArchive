"""用项目内的合成目录验证抽检范围、数据一致性和失败诊断。"""
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fixtures.mini_catalog import write_sample_zip
from fixtures.service import ROOT
from tools import build_catalog, validate_catalog as validator


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name) / "测试索引"
        self.site.mkdir()
        self.library = self.site.parent / "合成库"
        self.args = ["--index-dir", str(self.site), "--source-root", str(self.library)]
        self.files = self.site / "files.jsonl"
        self.shard = self.site / "files/p0001.js"
        packages, rows = [], []
        for i in range(1, 22):
            pid, name = f"p{i:04d}", f"{i}.zip"
            write_sample_zip(self.library / name, "demo.wav")
            packages.append({"id": pid, "brand": "Test", "name": name, "path": name,
                             "granularity": "package", "audio_count": 1})
            rows.append(json.dumps({"p": pid, "n": "demo.wav"}))
        self.index = self.site / "index.json"
        self.index.write_text(json.dumps({"meta": {}, "packages": packages}), encoding="utf-8")
        self.files.write_text("\n".join(rows), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            build_catalog.main(self.args)

    def validate(self, *options, error=None):
        with redirect_stdout(io.StringIO()) as out:
            code = validator.main(self.args + list(options))
        result = json.loads(out.getvalue())
        self.assertEqual(code, 1 if error else 0, result)
        if error:
            self.assertIn(error, "\n".join(result["errors"]))
        else:
            self.assertEqual(result["errors"], [])
        return result

    def test_bad_optional_tables_stop_before_writing_and_metadata_finds_drift(self):
        before = self.shard.read_bytes()
        catalog = self.site / "catalog_data.js"
        original = catalog.read_bytes()
        for name, data in (("charts.json", "{"), ("covers_map.json", "null"),
                           ("charts.json", '{"entries":[]}'), ("covers_map.json", "{}")):
            with self.subTest(name=name, data=data):
                path = self.site / name
                path.write_text(data, encoding="utf8")
                with self.assertRaisesRegex(ValueError, name):
                    build_catalog.main(self.args)
                self.assertEqual((before, original), (self.shard.read_bytes(), catalog.read_bytes()))
                self.validate("--metadata-only", error=name)
                path.unlink()
        path = self.site / "charts.json"
        v = {"p": "p0001", "n": "demo.wav", "d": "", "s": 0, "e": "", "k": "other"}
        path.write_text(json.dumps({"entries": [{"id": "e", "versions": [v]}]}), encoding="utf8")
        self.validate("--metadata-only", error="charts.json")
        with redirect_stdout(io.StringIO()):
            build_catalog.main(self.args)
        self.validate("--metadata-only")
        path.unlink()
        self.validate("--metadata-only", error="charts.json")

    def test_metadata_never_opens_library_and_full_check_reaches_21st(self):
        (self.library / "21.zip").write_bytes(b"bad")
        with patch.object(validator.paths, "source_root", side_effect=AssertionError("read library")):
            meta = self.validate("--metadata-only")
            self.assertEqual((meta["files"], meta["zips_checked"], meta["zip_scope"]), (21, 0, "none"))
        self.assertEqual(self.validate()["zips_checked"], 20)
        full = self.validate("--all-zips", error="p0021")
        self.assertEqual((full["zips_checked"], full["zip_scope"]), (20, "all"))

    def test_directory_failure_stays_fatal_and_other_members_are_checked(self):
        with zipfile.ZipFile(self.library / "2.zip", "a") as z:
            z.writestr("dir/", b"")
            z.writestr("dir/extra.txt", b"more")
        original = zipfile.ZipFile.open

        def fail_directory(z, member, *args, **kwargs):
            if member.is_dir():
                raise zipfile.BadZipFile("bad directory header")
            return original(z, member, *args, **kwargs)

        with patch.object(zipfile.ZipFile, "open", fail_directory):
            result = self.validate("--all-zips", error="目录项 dir/")
        report = result["zip_report"]
        self.assertEqual((report["status"], report["requested"], report["passed"]), ("failed", 21, 20))
        bad, = report["failed"]
        self.assertEqual((bad["id"], bad["files_ok"], bad["failed_members"]), ("p0002", 2, 1))
        self.assertTrue(bad["issues"][0]["directory"])

    def test_missing_archive_is_unverified(self):
        (self.library / "4.zip").unlink()
        report = self.validate("--all-zips", error="p0004")["zip_report"]
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["unavailable"], ["p0004"])
        self.assertEqual(report["failed"], [])

    def test_compare_reports_id_changes_without_reassigning_packages(self):
        before = self.index.read_bytes()
        data = json.loads(before)
        data["packages"].pop()
        data["packages"][0]["path"] = "old.zip"
        data["packages"].append({"id": "p1001", "path": "removed.zip", "audio_count": 1})
        prior = self.site.parent / "prior.json"
        prior.write_text(json.dumps(data), encoding="utf-8")
        diff = self.validate("--metadata-only", "--compare-index", str(prior))["package_diff"]
        self.assertEqual([row["id"] for row in diff["added"]], ["p0021"])
        self.assertEqual([row["id"] for row in diff["removed"]], ["p1001"])
        self.assertEqual([row["after"]["id"] for row in diff["changed"]], ["p0001"])
        self.assertEqual(self.index.read_bytes(), before)

    def test_only_generated_shards_must_match(self):
        extra = self.shard.with_name("p9999.js")
        self.shard.rename(extra)
        result = self.validate("--metadata-only", error="缺少 p0001.js")
        self.assertIn("多出 p9999.js", result["errors"][0])

    def test_invalid_assignment_and_changed_rows(self):
        text = self.shard.read_text(encoding="utf-8")
        for changed, message in (
            (text[:-3], "p0001.js"),
            (text.replace("demo.wav", "different.wav"), "第 1 行"),
            (text.replace('"p":"p0001"', '"p":"p0002"'), "p 字段"),
            (text.replace('"sp":null', '"sp":"bad"'), "子包归属"),
        ):
            with self.subTest(message=message):
                self.shard.write_text(changed, encoding="utf-8")
                self.validate("--metadata-only", error=message)

    def test_truncated_or_invalid_input_returns_json_with_location(self):
        rows = self.files.read_text(encoding="utf-8").splitlines()
        self.files.write_text("\n".join(rows[:-1]), encoding="utf-8")
        self.validate("--metadata-only", error="p0021")
        self.files.write_text(rows[0] + "\n{", encoding="utf-8")
        self.validate("--metadata-only", error="第 2 行")

    def test_stale_catalog_and_duplicate_ids_are_rejected(self):
        data = json.loads(self.index.read_text(encoding="utf-8"))
        data["packages"][0]["path"] = "changed.zip"
        self.index.write_text(json.dumps(data), encoding="utf-8")
        self.validate("--metadata-only", error="catalog_data.js")
        data["packages"].append(data["packages"][0])
        self.index.write_text(json.dumps(data), encoding="utf-8")
        self.validate("--metadata-only", error="重复 package id")
