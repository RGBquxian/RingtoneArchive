"""仓库自检清单：新增发布工具必须显式列入。"""
import unittest

from tools import ci_check


class CiCheckTests(unittest.TestCase):
    def test_required_lists_new_release_tools(self):
        for name in ("tools/verify_release.py", "tools/build_name_index.py", "tools/smoke_exe.py"):
            self.assertIn(name, ci_check.REQUIRED)


if __name__ == "__main__":
    unittest.main()
