# -*- coding: utf-8 -*-
"""近重复包「成员独有音频」只读清单与迁移包生成器（清单第 4 项 / 承接第 19 项）。

口径与旧索引器 build_index.py 完全一致：
  - 音频扩展名 = 旧索引器 AUDIO_EXT；忽略 __MACOSX / .DS_Store / Thumbs.db / Desktop.ini；
  - 文件名按 decode_zip_filename 还原编码（不改 zip）；
  - 内容指纹 = zip 中央目录 CRC32 + 文件字节数（比对阶段不解压音频，只在写迁移包时读取字节）。

用法：
  python tools/catalog_fp.py plan [--root "D:\\铃声音效合集"] [--group g05]
      只读，输出独有音频清单 JSON 到 stdout（不改任何文件）。
  python tools/catalog_fp.py export --out DIR [--root ...] [--group g05]
      只读原始合集，为有独有音频的成员生成「迁移包」zip = 代表包全部条目 + 成员独有音频，
      另有 migration_export_report.json / 迁移单.md。不写入 D:\\铃声音效合集，不改旧索引/本工作区索引。

迁移包只是候选新 zip，由用户人工核对后自行替换代表包并重建索引（见导出的迁移单）。
同名但内容与代表包不同的独有音频在迁移包里改名为 `<原名>__from_<成员包id>.<原扩展名>`，保留原扩展名以便继续识别播放。
"""
import argparse
import datetime
import json
import os
import posixpath
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD_INDEX = r"C:\Users\Lenovo\WorkBuddy\2026-12-21-16-35-19\index\index.json"

# 与旧索引器一致的音频扩展名 / 垃圾文件名（复制常量，不 import 旧模块的副作用）
AUDIO_EXT = {
    ".ogg", ".wav", ".mp3", ".opus", ".mid", ".midi", ".m4a", ".aac", ".flac",
    ".amr", ".oga", ".wma", ".aif", ".aiff", ".mka", ".imy", ".3gp", ".m4r",
    ".mmf", ".qcp", ".ape", ".pmd", ".mxmf",
}
JUNK = {"__macosx", ".ds_store", "thumbs.db", "desktop.ini"}


def decode_name(info):
    """还原未设 UTF-8 标志、被 zipfile 按 cp437 解码的 GBK/UTF-8 文件名（与旧索引器一致）。"""
    name = info.filename
    if info.flag_bits & 0x800:
        return name, False
    try:
        raw = name.encode("cp437")
    except UnicodeEncodeError:
        return name, False
    if all(b < 0x80 for b in raw):
        return name, False

    def plausible(s):
        hi = [c for c in s if ord(c) >= 128]
        if not hi:
            return False
        ok = sum(1 for c in hi
                 if (0x4E00 <= ord(c) <= 0x9FFF) or (0x3400 <= ord(c) <= 0x4DBF)
                 or (0x3000 <= ord(c) <= 0x303F) or (0xFF00 <= ord(c) <= 0xFFEF)
                 or (0x3040 <= ord(c) <= 0x30FF) or (0xAC00 <= ord(c) <= 0xD7AF))
        return ok >= len(hi) * 0.5

    try:
        cand = raw.decode("utf-8")
        if cand != name and not any(ord(c) < 32 for c in cand) and plausible(cand):
            return cand, True
    except UnicodeDecodeError:
        pass
    for enc in ("gb18030", "shift_jis", "euc-kr", "big5"):
        try:
            cand = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if cand != name and plausible(cand):
            return cand, True
    return name, False


def zip_audio_entries(zpath):
    """只读 zip 中央目录，返回音频条目列表：[(norm_path, display_name, info)]。"""
    out = []
    with zipfile.ZipFile(zpath) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            iname, _fixed = decode_name(info)
            iname = iname.replace("\\", "/")
            base = iname.rsplit("/", 1)[-1]
            low = iname.lower()
            if "__macosx" in low or base.lower() in JUNK:
                continue
            ext = os.path.splitext(base)[1].lower()
            if ext not in AUDIO_EXT:
                continue
            out.append((posixpath.normpath(iname).lstrip("/"), iname, info))
    return out


