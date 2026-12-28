"""服务和托盘自行登记。停止时验证实例，强停仅操作已复核的进程句柄。"""
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path

_ENTRY = None
_MARKER = None


def program_path(script):
    return os.path.normcase(os.path.realpath(sys.executable if getattr(sys, "frozen", False) else script))


def _name(state):
    fields = [state[k] for k in ("pid", "created", "exe", "program", "role", "instance_id")]
    return "RingtoneArchive_" + hashlib.sha256(json.dumps(fields).encode()).hexdigest()


if os.name == "nt":
    import ctypes as c
    from ctypes import wintypes as w

    _kernel = c.WinDLL("kernel32", use_last_error=True)
    _QUERY, _SYNC, _KILL = 0x1000, 0x100000, 1

    def _api(name, result, *args):
        fn = getattr(_kernel, name)
        fn.restype, fn.argtypes = result, args
        return fn

    _open = _api("OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    _close = _api("CloseHandle", w.BOOL, w.HANDLE)
    _wait = _api("WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    _terminate = _api("TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    _times = _api("GetProcessTimes", w.BOOL, w.HANDLE, *([c.POINTER(c.c_uint64)] * 4))
    _image = _api("QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD))
    _create_event = _api("CreateEventW", w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
    _open_event = _api("OpenEventW", w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)

    def _handle(pid, kill=False):
        h = _open(_QUERY | _SYNC | (_KILL if kill else 0), False, pid)
        if not h and c.get_last_error() != 87:  # ERROR_INVALID_PARAMETER 表示 PID 已消失
            raise c.WinError(c.get_last_error())
        return h

    def _windows_info(handle):
        times = [c.c_uint64() for _ in range(4)]
        size = w.DWORD(32768)
        buf = c.create_unicode_buffer(size.value)
        if not _times(handle, *map(c.byref, times)) or not _image(handle, 0, buf, c.byref(size)):
            raise c.WinError(c.get_last_error())
        return times[0].value, os.path.normcase(os.path.realpath(buf.value))

    def _details(pid):
        h = _handle(pid)
        if not h:
            return None
        try:
            return None if _wait(h, 0) == 0 else _windows_info(h)
        finally:
            _close(h)

    def _mark(name):
        handle = _create_event(None, True, False, "Local\\" + name)
        if not handle:
            raise c.WinError(c.get_last_error())
        return handle  # 持有至本进程退出，状态文件中的标识单独无效

    def _present(state):
        h = _open_event(_SYNC, False, "Local\\" + _name(state))
        if not h:
            if c.get_last_error() == 2:
                return False
            raise c.WinError(c.get_last_error())
        _close(h)
        return True

else:
    # Linux CI 以 /proc 的启动时刻和进程持有的临时描述符核验。其他平台不按裸 PID 强停。
    def _details(pid):
        base = Path("/proc") / str(pid)
        try:
            fields = (base / "stat").read_bytes().rsplit(b") ", 1)[1].split()
            if fields[0] == b"Z":
                return None
            return int(fields[19]), os.path.realpath(os.readlink(base / "exe"))
        except (FileNotFoundError, ProcessLookupError):
            return None

    def _mark(name):
        if not hasattr(os, "memfd_create"):
            raise OSError("当前平台无法创建可复核的进程标识")
        return os.memfd_create(name, os.MFD_CLOEXEC)

    def _present(state):
        fd = state.get("marker_fd")
        if type(fd) is not int or fd < 0:
            return False
        try:
            return os.readlink("/proc/%d/fd/%d" % (state["pid"], fd)) == "/memfd:%s (deleted)" % _name(state)
        except (FileNotFoundError, ProcessLookupError):
            return False


def identity(script, role):
    global _ENTRY, _MARKER
    if _ENTRY is None or _ENTRY["pid"] != os.getpid():
        pid = os.getpid()
        info = _details(pid)
        if not info:
            raise OSError("无法读取进程创建时间及可执行文件")
        state = dict(pid=pid, created=info[0], exe=info[1], program=program_path(script),
                     role=role, instance_id=secrets.token_hex(16))
        _MARKER = _mark(_name(state))
        if os.name != "nt":
            state["marker_fd"] = _MARKER
        _ENTRY = state
    if (_ENTRY["program"], _ENTRY["role"]) != (program_path(script), role):
        raise ValueError("一个进程只能登记一种角色")
    return _ENTRY.copy()


def matches(state, script, role):
    if not isinstance(state, dict) or type(state.get("pid")) is not int or not 0 < state["pid"] < 2**32:
        return False
    if (state.get("role") != role or state.get("program") != program_path(script)
            or type(state.get("created")) is not int or not isinstance(state.get("exe"), str)
            or not isinstance(state.get("instance_id"), str) or len(state["instance_id"]) != 32):
        return False
    return _present(state) and _details(state["pid"]) == (state["created"], state["exe"])


def wait_exit(state, script, role, timeout=4.0):
    deadline = time.monotonic() + timeout
    while matches(state, script, role):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def force_stop(state, script, role):
    """二次核验后在同一句柄上结束并等待，绝不按进程名、进程树或裸 PID 终止。"""
    if not matches(state, script, role) or state["pid"] == os.getpid():
        return False
    if os.name == "nt":
        h = _handle(state["pid"], kill=True)
        if not h:
            return False
        try:
            if _windows_info(h) != (state["created"], state["exe"]) or not _present(state):
                return False
            if not _terminate(h, 1):
                raise c.WinError(c.get_last_error())
            return _wait(h, 4000) == 0
        finally:
            _close(h)
    import signal
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        return False
    fd = os.pidfd_open(state["pid"])
    try:
        if not matches(state, script, role):
            return False
        signal.pidfd_send_signal(fd, signal.SIGKILL)
        return wait_exit(state, script, role)
    finally:
        os.close(fd)
