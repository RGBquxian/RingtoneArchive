"""只在临时目录验证公开打包输入，不运行安装程序或访问本机用户配置。"""
from pathlib import Path
from unittest.mock import patch
import hashlib
import json
import os
import runpy
import sys
import tempfile
import unittest

from fixtures.service import ROOT
from tools import catalog_paths, release_build


class PublicRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.stage = self.home / "runtime"
        self.stage.mkdir()
        self.original = self.inputs()

    def inputs(self):
        return {"tools/" + name: hashlib.sha256((ROOT / "tools" / name).read_bytes()).hexdigest()
                for name in release_build.RUNTIME_SOURCES}

    def test_staged_scripts_are_portable_and_originals_are_unchanged(self):
        release_build.stage_runtime(self.stage, self.original)
        self.assertEqual({p.name for p in self.stage.iterdir()}, set(release_build.RUNTIME_SOURCES))
        self.assertEqual(self.inputs(), self.original)
        for path in self.stage.iterdir():
            source = path.read_text(encoding="utf-8-sig")
            self.assertNotIn(catalog_paths.DEFAULT_SOURCE_ROOT, source)
            self.assertNotIn(catalog_paths.DEFAULT_SOURCE_ROOT.replace("\\", "\\\\"), source)
            compile(source, path.name, "exec")
            if path.name not in ("exe_entry.py", "catalog_library.py", "catalog_paths.py"):
                self.assertEqual(path.read_bytes(), (ROOT / "tools" / path.name).read_bytes())

    def test_no_developer_default_in_frozen_build_and_custom_library_still_wins(self):
        release_build.stage_runtime(self.stage, self.original)
        exe = self.home / "portable" / "RingtoneArchive.exe"
        settings = self.home / "profile"
        override = str(self.home / "chosen")
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "executable", str(exe)), \
                patch.dict(os.environ, {"LOCALAPPDATA": str(settings), "RINGTONE_SOURCE_ROOT": ""}):
            loaded = runpy.run_path(str(self.stage / "catalog_paths.py"))
            source_root = loaded["source_root"]
            config = Path(loaded["LIBRARY_FILE"])
            self.assertTrue(config.is_relative_to(settings))
            self.assertEqual(source_root(meta={}), str(exe.parent / "铃声音效合集"))
            self.assertFalse(exe.parent.exists())
            self.assertEqual(source_root(meta={"source_root": override}), override)
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"source_root":override}), encoding="utf8")
            self.assertEqual(source_root(meta={}), override)
            env = str(self.home / "from_env")
            os.environ["RINGTONE_SOURCE_ROOT"] = env
            self.assertEqual(source_root(meta={}), env)
            self.assertEqual(source_root(override, meta={}), override)

    def test_runtime_staging_rejects_source_drift(self):
        self.original["tools/catalog_paths.py"] = "0" * 64
        with self.assertRaisesRegex(release_build.guard.UnsafeRelease, "catalog_paths.py"):
            release_build.stage_runtime(self.stage, self.original)
