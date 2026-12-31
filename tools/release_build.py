"""目录版构建记录。输入和输出只记相对名与内容摘要，收据放在 build/，不随程序交付。"""
import ast
import hashlib
import json
from pathlib import Path

if __package__:
    from . import catalog_paths as paths, pwa_assets as pwa, release_guard as guard
else:
    import catalog_paths as paths
    import pwa_assets as pwa
    import release_guard as guard

PROJECT = Path(__file__).resolve().parents[1]
HIDDEN_IMPORTS = (
    "app_window", "serve_catalog", "catalog_access", "catalog_audio", "catalog_diag",
    "catalog_ffmpeg", "catalog_library", "catalog_paths", "catalog_process", "catalog_qr",
    "catalog_service", "catalog_synth", "catalog_tray", "catalog_update",
)
RUNTIME_SOURCES = ("exe_entry.py",) + tuple(module + ".py" for module in HIDDEN_IMPORTS)
BUILD_SOURCES = ("build_exe.py", "release_build.py", "release_guard.py", "pwa_assets.py",
                 "webview2/WebView2Loader.dll", "webview2/LICENSE.txt", "webview2/NOTICE.txt")
TEMPLATES = ("catalog.css", "catalog.js", "catalog_template.html") + tuple(
    "pwa/" + name for name in paths.STATIC_FILES)


def digest(path):
    if not path.is_file() or path.resolve() != path.absolute():
        raise guard.UnsafeRelease("构建输入缺失或为链接：" + path.name)
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(256 * 1024), b""):
            sha.update(part)
    return sha.hexdigest()


def capture(source):
    """构建前后各采样一次，避免将编译时变动的输入记为已打包。"""
    folder = Path(source)
    names = guard.check_source(folder) | {"index.json", pwa.RECEIPT}
    groups = (("tools", PROJECT / "tools", RUNTIME_SOURCES + BUILD_SOURCES),
              ("templates", PROJECT / "templates", TEMPLATES),
              ("index", folder, sorted(names)))
    return {group + "/" + name: digest(base / name)
            for group, base, files in groups for name in files}


def _portable_module(name, raw):
    """只改发行副本的默认值和模块说明，保留源码模式的兼容路径。"""
    text = raw.decode("utf-8-sig")
    tree = ast.parse(text, filename=name)
    lines = text.splitlines(keepends=True)
    old = paths.DEFAULT_SOURCE_ROOT
    if name == "catalog_paths.py":
        definitions = [n for n in tree.body if isinstance(n, ast.Assign)
                       and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                       and n.targets[0].id == "DEFAULT_SOURCE_ROOT"]
        if (len(definitions) != 1 or not isinstance(definitions[0].value, ast.Constant)
                or definitions[0].value.value != old or definitions[0].lineno != definitions[0].end_lineno):
            raise guard.UnsafeRelease("需核对发行版默认素材目录：" + name)
        lines[definitions[0].lineno - 1] = 'DEFAULT_SOURCE_ROOT = os.path.join(APP_DIR, "铃声音效合集")\n'
    if old in (ast.get_docstring(tree, clean=False) or ""):
        doc = tree.body[0]
        for i in range(doc.lineno - 1, doc.end_lineno):
            lines[i] = lines[i].replace(old.replace("\\", "\\\\"), "程序目录下的“铃声音效合集”")
    result = "".join(lines)
    if any(isinstance(n, ast.Constant) and isinstance(n.value, str) and old in n.value
           for n in ast.walk(ast.parse(result, filename=name))):
        raise guard.UnsafeRelease("发行版脚本残留开发机素材路径：" + name)
    return result.encode("utf8") if result != text else raw


def stage_runtime(destination, before):
    """从已记录的输入创建临时冻结源，拒绝正在构建时被替换的脚本。"""
    for name in RUNTIME_SOURCES:
        raw = (PROJECT / "tools" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != before.get("tools/" + name):
            raise guard.UnsafeRelease("冻结前源码已变化：" + name)
        with (Path(destination) / name).open("xb") as stream:
            stream.write(_portable_module(name, raw))


def public_site(source):
    """先核实原页面仍与模板和分片一致，再内存渲染不含个人素材路径的发布副本。"""
    source = Path(source)
    templates = PROJECT / "templates"
    plan = pwa.plan(source, templates)
    if pwa.WORKER in plan.custom:
        raise guard.UnsafeRelease("自定义 service-worker.js 无法重算离线摘要，保留原件并中止发版")
    raw = (source / "catalog_data.js").read_text(encoding="utf-8-sig").strip()
    prefix = "window.CATALOG = "
    if not raw.startswith(prefix) or not raw.endswith(";"):
        raise guard.UnsafeRelease("catalog_data.js 不是受管的目录数据，请先构建目录")
    data = json.loads(raw[len(prefix):-1])
    if not isinstance(data, dict) or not isinstance(data.get("meta"), dict) or not isinstance(
            data.get("shard_integrity"), dict) or not isinstance(data.get("generated_at"), str):
        raise guard.UnsafeRelease("catalog_data.js 缺少元数据、分片摘要或生成时间")
    shards = data["shard_integrity"]
    pwa.verify(source, data, {f.name for f in (source / "files").glob("*.js")})
    _, original, files = pwa.render(templates, data, shards, plan)
    for name, content in {**original, **files}.items():
        if (source / name).read_bytes() != content:
            raise guard.UnsafeRelease("站点与模板不一致，请先重新构建目录：" + name)

    index = paths.read_json(source / "index.json")
    if not isinstance(index, dict) or not isinstance(index.get("meta"), dict):
        raise guard.UnsafeRelease("index.json 元数据无效")
    for obj in (data, index):
        obj["meta"].pop("source_root", None)
    _, page, assets = pwa.render(templates, data, shards, plan)
    page[pwa.WORKER] = assets[pwa.WORKER]
    page["embed_index.json"] = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    return page


def receipt(app):
    return Path(app).absolute().parents[1] / "build" / (Path(app).name + "-inputs.json")


def _match(label, recorded, current):
    if not isinstance(recorded, dict):
        raise guard.UnsafeRelease("构建记录不完整：" + label)
    changed = sorted(name for name in set(recorded) | set(current)
                     if name not in recorded or name not in current or recorded[name] != current[name])
    if changed:
        raise guard.UnsafeRelease(label + "已变化，请用 build_exe.py 重新构建：" + "，".join(changed[:6]))


def _outputs(app, source):
    names = guard.app_files(app, source, projection=public_site)
    return {name: digest(Path(app) / name) for name in names}


def certify(app, source, before):
    """只在冻结完成、站点匹配、输入无变化后原子写入本机构建记录。"""
    outputs = _outputs(app, source)
    _match("构建期间输入", before, capture(source))
    data = {"schema": 1, "inputs": before, "outputs": outputs}
    path = receipt(app)
    if path.resolve() != path or path.is_symlink():
        raise guard.UnsafeRelease("构建记录目录不能为链接")
    path.parent.mkdir(parents=True, exist_ok=True)
    pwa.write_if_changed(path, (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf8"))
    return data


def verify(app, source):
    """两种发行入口都拒绝旧构建、缺失收据、内容变化以及额外文件。"""
    outputs = _outputs(app, source)
    path = receipt(app)
    if not path.is_file() or path.resolve() != path:
        raise guard.UnsafeRelease("缺少独立构建记录，请先执行 build_exe.py")
    data = paths.read_json(path)
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise guard.UnsafeRelease("构建记录格式错误，请重新构建")
    _match("构建输入", data.get("inputs"), capture(source))
    _match("目录版文件", data.get("outputs"), outputs)
    return outputs
