"""冒烟脚本的隔离边界、版本/索引校验辅助与注册表快照。单测不启动 EXE、不联网、不访问真实注册表。"""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import smoke_exe as smoke


class FakeKey:
    def __init__(self, module):
        self.module = module

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinReg(types.ModuleType):
    HKEY_CURRENT_USER = object()
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1
    REG_EXPAND_SZ = 2

    def __init__(self, values=None):
        super().__init__("winreg")
        self.values = dict(values or {})
        self.fail_open = None
        self.fail_query = None
        self.last_set_type = None

    def OpenKey(self, root, path, reserved, access):
        if self.fail_open:
            raise self.fail_open
        return FakeKey(self)

    def CreateKeyEx(self, root, path, reserved, access):
        return FakeKey(self)

    def QueryValueEx(self, key, name):
        if self.fail_query:
            raise self.fail_query
        try:
            value, kind = self.values[name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc
        return value, kind

    def SetValueEx(self, key, name, reserved, kind, value):
        self.last_set_type = kind
        self.values[name] = (value, kind)

    def DeleteValue(self, key, name):
        try:
            del self.values[name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc


def make_index(owners, entries, schema=2):
    payload = json.dumps({"schema": schema, "owners": owners, "entries": entries},
                         ensure_ascii=False, separators=(",", ":"))
    raw = ("window.CATALOG_NAME_INDEX = " + payload + ";").encode("utf-8")
    meta = {"schema": schema, "owners": len(owners), "rows": len(entries), "bytes": len(raw),
            "integrity": base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii")}
    return raw, meta


def make_catalog(rows, name_index=None, version="a" * 24):
    data = {"cache_version": version, "packages": [{"id": "p0026"}],
            "subpackages": [{"id": "p0026-s01", "pkg": "p0026"}], "file_index": {"count": rows}}
    if name_index is not None:
        data["name_index"] = name_index
    raw = ("window.CATALOG = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";").encode("utf-8")
    return raw, data


class LocalSmokeTests(unittest.TestCase):
    def test_local_environment_is_offline_and_scoped(self):
        with patch.dict(os.environ, {"RINGTONE_UPDATE": "1", "RINGTONE_FFMPEG_OFFLINE": "0",
                                     "_PYI_PARENT_PROCESS_LEVEL": "1", "RINGTONE_BROWSER": "chrome"}):
            env = smoke.build_env("isolated", local_only=True)
            self.assertEqual([env[key] for key in ("TMP", "TEMP", "LOCALAPPDATA")], ["isolated"] * 3)
            self.assertEqual(env["RINGTONE_UPDATE"], "0")
            self.assertEqual(env["RINGTONE_FFMPEG_OFFLINE"], "1")
            self.assertNotIn("_PYI_PARENT_PROCESS_LEVEL", env)
            self.assertNotIn("RINGTONE_BROWSER", env)
            self.assertEqual(os.environ["RINGTONE_UPDATE"], "1")
            self.assertEqual(smoke.build_env("normal")["RINGTONE_UPDATE"], "1")

    def test_local_run_skips_lan_and_registry_even_on_failure(self):
        # 模拟被测程序启动失败，仍须执行最后的 stop，不能进入完整模式的注册表恢复分支。
        with tempfile.TemporaryDirectory() as tmp, patch.object(smoke.paths, "DATA_DIR", tmp), \
                patch.object(smoke, "run_exe", return_value=(1, "", "")) as run, \
                patch.object(smoke, "http_get", return_value=(0, b"")), \
                patch.object(smoke, "port_open", return_value=False), \
                patch.object(smoke, "wait_until", return_value=False), \
                patch.object(smoke, "read_run_entry") as read, \
                patch.object(smoke, "write_run_entry") as write, \
                patch.object(smoke.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as stop, \
                patch.object(smoke, "RESULTS", []), redirect_stdout(io.StringIO()):
            self.assertEqual(smoke.main(["--local-only"]), 1)
            actions = [call.args[1] for call in run.call_args_list]
            self.assertFalse(any(args[:1] == ["lan"] for args in actions))
            self.assertEqual([a for a in actions if a[:1] == ["autostart"]], [["autostart", "status"]])
            read.assert_not_called()
            write.assert_not_called()
            self.assertEqual(stop.call_args.args[0][-1], "stop")
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_full_run_aborts_without_writes_when_run_key_read_fails(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(smoke, "read_run_entry",
                                                               side_effect=PermissionError("denied")), \
                patch.object(smoke, "write_run_entry") as write, \
                patch.object(smoke, "run_exe") as run, \
                patch.object(smoke, "RESULTS", []), redirect_stdout(io.StringIO()):
            exe = os.path.join(tmp, "RingtoneArchive.exe")
            Path(exe).write_bytes(b"x")
            self.assertEqual(smoke.main(["--exe", exe]), 1)
            run.assert_not_called()
            write.assert_not_called()

    # ---------- 注册表快照 ----------
    def test_registry_snapshot_distinguishes_missing_and_preserves_type(self):
        fake = FakeWinReg({"RingtoneArchiveCatalog": (r"%LOCALAPPDATA%\RingtoneArchive.exe --tray", 2)})
        with patch.dict(sys.modules, {"winreg": fake}):
            entry = smoke.read_run_entry()
            self.assertEqual(entry, ("present", r"%LOCALAPPDATA%\RingtoneArchive.exe --tray", 2))
            smoke.write_run_entry(("missing", None, None))
            self.assertEqual(smoke.read_run_entry(), ("missing", None, None))
            smoke.write_run_entry(entry)
            self.assertEqual(smoke.read_run_entry(), entry)
            self.assertEqual(fake.last_set_type, 2)

    def test_registry_read_failure_is_not_treated_as_missing(self):
        fake = FakeWinReg()
        fake.fail_query = PermissionError("denied")
        with patch.dict(sys.modules, {"winreg": fake}):
            with self.assertRaises(OSError):
                smoke.read_run_entry()
        fake = FakeWinReg()
        fake.fail_open = PermissionError("denied")
        with patch.dict(sys.modules, {"winreg": fake}):
            with self.assertRaises(OSError):
                smoke.read_run_entry()

    # ---------- 目录与索引校验 ----------
    def test_catalog_data_structure(self):
        raw, _data = make_catalog(2)
        data, version = smoke.validate_catalog_data(raw)
        self.assertEqual(data["file_index"]["count"], 2)
        self.assertEqual(version, "a" * 24)
        for bad in (b"window.OTHER = {};", b"window.CATALOG = [];",
                    b"window.CATALOG = " + json.dumps({"cache_version": "x", "packages": [1], "file_index": {"count": 1}}).encode() + b";",
                    b"window.CATALOG = " + json.dumps({"cache_version": "a" * 24, "packages": [], "file_index": {"count": 1}}).encode() + b";"):
            with self.subTest(bad=bad[:40]):
                with self.assertRaises(ValueError):
                    smoke.validate_catalog_data(bad)

    def test_small_library_name_index_passes_with_known_hits(self):
        raw, meta = make_index(["p0026", "p0026-s01"], [[0, "Alarm.ogg"], [1, "Cloud Ring.mp3"]])
        _raw_catalog, catalog = make_catalog(2, meta)
        result = smoke.validate_name_index(catalog, raw, expected_hits={"alarm": 1, "alarm cloud": 0})
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["owners"], 2)
        self.assertEqual(result["bytes"], len(raw))
        self.assertEqual(result["schema"], 2)
        with self.assertRaises(ValueError):
            smoke.validate_name_index(catalog, raw, expected_hits={"alarm": 2})

    def test_declared_schema_must_be_integer_two_even_with_consistent_digest(self):
        for schema in (1, 3, 2.0, "2", True):
            with self.subTest(schema=schema), self.assertRaisesRegex(ValueError, "schema"):
                raw, meta = make_index(["p0026"], [[0, "x"]], schema)
                smoke.validate_name_index(make_catalog(1, meta)[1], raw)
        raw, meta = make_index(["p0026"], [[0, "x"]])
        with self.assertRaisesRegex(ValueError, "schema"):
            smoke.validate_name_index(make_catalog(1, dict(meta, schema=2.0))[1], raw)
        with self.assertRaisesRegex(ValueError, "元数据"):
            smoke.validate_name_index({"name_index": None}, None)

    def test_all_owners_must_exist_even_when_not_referenced_by_a_row(self):
        for unknown in ("p9876", "p0026-s98"):
            raw, meta = make_index(["p0026", unknown], [[0, "x"]])
            with self.subTest(owner=unknown), self.assertRaisesRegex(ValueError, "owners"):
                smoke.validate_name_index(make_catalog(1, meta)[1], raw)

    def test_subpackage_must_belong_to_a_registered_and_indexed_parent(self):
        raw, meta = make_index(["p0026", "p0026-s01"], [[1, "x"]])
        for parent in (None, "p9876", "p0001"):
            catalog = make_catalog(1, meta)[1]
            catalog["packages"].append({"id": "p0001"})
            catalog["subpackages"][0]["pkg"] = parent
            with self.subTest(parent=parent), self.assertRaisesRegex(ValueError, "父包"):
                smoke.validate_name_index(catalog, raw)
        raw, meta = make_index(["p0026-s01"], [[0, "x"]])
        with self.assertRaisesRegex(ValueError, "父包"):
            smoke.validate_name_index(make_catalog(1, meta)[1], raw)

    def test_undeclared_index_is_skipped_for_old_library(self):
        raw, meta = make_index(["p0026"], [[0, "Alarm.ogg"]])
        _raw_catalog, catalog = make_catalog(1)
        self.assertIsNone(smoke.validate_name_index(catalog, None))
        with self.assertRaises(ValueError):
            smoke.validate_name_index(catalog, raw)

    def test_declared_index_missing_file_fails(self):
        _raw, meta = make_index(["p0026"], [[0, "Alarm.ogg"]])
        _raw_catalog, catalog = make_catalog(1, meta)
        with self.assertRaisesRegex(ValueError, "缺少 name_index.js"):
            smoke.validate_name_index(catalog, None)

    def test_declared_index_content_mismatch_fails(self):
        raw, meta = make_index(["p0026"], [[0, "Alarm.ogg"]])
        _raw_catalog, catalog = make_catalog(1, meta)
        for bad in (raw + b" ", raw.replace(b"Alarm.ogg", b"Other.ogg")):
            with self.subTest(size=len(bad)):
                with self.assertRaises(ValueError):
                    smoke.validate_name_index(catalog, bad)
        # 只改目录元数据中的摘要或字节数
        for key in ("integrity", "bytes", "rows", "owners", "schema"):
            broken = dict(meta)
            broken[key] = (broken[key] + 1) if isinstance(broken[key], int) else "AAAA"
            _raw_catalog, catalog = make_catalog(1, broken)
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    smoke.validate_name_index(catalog, raw)

    def test_row_structure_and_source_row_count_are_checked(self):
        raw, meta = make_index(["p0026"], [[0, "Alarm.ogg"]])
        _raw_catalog, catalog = make_catalog(1, meta)
        # 来源行数 file_index.count 与索引行数不一致
        _raw_catalog, wrong_source = make_catalog(2, meta)
        with self.assertRaisesRegex(ValueError, "来源行数"):
            smoke.validate_name_index(wrong_source, raw)
        for entries in ([[1, "Alarm.ogg"]], [[0, ""]], [["0", "Alarm.ogg"]], [[0, "Alarm.ogg", 1]]):
            bad_raw, bad_meta = make_index(["p0026"], entries)
            _raw_catalog, catalog = make_catalog(len(entries), bad_meta)
            with self.subTest(entries=entries):
                with self.assertRaises(ValueError):
                    smoke.validate_name_index(catalog, bad_raw)
        dup_raw, dup_meta = make_index(["p0026", "p0026"], [[0, "Alarm.ogg"], [1, "B.ogg"]])
        _raw_catalog, dup_catalog = make_catalog(2, dup_meta)
        with self.assertRaisesRegex(ValueError, "owners"):
            smoke.validate_name_index(dup_catalog, dup_raw)

    # ---------- 版本判定 ----------
    def test_version_problems_detects_self_consistent_wrong_version(self):
        self.assertEqual(smoke.version_problems("1.2.1", "1.2.1", "1.2.1", "1.2.1"), [])
        self.assertTrue(smoke.version_problems("1.2.0", "1.2.0", "1.2.1", "1.2.1"))
        self.assertTrue(smoke.version_problems("1.2.1", "1.2.1", "1.2.1", "1.2.0"))
        self.assertTrue(smoke.version_problems("1.2.1", "1.2.0", "1.2.1", "1.2.1"))
        self.assertTrue(smoke.version_problems("", "", "", ""))

    def test_resolve_expected_version_combines_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            os.makedirs(repo)
            inside_exe = os.path.join(repo, "dist", "RingtoneArchive", "RingtoneArchive.exe")
            with patch.object(smoke, "HERE", repo), \
                    patch.object(smoke, "read_repo_version", return_value="1.2.1"), \
                    patch.object(smoke, "read_manifest_version", return_value=""):
                target, problems, _sources = smoke.resolve_expected_version(inside_exe)
                self.assertEqual(target, "1.2.1")
                self.assertEqual(problems, [])
            with patch.object(smoke, "HERE", repo), \
                    patch.object(smoke, "read_repo_version", return_value="1.2.1"), \
                    patch.object(smoke, "read_manifest_version", return_value="1.2.0"):
                target, problems, _sources = smoke.resolve_expected_version(inside_exe)
                self.assertEqual(target, "1.2.1")
                self.assertTrue(problems)
            outside_exe = os.path.join(tmp, "installed", "RingtoneArchive", "RingtoneArchive.exe")
            with patch.object(smoke, "HERE", repo), \
                    patch.object(smoke, "read_repo_version", return_value="1.2.1"), \
                    patch.object(smoke, "read_manifest_version", return_value=""):
                target, problems, _sources = smoke.resolve_expected_version(outside_exe, "1.2.0")
                self.assertEqual(target, "1.2.0")
                self.assertEqual(problems, [])
                target, problems, _sources = smoke.resolve_expected_version(outside_exe)
                self.assertEqual(target, "1.2.1")
                self.assertEqual(problems, [])
            with patch.object(smoke, "HERE", repo), \
                    patch.object(smoke, "read_repo_version", return_value="1.2.1"), \
                    patch.object(smoke, "read_manifest_version", return_value="invalid"):
                _target, problems, _sources = smoke.resolve_expected_version(inside_exe)
                self.assertTrue(any("清单" in item for item in problems))
