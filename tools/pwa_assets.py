"""生成一套版本一致的目录页与离线资源。定制资源保留，受管资源按内容更新。"""
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import NamedTuple

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

WORKER = "service-worker.js"
RECEIPT = "pwa_managed.json"
# 目录生成器产出的可选静态资源：与站点白名单同源（catalog_paths.OPTIONAL_METADATA）。
EXTRA_MANAGED = paths.OPTIONAL_SITE_FILES
# 首次迁移仅识别随附 v11 脚本，旧目录中的定制 Worker 不自动接管。
LEGACY_WORKER = "86f909233d2e912aa6b1bb295e739d8a8dbb030593bf3e9b034fd463e63b4099"


def integrity(content):
    return base64.b64encode(hashlib.sha256(content).digest()).decode("ascii")


class Plan(NamedTuple):
    files: dict
    custom: list
    observed: dict


def _digest(path):
    return integrity(path.read_bytes()) if path.exists() else None


def plan(directory, templates):
    folder = Path(directory)
    receipt = folder / RECEIPT
    previous = paths.read_json(receipt) if receipt.exists() else {}
    if not isinstance(previous, dict) or any(
            not isinstance(items, list) or not all(isinstance(item, str) for item in items)
            for items in previous.values()):
        raise ValueError("PWA 收据无效，请先核查 " + str(receipt))
    files, custom, observed = {}, [], {}
    for name in paths.STATIC_FILES:
        target = folder / name
        template = (Path(templates) / "pwa" / name).read_bytes()
        actual = target.read_bytes() if target.exists() else None
        observed[name] = integrity(actual) if actual is not None else None
        if actual is not None and actual != template:
            managed = observed[name] in previous.get(name, [])
            if name == WORKER and hashlib.sha256(actual.replace(b"\r\n", b"\n")).hexdigest() == LEGACY_WORKER:
                managed = True
            if not managed:
                custom.append(name)
                files[name] = actual
                continue
        files[name] = template
    for name in EXTRA_MANAGED:
        target = folder / name
        if target.is_file():
            content = target.read_bytes()
            observed[name] = integrity(content)
            files[name] = content
    if custom:
        print("PWA 定制文件与模板不同，保留原件：" + ", ".join(custom), file=sys.stderr)
    return Plan(files, custom, observed)


def write_if_changed(path, content):
    """同一目录内原子替换，避免覆盖一半的脚本被浏览器读到。"""
    if path.is_file() and path.read_bytes() == content:
        return
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix="catalog-", suffix=".tmp", delete=False)
    try:
        with tmp:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _managed(folder, files, plan):
    """先登记旧、新摘要。中断后重建，依然能识别上次已写入的受管文件。"""
    def save(record):
        text = json.dumps(record, indent=2, sort_keys=True) + "\n"
        write_if_changed(folder / RECEIPT, text.encode("utf-8"))

    managed = {name: [integrity(value)] for name, value in files.items() if name not in plan.custom}
    pending = {name: list(dict.fromkeys(values + [plan.observed[name]])) if plan.observed[name] else values
               for name, values in managed.items()}
    save(pending)
    # Worker 最后发布。中途切换版本时，安装程序会拒绝不配套的目录。
    for name in sorted(managed, key=lambda key: key == WORKER):
        if _digest(folder / name) != plan.observed[name]:
            raise ValueError("PWA 文件在构建中发生变化，保留文件并请重试：" + name)
        write_if_changed(folder / name, files[name])
    if managed != pending:
        save(managed)


def render(templates, data, shards, plan):
    """纯渲染供目录生成与发行暂存共用。重新计算版本时排除上一次写入的版本号。"""
    templates = Path(templates)
    files = plan.files.copy()
    data = dict(data)
    data.pop("cache_version", None)
    css, js, page = [(templates / name).read_text(encoding="utf-8")
                     for name in ("catalog.css", "catalog.js", "catalog_template.html")]
    data["shard_integrity"] = shards
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    sig = hashlib.sha256()
    for part in (css, js, page, body, os.linesep):
        sig.update(part.encode("utf-8") + b"\0")
    for name, payload in sorted(files.items()):
        sig.update(name.encode("utf-8") + hashlib.sha256(payload).digest())
    revision = sig.hexdigest()[:24]
    data["cache_version"] = revision
    page = (page.replace("/*__CSS__*/", css)
            .replace("/*__JS__*/", js)
            .replace("__GENERATED_AT__", data["generated_at"])
            .replace("__CATALOG_VERSION__", revision))
    serialized = "window.CATALOG = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    # 摘要按实际写入的字节计算，包含 Windows 换行符。
    output = {name: text.replace("\n", os.linesep).encode("utf-8")
              for name, text in (("catalog_data.js", serialized), ("catalog.html", page))}
    if WORKER not in plan.custom:
        worker = files[WORKER].decode("utf-8")
        if "__CATALOG_VERSION__" not in worker or "/*__ASSET_DIGESTS__*/{}" not in worker:
            raise ValueError("离线脚本缺少版本或摘要占位符")
        digests = {name: integrity(value) for name, value in {**output, **files}.items() if name != WORKER}
        digests.update({"files/" + pid + ".js": value for pid, value in shards.items()})
        files[WORKER] = (worker.replace("__CATALOG_VERSION__", revision)
                         .replace("/*__ASSET_DIGESTS__*/{}", json.dumps(digests, separators=(",", ":")))
                         .encode("utf-8"))
    return revision, output, files


