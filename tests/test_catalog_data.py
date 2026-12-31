"""校验真实发布快照和临时构建产物。

validate_catalog.py 逐条对照源索引与分片，可选择抽检或全检 ZIP。
这里独立清点生成的 JS 和子包归属，另用临时数据跑真实生成器。
"""
import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from pathlib import Path

from tools import build_catalog, build_name_index, catalog_paths as paths, pwa_assets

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
    audio = {p["id"]: p["audio"] for p in data["packages"]}
    for pid in sorted(parents):
        rows = shard(directory, pid) if audio[pid] else []
        case.assertEqual(len(rows), audio[pid], pid)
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
        # 以本次源索引及独立补充表为依据。追加包后不必手工改旧版的固定总数。
        raw = json.loads((INDEX / "index.json").read_text(encoding="utf-8"))
        path = INDEX / "split_supplement.json"
        extra = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        packages = raw["packages"]
        self.assertTrue(packages)
        self.assertEqual({p["id"] for p in data["packages"]}, {p["id"] for p in packages})
        subs = raw.get("subpackages", []) + extra.get("subpackages", [])
        self.assertEqual({s["id"] for s in data["subpackages"]}, {s["id"] for s in subs})
        for key, count in (("packages", len(packages)), ("subpackages", len(subs))):
            self.assertIsInstance(data[key], list)
            self.assertEqual(len(data[key]), count)
            self.assertEqual(data["stats"][key], count)
        self.assertEqual(data["file_index"], {"dir": "files",
                         "packages": sum(p["audio_count"] > 0 for p in packages),
                         "count": sum(p["audio_count"] for p in packages)})
        self.assertEqual(data["stats"]["supplement_subpackages"], len(extra.get("subpackages", [])))
        self.assertEqual(data["labels"]["kind"]["ringtone"], "来电铃声")

    def test_all_subpackage_counts(self):
        check_owners(self, INDEX, self.data)

    def test_p0026_and_p0065_directories(self):
        known = {p["path"]: p["id"] for p in self.data["packages"]}
        for path, pid, names, counts in (
            ("DEXP/DEXP功能机系列（2款）.zip", "p0026", ["DEXP Larus S3", "DEXP Larus C5"], [29, 21]),
            ("LG/LG AKA专属.zip", "p0065", [f"ThemeAKA{i}" for i in range(1, 5)], [5, 5, 5, 5]),
        ):
            with self.subTest(pid=pid):
                if path not in known:
                    self.skipTest("自建库无此历史样本：" + path)
                self.assertEqual(known[path], pid)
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

    def test_pwa_matches_real_bytes_and_updates_when_only_one_shard_changes(self):
        self.build()
        data = catalog(self.out)
        worker = (self.out / pwa_assets.WORKER).read_text(encoding="utf-8")
        version = data["cache_version"]
        self.assertIn('const VERSION = "' + version + '"', worker)
        self.assertIn('src="catalog_data.js?v=' + version + '"',
                      (self.out / "catalog.html").read_text(encoding="utf-8"))
        digests = json.loads(worker.split("const DIGESTS = ", 1)[1].split(";", 1)[0])
        self.assertEqual(set(digests), {"files/p0026.js", "files/p0065.js", "catalog.html",
                                       "catalog_data.js", "manifest.json", "icon.svg",
                                       "icon-192.png", "icon-512.png", "icon-maskable-512.png",
                                       "name_index.js"})
        for name, value in digests.items():
            self.assertEqual(pwa_assets.integrity((self.out / name).read_bytes()), value, name)
        self.assertEqual(data["shard_integrity"]["p0026"], digests["files/p0026.js"])
        # 生成时间及目录其他字段保持不变，只有分片内容改变。
        data.pop("cache_version")
        shards = data.pop("shard_integrity")
        shards["p0026"] = pwa_assets.integrity(b"changed")
        templates = ROOT / "templates"
        plan = pwa_assets.plan(self.out, templates)
        new = pwa_assets.publish(self.out, templates, data, shards, plan)
        self.assertNotEqual(version, new)

    def test_build_writes_optional_name_index_and_receipt(self):
        self.build()
        raw = (self.out / "name_index.js").read_bytes()
        left = raw.decode("utf-8").strip()
        self.assertTrue(left.startswith("window.CATALOG_NAME_INDEX = "))
        data = json.loads(left[len("window.CATALOG_NAME_INDEX = "):].rstrip(";"))
        rows = [line for line in (self.out / "files.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(data["schema"], 2)
        self.assertEqual(len(data["entries"]), len(rows))
        self.assertEqual(data["owners"], ["p0026", "p0065", "p0026-s01", "p0026-s02",
                                          "p0065-s01", "p0065-s02", "p0065-s03", "p0065-s04"])
        catalog_data = catalog(self.out)
        self.assertEqual(catalog_data["name_index"], build_name_index.describe(data, raw))
        self.assertEqual(catalog_data["name_index"]["rows"], catalog_data["file_index"]["count"])
        # 归属与最终分片一致：p0065 的行归入各自子包，p0026 的旧子包也保留。
        owner_of = {owner: i for i, owner in enumerate(data["owners"])}
        entries = data["entries"]
        self.assertIn([owner_of["p0065-s01"], "0.ogg"], entries)
        self.assertIn([owner_of["p0026-s02"], "test.wav"], entries)
        receipt = json.loads((self.out / pwa_assets.RECEIPT).read_text(encoding="utf-8"))
        self.assertIn("name_index.js", receipt)

    def test_pwa_preserves_custom_worker_and_icon_across_rebuilds(self):
        self.build()
        for name in ("icon.svg", pwa_assets.WORKER):
            (self.out / name).write_bytes(b"my customization")
        for _ in range(2):
            err = io.StringIO()
            with redirect_stderr(err):
                self.build()
            receipt = json.loads((self.out / pwa_assets.RECEIPT).read_text(encoding="utf-8"))
            for name in ("icon.svg", pwa_assets.WORKER):
                self.assertIn(name, err.getvalue())
                self.assertNotIn(name, receipt)
                self.assertEqual((self.out / name).read_bytes(), b"my customization")

    def test_pwa_recovers_interrupted_publication_and_keeps_concurrent_edits(self):
        self.build()
        templates = ROOT / "templates"
        original = pwa_assets.write_if_changed
        plan = pwa_assets.plan(self.out, templates)
        plan.files["icon.svg"] = b"<svg><!-- updated --></svg>"
        def interrupted(path, content):
            if path.name == pwa_assets.WORKER:
                raise OSError("interrupted")
            original(path, content)

        with patch.object(pwa_assets, "write_if_changed", interrupted), self.assertRaises(OSError):
            pwa_assets.publish(self.out, templates, {"generated_at": "fixed"}, {}, plan)
        self.assertEqual((self.out / "icon.svg").read_bytes(), plan.files["icon.svg"])
        self.assertEqual(pwa_assets.plan(self.out, templates).custom, [])
        self.build()
        self.assertEqual((self.out / "icon.svg").read_bytes(), (templates / "pwa" / "icon.svg").read_bytes())
        plan = pwa_assets.plan(self.out, templates)
        (self.out / "icon.svg").write_bytes(b"user edited during build")
        with self.assertRaisesRegex(ValueError, "icon.svg"):
            pwa_assets.publish(self.out, templates, catalog(self.out), {}, plan)
        self.assertEqual((self.out / "icon.svg").read_bytes(), b"user edited during build")

    def test_pwa_detects_bytes_changed_after_publication(self):
        self.build()
        data = catalog(self.out)
        parts = {"p0026.js", "p0065.js"}
        pwa_assets.verify(self.out, data, parts)
        for name in ("catalog.html", "files/p0065.js", "manifest.json", "catalog_data.js",
                     "service-worker.js", "name_index.js"):
            with self.subTest(name=name):
                target = self.out / name
                original = target.read_bytes()
                target.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    pwa_assets.verify(self.out, data, parts)
                target.write_bytes(original)

    def test_pwa_verify_requires_declared_name_index_file_and_receipt(self):
        self.build()
        data = catalog(self.out)
        parts = {"p0026.js", "p0065.js"}
        original = (self.out / "name_index.js").read_bytes()
        (self.out / "name_index.js").unlink()
        with self.assertRaisesRegex(ValueError, "文件名索引"):
            pwa_assets.verify(self.out, data, parts)
        (self.out / "name_index.js").write_bytes(original)
        pwa_assets.verify(self.out, data, parts)
        receipt_path = self.out / pwa_assets.RECEIPT
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt.pop("name_index.js")
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "收据"):
            pwa_assets.verify(self.out, data, parts)

    def test_pwa_unrecognized_existing_worker_is_never_adopted(self):
        worker = self.out / pwa_assets.WORKER
        worker.write_bytes(b"site-specific script")
        with redirect_stderr(io.StringIO()) as err:
            self.build()
        self.assertIn(pwa_assets.WORKER, err.getvalue())
        self.assertEqual(worker.read_bytes(), b"site-specific script")
        receipt = json.loads((self.out / pwa_assets.RECEIPT).read_text(encoding="utf-8"))
        self.assertNotIn(pwa_assets.WORKER, receipt)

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

    def test_optional_whitelist_is_shared_between_site_and_pwa(self):
        self.assertEqual(pwa_assets.EXTRA_MANAGED, paths.OPTIONAL_SITE_FILES)
        self.assertEqual(tuple(paths.OPTIONAL_METADATA), paths.OPTIONAL_SITE_FILES)
        self.assertEqual(paths.OPTIONAL_METADATA["name_index.js"], "name_index")

    def test_pwa_rejects_stale_optional_entries_when_metadata_absent(self):
        self.build()
        data = catalog(self.out)
        parts = {"p0026.js", "p0065.js"}
        original = (self.out / "name_index.js").read_bytes()
        undeclared = {key: value for key, value in data.items() if key != "name_index"}
        # 目录未声明但文件仍在、收据与 Worker 仍登记 → 不能跳过
        with self.assertRaisesRegex(ValueError, "未声明"):
            pwa_assets.verify(self.out, undeclared, parts)
        # 文件丢失也不能被略过
        (self.out / "name_index.js").unlink()
        with self.assertRaisesRegex(ValueError, "未声明"):
            pwa_assets.verify(self.out, undeclared, parts)
        (self.out / "name_index.js").write_bytes(original)

    def test_pwa_rejects_malformed_optional_metadata(self):
        self.build()
        data = catalog(self.out)
        parts = {"p0026.js", "p0065.js"}
        for bad in ("bad", [], None):
            with self.subTest(bad=bad):
                broken = dict(data, name_index=bad)
                with self.assertRaisesRegex(ValueError, "元数据格式错误"):
                    pwa_assets.verify(self.out, broken, parts)

    def test_pwa_rejects_declared_index_missing_from_worker_or_receipt(self):
        self.build()
        data = catalog(self.out)
        parts = {"p0026.js", "p0065.js"}
        templates = ROOT / "templates"
        receipt_path = self.out / pwa_assets.RECEIPT
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        worker_path = self.out / pwa_assets.WORKER
        script = worker_path.read_text(encoding="utf-8")
        # 去掉 Worker 中的 name_index 摘要，并同步收据里的 Worker 摘要，使检查聚焦于未登记项
        marker = "const DIGESTS = "
        start = script.index(marker) + len(marker)
        end = script.index(";", start)
        digests = json.loads(script[start:end])
        self.assertIn("name_index.js", digests)
        digests.pop("name_index.js")
        new_script = script[:start] + json.dumps(digests, separators=(",", ":")) + script[end:]
        new_bytes = new_script.encode("utf-8")
        worker_path.write_bytes(new_bytes)
        receipt[pwa_assets.WORKER] = [pwa_assets.integrity(new_bytes)]
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "离线脚本未登记文件名索引"):
            pwa_assets.verify(self.out, data, parts)

    def test_undeclared_legacy_site_without_optional_file_still_verifies(self):
        self.build()
        parts = {"p0026.js", "p0065.js"}
        templates = ROOT / "templates"
        (self.out / "name_index.js").unlink()
        data = catalog(self.out)
        data.pop("name_index")
        plan = pwa_assets.plan(self.out, templates)
        pwa_assets.publish(self.out, templates, data, data["shard_integrity"], plan)
        fresh = catalog(self.out)
        self.assertNotIn("name_index", fresh)
        receipt = json.loads((self.out / pwa_assets.RECEIPT).read_text(encoding="utf-8"))
        self.assertNotIn("name_index.js", receipt)
        pwa_assets.verify(self.out, fresh, parts)
