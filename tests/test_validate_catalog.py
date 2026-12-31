"""用项目内的合成目录验证抽检范围、数据一致性和失败诊断。"""
import base64
import copy
import hashlib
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

    def test_name_index_is_validated_line_by_line_against_shards(self):
        data = validator._assignment(self.site / "catalog_data.js", "window.CATALOG = ", dict)
        idx = json.loads(self.index.read_text(encoding="utf-8"))
        packages = validator._packages(idx["packages"], "index.json", "audio_count")
        validator._check_name_index(self.site, data, packages)
        self.validate("--metadata-only")
        index_path = self.site / "name_index.js"
        original = index_path.read_bytes()
        payload = validator._assignment(index_path, "window.CATALOG_NAME_INDEX = ", dict)

        def meta_for(raw, schema=2, owners=None, rows=None, byte_count=None, integrity=None):
            return {
                "schema": schema,
                "owners": len(payload["owners"]) if owners is None else owners,
                "rows": len(payload["entries"]) if rows is None else rows,
                "bytes": len(raw) if byte_count is None else byte_count,
                "integrity": base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii")
                if integrity is None else integrity,
            }

        # 1) 文件内容改动但元数据未同步 → 摘要不符；经 CLI 报「文件名索引」
        index_path.write_bytes(original.replace(b"demo.wav", b"dem0.wav", 1))
        self.validate("--metadata-only", error="文件名索引")
        index_path.write_bytes(original)

        # 2) 同步元数据后，行文件名与最终分片不一致
        changed = copy.deepcopy(payload)
        changed["entries"][0][1] = "other.wav"
        raw = ("window.CATALOG_NAME_INDEX = " + json.dumps(changed, ensure_ascii=False, separators=(",", ":")) + ";\n").encode("utf-8")
        index_path.write_bytes(raw)
        data2 = copy.deepcopy(data)
        data2["name_index"] = meta_for(raw)
        with self.assertRaisesRegex(ValueError, "第 1 行文件名与最终分片不一致"):
            validator._check_name_index(self.site, data2, packages)

        # 3) 归属下标指向另一个包
        changed = copy.deepcopy(payload)
        changed["entries"][0][0] = 1
        raw = ("window.CATALOG_NAME_INDEX = " + json.dumps(changed, ensure_ascii=False, separators=(",", ":")) + ";\n").encode("utf-8")
        index_path.write_bytes(raw)
        data2["name_index"] = meta_for(raw)
        with self.assertRaisesRegex(ValueError, "第 1 行归属与最终分片不一致"):
            validator._check_name_index(self.site, data2, packages)

        # 4) 行数、owners、字节数、摘要、schema 与目录元数据不一致
        index_path.write_bytes(original)
        base_meta = meta_for(original)
        for key, value, message in (
            ("rows", base_meta["rows"] + 1, "行数"),
            ("owners", base_meta["owners"] + 1, "owners"),
            ("bytes", base_meta["bytes"] + 1, "字节数"),
            ("integrity", "AAAA", "摘要"),
            ("schema", 1, "schema"),
        ):
            broken = copy.deepcopy(data)
            broken["name_index"] = dict(base_meta)
            broken["name_index"][key] = value
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, message):
                    validator._check_name_index(self.site, broken, packages)

        # 5) owners 顺序或重复与最终分片不一致
        bad_owners = copy.deepcopy(payload)
        bad_owners["owners"] = list(reversed(bad_owners["owners"]))
        raw_owners = ("window.CATALOG_NAME_INDEX = " + json.dumps(bad_owners, ensure_ascii=False, separators=(",", ":")) + ";\n").encode("utf-8")
        index_path.write_bytes(raw_owners)
        broken = copy.deepcopy(data)
        broken["name_index"] = meta_for(raw_owners)
        with self.assertRaisesRegex(ValueError, "owners"):
            validator._check_name_index(self.site, broken, packages)

        # 6) 声明了索引但文件缺失；未声明时跳过（旧站点由 pwa_assets 校验残留）
        index_path.unlink()
        self.validate("--metadata-only", error="文件名索引")
        legacy = copy.deepcopy(data)
        legacy.pop("name_index")
        self.assertIsNone(validator._check_name_index(self.site, legacy, packages))
