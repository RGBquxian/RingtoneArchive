# -*- coding: utf-8 -*-
"""第 31 项：自动更新检查（GitHub Releases 渠道；只读、不联网失败即静默）。

渠道与配置（全部可选，默认无需配置）：
  - 默认仓库 REPO_DEFAULT（GitHub Releases 的 latest 接口）；可用环境变量覆盖：
      RINGTONE_UPDATE_REPO=owner/repo        换仓库
      RINGTONE_UPDATE_API=<完整 URL>          直接指定 latest release JSON 地址（镜像 / 自测用）
      RINGTONE_UPDATE=0|off|false|no          完全禁用检查（页面 / 托盘都不再查询）
      RINGTONE_UPDATE_TTL=<秒>                缓存有效期（默认 21600 = 6 小时；0 表示每次都查）
  - 请求 https://api.github.com/repos/<owner>/<repo>/releases/latest（GitHub REST，无需登录；
    未认证限流 60 次/小时/IP，本程序一天最多查几次，远低于限流）。
  - 比较：tag_name 去掉前缀 v 后与当前版本（tools/exe_entry.py 的 VERSION，正则读取不 import）做
    数字段比较，latest > current 才算有更新。draft / prerelease 一律忽略。
  - 缓存：<数据目录>/update_check.json（打包版 %LOCALAPPDATA%\\RingtoneArchive\\，源码运行工作区 .workbuddy\\），
    原子写入；离线或请求失败时返回 ok=False（有旧缓存则附带 stale 旧值，但页面/托盘只在 ok=True 时提示），
    从不抛异常、不弹错误框、不自动下载/安装任何东西。

调用方：
  - serve_catalog.py：GET /__update[?force=1] → JSON（页面横幅轮询；缓存 6 小时，force=1 强制刷新）
  - catalog_tray.py：托盘启动后后台查一次 → 有新版本弹气泡提示；右键菜单「检查更新…」/「打开下载页」
  - 命令行：python tools/catalog_update.py check [--force] [--json]

返回的 JSON 字段：
  ok(bool) current latest(最新版号，可能是空) has_update(bool) tag name url(Release 页面)
  published_at notes(截断的更新说明) repo checked_at(epoch 秒) cached(bool) stale(bool，可选) error(可选)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

HERE = paths.SITE_ROOT
ENTRY = os.path.join(HERE, "tools", "exe_entry.py")
REPO_DEFAULT = "RGBquxian/RingtoneArchive"
API_TEMPLATE = "https://api.github.com/repos/%s/releases/latest"
CACHE_NAME = "update_check.json"
DEFAULT_TTL = 6 * 3600
USER_AGENT = "RingtoneArchive-UpdateCheck"


DATA_DIR = paths.DATA_DIR
CACHE_FILE = os.path.join(DATA_DIR, CACHE_NAME)


def _env_off(name):
    return (os.environ.get(name) or "").strip().lower() in ("0", "off", "false", "no")


def disabled():
    return _env_off("RINGTONE_UPDATE")


def repo():
    return (os.environ.get("RINGTONE_UPDATE_REPO") or "").strip() or REPO_DEFAULT


def _cache_ttl():
    raw = (os.environ.get("RINGTONE_UPDATE_TTL") or "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return DEFAULT_TTL


def current_version():
    """程序版本：打包 exe 从入口模块读取；源码运行再读取 tools/exe_entry.py。"""
    for name in ("exe_entry", "__main__"):
        module = sys.modules.get(name)
        value = getattr(module, "VERSION", "") if module is not None else ""
        if isinstance(value, str) and value.strip():
            return value.strip()
    try:
        with open(ENTRY, encoding="utf-8") as fh:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', fh.read(), re.M)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return "0.0.0"


def parse_version(text):
    """'v1.2.3' → (1, 2, 3)；无法解析返回 None。"""
    s = str(text or "").strip()
    if s[:1] in ("v", "V"):
        s = s[1:]
    m = re.match(r"^(\d+(?:\.\d+)*)", s)
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest, current):
    a, b = parse_version(latest), parse_version(current)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return a > b


def _api_url():
    url = (os.environ.get("RINGTONE_UPDATE_API") or "").strip()
    if url:
        return url
    return API_TEMPLATE % repo()


def _load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _save_cache(data):
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass


def _fetch(url, timeout):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(512 * 1024)
    return json.loads(raw.decode("utf-8", "replace"))


def _result_from_release(rel, cur, now):
    tag = str(rel.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    if not parse_version(latest):
        latest = str(rel.get("name") or "").strip()
    notes = str(rel.get("body") or "")
    if len(notes) > 600:
        notes = notes[:600] + "…"
    has_update = False if (rel.get("draft") or rel.get("prerelease")) else is_newer(latest, cur)
    return {
        "ok": True,
        "current": cur,
        "latest": latest if parse_version(latest) else cur,
        "has_update": bool(has_update),
        "tag": tag,
        "name": str(rel.get("name") or tag),
        "url": str(rel.get("html_url") or ""),
        "published_at": str(rel.get("published_at") or ""),
        "notes": notes,
        "repo": repo(),
        "checked_at": int(now),
    }


def check_update(force=False, timeout=3.5):
    """查 GitHub Releases 最新版；返回 dict（见模块说明），任何失败都不抛异常。"""
    cur = current_version()
    now = int(time.time())
    if disabled():
        return {"ok": False, "disabled": True, "current": cur, "latest": "", "has_update": False,
                "tag": "", "name": "", "url": "", "published_at": "", "notes": "",
                "repo": repo(), "checked_at": now, "error": "disabled"}
    cache = _load_cache()
    ttl = _cache_ttl()
    if (not force and cache and cache.get("ok") and cache.get("repo") == repo()
            and cache.get("current") == cur and 0 <= now - int(cache.get("checked_at") or 0) < ttl):
        res = dict(cache)
        res["cached"] = True
        return res
    try:
        rel = _fetch(_api_url(), timeout)
        if not isinstance(rel, dict):
            raise ValueError("unexpected response")
        res = _result_from_release(rel, cur, now)
        res["cached"] = False
        _save_cache(res)
        return res
    except Exception as exc:  # 离线 / 404 / 限流 / 解析失败：静默
        err = "%s: %s" % (type(exc).__name__, exc)
        if cache and isinstance(cache, dict):
            res = dict(cache)
            res["ok"] = False
            res["stale"] = True
            res["cached"] = True
            res["error"] = err
            return res
        return {"ok": False, "current": cur, "latest": "", "has_update": False,
                "tag": "", "name": "", "url": "", "published_at": "", "notes": "",
                "repo": repo(), "checked_at": now, "cached": False, "error": err}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="自动更新检查（GitHub Releases；只读，失败静默）")
    ap.add_argument("cmd", nargs="?", default="check", choices=("check", "status", "cache"))
    ap.add_argument("--force", action="store_true", help="忽略缓存立即查询")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = paths.add_arguments(ap).parse_args(argv)
    if args.cmd == "cache":
        print(json.dumps(_load_cache() or {}, ensure_ascii=False, indent=1))
        return 0
    if args.cmd == "status":
        print("当前版本：%s；仓库：%s；数据目录：%s；缓存：%s" % (current_version(), repo(), DATA_DIR, CACHE_FILE))
        return 0
    info = check_update(force=args.force)
    if args.json:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0 if info.get("ok") else 1
    if not info.get("ok"):
        print("更新检查不可用：%s" % (info.get("error") or "未知原因"))
        return 1
    if info.get("has_update"):
        print("发现新版本 v%s（当前 v%s）" % (info.get("latest"), info.get("current")))
        if info.get("url"):
            print("下载页：%s" % info.get("url"))
        if info.get("notes"):
            print(info.get("notes"))
    else:
        print("已是最新版本（v%s）" % info.get("current"))
    if info.get("cached"):
        print("（来自缓存，检查时间 %s）" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(info.get("checked_at") or 0))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
