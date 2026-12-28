"""校验真实发布快照和临时构建产物。

validate_catalog.py 检查源索引的包 ID 唯一性、files.jsonl 的父包引用、
目录页/数据文件/分片是否存在，并用 testzip 抽检前 20 个 ZIP。
这里直接解析生成的 JS，逐条清点各子包归属，另用临时数据跑真实生成器。
"""
import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

from tools import build_catalog

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "index"


def read_js(path, prefix):
    text = path.read_text(encoding="utf-8").strip()
    if not (text.startswith(prefix) and text.endswith(";")):
        raise AssertionError(f"{path.name}: unexpected JS assignment")
    return json.loads(text[len(prefix):-1])


def catalog(directory):
    return read_js(directory / "catalog_data.js", "window.CATALOG = ")


def shard(directory, pid):
    return read_js(directory / "files" / (pid + ".js"),
                   f'window.CATALOG_FILES=window.CATALOG_FILES||{{}};window.CATALOG_FILES["{pid}"]=')


def check_owners(case, directory, data):
    parents = {p["id"] for p in data["packages"]}
    expected = {(s["pkg"], s["id"]): s["audio"] for s in data["subpackages"]}
    case.assertEqual(len(parents), len(data["packages"]))
    case.assertEqual(len({s["id"] for s in data["subpackages"]}), len(data["subpackages"]))
    case.assertTrue(all(parent in parents for parent, _ in expected))
    actual = Counter()
    total = 0
    for pid in sorted(parents):
        rows = shard(directory, pid)
        total += len(rows)
        for row in rows:
            case.assertEqual(row["p"], pid)
            if row["sp"]:
                actual[pid, row["sp"]] += 1
    case.assertEqual(actual, Counter(expected))
    case.assertEqual(total, data["file_index"]["count"])
    case.assertEqual(total, data["stats"]["audio"])


# 纯源码检出没有 index/。如果存在但残缺，必须报错，不能当成无索引跳过。
@unittest.skipUnless(INDEX.exists(), "source-only checkout: no generated index/")
class PublishedCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = catalog(INDEX)

    def test_catalog_structure(self):
        data = self.data
        for key, count in (("packages", 1103), ("subpackages", 585)):
            self.assertIsInstance(data[key], list)
            self.assertEqual(len(data[key]), count)
            self.assertEqual(data["stats"][key], count)
        self.assertEqual(data["file_index"], {"dir": "files", "packages": 1103, "count": 130107})
        self.assertEqual(data["stats"]["supplement_subpackages"], 128)
        self.assertEqual(data["labels"]["kind"]["ringtone"], "来电铃声")

    def test_all_subpackage_counts(self):
        check_owners(self, INDEX, self.data)

    def test_p0026_and_p0065_directories(self):
        for pid, names, counts in (
            ("p0026", ["DEXP Larus S3", "DEXP Larus C5"], [29, 21]),
            ("p0065", [f"ThemeAKA{i}" for i in range(1, 5)], [5, 5, 5, 5]),
        ):
            with self.subTest(pid=pid):
                ids = {name: f"{pid}-s{i:02}" for i, name in enumerate(names, 1)}
                rows = shard(INDEX, pid)
                self.assertEqual(Counter(f["sp"] for f in rows), dict(zip(ids.values(), counts)))
                for f in rows:
                    self.assertEqual(f["sp"], ids[f["d"].split("/")[0]])


class CatalogBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.out = root / "generated"
        self.out.mkdir()
        packages = [
            {"id": pid, "name": pid, "brand": "Demo", "path": pid + ".zip",
             "granularity": "package", "audio_count": count}
            for pid, count in (("p0026", 2), ("p0065", 20))
        ]
        legacy = [{"id": f"p0026-s0{i}", "package": "p0026", "name": name,
                   "granularity": "model", "audio_count": 1}
                  for i, name in enumerate(("DEXP Larus S3", "DEXP Larus C5"), 1)]
        self.dump(self.out / "index.json", {"meta": {"source_root": str(root)},
                                            "packages": packages, "subpackages": legacy})
        self.subs = [{"id": f"p0065-s0{i}", "package": "p0065", "name": f"ThemeAKA{i}",
                      "dir": f"ThemeAKA{i}/", "granularity": "model", "audio_count": 5}
                     for i in range(1, 5)]
        rows = [{"p": "p0026", "sp": s["id"], "d": s["name"], "n": "test.wav"} for s in legacy]
        rows += [{"p": "p0065", "d": s["name"] + "\\.\\Alarm", "n": f"{i}.ogg"}
                 for s in self.subs for i in range(5)]
        (self.out / "files.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        for name in ("year_hints_v2", "year_research", "year_report"):
            self.dump(self.out / (name + ".json"), {})

    @staticmethod
    def dump(path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def build(self):
        self.dump(self.out / "split_supplement.json",
                  {"packages": {"p0065": {"subpackage_count": 4}}, "subpackages": self.subs})
        with redirect_stdout(io.StringIO()):
            build_catalog.main(["--index-dir", str(self.out), "--source-root", str(self.out.parent)])

    def test_supplement_reaches_written_shards(self):
        self.build()
        data = catalog(self.out)
        self.assertEqual(len(data["subpackages"]), 6)
        check_owners(self, self.out, data)
        for row in shard(self.out, "p0065"):
            self.assertEqual(row["sp"], "p0065-s0" + row["d"].split("\\")[0][-1])
        self.assertEqual([r["sp"] for r in shard(self.out, "p0026")], ["p0026-s01", "p0026-s02"])

    def test_bad_counts_rejected_before_writing_shards(self):
        self.subs[0]["audio_count"] += 1
        with self.assertRaisesRegex(ValueError, "p0065-s01"):
            self.build()
        self.assertFalse(list((self.out / "files").glob("*.js")))