def publish(directory, templates, data, shards, plan):
    folder, templates = Path(directory), Path(templates)
    for name, digest in plan.observed.items():
        if _digest(folder / name) != digest:
            raise ValueError("PWA 文件在构建中发生变化，保留文件并请重试：" + name)
    revision, output, files = render(templates, data, shards, plan)
    for name, payload in output.items():
        write_if_changed(folder / name, payload)
    _managed(folder, files, plan)
    return revision


def verify(folder, data, expected):
    """旧版目录没有版本字段，仍按原有方式校验。自定义 Worker 不强行解释其脚本。"""
    if "cache_version" not in data and "shard_integrity" not in data:
        return
    version = data.get("cache_version")
    page = (folder / "catalog.html").read_text(encoding="utf-8")
    if not version or f'src="catalog_data.js?v={version}"' not in page:
        raise ValueError("catalog.html 与目录版本不匹配，请重新构建")
    parts = data.get("shard_integrity")
    if not isinstance(parts, dict) or set(parts) != {name[:-3] for name in expected}:
        raise ValueError("离线摘要与文件分片清单不一致")
    for name in expected:
        if _digest(folder / "files" / name) != parts[name[:-3]]:
            raise ValueError("文件分片内容与离线摘要不符：" + name)
    receipt = folder / RECEIPT
    if not receipt.exists():
        return
    managed = paths.read_json(receipt)
    if not isinstance(managed, dict):
        raise ValueError("PWA 收据无效")
    if WORKER not in managed:
        return
    declared_optional = {}
    for name in paths.OPTIONAL_SITE_FILES:
        meta_key = paths.OPTIONAL_METADATA[name]
        if meta_key in data:
            meta = data.get(meta_key)
            if not isinstance(meta, dict):
                raise ValueError("目录中 %s 元数据格式错误，请重新构建" % meta_key)
            declared_optional[name] = meta
    script = (folder / WORKER).read_text(encoding="utf-8")
    if (f'const VERSION = "{version}";' not in script or
            managed[WORKER] != [_digest(folder / WORKER)]):
        raise ValueError("离线脚本已更改或与目录版本不一致，请重新构建")
    literal = script.partition("const DIGESTS = ")[2].partition(";")[0]
    digests = json.loads(literal)
    for name in ("catalog.html", "catalog_data.js", *paths.STATIC_FILES):
        if name != WORKER and (name not in digests or digests[name] != _digest(folder / name)):
            raise ValueError("离线资源与目录不一致，请重新构建：" + name)
    for name in paths.OPTIONAL_SITE_FILES:
        target = folder / name
        meta_key = paths.OPTIONAL_METADATA[name]
        declared = declared_optional.get(name)
        in_receipt = name in managed
        in_worker = name in digests
        exists = target.is_file() and not target.is_symlink()
        if declared is None:
            # 旧站点未声明：允许缺省（页面禁用入口）；但不得残留文件、收据或 Worker 登记。
            if exists or in_receipt or in_worker:
                raise ValueError("目录未声明 %s，但文件、收据或离线脚本仍登记：%s" % (meta_key, name))
            continue
        if not exists:
            raise ValueError("目录声明了文件名索引但文件缺失：" + name)
        digest = _digest(target)
        if digest != declared.get("integrity"):
            raise ValueError("文件名索引摘要与目录数据不一致：" + name)
        if declared.get("rows") != (data.get("file_index") or {}).get("count"):
            raise ValueError("文件名索引行数与文件清单不一致：" + name)
        if declared.get("bytes") != target.stat().st_size:
            raise ValueError("文件名索引字节数与实际文件不一致：" + name)
        if not in_receipt:
            raise ValueError("PWA 收据未登记文件名索引，请重新构建：" + name)
        if not in_worker:
            raise ValueError("离线脚本未登记文件名索引，请重新构建：" + name)
        if digests.get(name) != digest:
            raise ValueError("离线资源与目录不一致，请重新构建：" + name)
    for pid, digest in parts.items():
        if digests.get("files/" + pid + ".js") != digest:
            raise ValueError("离线脚本与分片不一致：" + pid)
