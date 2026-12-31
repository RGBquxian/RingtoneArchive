"""在临时站点运行真实 serve_catalog.main，不读个人配置、旧工作区或素材库。"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import urlencode

from .mini_catalog import sample_audio, write_sample_zip

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
HTML = b"<!doctype html><title>Test catalog</title>"
ENTRY = {"p": "p0026", "d": "Alarm tones", "n": "测试 01.wav"}

def isolated_env():
    env = dict(os.environ, RINGTONE_FFMPEG="off", PYTHONUTF8="1")
    for key in ("RINGTONE_INDEX_DIR", "RINGTONE_SOURCE_ROOT", "PYTHONPATH"):
        env.pop(key, None)
    return env


def make_site(site, missing):
    tools = site / "tools"
    tools.mkdir()
    for name in ("serve_catalog", "catalog_access", "catalog_ffmpeg", "catalog_audio", "catalog_process", "catalog_paths", "catalog_library", "catalog_qr", "catalog_synth"):
        shutil.copyfile(ROOT / "tools" / (name + ".py"), tools / (name + ".py"))
    index = site / "index"
    index.mkdir()
    library = site / "library"
    data = {"meta": {"source_root": str(library)}, "packages": [
        {"id": ENTRY["p"], "path": "sample.zip"}, {"id": "p0065", "path": "absent.zip"}
    ]}
    (index / "embed_index.json").write_text(json.dumps(data), encoding="utf-8")
    (index / "catalog.html").write_bytes(HTML)
    archive = library / "sample.zip"
    if missing:
        # 目录缺失时保留一条真实登记记录，才能区分服务 409 与未登记文件 404。
        size, audio = len(sample_audio()), b""
    else:
        audio = write_sample_zip(archive, ENTRY["d"] + "/" + ENTRY["n"])
        size = len(audio)
    (index / "files").mkdir()
    for pid in ("p0026", "p0065"):
        rows = [dict(ENTRY, p=pid, e="wav", s=size)]
        (index / "files" / (pid + ".js")).write_text(
            'window.CATALOG_FILES=window.CATALOG_FILES||{};window.CATALOG_FILES["' + pid + '"]=' +
            json.dumps(rows) + ";", encoding="utf-8")
    return audio


class Client:
    def __init__(self, site, port, audio, process):
        self.site, self.port, self.audio, self.process = site, port, audio, process
        self.state = site / ".workbuddy" / "catalog_service.json"

    def request(self, path, headers=None, body=None, method=None, host=HOST):
        conn = HTTPConnection(host, self.port, timeout=4)
        phase, status = "send", None
        try:
            conn.request(method or ("GET" if body is None else "POST"), path, body, headers or {})
            phase = "response"
            response = conn.getresponse()
            phase, status = "body", response.status
            return status, response.headers, response.read()
        except (OSError, HTTPException) as exc:
            # unittest 自带用例名。只记阶段、状态和进程信息，绝不重发管理请求。
            info = {"phase": phase, "http": status, "server_exit": self.process.poll(),
                    "error": getattr(exc, "winerror", None) or getattr(exc, "errno", None)}
            exc.request_diagnostic = info
            if hasattr(exc, "add_note"):
                exc.add_note(f"HTTP diagnostic {info}")
            raise
        finally:
            conn.close()

    def get_audio(self, headers=None, **params):
        return self.request("/__audio?" + urlencode({**ENTRY, **params}), headers)

    def wait_ready(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"Test server exited during startup, rc={self.process.returncode}")
            try:
                status, _, body = self.request("/__status")
            except OSError:
                time.sleep(0.05)
                continue
            if status != 200 or json.loads(body)["pid"] != self.process.pid:
                raise RuntimeError(f"Unexpected server during startup, HTTP {status}")
            return
        raise TimeoutError("Test server did not start")

    def stop(self):
        state = json.loads(self.state.read_text(encoding="utf-8"))
        if state["pid"] != self.process.pid or state["port"] != self.port:
            raise AssertionError("Test service identity changed")
        headers = {"Content-Type": "application/json", "X-Ringtone-Token": state["token"]}
        status, _, body = self.request("/__service", headers, b'{"action":"stop"}')
        if status != 200 or not json.loads(body)["accepted"]:
            raise AssertionError(f"Stop rejected, HTTP {status}")
        if self.process.wait(timeout=6) != 0 or self.state.exists():
            raise AssertionError(f"Unclean server shutdown, rc={self.process.returncode}")


@contextmanager
def running_service(*, missing=False):
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        site = Path(temp)
        audio = make_site(site, missing)
        with start_site(site, audio) as client:
            yield client


@contextmanager
def start_site(site, audio, *options, adapter=None):
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-B", "tools/serve_catalog.py", "--host", HOST,
               "--port", str(port), *options]
    if adapter:
        # 只在夹具子进程注入网卡地址，在同一机器的第二个回环地址执行 LAN 断言。
        command[2:3] = ["-c", "from tools import serve_catalog as s; "
                        "s.lan_ip = lambda: %r; s.main()" % adapter]
    with subprocess.Popen(command, cwd=site, env=isolated_env(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8") as proc:
        try:
            client = Client(site, port, audio, proc)
            client.wait_ready()
            try:
                yield client
            finally:
                if proc.poll() is None or sys.exc_info()[0] is None:
                    client.stop()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
