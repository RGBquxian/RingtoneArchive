# -*- coding: utf-8 -*-
"""第 37 项：打包产物冒烟脚本（把第 28 项 windowed 冒烟固化为可重复执行的一次性脚本）。

用法：
  python tools/smoke_exe.py                              # 默认测 dist/RingtoneArchive/RingtoneArchive.exe
  python tools/smoke_exe.py --exe "C:\\...\\RingtoneArchive.exe"  # 安装版（安装目录里的 exe）/ 任意 onedir 产物
  python tools/smoke_exe.py --local-only                 # 只测本机，不切换 LAN、不写自启项，不查询更新
  python tools/smoke_exe.py --keep-temp -v               # 保留临时数据目录、打印每次调用的输出

默认 36 项检查（全部通过打印 `SMOKE OK 36/36`、退出码 0；任一失败打印 FAIL 明细、退出码 1）：
  A 参数面：exe 存在、--version、--help、未知参数 rc=2 且不误启动
  B 默认动作（RINGTONE_NO_BROWSER=1）：打印地址、起托盘+服务、状态文件/服务进程/托盘进程就绪
  C 服务面：status、/__status、/__update 当前版本与 --version 一致、/index/catalog.html、/index/name_index.js 可选文件名索引、/__audio 未知包 404、restart（托盘 PID 不变、服务仍在线）、lan on/off
  D 停止面：stop（两行输出）、状态/托盘文件清空、进程退出、端口关闭、停止后 status（默认端口空闲时 rc=1「未运行」；被外部程序占用时提示「非本脚本记录」）
  E 其它入口：start/stop、tray/stop、--qr --text（SVG）/ 超长文本 rc=2、diag 落盘报告、autostart status/on/off
隔离：把子进程的 LOCALAPPDATA 指到 %TEMP%\\ringtone_smoke_xxx，打包版数据目录随之落到该临时目录
（不碰真实 %LOCALAPPDATA%\\RingtoneArchive，也不在工作区/exe 目录写任何文件）；并设
RINGTONE_NO_BROWSER=1 / RINGTONE_NO_MSGBOX=1 / RINGTONE_NO_FOLDER_DIALOG=1，全程不打开浏览器或窗口。
跑完删除临时目录（--keep-temp 保留）。autostart 检查会临时写 HKCU\\...\\Run\\RingtoneArchiveCatalog，
结束（含中途失败）时一律还原成运行前的值。
纯标准库；仅支持 Windows。
"""
import argparse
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
else:
    import catalog_paths as paths

HERE = paths.SITE_ROOT
DEFAULT_EXE = os.path.join(HERE, "dist", "RingtoneArchive", "RingtoneArchive.exe")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "RingtoneArchiveCatalog"
STRIP_ENV = ("RINGTONE_APP_DEBUG", "RINGTONE_APP_GEOM", "RINGTONE_APP_WINDOW", "RINGTONE_BROWSER",
             "RINGTONE_FFMPEG", "RINGTONE_WEBVIEW2", "RINGTONE_WEBVIEW2_ARGS", "RINGTONE_WEBVIEW2_DATA",
             "RINGTONE_UNINSTALL_DELETE_DATA")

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


def reg_get_run_value():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            try:
                value, _ = winreg.QueryValueEx(key, RUN_NAME)
                return value
            except FileNotFoundError:
                return None
    except OSError:
        return None


def reg_set_run_value(value):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, value)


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
    ap = argparse.ArgumentParser(description="打包产物冒烟（默认 36 项检查，隔离数据目录，不打开浏览器或窗口）")
    ap.add_argument("--local-only", action="store_true",
                    help="只测本机，跳过 LAN 切换与自启写入，禁用在线更新，临时文件放在项目 .workbuddy/ 内")
    ap.add_argument("--exe", default=DEFAULT_EXE, help="要测的 RingtoneArchive.exe（默认 %s）" % DEFAULT_EXE)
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

    check("exe 存在：%s" % exe, os.path.isfile(exe))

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
    orig_run = None if args.local_only else reg_get_run_value()
    t_start = time.time()

    def state():
        return read_json(state_path)

    def tray_pid():
        return read_json(tray_path).get("pid")

    def base_url():
        st = state()
        return "http://127.0.0.1:%d" % int(st.get("port") or 8765)

    try:
        # ---------- A 参数面 ----------
        rc, out, err = run_exe(exe, ["--version"], env, timeout)
        m = re.search(r"RingtoneArchive\s+(\d+\.\d+\.\d+)", out)
        version = m.group(1) if m else ""
        check("--version 输出版本号", rc == 0 and bool(m), "rc=%s out=%r" % (rc, out[:80]))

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
        check("/__update 当前版本与 --version 一致",
              code == 200 and bool(version) and update.get("current") == version,
              "code=%s current=%r expected=%r" % (code, update.get("current"), version))

        code, body = http_get(base + "/index/catalog.html")
        check("/index/catalog.html 200 且体积正常", code == 200 and len(body) > 100000, "code=%s len=%d" % (code, len(body)))

        code, body = http_get(base + "/index/name_index.js")
        check("/index/name_index.js 200 且含可选文件名索引",
              code == 200 and len(body) > 100000 and b"window.CATALOG_NAME_INDEX" in body,
              "code=%s len=%d" % (code, len(body)))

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
            rc1, out1, err1 = run_exe(exe, ["autostart", "on"], env, timeout)
            expect_cmd = '"%s" --tray' % exe
            on_ok = rc1 == 0 and reg_get_run_value() == expect_cmd
            rc2, out2, err2 = run_exe(exe, ["autostart", "off"], env, timeout)
            off_ok = rc2 == 0 and reg_get_run_value() is None
            check("autostart on/off 写读删 Run 项", on_ok and off_ok,
                  "on rc=%s val=%r; off rc=%s val=%r" % (rc1, reg_get_run_value() if not on_ok else expect_cmd, rc2, reg_get_run_value()))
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
        try:
            if not args.local_only and reg_get_run_value() != orig_run:
                reg_set_run_value(orig_run)
        except Exception as exc:
            check("恢复开机自启注册表", False, str(exc))
        if args.keep_temp:
            print("临时数据目录保留：%s" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    failed = [name for name, ok, _ in RESULTS if not ok]
    elapsed = time.time() - t_start
    if failed:
        print("SMOKE FAIL %d/%d 失败项：%s（%.1fs）" % (len(RESULTS) - len(failed), len(RESULTS), "；".join(failed), elapsed))
        return 1
    print("SMOKE OK %d/%d（%.1fs）" % (len(RESULTS), len(RESULTS), elapsed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
