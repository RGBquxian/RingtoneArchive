"""本机管理凭据与局域网浏览会话分离。仅使用标准库。"""
import hmac
import json
import os
import secrets
import tempfile
import threading
import time
from http.cookies import SimpleCookie, CookieError

LOOPBACK = ("127.0.0.1", "localhost", "[::1]")
SESSION_SECONDS = 8 * 3600
PAIR_SECONDS = 600


def _owner_only(filename):
    if os.name != "nt":
        os.chmod(filename, 0o600)
        return
    # 先为尚未写入凭据的临时文件设置受保护的 DACL，禁止继承目录的宽松权限。
    import ctypes as c
    adv = c.WinDLL("advapi32", use_last_error=True)
    desc = c.c_void_p()
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            "D:P(A;;FA;;;OW)", 1, c.byref(desc), None):
        raise c.WinError(c.get_last_error())
    try:
        if not adv.SetFileSecurityW(str(filename), c.c_uint32(0x80000004), desc):
            raise c.WinError(c.get_last_error())
    finally:
        c.WinDLL("kernel32").LocalFree(desc)


def private_write(filename, data):
    folder = os.path.dirname(os.path.abspath(filename))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            _owner_only(tmp)
            stream.write(data)
        os.replace(tmp, filename)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write_record(filename, state):
    private_write(filename, json.dumps(state, ensure_ascii=False, indent=2))


def header(headers, name, default=None):
    values = headers.get_all(name) or []
    return values[0] if len(values) == 1 else (default if not values else None)


def same_site(headers, port, lan_address, *, write=False):
    """要求精确主机及端口。无浏览器元数据的本机 CLI 仍须提供管理令牌。"""
    host = (header(headers, "Host") or "").lower()
    local = {f"{h}:{port}" for h in LOOPBACK}
    if port == 80:
        local.update(LOOPBACK)
    lan = {f"{lan_address}:{port}"} if lan_address else set()
    if port == 80 and lan_address:
        lan.add(lan_address)
    if host not in local | lan:
        return None
    origin = header(headers, "Origin", "")
    site = header(headers, "Sec-Fetch-Site", "")
    if origin not in ("", "http://" + host) or site not in ("", "same-origin", "none"):
        return None
    if write and site and (site != "same-origin" or not origin):
        return None
    return "local" if host in local else "lan"


class Access:
    def __init__(self, address=None):
        self.admin = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.reset(address)

    def reset(self, address):
        with self.lock:
            self.address = address
            self.sessions = {}
            self.renew()

    def renew(self):
        self.invite = secrets.token_urlsafe(24)
        self.until = time.monotonic() + PAIR_SECONDS

    def url(self, port):
        with self.lock:
            if not self.address or self.address in LOOPBACK:
                return ""
            if time.monotonic() >= self.until:
                self.renew()
            return f"http://{self.address}:{port}/__pair?code={self.invite}"

    def pair(self, code):
        with self.lock:
            now = time.monotonic()
            if (not self.address or now >= self.until or not code.isascii()
                    or not hmac.compare_digest(self.invite, code)):
                return None
            self.renew()
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            if len(self.sessions) >= 32:
                self.sessions.pop(next(iter(self.sessions)))
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = now + SESSION_SECONDS
            return sid

    def authorized(self, headers):
        try:
            cookie = SimpleCookie(header(headers, "Cookie") or "")
            key = cookie["ringtone_session"].value
        except (CookieError, KeyError, ValueError):
            return False
        with self.lock:
            return self.sessions.get(key, 0) > time.monotonic()

    def manages(self, headers):
        value = header(headers, "X-Ringtone-Token") or ""
        return value.isascii() and hmac.compare_digest(self.admin, value)
