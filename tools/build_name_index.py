# -*- coding: utf-8 -*-
"""生成可选的全库文件名索引（schema 2：统一归属字典）。

归属与最终分片一致：未归入子包的行记整包 ID，已归入子包的行记子包 ID。
整站构建（build_catalog.py）直接使用 assign_subpackages() 处理后的 files_by_pkg；
单独运行本脚本时读取最终分片 files/pXXXX.js，确保与页面实际浏览的分片一致。

输出内容：window.CATALOG_NAME_INDEX = {"schema":2,"owners":[...],"entries":[[归属下标,文件名],...]};
- owners：排序后的全部整包 ID，后接排序后的全部子包 ID（仅包含实际有文件行的子包）
- entries：按包号、包内分片顺序；文件名保留原大小写，搜索时由前端转小写比较

用法：
  python tools/build_name_index.py --index-dir index --out <路径>/name_index.js
  python tools/build_name_index.py --index-dir index --out <路径>/name_index.js --check
"""
import argparse
import base64
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

SCHEMA = 2
PKG_RE = re.compile(r"p[0-9]{4,}\Z")
SUB_RE = re.compile(r"p[0-9]{4,}-s[0-9]+\Z")
SHARD_PREFIX = "window.CATALOG_FILES=window.CATALOG_FILES||{};window.CATALOG_FILES[%s]="


def _validate_rows(pid, rows):
    """校验一个包的文件行，返回规范化后的 (归属 ID, 文件名) 列表。"""
    if not isinstance(pid, str) or not PKG_RE.match(pid):
        raise ValueError("包号无效：%r" % (pid,))
    if not isinstance(rows, list):
        raise ValueError("包 %s 的文件清单不是数组" % pid)
    result = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError("包 %s 第 %d 行不是对象" % (pid, index))
        name = row.get("n")
        if not isinstance(name, str) or not name:
            raise ValueError("包 %s 第 %d 行文件名无效：%r" % (pid, index, name))
        owner = pid
        sp = row.get("sp")
        if sp not in (None, ""):
            if not isinstance(sp, str) or not SUB_RE.match(sp) or not sp.startswith(pid + "-"):
                raise ValueError("包 %s 第 %d 行子包归属无效：%r" % (pid, index, sp))
            owner = sp
        result.append((owner, name))
    return result


def build_from_rows(files_by_pkg):
    """由最终归属数据生成 schema 2 索引；build_catalog 与独立 CLI 共用。"""
    if not isinstance(files_by_pkg, dict) or not files_by_pkg:
        raise ValueError("没有可生成索引的文件行")
    packages = sorted(files_by_pkg)
    rows_by_owner = []
    subs = set()
    for pid in packages:
        for owner, name in _validate_rows(pid, files_by_pkg[pid]):
            rows_by_owner.append((owner, name))
            if owner != pid:
                subs.add(owner)
    owners = packages + sorted(subs)
    order = {owner: index for index, owner in enumerate(owners)}
    entries = [[order[owner], name] for owner, name in rows_by_owner]
    return {"schema": SCHEMA, "owners": owners, "entries": entries}


def read_shards(index_dir):
    """读取最终分片，返回 {包号: 行列表}；分片顺序即页面实际顺序。"""
    folder = os.path.join(index_dir, "files")
    if not os.path.isdir(folder):
        raise ValueError("缺少最终分片目录：%s（请先运行 build_catalog.py）" % folder)
    result = {}
    for entry in sorted(os.listdir(folder)):
        if not entry.endswith(".js"):
            continue
        pid = entry[:-3]
        if not PKG_RE.match(pid):
            continue
        source = os.path.join(folder, entry)
        try:
            with open(source, encoding="utf-8") as fh:
                raw = fh.read()
        except OSError as exc:
            raise ValueError("无法读取分片 %s：%s" % (entry, exc))
        prefix = SHARD_PREFIX % json.dumps(pid)
        if not raw.startswith(prefix):
            raise ValueError("分片格式无效：%s" % entry)
        body = raw[len(prefix):].rstrip()
        if not body.endswith(";"):
            raise ValueError("分片缺少结束符：%s" % entry)
        try:
            rows = json.loads(body[:-1])
        except ValueError as exc:
            raise ValueError("分片不是合法 JSON：%s（%s）" % (entry, exc))
        if not isinstance(rows, list):
            raise ValueError("分片内容不是数组：%s" % entry)
        for row in rows:
            if isinstance(row, dict) and row.get("p") not in (None, pid):
                raise ValueError("分片 %s 含其他包的行：%r" % (entry, row.get("p")))
        result[pid] = rows
    if not result:
        raise ValueError("没有可用的最终分片：%s" % folder)
    return result


def build(index_dir):
    return build_from_rows(read_shards(index_dir))


def render(payload):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return ("window.CATALOG_NAME_INDEX = " + body + ";\n").encode("utf-8")


def describe(payload, content):
    """写入 catalog_data 的索引元数据：schema、归属数、行数、字节数与摘要。"""
    return {
        "schema": payload["schema"],
        "owners": len(payload["owners"]),
        "rows": len(payload["entries"]),
        "bytes": len(content),
        "integrity": base64.b64encode(hashlib.sha256(content).digest()).decode("ascii"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成可选的全库文件名索引（schema 2）")
    paths.add_arguments(parser)
    parser.add_argument("--out", default="", help="输出 JS 路径；默认写入 <索引目录>/name_index.js")
    parser.add_argument("--check", action="store_true", help="只核对已输出的文件与当前最终分片是否一致")
    args = parser.parse_args(argv)
    out = args.out or os.path.join(args.index_dir, "name_index.js")
    try:
        payload = build(args.index_dir)
        content = render(payload)
    except (OSError, ValueError) as exc:
        print("文件名索引生成失败：%s" % exc, file=sys.stderr)
        return 1
    if args.check:
        try:
            with open(out, "rb") as fh:
                existing = fh.read()
        except OSError:
            existing = None
        if existing != content:
            print("文件名索引已过期或缺失：%s" % out, file=sys.stderr)
            return 1
    else:
        target = Path(os.path.abspath(out))
        target.parent.mkdir(parents=True, exist_ok=True)
        # 同目录唯一临时文件，避免并发生成互相覆盖。
        tmp = tempfile.NamedTemporaryFile(dir=target.parent, prefix="catalog-", suffix=".tmp", delete=False)
        try:
            with tmp:
                tmp.write(content)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, target)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    meta = describe(payload, content)
    meta.update({"schema": payload["schema"], "out": out})
    print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
