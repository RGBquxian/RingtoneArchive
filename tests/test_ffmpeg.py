"""只用临时目录和内存中的 ZIP 数据，不联网、不执行组件。"""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from fixtures.service import ROOT
from tools import catalog_ffmpeg as ff

TEST_EXE = b"MZ" + b"test-only" * 128


def package(name=ff.MEMBER, content=TEST_EXE):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, content)
    return buf.getvalue()


class Response(io.BytesIO):
    status = 200

    def __init__(self, data, length=None, final=ff.DEFAULT_URL):
        super().__init__(data)
        self.headers = {"Content-Length": str(length)} if length is not None else {}
        self.final = final

    def geturl(self):
        return self.final


class ComponentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        work = Path(temp.name)
        for attr, path in (("DATA_DIR", work / "data"), ("APP_DIR", work / "app"), ("SITE_ROOT", work / "app")):
            self.enterContext(patch.object(ff.paths, attr, str(path)))
        self.enterContext(patch.dict(os.environ, RINGTONE_FFMPEG="", RINGTONE_FFMPEG_URL="",
                                    RINGTONE_FFMPEG_OFFLINE=""))
        self.enterContext(patch.object(ff.shutil, "which", return_value=None))
        self.enterContext(patch.dict("sys.modules", {"imageio_ffmpeg": None}))
        self.open = self.enterContext(patch.object(ff.urllib.request, "urlopen"))

    def fetch(self, data, *, reference=None, length=None, final=ff.DEFAULT_URL):
        reference = data if reference is None else reference
        with patch.object(ff, "ZIP_SHA256", hashlib.sha256(reference).hexdigest()), \
                patch.object(ff, "ZIP_SIZE", len(reference)), patch.object(ff, "MIN_EXE", 256):
            self.open.return_value = Response(data, length, final)
            return ff.download()

    def install(self):
        data = package()
        self.enterContext(patch.object(ff, "ZIP_SHA256", hashlib.sha256(data).hexdigest()))
        self.enterContext(patch.object(ff, "ZIP_SIZE", len(data)))
        self.enterContext(patch.object(ff, "MIN_EXE", 256))
        self.open.return_value = Response(data, len(data))
        result = ff.download()
        self.assertTrue(result["ok"], result)
        return Path(result["path"])

    def test_manual_copies_untouched_and_reversible(self):
        manual = [Path(d) / name for d in ff.paths.optional_ffmpeg_dirs()
                  for name in ("ffmpeg.exe", "bin/ffmpeg.exe")]
        for path in manual:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"user supplied")
        self.assertTrue(ff.status()["installed"])
        result = ff.remove()
        self.assertTrue(result["ok"])
        self.assertEqual(result["removed"], [])
        self.assertFalse(ff.status()["installed"])
        self.assertTrue(all(p.read_bytes() == b"user supplied" for p in manual))
        self.assertTrue(ff.enable()["ok"])
        self.assertTrue(ff.status()["installed"])
        self.open.assert_not_called()

    def test_download_receipt_and_owned_remove(self):
        path = self.install()
        info = ff.status()
        self.assertTrue(info["managed"])
        self.assertEqual(Path(info["path"]), path)
        self.assertEqual(path.read_bytes(), TEST_EXE)
        self.assertEqual(info["state"]["version"], ff.VERSION)
        self.assertEqual(info["state"]["sha256"], hashlib.sha256(TEST_EXE).hexdigest())
        self.assertTrue(ff.download()["already"])
        self.open.assert_called_once()
        self.assertEqual(ff.remove()["removed"], [str(path)])
        self.assertFalse(path.exists())
        self.assertFalse(ff._state_file().exists())

    def test_same_size_tamper_and_environment_alias_rejected(self):
        path = self.install()
        original = path.stat()
        changed = TEST_EXE[:-1] + b"?"
        path.write_bytes(changed)
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        with patch.dict(os.environ, RINGTONE_FFMPEG=str(path)):
            self.assertFalse(ff.status()["installed"])
        self.assertFalse(ff.remove()["ok"])
        self.assertFalse(ff.download()["ok"])
        self.assertEqual(path.read_bytes(), changed)
        self.open.assert_called_once()

    def test_foreign_receipt_and_existing_file_never_overwritten(self):
        path = self.install()
        receipt = ff._state_file()
        other = path.parent.parent.parent / "user.exe"
        other.write_bytes(TEST_EXE)
        state = json.loads(receipt.read_text(encoding="utf-8"))
        state["path"] = str(other)
        receipt.write_text(json.dumps(state), encoding="utf-8")
        for _ in range(2):
            self.assertFalse(ff.remove()["ok"])
            self.assertFalse(ff.download()["ok"])
            self.assertTrue(path.is_file() and other.is_file())
            receipt.unlink(missing_ok=True)

    def test_bad_digest_length_https_and_member_rejected(self):
        valid = package()
        for params in (dict(data=valid[:-1], reference=valid),
                       dict(data=valid + b"?", reference=valid),
                       dict(data=valid, length=len(valid) + 1),
                       dict(data=valid, final="http://invalid.test/payload.zip"),
                       dict(data=b"?" + valid[1:], reference=valid),
                       dict(data=package("other/ffmpeg.exe")),
                       dict(data=package("../" + ff.MEMBER)),
                       dict(data=package(content=b"MZ")),
                       dict(data=package(content=b"not windows" * 300))):
            self.assertFalse(self.fetch(**params)["ok"])
            self.assertFalse(ff._dir().exists())
        with patch.dict(os.environ, RINGTONE_FFMPEG_OFFLINE="1"):
            self.open.reset_mock()
            self.assertFalse(ff.download()["ok"])
            self.open.assert_not_called()

    def test_receipt_failure_cannot_commit_binary(self):
        with patch.object(ff.access, "write_record", side_effect=OSError("read-only")):
            self.assertFalse(self.fetch(package())["ok"])
        self.assertFalse(ff._dir().exists())
        self.assertFalse(list(ff._base().glob("stage-*")))