def load_index():
    idx = json.load(open(OLD_INDEX, encoding="utf-8"))
    root = idx.get("meta", {}).get("source_root") or r"D:\铃声音效合集"
    # 第 22 项（素材库路径可配置）：library.json 里设置了素材库目录时覆盖索引默认（--root 仍可显式指定）
    try:
        if os.path.join(HERE, "tools") not in sys.path:
            sys.path.insert(0, os.path.join(HERE, "tools"))
        import catalog_library
        root = catalog_library.configured_or_none() or root
    except Exception:
        pass
    return idx, root


def build_plan(idx, root, only_group=""):
    pkgs = {p["id"]: p for p in idx.get("packages", [])}
    groups = []
    for g in idx.get("dup_groups", []):
        if only_group and g["id"] != only_group:
            continue
        prim = pkgs.get(g["primary"])
        if not prim:
            continue
        prim_zip = os.path.join(root, prim["path"])
        prim_entries = zip_audio_entries(prim_zip) if os.path.isfile(prim_zip) else []
        prim_fps = set((info.CRC, info.file_size) for _p, _n, info in prim_entries)
        prim_paths = {}
        for p, _n, info in prim_entries:
            prim_paths.setdefault(p, (info.CRC, info.file_size))
        members = []
        for mid in g.get("members", []):
            if mid == g["primary"]:
                continue
            mp = pkgs.get(mid)
            if not mp:
                continue
            mz = os.path.join(root, mp["path"])
            if not os.path.isfile(mz):
                continue
            entries = zip_audio_entries(mz)
            only, same_path = [], 0
            for p, nm, info in entries:
                fp = (info.CRC, info.file_size)
                if fp in prim_fps:
                    continue
                conflict = prim_paths.get(p)
                is_conflict = conflict is not None and conflict != fp
                if is_conflict:
                    same_path += 1
                only.append({
                    "path": p, "name": nm.rsplit("/", 1)[-1], "crc32": info.CRC, "size": info.file_size,
                    "ext": os.path.splitext(nm)[1].lstrip(".").lower(),
                    "same_path_conflict": bool(is_conflict),
                })
            only.sort(key=lambda x: x["path"])
            members.append({
                "id": mid, "name": mp.get("name", mid), "path": mp.get("path", ""),
                "size_bytes": mp.get("size_bytes", 0), "audio": mp.get("audio_count", 0),
                "audio_unique": mp.get("audio_unique", 0), "dup_intra": mp.get("dup_intra", 0),
                "unique_only": len(only), "unique_only_bytes": sum(x["size"] for x in only),
                "same_path_conflict": same_path, "files": only,
            })
        primary = {
            "id": prim["id"], "name": prim.get("name", prim["id"]), "path": prim.get("path", ""),
            "size_bytes": prim.get("size_bytes", 0), "audio": prim.get("audio_count", 0),
            "audio_unique": prim.get("audio_unique", 0), "dup_intra": prim.get("dup_intra", 0),
        }
        groups.append({
            "id": g["id"], "primary": primary, "similarity": g.get("min_jaccard", 0),
            "names": g.get("names", []), "members": members,
            "member_unique_only": sum(m["unique_only"] for m in members),
            "conflicts": sum(m["same_path_conflict"] for m in members),
        })
    return {
        "app": "铃声档案馆", "kind": "catalogDupMigrationPlan",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "index_generated_at": idx.get("meta", {}).get("generated_at", ""),
        "source_root": root, "readonly": True,
        "summary": {
            "groups": len(groups),
            "members": sum(len(g["members"]) for g in groups),
            "members_with_unique": sum(1 for g in groups for m in g["members"] if m["unique_only"] > 0),
            "unique_only": sum(g["member_unique_only"] for g in groups),
            "unique_only_bytes": sum(m["unique_only_bytes"] for g in groups for m in g["members"]),
            "conflicts": sum(g["conflicts"] for g in groups),
        },
        "groups": groups,
    }


