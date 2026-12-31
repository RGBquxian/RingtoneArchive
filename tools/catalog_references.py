"""目录构建与验收共用的可选资料校验。仅查询榜单引用的包，不展开音频。"""
from collections import defaultdict
import json
import os
from pathlib import Path

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths


class InvalidReference(ValueError):
    """已有补充资料损坏或引用不再可用，需要保留候选供人工检查。"""


REVIEW_EXIT = 3


def _read(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise InvalidReference(f"{path.name} 不能检查：{exc}") from exc
    try:
        if path.resolve() != path.absolute() or not path.is_file():
            raise InvalidReference(f"{path.name} 不是本目录的普通文件")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InvalidReference(f"{path.name} 读取失败：{exc}") from exc
    if not isinstance(data, dict) or not data:
        raise InvalidReference(f"{path.name} 应为非空对象")
    return data


def _check_charts(charts, packages, rows_for):
    entries = charts.get("entries")
    if not isinstance(entries, list) or not entries:
        raise InvalidReference("charts.json 缺少榜单条目")
    ids, wanted = set(), defaultdict(list)
    for i, item in enumerate(entries, 1):
        key = item.get("id") if isinstance(item, dict) else None
        if not isinstance(key, str) or not key.strip() or key in ids:
            raise InvalidReference(f"charts.json 第 {i} 个条目 ID 无效或重复")
        ids.add(key)
        versions = item.get("versions")
        main = item.get("primary_index", 0)
        if (not isinstance(versions, list) or not versions or type(main) is not int
                or not 0 <= main < len(versions)):
            raise InvalidReference(f"charts.json {key} 版本列表或主版本序号无效")
        for n, v in enumerate(versions, 1):
            where = f"charts.json {key} 第 {n} 个版本"
            pid = v.get("p") if isinstance(v, dict) else None
            if not isinstance(pid, str) or pid not in packages:
                raise InvalidReference(f"{where} 引用不存在的包 {pid!r}")
            if (not isinstance(v.get("n"), str) or not v["n"]
                    or not isinstance(v.get("d"), str) or not isinstance(v.get("e"), str)
                    or type(v.get("s")) is not int or v["s"] < 0):
                raise InvalidReference(f"{where} 文件字段无效")
            wanted[pid].append((v, where))

    counts = {"entries": len(ids), "versions": sum(map(len, wanted.values()))}
    summary = charts.get("summary", {})
    if not isinstance(summary, dict) or any(summary.get(k, v) != v for k, v in counts.items()):
        raise InvalidReference("charts.json 榜单汇总与条目或版本数量不符")
    for pid, versions in wanted.items():
        members = defaultdict(list)
        for row in rows_for(pid):
            members[row["d"], row["n"]].append(row)
        for v, where in versions:
            label = f"{where} {pid} {v['d']}/{v['n']}"
            matches = members[v["d"], v["n"]]
            if len(matches) != 1:
                raise InvalidReference(f"{label} 匹配 {len(matches)} 条音频，须唯一")
            row = matches[0]
            # build_charts 用原始文件行，补充拆包会给原本无子包的行加上 sp。
            if (v["s"] != row["s"] or v["e"] != row["e"]
                    or (v.get("sp") is not None and v["sp"] != row.get("sp"))
                    or (v.get("k") or "other") != (row.get("k") or "other")):
                raise InvalidReference(f"{label} 大小、格式、子包或类型已变化")


def _check_covers(directory, covers, packages):
    files = set()
    for group in ("families", "brands", "kinds", "packages"):
        mapping = covers.get(group, {})
        if not isinstance(mapping, dict):
            raise InvalidReference(f"covers_map.json 的 {group} 不是映射")
        for key, name in mapping.items():
            if group == "packages" and key not in packages:
                raise InvalidReference(f"covers_map.json 引用不存在的包 {key}")
            if not key or not isinstance(name, str) or not paths.is_site_asset("covers/" + name):
                raise InvalidReference(f"covers_map.json {group} 的封面文件名无效：{name!r}")
            files.add(name)
    if not files:
        raise InvalidReference("covers_map.json 缺少封面映射")
    for name in sorted(files):
        path = paths.public_asset(directory, "covers/" + name)
        if not path:
            raise InvalidReference(f"covers_map.json 封面缺失或不可访问：{name}")
        try:
            with open(path, "rb") as f:
                head = f.read(20)
                size = os.fstat(f.fileno()).st_size
        except OSError as exc:
            raise InvalidReference(f"covers_map.json 无法读取 {name}：{exc}") from exc
        # 仅校验容器头和长度，不要求校验环境安装 Pillow。
        chunk = int.from_bytes(head[16:20], "little")
        if (len(head) < 20 or head[:4] != b"RIFF" or head[8:12] != b"WEBP"
                or head[12:16] not in (b"VP8 ", b"VP8L", b"VP8X")
                or int.from_bytes(head[4:8], "little") + 8 != size or not 0 < chunk <= size - 20):
            raise InvalidReference(f"covers_map.json WebP 文件头或长度无效：{name}")


def load(directory, packages, rows_for, *, published=None, staged=False):
    """无配套资料时允许空目录视图。已发布的内容须与同目录两张源表一致。"""
    directory = Path(directory)
    charts = _read(directory / "charts.json")
    covers = _read(directory / "covers_map.json")
    if charts is not None:
        _check_charts(charts, packages, rows_for)
    if covers is not None:
        _check_covers(directory, covers, packages)
    # 入库继承旧目录时，缺失原有源表不应意外清空网页。新库没有资料时仍可独立创建。
    prior = directory / "catalog_data.js"
    if staged and (charts is None or covers is None) and prior.is_file():
        try:
            raw = prior.read_text(encoding="utf-8-sig").strip()
            old = json.loads(raw.removeprefix("window.CATALOG = ").removesuffix(";"))
            if not isinstance(old, dict):
                raise ValueError("不是目录对象")
        except (OSError, ValueError) as exc:
            raise InvalidReference(f"无法核对旧 catalog_data.js 的可选资料：{exc}") from exc
        if charts is None and old.get("charts"):
            raise InvalidReference("原目录已有榜单，缺少 charts.json")
        if covers is None and old.get("covers"):
            raise InvalidReference("原目录已有封面映射，缺少 covers_map.json")
    if published is not None:
        for key, value, filename in (("charts", charts, "charts.json"), ("covers", covers, "covers_map.json")):
            if published.get(key, {}) != (value or {}):
                raise InvalidReference(f"catalog_data.js 的 {key} 与 {filename} 不一致或源表缺失")
    return charts or {}, covers or {}
