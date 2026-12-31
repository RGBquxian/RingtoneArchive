"""只在临时副本运行。覆盖新电脑的初始化、换盘、重扫、导入与打包选材。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures.mini_catalog import write_sample_zip
from fixtures.service import ROOT, isolated_env, start_site
from tools import build_exe, catalog_paths as paths


def _cleanup_temp(temp):
    """Windows 上文件或目录可能短暂被占用。只重试清理，持续失败仍报错。"""
    for delay in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8, None):
        try:
            temp.cleanup()
            return
        except OSError as exc:
            # 访问被拒、共享冲突、文件锁、目录尚未清空。
            if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33, 145):
                raise
            time.sleep(delay)


class PortableCatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(_cleanup_temp, temp)
        self.home = Path(temp.name)
        self.site = self.home / "独立项目"
        self.site.mkdir()
        self.index = self.home / "目录 副本"
        self.library = self.home / "测试 素材"
        self.options = ["--index-dir", os.path.relpath(self.index, self.site),
                        "--source-root", os.path.relpath(self.library, self.site)]
        shutil.copytree(ROOT / "tools", self.site / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "inno", "webview2"))
        shutil.copytree(ROOT / "templates", self.site / "templates")
        self.audio = write_sample_zip(self.library / "Demo" / "Test 2022.zip")

    def tool(self, script, *extra, success=True):
        result = subprocess.run([sys.executable, "-B", "tools/" + script + ".py",
                                 *self.options, *extra], cwd=self.site, env=isolated_env(),
                                text=True, encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout

    def index_data(self):
        return paths.read_json(self.index / "index.json")

    def test_build_validate_and_serve_without_author_files(self):
        self.tool("build_index")
        self.tool("build_catalog")
        self.assertEqual(json.loads(self.tool("validate_catalog")),
                         {"packages": 1, "files": 1, "file_parts": 1, "zips_checked": 1, "errors": []})
        self.assertFalse((self.site / "index").exists())
        self.assertFalse((self.index / "year_hints_v2.json").exists())
        self.assertEqual(self.index_data()["meta"]["source_root"], str(self.library))
        moved = self.home / "迁移后"
        self.library.rename(moved)
        self.options[-1] = os.path.relpath(moved, self.site)
        self.assertEqual(json.loads(self.tool("validate_catalog"))["zips_checked"], 1)
        with start_site(self.site, self.audio, *self.options) as client:
            status = json.loads(client.request("/__status")[2])
            self.assertEqual(status["packages"], 1)
            self.assertTrue(status["root_ok"])
            self.assertEqual(status["source_root"], str(moved))
            self.assertEqual(status["default_root"], str(self.library))
            self.assertEqual(status["index_dir"], str(self.index))
            # 实际执行管理命令；--help 会提前退出，不能覆盖参数默认值和正在运行的路径继承。
            command = [sys.executable, "-B", "tools/catalog_service.py", "status"]
            result = subprocess.run(command, cwd=self.site, env=isolated_env(),
                                    text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertIn(str(moved), result.stdout)
            self.assertIn(str(client.process.pid), result.stdout)
            for name in ("catalog.html", "catalog_data.js", "files/p0001.js", *paths.STATIC_FILES):
                code, _, body = client.request("/index/" + name + "?test=1")
                self.assertEqual(code, 200)
                self.assertEqual(body, (self.index / name).read_bytes())
            for name in ("index.json", "files.jsonl", "pwa_managed.json"):
                self.assertEqual(client.request("/index/" + name)[0], 404)
            code, _, body = client.get_audio(p="p0001")
            self.assertEqual(code, 200)
            self.assertEqual(body, self.audio)
        self.assertFalse((self.site / ".workbuddy" / "library.json").exists())

    def test_preserve_ids_and_append_even_after_deleting_tail(self):
        self.index.mkdir()
        seed = {"packages": [{"id": "p1110", "path": "Demo/Test 2022.zip"}]}
        (self.index / "index.json").write_text(json.dumps(seed), encoding="utf-8")
        first = self.library / "AAA" / "A.zip"
        write_sample_zip(first)
        self.tool("build_index")
        ids = {p["path"]: p["id"] for p in self.index_data()["packages"]}
        self.assertEqual(ids, {"AAA/A.zip": "p1111", "Demo/Test 2022.zip": "p1110"})
        first.unlink()
        self.tool("build_index")
        write_sample_zip(first.with_name("B.zip"))
        self.tool("build_index")
        self.assertEqual({p["id"] for p in self.index_data()["packages"]}, {"p1110", "p1112"})
        self.assertEqual(self.index_data()["meta"]["next_package_id"], 1113)

    def test_bad_zip_or_empty_library_preserves_previous_inputs(self):
        self.tool("build_index")
        raw = [self.index / "index.json", self.index / "files.jsonl"]
        original = [p.read_bytes() for p in raw]
        bad = self.library / "bad.zip"
        bad.write_bytes(b"bad")
        self.tool("build_index", success=False)
        self.assertEqual(original, [p.read_bytes() for p in raw])
        target = self.home / "empty"
        target.mkdir()
        self.options[-1] = str(target)
        self.tool("build_index", success=False)
        self.assertEqual(original, [p.read_bytes() for p in raw])

    def test_import_propagates_both_directories_to_children(self):
        incoming = self.home / "Incoming.zip"
        write_sample_zip(incoming, "ringtones/other.wav")
        self.tool("import_package", "--zip", str(incoming), "--brand", "Demo")
        self.assertTrue(incoming.exists())
        self.assertTrue((self.library / "Demo" / "Incoming.zip").exists())
        self.assertEqual(len(self.index_data()["packages"]), 2)
        self.assertEqual(json.loads(self.tool("validate_catalog"))["files"], 2)
        self.assertFalse((self.site / "index").exists())
        self.assertTrue((self.index / "entry_audit.json").exists())

    def test_packaging_is_isolated_and_embedded_index_is_servable(self):
        self.tool("build_index")
        self.tool("build_catalog")
        raw = (self.index / "index.json").read_bytes()
        (self.index / "embed_index.json").write_text("untouched", encoding="utf-8")
        write_sample_zip(self.index / "import_reports" / "backup" / "private.zip")
        dest = self.site / "index"
        build_exe.stage_site(self.index, dest)
        self.assertEqual((dest / "embed_index.json").read_bytes(), raw)
        self.assertEqual((self.index / "embed_index.json").read_text(encoding="utf-8"), "untouched")
        for name in ("files.jsonl", "index.json", "import_reports"):
            self.assertFalse((dest / name).exists())
        with start_site(self.site, self.audio) as client:
            self.assertEqual(client.get_audio(p="p0001")[2], self.audio)
            self.assertEqual(client.request("/index/embed_index.json")[0], 404)
        build_exe.stage_site(self.index, self.home / "override", str(self.home))
        self.assertEqual(paths.load_index(self.home / "override", runtime=True)["meta"]["source_root"],
                         str(self.home))
        self.assertEqual((self.index / "index.json").read_bytes(), raw)

    def test_precedence_and_frozen_order(self):
        self.index.mkdir()
        config = self.home / "library.json"
        config.write_text(json.dumps({"source_root": "settings"}), encoding="utf-8")
        for name, location in (("index", "raw"), ("embed_index", "embedded")):
            (self.index / (name + ".json")).write_text(
                json.dumps({"meta": {"source_root": location}}), encoding="utf-8")
        with patch.dict(os.environ, {"RINGTONE_INDEX_DIR": str(self.index),
                                     "RINGTONE_SOURCE_ROOT": "env"}):
            self.assertEqual(paths.index_dir("explicit"), os.path.abspath("explicit"))
            self.assertEqual(paths.source_root("explicit", library_file=config), os.path.abspath("explicit"))
            self.assertEqual(paths.source_root(library_file=config), os.path.abspath("env"))
            del os.environ["RINGTONE_SOURCE_ROOT"]
            self.assertEqual(paths.source_root(library_file=config), os.path.abspath("settings"))
            config.unlink()
            self.assertEqual(paths.source_root(library_file=config), os.path.abspath("raw"))
            with patch.object(paths, "FROZEN", True):
                self.assertEqual(paths.source_root(library_file=config), os.path.abspath("embedded"))
                self.assertEqual(paths.load_index()["meta"]["source_root"], "raw")
