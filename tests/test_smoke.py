import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request

import pytest


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _request(url: str, data: dict | None = None):
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read()


def _wait_ready(base: str, proc: subprocess.Popen, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            pytest.fail(f"server exited early with code {proc.returncode}")
        try:
            if _request(f"{base}/api/health")[0] == 200:
                return
        except OSError:
            time.sleep(0.2)
    pytest.fail("server did not become ready")


def test_real_server_starts_serves_and_stops_cleanly(tmp_path):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "NETLANDING_DATA_DIR": str(tmp_path)}
    env.pop("NETLANDING_DB_URL", None)
    log = (tmp_path / "server.log").open("w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "netlanding", "--no-browser", "--port", str(port)],
        env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        _wait_ready(base, proc)

        status, body = _request(f"{base}/")
        assert status == 200 and b"<html" in body.lower()

        assert _request(f"{base}/api/sources", {"name": "Smoke"})[0] == 201
        sources = json.loads(_request(f"{base}/api/sources")[1])
        assert [s["name"] for s in sources] == ["Smoke"]

        if sys.platform == "win32":
            return
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=20) == 0, (tmp_path / "server.log").read_text()
        assert any(p.name.endswith("-shutdown.db") for p in (tmp_path / "backups").iterdir()), (
            "no snapshot written on shutdown"
        )
        assert not (tmp_path / "netlanding.pid").exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        log.close()
