"""用小型数据验证候选引用与日期取舍，不读取正式索引或 ZIP。"""
import json
from pathlib import Path
import tempfile
import unittest

from fixtures.service import ROOT
from tools import catalog_references as refs
from tools.legacy.build_split_supplement import keep_reviewed_hints


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.v = dict(p="p0012", sp=None, d="folder", n="theme.wav", s=45, e="wav", k="other")
        self.row = dict(self.v, k=None, sp="p0012-s04")
        self.entry = dict(id="demo", primary_index=0, versions=[self.v])
        self.charts = dict(entries=[self.entry], summary=dict(entries=1, versions=1))

    def write(self, name, data):
        (self.out / name).write_text(json.dumps(data), encoding="utf8")

    def read(self, **options):
        return refs.load(self.out, {"p0012"}, lambda pid: [self.row], **options)

    def test_fresh_library_and_previously_published_library(self):
        self.assertEqual(self.read(staged=True), ({}, {}))
        for field, filename in [("charts", "charts.json"), ("covers", "covers_map.json")]:
            (self.out / "catalog_data.js").write_text(
                "window.CATALOG = " + json.dumps({field: {"v": 1}}) + ";", encoding="utf8")
            with self.assertRaisesRegex(refs.InvalidReference, filename):
                self.read(staged=True)

    def test_exact_chart_references_and_normalized_empty_kind(self):
        self.write("charts.json", self.charts)
        self.assertEqual(self.read()[0], self.charts)
        with self.assertRaisesRegex(refs.InvalidReference, "匹配 2"):
            refs.load(self.out, {"p0012"}, lambda pid: [self.row, self.row])
        for field, value in (("p", "p0099"), ("d", "other"), ("n", "missing.wav"), ("s", 46),
                             ("sp", "p0012-s01"), ("e", "mp3"), ("k", "ringtone")):
            with self.subTest(key=field):
                self.entry["versions"] = [dict(self.v, **{field: value})]
                self.write("charts.json", self.charts)
                with self.assertRaisesRegex(refs.InvalidReference, "demo"):
                    self.read()

    def test_malformed_chart_structure_and_summaries(self):
        for data in ({"entries": [self.entry, self.entry]}, {"entries": [None]},
                     {"entries": [dict(self.entry, primary_index=1)]},
                     {"entries": [dict(self.entry, versions=[None])]},
                     dict(self.charts, summary={"versions": 2})):
            self.write("charts.json", data)
            with self.assertRaisesRegex(refs.InvalidReference, "charts.json"):
                self.read()

    def test_cover_missing_unsafe_truncated_or_broken(self):
        folder = self.out / "covers"
        folder.mkdir()
        cover = folder / "family-demo.webp"
        self.write("covers_map.json", {"families": {"Demo": cover.name}})
        with self.assertRaisesRegex(refs.InvalidReference, "封面缺失"):
            self.read()
        # 这里只测试容器和长度。图像解码属于生成器。
        header = b"RIFF" + (22).to_bytes(4, "little") + b"WEBPVP8 " + (10).to_bytes(4, "little")
        for bad in (b"", b"not-a-webp", header + bytes(9), header[:16] + bytes(14)):
            cover.write_bytes(bad)
            with self.assertRaisesRegex(refs.InvalidReference, "WebP"):
                self.read()
        cover.write_bytes(header + bytes(10))
        self.assertEqual(self.read()[1]["families"]["Demo"], cover.name)
        for invalid in ({"families": {"Demo": "../family-demo.webp"}}, {"brands": []},
                        {"packages": {"p0099": cover.name}}):
            self.write("covers_map.json", invalid)
            with self.assertRaisesRegex(refs.InvalidReference, "covers_map.json"):
                self.read()

    def test_parent_year_change_retains_hint_by_directory_not_ordinal(self):
        before = dict(id="p0012-s01", package="p0012", package_name="Demo", brand="Z", dir="A",
                      hint={"y": 2018, "c": "low", "src": "parent"}, audio_count=2, audio_bytes=55)
        changed = dict(before, id="p0012-s02", hint={"r": [2018, 2026], "c": "mid", "src": "parent"})
        new = dict(changed, id=before["id"], dir="B")
        with self.assertRaisesRegex(ValueError, "素材与年份"):
            keep_reviewed_hints([before], [dict(changed, audio_count=3)])
        review, = keep_reviewed_hints([before], [new, changed])
        self.assertEqual(review["id"], changed["id"])
        self.assertEqual(review["proposed"], new["hint"])
        self.assertEqual(changed["hint"], before["hint"])
        self.assertEqual(keep_reviewed_hints([changed], [changed]), [])
        explicit = dict(changed, year=2022, hint={"src": "explicit", "y": 2022})
        self.assertEqual(keep_reviewed_hints([before], [explicit]), [])
        self.assertEqual(explicit["hint"]["y"], 2022)