def write_migration_zip(g, m, root, out_dir):
    """生成「代表包 + 成员独有音频」迁移 zip；与代表包同名但内容不同的独有音频改名保留。"""
    prim_zip = os.path.join(root, g["primary"]["path"])
    mem_zip = os.path.join(root, m["path"])
    dest = os.path.join(out_dir, "merge_%s_%s_into_%s.zip" % (g["id"], m["id"], g["primary"]["id"]))
    renamed = []
    with zipfile.ZipFile(prim_zip) as pz, zipfile.ZipFile(mem_zip) as mz, zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as oz:
        prim_norm = set()
        for info in pz.infolist():
            if info.is_dir():
                continue
            nm, _fx = decode_name(info)
            nm = nm.replace("\\", "/")
            prim_norm.add(nm)
            data = pz.read(info)
            zi = zipfile.ZipInfo(nm, date_time=info.date_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            zi.flag_bits = 0x800 if (info.flag_bits & 0x800 or not nm.isascii()) else info.flag_bits
            oz.writestr(zi, data)
        mem_by_norm = {}
        for info in mz.infolist():
            if info.is_dir():
                continue
            nm, _fx = decode_name(info)
            nm = nm.replace("\\", "/")
            key = posixpath.normpath(nm).lstrip("/")
            mem_by_norm.setdefault(key, (nm, info))
        for f in m["files"]:
            nm, info = mem_by_norm.get(f["path"], (None, None))
            if info is None:
                continue
            target = nm
            if target in prim_norm:
                target = nm + "__from_" + m["id"] + os.path.splitext(nm)[1]
                renamed.append({"member": m["id"], "primary": g["primary"]["id"], "path": f["path"], "as": target, "why": "与代表包同名但内容不同"})
            data = mz.read(info)
            zi = zipfile.ZipInfo(target, date_time=info.date_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            zi.flag_bits = 0x800 if (not target.isascii()) else info.flag_bits
            oz.writestr(zi, data)
    return dest, renamed


def migration_markdown(plan, report, out_dir):
    L = []
    L.append("# 系统铃声档案馆 · 近重复成员独有音频迁移单")
    L.append("")
    L.append("- 生成时间：" + report["generated_at"] + "（本机时间）")
    L.append("- 索引生成时间：" + plan.get("index_generated_at", ""))
    L.append("- 迁移包目录：`" + out_dir + "`")
    L.append("- **只读生成**：原始合集 `D:\\铃声音效合集` 未被修改；迁移包是候选新 zip，需人工核对后再替换代表包并重建索引。")
    L.append("")
    L.append("## 一、摘要")
    L.append("")
    s = plan["summary"]
    L.append("- 近重复组 " + str(s["groups"]) + " 组，非代表成员 " + str(s["members"]) + " 个；其中 **" + str(s["members_with_unique"]) + " 个成员** 有代表包未覆盖的独有音频，共 **" + str(s["unique_only"]) + "** 个（" + str(s["unique_only_bytes"]) + " 字节）。")
    L.append("- 同名不同内容的路径冲突 **" + str(s["conflicts"]) + "** 处：迁移包内改名为 `<原名>__from_<成员包id>.<原扩展名>` 保留，不覆盖代表包同名文件。")
    L.append("")
    L.append("## 二、迁移包清单")
    L.append("")
    L.append("| 组 | 代表包（保留） | 成员包（待合并移除） | 独有音频 | 独有字节 | 冲突 | 迁移包 | 迁移包大小 |")
    L.append("|---|---|---|---:|---:|---:|---|---:|")
    for z in report["zips"]:
        L.append("| " + z["group"] + " | " + z["primary"] + " " + z["primary_name"] + " | " + z["member"] + " " + z["member_name"] + " | " + str(z["added_files"]) + " | " + str(z["added_bytes"]) + " | " + str(len(z["renamed"])) + " | `" + z["zip"] + "` | " + str(z["bytes"]) + " |")
    L.append("")
    L.append("## 三、无需迁移的成员（独有音频 0，可直接按合并清单移除）")
    L.append("")
    none = [m for g in plan["groups"] for m in g["members"] if m["unique_only"] == 0]
    if none:
        for m in none:
            L.append("- " + m["id"] + " " + m["name"] + "（" + m["path"] + "）")
    else:
        L.append("- 无")
    L.append("")
    L.append("## 四、独有音频明细")
    L.append("")
    for g in plan["groups"]:
        for m in g["members"]:
            if not m["files"]:
                continue
            L.append("### " + g["id"] + " · " + m["id"] + " " + m["name"] + " → 迁移入 " + g["primary"]["id"] + " " + g["primary"]["name"])
            L.append("")
            L.append("| 路径 | 字节 | CRC32 | 冲突 |")
            L.append("|---|---:|---|---|")
            for f in m["files"]:
                L.append("| `" + f["path"] + "` | " + str(f["size"]) + " | " + str(f["crc32"]) + " | " + ("同名不同内容，迁移包改名" if f["same_path_conflict"] else "—") + " |")
            L.append("")
    L.append("## 五、执行步骤（人工）")
    L.append("")
    L.append("1. 生成迁移包：`python tools/catalog_fp.py export --out \"<目录>\"`（本单已生成）；核对 `migration_export_report.json`。")
    L.append("2. 抽查：用压缩工具打开迁移包，确认条目数 = 代表包条目数 + 独有音频数，且 `__from_` 改名文件存在。")
    L.append("3. 替换代表包：把迁移包重命名/复制为对应代表包的原始路径（如 `" + (plan["groups"][0]["primary"]["path"] if plan["groups"] else "") + "` 这类路径），旧代表包先另存备份。")
    L.append("4. 重建索引：按入库流程运行 `python tools/import_package.py --replace ...` 或旧索引器 + `tools/build_catalog.py`、`tools/validate_catalog.py`，确认新代表包的 `audio_unique` = 旧值 + 独有音频数。")
    L.append("5. 移除成员包：确认新代表包可试听、文件清单齐全后，再把成员包移出合集并重建索引。")
    L.append("")
    L.append("> 本工具不改动原始合集、旧索引与本工作区索引；如不放心，可先在副本目录用 `--root` 参数试验。")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="近重复包成员独有音频：只读清单 / 生成迁移 zip")
    ap.add_argument("cmd", choices=["plan", "export"])
    ap.add_argument("--root", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--group", default="")
    args = ap.parse_args()
    idx, root = load_index()
    if args.root:
        root = args.root
    plan = build_plan(idx, root, args.group)
    if args.cmd == "plan":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return
    if not args.out:
        raise SystemExit("export 需要 --out 目录")
    os.makedirs(args.out, exist_ok=True)
    report = {"app": "铃声档案馆", "kind": "catalogDupMigrationExport", "generated_at": datetime.datetime.now().isoformat(timespec="seconds"), "out_dir": os.path.abspath(args.out), "zips": []}
    for g in plan["groups"]:
        for m in g["members"]:
            if not m["unique_only"]:
                continue
            dest, renamed = write_migration_zip(g, m, root, args.out)
            report["zips"].append({
                "group": g["id"], "member": m["id"], "member_name": m["name"], "member_path": m["path"],
                "primary": g["primary"]["id"], "primary_name": g["primary"]["name"], "target_path": g["primary"]["path"],
                "zip": os.path.basename(dest), "bytes": os.path.getsize(dest),
                "added_files": m["unique_only"], "added_bytes": m["unique_only_bytes"], "renamed": renamed,
            })
    with open(os.path.join(args.out, "migration_export_report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "migration_plan.md"), "w", encoding="utf-8") as fh:
        fh.write(migration_markdown(plan, report, os.path.abspath(args.out)))
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
