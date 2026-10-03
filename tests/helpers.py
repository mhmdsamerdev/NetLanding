"""Run the real `netlanding` process against a throwaway data directory."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager

import pytest


def reset_db(base_currency: str = "USD") -> None:
    """Empty every table, add the settings row, and delete all snapshots."""
    from netlanding import backup, models
    from netlanding.database import SessionLocal

    with SessionLocal() as db:
        for m in (models.Entry, models.Source, models.BankAccount, models.Settings):
            db.query(m).delete()
        db.add(models.Settings(base_currency=base_currency))
        db.commit()
    for p in backup.backups_dir().iterdir():
        p.unlink()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(url: str, data: dict | None = None):
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read()


def env_for(data_dir) -> dict:
    env = {**os.environ, "NETLANDING_DATA_DIR": str(data_dir)}
    env.pop("NETLANDING_DB_URL", None)
    return env


def cli(data_dir, *args, timeout: float = 60) -> subprocess.CompletedProcess:
    """Run `netlanding <args>` to completion; cwd is the data dir."""
    return subprocess.run(
        [sys.executable, "-m", "netlanding", *args],
        env=env_for(data_dir), cwd=data_dir, capture_output=True, text=True, timeout=timeout,
    )


def wait_ready(base: str, proc: subprocess.Popen, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            pytest.fail(f"server exited early with code {proc.returncode}")
        try:
            if request(f"{base}/api/health")[0] == 200:
                return
        except OSError:
            time.sleep(0.2)
    pytest.fail("server did not become ready")


@contextmanager
def server(data_dir, port: int | None = None):
    """Start the server and wait until it answers; yields (base_url, process)."""
    port = port or free_port()
    base = f"http://127.0.0.1:{port}"
    log = (data_dir / "server.log").open("w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "netlanding", "--no-browser", "--port", str(port)],
        env=env_for(data_dir), stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        wait_ready(base, proc)
        yield base, proc
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        log.close()
