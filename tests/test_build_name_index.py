"""可选文件名索引生成器（schema 2 统一归属字典）：结构、归属、稳定性与校验。"""
import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools import build_name_index as indexer


def shard_script(pid, rows):
    return ('window.CATALOG_FILES=window.CATALOG_FILES||{};window.CATALOG_FILES["%s"]=%s;'
            % (pid, json.dumps(rows, ensure_ascii=False, separators=(",", ":"))))


class NameIndexTests(unittest.TestCase):
    def make_index(self, rows_by_pkg, raw_manifest=None):
        temp = tempfile.TemporaryDirectory()
        folder = Path(temp.name)
        files = folder / "files"
        files.mkdir()
        for pid, rows in rows_by_pkg.items():
            (files / (pid + ".js")).write_text(shard_script(pid, rows), encoding="utf-8")
        if raw_manifest is not None:
            (folder / "files.jsonl").write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in raw_manifest) + "\n",
                encoding="utf-8")
        return temp, folder

    def test_build_from_rows_uses_final_subpackage_ownership(self):
        rows = {
            "p0002": [{"p": "p0002", "n": "Beta.ogg"},
                      {"p": "p0002", "sp": "p0002-s02", "n": "Sub.ogg"}],
            "p0001": [{"p": "p0001", "sp": "p0001-s01", "n": "Alarm.ogg"},
                      {"p": "p0001", "n": "Own.ogg"}],
        }
        payload = indexer.build_from_rows(rows)
        self.assertEqual(payload["schema"], 2)
        self.assertEqual(payload["owners"], ["p0001", "p0002", "p0001-s01", "p0002-s02"])
        self.assertEqual(payload["entries"], [
            [2, "Alarm.ogg"], [0, "Own.ogg"], [1, "Beta.ogg"], [3, "Sub.ogg"]])

    def test_build_reads_final_shards_not_raw_manifest(self):
        rows = {
            "p0001": [{"p": "p0001", "n": "Alarm.ogg"},
                      {"p": "p0001", "sp": "p0001-s01", "n": "Sub.ogg"}],
        }
        raw = [{"p": "p0001", "n": "Stale.ogg"}]
        temp, folder = self.make_index(rows, raw)
        with temp:
            payload = indexer.build(str(folder))
        self.assertEqual(payload, indexer.build_from_rows(rows))
        self.assertEqual(payload["owners"], ["p0001", "p0001-s01"])
        self.assertEqual(payload["entries"], [[0, "Alarm.ogg"], [1, "Sub.ogg"]])

    def test_render_is_deterministic_and_describes_content(self):
        rows = {"p0001": [{"p": "p0001", "n": "Alarm.ogg"}]}
        temp, folder = self.make_index(rows)
        with temp:
            payload = indexer.build(str(folder))
        first = indexer.render(payload)
        second = indexer.render(payload)
        self.assertEqual(first, second)
        self.assertTrue(first.startswith(b"window.CATALOG_NAME_INDEX = "))
        body = first.decode("utf-8").strip()[len("window.CATALOG_NAME_INDEX = "):].rstrip(";")
        self.assertEqual(json.loads(body), {"schema": 2, "owners": ["p0001"], "entries": [[0, "Alarm.ogg"]]})
        meta = indexer.describe(payload, first)
        self.assertEqual(meta["schema"], 2)
        self.assertEqual(meta["owners"], 1)
        self.assertEqual(meta["rows"], 1)
        self.assertEqual(meta["bytes"], len(first))
        self.assertEqual(meta["integrity"], base64.b64encode(hashlib.sha256(first).digest()).decode("ascii"))

    def test_cli_writes_and_checks_output(self):
        rows = {"p0001": [{"p": "p0001", "n": "Alarm.ogg"}]}
        temp, folder = self.make_index(rows)
        with temp:
            out = folder / "names" / "name_index.js"
            argv = ["--index-dir", str(folder), "--out", str(out)]
            self.assertEqual(indexer.main(argv), 0)
            self.assertTrue(out.is_file())
            self.assertEqual(indexer.main(argv + ["--check"]), 0)
            out.write_bytes(out.read_bytes().replace(b"Alarm", b"Other"))
            self.assertEqual(indexer.main(argv + ["--check"]), 1)

    def test_invalid_rows_are_rejected(self):
        cases = [
            {"../evil": [{"n": "x.ogg"}]},
            {"p0001": "not-a-list"},
            {"p0001": ["not-a-row"]},
            {"p0001": [{"n": ""}]},
            {"p0001": [{"n": 12}]},
            {"p0001": [{"sp": "p0002-s01", "n": "x.ogg"}]},
            {"p0001": [{"sp": "p0001-bad", "n": "x.ogg"}]},
        ]
        for rows in cases:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                indexer.build_from_rows(rows)

    def test_missing_or_malformed_shards_are_rejected(self):
        temp = tempfile.TemporaryDirectory()
        with temp:
            folder = Path(temp.name)
            with self.assertRaises(ValueError):
                indexer.build(str(folder))
            files = folder / "files"
            files.mkdir()
            (files / "p0001.js").write_text("window.CATALOG_FILES={};", encoding="utf-8")
            with self.assertRaises(ValueError):
                indexer.build(str(folder))
            (files / "p0001.js").write_text(shard_script("p0001", [{"p": "p0002", "n": "x.ogg"}]), encoding="utf-8")
            with self.assertRaises(ValueError):
                indexer.build(str(folder))
            self.assertEqual(indexer.main(["--index-dir", str(folder)]), 1)
