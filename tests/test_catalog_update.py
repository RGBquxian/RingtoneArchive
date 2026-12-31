"""更新检查的版本读取：打包运行取入口模块，源码运行读文件。"""
import sys
import types
import unittest
from unittest.mock import patch

from tools import catalog_update


class UpdateVersionTests(unittest.TestCase):
    def test_source_entry_version_is_semver(self):
        value = catalog_update.current_version()
        self.assertRegex(value, r"^\d+\.\d+\.\d+$")

    def test_frozen_entry_module_version_wins(self):
        fake = types.ModuleType("exe_entry")
        fake.VERSION = "9.8.7"
        with patch.dict(sys.modules, {"exe_entry": fake}):
            self.assertEqual(catalog_update.current_version(), "9.8.7")

    def test_main_module_version_is_used_as_fallback(self):
        fake = types.ModuleType("__main__")
        fake.VERSION = "6.5.4"
        saved_main = sys.modules.get("__main__")
        sys.modules["__main__"] = fake
        try:
            with patch.dict(sys.modules, {}, clear=False):
                sys.modules.pop("exe_entry", None)
                self.assertEqual(catalog_update.current_version(), "6.5.4")
        finally:
            sys.modules["__main__"] = saved_main
