"""本机管理凭据与局域网浏览会话分离。仅使用标准库。"""
import hmac
import ipaddress
import json
import os
import secrets
import socket
import tempfile
import threading
import time
from http.cookies import SimpleCookie, CookieError

LOOPBACK = ("127.0.0.1", "localhost", "[::1]")
SESSION_SECONDS = 8 * 3600
PAIR_SECONDS = 600


# IPv4Address.is_private 还包含测试、文档等网段，不能当作家庭/办公局域网判断。
_LAN_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
_BENCHMARK = ipaddress.IPv4Network("198.18.0.0/15")


def select_lan_ip(candidates):
    """同优先级保留路由顺序，常规内网地址优先于其他可路由单播地址。"""
    fallback = None
    for value in candidates:
        try:
            ip = ipaddress.IPv4Address(value)
        except ValueError:
            continue
        if (ip in _BENCHMARK or ip.is_link_local or ip.is_loopback or ip.is_unspecified
                or ip.is_multicast or ip.is_reserved):
            continue
        if any(ip in network for network in _LAN_NETWORKS):
            return str(ip)
        if ip.is_global and fallback is None:
            fallback = str(ip)
    if fallback:
        return fallback
    raise OSError("没有可用的局域网 IPv4 地址，请检查 Wi-Fi 或通过 serve_catalog.py --host 手动指定网卡地址。")


def lan_ip():
    candidates = []
    try:
        # UDP connect 只查询路由。虚拟网卡占用默认路由时仍需检查其余接口。
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.connect(("10.255.255.255", 1))
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        records = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM)
        candidates.extend(address[0] for *_, address in records)
    except OSError:
        pass
    return select_lan_ip(candidates)


def _user_sid():
    """取当前进程的 Windows 用户 SID，不依赖账户名或所有者别名的解释。"""
    import ctypes as c
    adv = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    token, length = c.c_void_p(), c.c_ulong()
    # GetCurrentProcess() 的伪句柄为 -1。TOKEN_QUERY = 8，TokenUser = 1。
    if not adv.OpenProcessToken(c.c_void_p(-1), 8, c.byref(token)):
        raise c.WinError(c.get_last_error())
    try:
        adv.GetTokenInformation(token, 1, None, 0, c.byref(length))
        if length.value < c.sizeof(c.c_void_p):
            raise c.WinError(c.get_last_error())
        info = c.create_string_buffer(length.value)
        if not adv.GetTokenInformation(token, 1, info, len(info), c.byref(length)):
            raise c.WinError(c.get_last_error())
        # TOKEN_USER 的首字段为 SID_AND_ATTRIBUTES.Sid，其缓冲区由 info 持有。
        sid = c.c_wchar_p()
        if not adv.ConvertSidToStringSidW(c.c_void_p.from_buffer(info), c.byref(sid)):
            raise c.WinError(c.get_last_error())
        try:
            return sid.value
        finally:
            kernel.LocalFree(sid)
    finally:
        kernel.CloseHandle(token)


def _owner_only(filename):
    if os.name != "nt":
        os.chmod(filename, 0o600)
        return
    # 先为尚未写入凭据的临时文件设置受保护的 DACL，禁止继承目录的宽松权限。
    import ctypes as c
    adv = c.WinDLL("advapi32", use_last_error=True)
    desc = c.c_void_p()
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            f"D:P(A;;FA;;;{_user_sid()})", 1, c.byref(desc), None):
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
