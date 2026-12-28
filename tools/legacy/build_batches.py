# -*- coding: utf-8 -*-
"""suspect_bundle 待核条目 → 按品牌分批的工作单（可重复运行）。

输入：index/entry_audit.json（清单元数据）、index/catalog_data.js（包信息）
逻辑：
  1) 取 tag 含 suspect_bundle 的条目（当前 173 条，全部为包级）；
  2) 用 BRAND_ALIAS 把零散品牌归并到「批次组」，每组 20–30 条最宜；
  3) 已核实（出现在 year_quality_overrides.json）的条目不再进批次；
  4) 输出 index/batch/batch_<组>.json + 汇总 index/batch/index.md。
每批记录含 id/name/entry 值/别名提示/推断线索（包内音频数、OS 名），便于逐条核实。
"""
import os, json, re, collections

if __package__:
    from ._config import paths
else:
    from _config import paths

# 品牌归并：把长尾品牌并到可核查的批次组
GROUPS = [
    ("01_三星", ["三星"]),
    ("02_荣耀华为", ["荣耀", "华为", "腾讯"]),
    ("03_OPPO系", ["OPPO＆真我", "一加"]),
    ("04_vivo", ["vivo", "iQOO"]),
    ("05_小米系", ["小米"]),
    ("06_传音系", ["传音"]),
    ("07_老牌国产", ["酷派", "金立", "海信", "海尔", "波导", "天语", "朵唯", "欧新",
                     "酷比", "亿通", "万利达", "天时达", "鑫时通", "卡美欧", "大Q",
                     "国美", "中兴", "中国移动", "步步高教育", "美图", "魅族", "努比亚",
                     "天珑", "庚Phone", "菠萝", "京崎", "联想", "摩托罗拉"]),
    ("08_韩系泛泰", ["泛泰", "LG"]),
    ("09_日系", ["京瓷", "富士通", "索尼", "NEC", "软银", "任天堂"]),
    ("10_印非中东", ["Micromax", "Celkon", "Leagoo", "Infinix", "itel", "Symphony",
                     "QMobile", "Walton", "Yezz", "GFive", "Explay", "NGM", "Vestel",
                     "WAO", "Rage", "Senseit", "Unihertz", "Elephone", "Mudita",
                     "Bmobile", "Ziox", "Benco", "Axioo", "Freetel", "ROKiT", "NIU",
                     "ivvi", "BenQ", "Acer", "华硕＆ROG", "纬图", "雷蛇", "沃达丰",
                     "AT&T", "Skypephone"]),
    ("11_系统与软件", ["▲ 特1：去除原生铃声的系统", "Linux发行版"]),
]

# 品牌名在 catalog 中的实际写法可能与上面不同，做一次模糊匹配
def group_of(brand):
    b = brand or ""
    for g, keys in GROUPS:
        for k in keys:
            if b == k or (k and k in b):
                return g
    return "99_其他"


def load_catalog(OUT):
    with open(os.path.join(OUT, "catalog_data.js"), encoding="utf-8") as f:
        t = f.read()
    return json.loads(t[t.index("{"):].rstrip().rstrip(";"))


def main(argv=None):
    OUT = paths.parse_paths("按所选目录的 catalog_data.js 生成核查清单", argv).index_dir
    cat = load_catalog(OUT)
    pk = {p["id"]: p for p in cat["packages"]}
    BDIR = os.path.join(OUT, "batch")
    audit = paths.read_json(os.path.join(OUT, "entry_audit.json"))
    ov = paths.read_json(os.path.join(paths.SITE_ROOT, "tools", "year_quality_overrides.json"))
    sus = [it for it in audit["items"] if "suspect_bundle" in it["tags"]]

    buckets = collections.OrderedDict((g, []) for g, _ in GROUPS)
    buckets["99_其他"] = []
    for it in sus:
        p = pk.get(it["id"], {})
        if it["id"] in ov:
            continue
        row = {
            "id": it["id"],
            "name": it["name"],
            "brand": p.get("brand", ""),
            "entry_year": it["y"],
            "entry_date": it["entry_date"],
            "audio": p.get("audio"),
            "os": " ".join(x for x in [p.get("os_family") or "", p.get("os_version") or ""] if x).strip(),
            "folders": (p.get("folders") or [])[:3],
            "checked": None,      # 核实后填 {"y":…, "c":…, "src":…, "ev":…}
        }
        buckets.setdefault(group_of(p.get("brand")), []).append(row)

    os.makedirs(BDIR, exist_ok=True)
    # 清理上一轮遗留的批次文件（避免已核完的分组仍显示旧清单）
    for fn in os.listdir(BDIR):
        if fn.startswith("batch_") and fn.endswith(".json"):
            os.remove(os.path.join(BDIR, fn))
    lines = ["# suspect_bundle 分批工作单", "",
             f"待核总数 {sum(len(v) for v in buckets.values())} 条（已修正的已剔除）", "",
             "| 批次 | 条数 | 说明 |", "|---|---|---|"]
    for g, rows in buckets.items():
        if not rows:
            continue
        rows.sort(key=lambda r: (r["name"] or ""))
        doc = {"batch": g, "count": len(rows),
               "howto": "逐条查 GSMArena / 中关村在线，把结论写进 checked（y 或 r、c、src、ev）"}
        doc["items"] = rows
        with open(os.path.join(BDIR, f"batch_{g}.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        lines.append(f"| {g} | {len(rows)} | {rows[0]['brand']} 等 |")
    with open(os.path.join(BDIR, "index.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
