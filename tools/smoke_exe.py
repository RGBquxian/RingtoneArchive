# -*- coding: utf-8 -*-
"""第 37 项：打包产物冒烟脚本（把第 28 项 windowed 冒烟固化为可重复执行的一次性脚本）。

用法：
  python tools/smoke_exe.py                              # 默认测 dist/RingtoneArchive/RingtoneArchive.exe
  python tools/smoke_exe.py --exe "C:\\...\\RingtoneArchive.exe" [--expect-version 1.2.1]
  python tools/smoke_exe.py --local-only                 # 只测本机，不切换 LAN、不写自启项，不查询更新
  python tools/smoke_exe.py --keep-temp -v               # 保留临时数据目录、打印每次调用的输出

默认 39 项检查（--local-only 跳过 LAN 开关、HKCU Run 写入与还原复读共 3 项，为 36 项）：
  A 参数面：exe 存在、--version（同时与目标版本/仓库/清单比对）、目标版本可确定且一致、--help、
            未知参数 rc=2 且不误启动
  B 默认动作（RINGTONE_NO_BROWSER=1）：打印地址、起托盘+服务、状态文件/服务进程/托盘进程就绪
  C 服务面：status、/__status、版本一致（CLI / /__update / 目标 / 清单）、/index/catalog.html、
            /index/catalog_data.js 结构与页面版本、文件名索引（按站点是否声明分支：未声明旧库跳过；
            已声明则校验结构、摘要、来源行数与已知命中，缺文件或失配失败）、/__audio 未知包 404、
            restart（托盘 PID 不变、服务仍在线）、lan on/off
  D 停止面：stop（两行输出）、状态/托盘文件清空、进程退出、端口关闭、停止后 status（默认端口空闲时
            rc=1「未运行」；被外部程序占用时提示「非本脚本记录」）
  E 其它入口：start/stop、tray/stop、--qr --text（SVG）/ 超长文本 rc=2、diag 落盘报告、
            autostart status/on/off（读改写区分“缺失”与读取失败，写回保留原值类型并复读）
隔离：把子进程的 LOCALAPPDATA 指到 %TEMP%\\ringtone_smoke_xxx，打包版数据目录随之落到该临时目录
（不碰真实 %LOCALAPPDATA%\\RingtoneArchive，也不在工作区/exe 目录写任何文件）；并设
RINGTONE_NO_BROWSER=1 / RINGTONE_NO_MSGBOX=1 / RINGTONE_NO_FOLDER_DIALOG=1，全程不打开浏览器或窗口。
跑完删除临时目录（--keep-temp 保留）。autostart 检查会临时写 HKCU\\...\\Run\\RingtoneArchiveCatalog，
结束（含中途失败）时按运行前快照还原（原本缺值则删除，原本有值按原类型写回）并复读一致；初始读取
失败视为错误，不执行任何注册表写入。完整模式与 --local-only 的摘要行会标明模式。
纯标准库；仅支持 Windows。
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

if __package__:
    from . import catalog_paths as paths
    from .build_name_index import PKG_RE, SUB_RE
else:
    import catalog_paths as paths
    from build_name_index import PKG_RE, SUB_RE

HERE = paths.SITE_ROOT
DEFAULT_EXE = os.path.join(HERE, "dist", "RingtoneArchive", "RingtoneArchive.exe")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "RingtoneArchiveCatalog"
STRIP_ENV = ("RINGTONE_APP_DEBUG", "RINGTONE_APP_GEOM", "RINGTONE_APP_WINDOW", "RINGTONE_BROWSER",
             "RINGTONE_FFMPEG", "RINGTONE_WEBVIEW2", "RINGTONE_WEBVIEW2_ARGS", "RINGTONE_WEBVIEW2_DATA",
             "RINGTONE_UNINSTALL_DELETE_DATA")
CATALOG_PREFIX = "window.CATALOG = "
NAME_INDEX_PREFIX = "window.CATALOG_NAME_INDEX = "
# 官方全量目录的已知查询命中（行数）；仅当 file_index.count == 130107 时作为基线断言。
KNOWN_FULL_LIBRARY_HITS = {"alarm": 3839, "alarm cloud": 224}
FORMAT_VERSION = re.compile(r"\d+\.\d+\.\d+")

RESULTS = []
VERBOSE = False


def check(name, cond, detail=""):
    ok = bool(cond)
    RESULTS.append((name, ok, detail))
    line = "[%s] %s" % ("PASS" if ok else "FAIL", name)
    if detail and (not ok or VERBOSE):
        line += "  — " + str(detail)[:400]
    print(line, flush=True)
    return ok


def dec(raw):
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def run_exe(exe, args, env, timeout):
    t0 = time.time()
    try:
        p = subprocess.run([exe] + list(args), env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=timeout)
        rc, out, err = p.returncode, dec(p.stdout), dec(p.stderr)
    except subprocess.TimeoutExpired as exc:
        rc, out, err = -9, dec(exc.stdout or b""), "TIMEOUT after %ss" % timeout
    except OSError as exc:
        rc, out, err = -1, "", "OSError: %s" % exc
    if VERBOSE:
        print("    $ %s %s -> rc=%s (%.2fs)\n%s%s" % (
            os.path.basename(exe), " ".join(args), rc, time.time() - t0,
            "".join("      " + ln + "\n" for ln in out.strip().splitlines()[:8]),
            "".join("      [err] " + ln + "\n" for ln in err.strip().splitlines()[:8])), end="", flush=True)
    return rc, out, err


def http_get(url, timeout=5.0):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception:
        return 0, b""


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def parse_js_data(raw, prefix):
    try:
        text = raw.decode("utf-8").strip()
    except (AttributeError, UnicodeDecodeError) as exc:
        raise ValueError("响应不是 UTF-8 文本：" + prefix.strip()) from exc
    if not (text.startswith(prefix) and text.endswith(";")):
        raise ValueError("响应格式无效：" + prefix.strip())
    try:
        return json.loads(text[len(prefix):-1])
    except ValueError as exc:
        raise ValueError("内嵌 JSON 无效：" + prefix.strip()) from exc


def validate_catalog_data(raw):
    data = parse_js_data(raw, CATALOG_PREFIX)
    if not isinstance(data, dict):
        raise ValueError("目录数据不是对象")
    version = data.get("cache_version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9a-f]{24}", version):
        raise ValueError("cache_version 无效")
    file_index = data.get("file_index")
    count = file_index.get("count") if isinstance(file_index, dict) else None
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise ValueError("file_index.count 无效")
    packages = data.get("packages")
    if not isinstance(packages, list) or not packages:
        raise ValueError("packages 为空")
    return data, version


def _check_index_owners(catalog, owners):
    """按 schema 2 的目录引用检查整包、子包和父包，不依赖完整库的固定条数。"""
    packages = catalog.get("packages")
    subs = catalog.get("subpackages", [])
    if not isinstance(packages, list) or not packages or not isinstance(subs, list):
        raise ValueError("目录 packages 或 subpackages 无效")
    package_ids = set()
    for item in packages:
        pid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(pid, str) or not PKG_RE.fullmatch(pid) or pid in package_ids:
            raise ValueError(f"目录整包 ID 无效或重复：{pid!r}")
        package_ids.add(pid)
    parents = {}
    for item in subs:
        sid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(sid, str) or not SUB_RE.fullmatch(sid) or sid in parents:
            raise ValueError(f"目录子包 ID 无效或重复：{sid!r}")
        pid = item.get("pkg")
        if not isinstance(pid, str) or pid not in package_ids or not sid.startswith(pid + "-"):
            raise ValueError(f"目录子包 {sid} 的父包无效：{pid!r}")
        parents[sid] = pid
    indexed = set(owners)
    for pos, owner in enumerate(owners):
        if owner in package_ids:
            continue
        if owner not in parents:
            raise ValueError(f"owners[{pos}] 未在目录登记：{owner}")
        if parents[owner] not in indexed:
            raise ValueError(f"owners[{pos}] 子包 {owner} 缺少父包 {parents[owner]}")


def validate_name_index(catalog, raw, expected_hits=None):
    """按目录元数据校验文件名索引；站点未声明时返回 None（旧库/小库兼容）。

    已声明时校验结构、归属下标、摘要、字节数、来源行数（file_index.count）与已知命中。
    raw 为 None 表示服务端未返回索引文件（已声明却缺失即失败）。
    """
    if "name_index" not in catalog:
        if raw is not None:
            raise ValueError("站点未声明文件名索引却返回了 name_index.js")
        return None
    declared = catalog["name_index"]
    if not isinstance(declared, dict):
        raise ValueError("name_index 元数据无效")
    if raw is None:
        raise ValueError("站点已声明文件名索引但缺少 name_index.js")
    data = parse_js_data(raw, NAME_INDEX_PREFIX)
    if not isinstance(data, dict):
        raise ValueError("文件名索引不是对象")
    schema = data.get("schema")
    owners = data.get("owners")
    entries = data.get("entries")
    if type(schema) is not int or schema != 2:
        raise ValueError("文件名索引必须使用整数 schema=2")
    if type(declared.get("schema")) is not int or declared["schema"] != schema:
        raise ValueError("目录元数据必须声明整数 schema=2")
    if not isinstance(owners, list) or not owners or not all(isinstance(x, str) and x for x in owners):
        raise ValueError("owners 无效")
    if len(set(owners)) != len(owners):
        raise ValueError("owners 存在重复")
    _check_index_owners(catalog, owners)
    if not isinstance(entries, list):
        raise ValueError("entries 无效")
    count = len(entries)
    if declared.get("owners") != len(owners):
        raise ValueError("owners 数量与目录元数据不一致")
    if declared.get("rows") != count:
        raise ValueError("索引行数与目录声明不一致")
    file_index = catalog.get("file_index") if isinstance(catalog.get("file_index"), dict) else {}
    if file_index.get("count") != count:
        raise ValueError("索引行数与来源行数 file_index.count 不一致")
    if declared.get("bytes") != len(raw):
        raise ValueError("索引字节数与目录声明不一致")
    integrity = base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii")
    if declared.get("integrity") != integrity:
        raise ValueError("索引摘要与目录元数据不一致")
    lower = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, list) or len(entry) != 2:
            raise ValueError("索引第 %d 行结构无效" % (index + 1))
        owner, name = entry
        if type(owner) is not int or not 0 <= owner < len(owners):
            raise ValueError("索引第 %d 行归属下标无效" % (index + 1))
        if not isinstance(name, str) or not name:
            raise ValueError("索引第 %d 行文件名为空" % (index + 1))
        lower.append(name.lower())
    hits = {}
    for term in ("alarm", "cloud", "ring", "alarm cloud"):
        terms = term.split()
        hits[term] = sum(1 for name in lower if all(part in name for part in terms))
    for term, want in (expected_hits or {}).items():
        terms = term.lower().split()
        got = sum(1 for name in lower if all(part in name for part in terms))
        hits[term] = got
        if got != want:
            raise ValueError("已知命中数不符：%s 期望 %d 实际 %d" % (term, want, got))
    return {"schema": schema, "owners": len(owners), "rows": count, "bytes": len(raw), "hits": hits}


def version_problems(version, current, expected, manifest=""):
    problems = []
    if not version:
        problems.append("--version 未输出版本号")
    if not expected:
        problems.append("无法确定目标版本（可用 --expect-version 指定）")
    elif version and version != expected:
        problems.append("--version=%s 与目标版本 %s 不一致" % (version, expected))
    if manifest and version and version != manifest:
        problems.append("--version=%s 与发布清单 %s 不一致" % (version, manifest))
    if not current:
        problems.append("/__update 未返回当前版本")
    elif version and current != version:
        problems.append("/__update current=%s 与 --version=%s 不一致" % (current, version))
    elif expected and current != expected:
        problems.append("/__update current=%s 与目标版本 %s 不一致" % (current, expected))
    return problems


def read_repo_version():
    path = os.path.join(HERE, "tools", "exe_entry.py")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return ""
    match = re.search(r'^VERSION\s*=\s*["\'](\d+\.\d+\.\d+)["\']', text, re.M)
    return match.group(1) if match else ""


def read_manifest_version(exe):
    dist = os.path.dirname(os.path.dirname(os.path.abspath(exe)))
    path = os.path.join(dist, "release-manifest.json")
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return "invalid"
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) and FORMAT_VERSION.fullmatch(version) else "invalid"


def resolve_expected_version(exe, explicit=""):
    """确定独立的目标版本；避免 --version 与 /__update 同时写错却互相相等。"""
    repo = read_repo_version()
    manifest = read_manifest_version(exe)
    problems = []
    if manifest == "invalid":
        problems.append("发布清单 release-manifest.json 无法读取或版本无效")
        manifest = ""
    if explicit and not FORMAT_VERSION.fullmatch(explicit):
        problems.append("--expect-version 格式无效：" + explicit)
    exe_abs = os.path.abspath(exe).lower()
    here = os.path.abspath(HERE).lower()
    in_repo = exe_abs.startswith(here + os.sep)
    if explicit:
        target = explicit
        if in_repo and repo and explicit != repo:
            problems.append("--expect-version=%s 与仓库 VERSION=%s 不一致" % (explicit, repo))
        if manifest and explicit != manifest:
            problems.append("--expect-version=%s 与发布清单=%s 不一致" % (explicit, manifest))
    elif in_repo:
        target = repo
        if not repo:
            problems.append("无法读取仓库 tools/exe_entry.py 的 VERSION")
        if manifest and repo and manifest != repo:
            problems.append("发布清单=%s 与仓库 VERSION=%s 不一致" % (manifest, repo))
    else:
        target = manifest or repo
        if not target:
            problems.append("无法确定目标版本（可用 --expect-version 指定）")
    sources = {"repo": repo, "manifest": manifest, "explicit": explicit, "in_repo": in_repo}
    return target, problems, sources


def read_run_entry():
    """读取 HKCU Run 自启值。返回 (state, value, regtype)。

    state 为 "missing" 表示值不存在；读取失败（权限等）抛出 OSError，绝不当成缺项。
    """
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return ("missing", None, None)
    with key:
        try:
            value, kind = winreg.QueryValueEx(key, RUN_NAME)
        except FileNotFoundError:
            return ("missing", None, None)
        return ("present", value, kind)


def write_run_entry(entry):
    """按快照恢复：missing 删除值，present 用原值与原注册表类型写回。"""
    state, value, kind = entry
    if state not in ("missing", "present"):
        raise ValueError("注册表快照状态无效：" + repr(state))
    import winreg
    key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
    with key:
        if state == "missing":
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, RUN_NAME, 0, kind or winreg.REG_SZ, value)


def finish_smoke(elapsed, local_only=False):
    failed = [name for name, ok, _ in RESULTS if not ok]
    tag = "，local-only" if local_only else "，完整"
    if failed:
        print("SMOKE FAIL %d/%d 失败项：%s（%.1fs%s）" % (
            len(RESULTS) - len(failed), len(RESULTS), "；".join(failed), elapsed, tag))
        return 1
    print("SMOKE OK %d/%d（%.1fs%s）" % (len(RESULTS), len(RESULTS), elapsed, tag))
    return 0


def port_open(port, host="127.0.0.1"):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.4)
            return sock.connect_ex((host, int(port))) == 0
    except OSError:
        return False


def pid_alive(pid):
    if not pid or pid <= 0:
        return False
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong(0)
            if not k32.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    except Exception:
        return False


def build_env(tmp, *, local_only=False):
    env = dict(os.environ)
    env["LOCALAPPDATA"] = tmp
    if local_only:
        env.update(TEMP=tmp, TMP=tmp, RINGTONE_UPDATE="0", RINGTONE_FFMPEG_OFFLINE="1",
                   NO_PROXY="127.0.0.1,localhost")
    env["RINGTONE_NO_BROWSER"] = "1"
    env["RINGTONE_NO_MSGBOX"] = "1"
    env["RINGTONE_NO_FOLDER_DIALOG"] = "1"
    for key in list(env):
        if key.startswith("_PYI_") or key in STRIP_ENV:
            env.pop(key, None)
    return env


def wait_until(pred, timeout=8.0, interval=0.15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(interval)
    return pred()


def main(argv=None):
    global VERBOSE
    RESULTS.clear()
    ap = argparse.ArgumentParser(description="打包产物冒烟（默认 39 项；--local-only 为 36 项；隔离数据目录，不打开浏览器或窗口）")
    ap.add_argument("--local-only", action="store_true",
                    help="只测本机，跳过 LAN 切换与自启写入，禁用在线更新，临时文件放在项目 .workbuddy/ 内")
    ap.add_argument("--exe", default=DEFAULT_EXE, help="要测的 RingtoneArchive.exe（默认 %s）" % DEFAULT_EXE)
    ap.add_argument("--expect-version", default="", help="期望版本号（默认取仓库 tools/exe_entry.py 的 VERSION，并与同级发布清单比对）")
    ap.add_argument("--timeout", type=float, default=90.0, help="单次调用超时秒数（默认 90）")
    ap.add_argument("--keep-temp", action="store_true", help="保留临时数据目录（排查用）")
    ap.add_argument("-v", "--verbose", action="store_true", help="打印每次调用的输出与耗时")
    # 不指定时让被测 EXE 读取自带的运行时索引，避免误测开发目录。
    paths.add_arguments(ap)
    ap.set_defaults(index_dir=None)
    args = ap.parse_args(argv)
    VERBOSE = args.verbose
    timeout = args.timeout
    exe = os.path.abspath(args.exe)
    t_start = time.time()

    check("exe 存在：%s" % exe, os.path.isfile(exe))

    orig_run = ("missing", None, None)
    if not args.local_only:
        try:
            orig_run = read_run_entry()
        except OSError as exc:
            check("读取 HKCU Run 初始值（失败时不执行任何注册表写入）", False, str(exc))
            return finish_smoke(time.time() - t_start, args.local_only)

    if args.local_only:
        os.makedirs(paths.DATA_DIR, exist_ok=True)
        print("[LOCAL] 仅本机，跳过 LAN 开启、LAN 关闭和自启项读写往返。仅查询自启状态。")
    tmp = tempfile.mkdtemp(prefix="ringtone_smoke_", dir=paths.DATA_DIR if args.local_only else None)
    env = build_env(tmp, local_only=args.local_only)
    env.pop("RINGTONE_INDEX_DIR", None)
    env.pop("RINGTONE_SOURCE_ROOT", None)
    if args.index_dir:
        env["RINGTONE_INDEX_DIR"] = args.index_dir
    if args.source_root:
        env["RINGTONE_SOURCE_ROOT"] = args.source_root
    # 外部程序（如开发服务）占着默认端口时，停止后 status 会报「端口被其他程序占用 / 非本脚本记录」而不是「未运行」
    default_port_busy = port_open(8765)
    data_dir = os.path.join(tmp, "RingtoneArchive")
    state_path = os.path.join(data_dir, "catalog_service.json")
    tray_path = os.path.join(data_dir, "catalog_tray.json")

    def state():
        return read_json(state_path)

    def tray_pid():
        return read_json(tray_path).get("pid")

    def base_url():
        st = state()
        return "http://127.0.0.1:%d" % int(st.get("port") or 8765)

    try:
        # ---------- A 参数面 ----------
        expected_version, version_issues, version_sources = resolve_expected_version(exe, args.expect_version)
        check("目标版本可确定且与仓库/发布清单一致", not version_issues,
              "；".join(version_issues) or ("target=%s（仓库=%s，清单=%s）" % (
                  expected_version, version_sources["repo"] or "无", version_sources["manifest"] or "无")))

        rc, out, err = run_exe(exe, ["--version"], env, timeout)
        m = re.search(r"RingtoneArchive\s+(\d+\.\d+\.\d+)", out)
        version = m.group(1) if m else ""
        check("--version 输出版本号且与目标版本一致",
              rc == 0 and bool(m) and version == expected_version,
              "rc=%s version=%r expected=%r out=%r" % (rc, version, expected_version, out[:60]))

        rc, out, err = run_exe(exe, ["--help"], env, timeout)
        check("--help 输出用法", rc == 0 and len(out) > 500, "rc=%s len=%d" % (rc, len(out)))

        rc, out, err = run_exe(exe, ["--definitely-invalid-arg"], env, timeout)
        check("未知参数 rc=2 且提示未知参数", rc == 2 and "未知参数" in (out + err), "rc=%s" % rc)
        check("未知参数不误启动（无状态/托盘文件）", not os.path.exists(state_path) and not os.path.exists(tray_path))

        # ---------- B 默认动作（等价双击） ----------
        rc, out, err = run_exe(exe, [], env, timeout)
        check("默认动作 rc=0 且打印目录页地址", rc == 0 and "http://127.0.0.1:" in out, "rc=%s" % rc)
        check("默认动作写出状态文件", wait_until(lambda: os.path.isfile(state_path), 5))
        st = state()
        svc_pid = st.get("pid")
        check("服务进程存活", pid_alive(svc_pid), "pid=%s" % svc_pid)
        check("托盘进程存活", wait_until(lambda: pid_alive(tray_pid()), 5), "pid=%s" % tray_pid())

        # ---------- C 服务面 ----------
        rc, out, err = run_exe(exe, ["status"], env, timeout)
        check("status 运行中（rc=0 含正在监听）", rc == 0 and "正在监听" in out, "rc=%s" % rc)

        base = base_url()
        code, body = http_get(base + "/__status")
        try:
            info = json.loads(body.decode("utf-8"))
        except Exception:
            info = {}
        check("/__status 200 且 packages/synth/ffmpeg 字段正常",
              code == 200 and int(info.get("packages") or 0) > 0 and info.get("synth") is True and "ffmpeg" in info,
              "code=%s keys=%s" % (code, sorted(info)[:8]))

        code, body = http_get(base + "/__update")
        try:
            update = json.loads(body.decode("utf-8"))
        except Exception:
            update = {}
        problems = version_problems(version, update.get("current"), expected_version,
                                    version_sources.get("manifest", ""))
        check("版本一致：CLI / 接口 / 目标 / 发布清单", code == 200 and not problems,
              "；".join(problems) or ("version=%s current=%s" % (version, update.get("current"))))

        code, html_body = http_get(base + "/index/catalog.html")
        check("/index/catalog.html 200 且引用目录数据脚本",
              code == 200 and b"catalog_data.js" in html_body, "code=%s len=%d" % (code, len(html_body)))

        code, catalog_body = http_get(base + "/index/catalog_data.js")
        catalog_data = None
        cache_version = ""
        catalog_problem = ""
        if code != 200:
            catalog_problem = "请求 /index/catalog_data.js 返回 HTTP %s" % code
        else:
            try:
                catalog_data, cache_version = validate_catalog_data(catalog_body)
                marker = ("catalog_data.js?v=%s" % cache_version).encode("utf-8")
                if marker not in html_body:
                    catalog_problem = "页面脚本版本与 cache_version 不一致"
            except ValueError as exc:
                catalog_problem = str(exc)
        check("/index/catalog_data.js 结构有效且与页面版本一致", not catalog_problem,
              catalog_problem or ("version=%s packages=%d" % (cache_version, len(catalog_data["packages"]))))

        index_problem = ""
        index_detail = "站点未声明文件名索引（旧库/小库，跳过）"
        if catalog_data is None:
            index_problem = "目录数据不可用，无法判定文件名索引"
        else:
            if "name_index" not in catalog_data:
                code, raw = http_get(base + "/index/name_index.js")
                try:
                    validate_name_index(catalog_data, raw if code == 200 else None)
                except ValueError as exc:
                    index_problem = str(exc)
                index_detail = "站点未声明文件名索引（旧库/小库，跳过）"
            else:
                code, raw = http_get(base + "/index/name_index.js")
                if code != 200:
                    index_problem = "已声明文件名索引但请求返回 HTTP %s" % code
                else:
                    count = (catalog_data.get("file_index") or {}).get("count")
                    expected_hits = KNOWN_FULL_LIBRARY_HITS if count == 130107 else None
                    try:
                        result = validate_name_index(catalog_data, raw, expected_hits)
                        index_detail = "schema=%s owners=%d rows=%d bytes=%d hits=%s" % (
                            result["schema"], result["owners"], result["rows"], result["bytes"], result["hits"])
                    except ValueError as exc:
                        index_problem = str(exc)
        check("文件名索引校验（未声明旧库跳过；已声明校验结构/摘要/行数/已知命中）",
              not index_problem, index_problem or index_detail)

        code, body = http_get(base + "/__audio?p=__no_such_pkg__&d=(root)&n=x.mp3")
        check("/__audio 未知包返回 404", code == 404, "code=%s" % code)

        tray_before = tray_pid()
        rc, out, err = run_exe(exe, ["restart"], env, timeout)
        check("restart rc=0", rc == 0, "rc=%s" % rc)
        check("restart 后托盘 PID 不变且存活", bool(tray_before) and tray_pid() == tray_before and pid_alive(tray_before),
              "before=%s after=%s" % (tray_before, tray_pid()))
        code, _ = http_get(base_url() + "/__status")
        check("restart 后服务仍在线", code == 200, "code=%s" % code)

        if args.local_only:
            current = state()
            check("默认启动与重启均只监听本机",
                  all(item.get("mode") == "local" and item.get("host") == "127.0.0.1"
                      for item in (st, current)))
        else:
            rc, out, err = run_exe(exe, ["lan", "on"], env, timeout)
            check("lan on rc=0 且状态为 lan", rc == 0 and state().get("mode") == "lan", "rc=%s mode=%s" % (rc, state().get("mode")))
            rc, out, err = run_exe(exe, ["lan", "off"], env, timeout)
            check("lan off rc=0 且状态恢复 local", rc == 0 and state().get("mode") == "local", "rc=%s mode=%s" % (rc, state().get("mode")))

        # ---------- D 停止面 ----------
        stop_svc_pid, stop_tray_pid, stop_port = state().get("pid"), tray_pid(), int(state().get("port") or 8765)
        rc, out, err = run_exe(exe, ["stop"], env, timeout)
        check("stop rc=0 且输出停服务+关托盘两行",
              rc == 0 and "已停止本地目录服务" in out and "已关闭托盘图标" in out, "rc=%s" % rc)
        check("stop 后状态/托盘文件清除",
              wait_until(lambda: not os.path.exists(state_path) and not os.path.exists(tray_path), 5))
        check("stop 后服务/托盘进程退出", wait_until(lambda: not pid_alive(stop_svc_pid) and not pid_alive(stop_tray_pid), 8),
              "svc=%s tray=%s" % (stop_svc_pid, stop_tray_pid))
        check("stop 后端口关闭", wait_until(lambda: not port_open(stop_port), 5), "port=%s" % stop_port)
        rc, out, err = run_exe(exe, ["status"], env, timeout)
        if default_port_busy:
            check("停止后 status 提示默认端口被其他程序占用", rc == 0 and "非本脚本记录" in out, "rc=%s out=%s" % (rc, out.strip()[:60]))
        else:
            check("停止后 status rc=1 且提示未运行", rc == 1 and "未运行" in out, "rc=%s" % rc)

        # ---------- E 其它入口 ----------
        rc, out, err = run_exe(exe, ["start"], env, timeout)
        check("start rc=0", rc == 0 and os.path.isfile(state_path), "rc=%s" % rc)
        check("start 后 /__status 200", http_get(base_url() + "/__status")[0] == 200)
        rc, out, err = run_exe(exe, ["stop"], env, timeout)
        check("stop（仅服务）rc=0 且状态文件清除", rc == 0 and wait_until(lambda: not os.path.exists(state_path), 5), "rc=%s" % rc)

        rc, out, err = run_exe(exe, ["tray"], env, timeout)
        tray_pid_now = tray_pid()
        check("tray rc=0 且托盘进程存活", rc == 0 and wait_until(lambda: pid_alive(tray_pid_now), 4),
              "rc=%s pid=%s" % (rc, tray_pid_now))
        rc, out, err = run_exe(exe, ["stop"], env, timeout)
        check("tray 后 stop rc=0 且托盘进程退出",
              rc == 0 and wait_until(lambda: not pid_alive(tray_pid_now), 8), "rc=%s pid=%s" % (rc, tray_pid_now))
        check("tray 后托盘文件清除", wait_until(lambda: not os.path.exists(tray_path), 5))

        rc, out, err = run_exe(exe, ["--qr", "--text", "http://127.0.0.1:8765"], env, timeout)
        check("--qr --text 输出 SVG", rc == 0 and "<svg" in out and len(out) > 500, "rc=%s len=%d" % (rc, len(out)))
        rc, out, err = run_exe(exe, ["--qr", "--text", "http://127.0.0.1:8765/" + "x" * 140], env, timeout)
        check("--qr 超长文本 rc=2 且提示过长", rc == 2 and "过长" in (out + err), "rc=%s" % rc)

        rc, out, err = run_exe(exe, ["diag"], env, timeout)
        diags = [f for f in os.listdir(data_dir) if f.startswith("catalog_diag_") and f.endswith(".txt")] if os.path.isdir(data_dir) else []
        report = ""
        if diags:
            with open(os.path.join(data_dir, diags[0]), encoding="utf-8", errors="replace") as fh:
                report = fh.read()
        check("diag rc=0 且报告写入数据目录", rc == 0 and bool(diags) and "系统铃声档案馆" in report and "数据目录" in report,
              "rc=%s files=%s" % (rc, diags))

        rc, out, err = run_exe(exe, ["autostart", "status"], env, timeout)
        check("autostart status rc=0 且输出开机自启状态", rc == 0 and "开机自启：" in out, "rc=%s" % rc)
        if not args.local_only:
            try:
                rc1, out1, err1 = run_exe(exe, ["autostart", "on"], env, timeout)
                expect_cmd = '"%s" --tray' % exe
                after_on = read_run_entry()
                on_ok = rc1 == 0 and after_on[0] == "present" and after_on[1] == expect_cmd
                rc2, out2, err2 = run_exe(exe, ["autostart", "off"], env, timeout)
                after_off = read_run_entry()
                off_ok = rc2 == 0 and after_off[0] == "missing"
                check("autostart on/off 写读删 Run 项", on_ok and off_ok,
                      "on rc=%s entry=%r; off rc=%s entry=%r" % (rc1, after_on, rc2, after_off))
            except OSError as exc:
                check("autostart on/off 写读删 Run 项", False, "读取注册表失败：" + str(exc))
    finally:
        # 只通过验证实例身份的命令清理。失败保留现场，禁止凭临时文件里的 PID 强停。
        try:
            result = subprocess.run([exe, "stop"], env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            if result.returncode:
                raise RuntimeError("stop rc=%d" % result.returncode)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            check("退出并清理测试进程", False, str(exc))
            args.keep_temp = True
        if not args.local_only:
            restore_error = ""
            try:
                current = read_run_entry()
                if current != orig_run:
                    write_run_entry(orig_run)
                    current = read_run_entry()
                if current != orig_run:
                    restore_error = "复读结果与运行前快照不一致：%r != %r" % (current, orig_run)
            except OSError as exc:
                restore_error = "恢复失败：" + str(exc)
            check("退出时 HKCU Run 按原值与原类型还原并复读一致", not restore_error,
                  restore_error or ("snapshot=%r" % (orig_run,)))
        if args.keep_temp:
            print("临时数据目录保留：%s" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    return finish_smoke(time.time() - t_start, args.local_only)


if __name__ == "__main__":
    sys.exit(main())
