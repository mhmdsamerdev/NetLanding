import json
import signal
import sys

import pytest
from helpers import request, server

pytestmark = pytest.mark.slow


def test_real_server_starts_serves_and_stops_cleanly(tmp_path):
    with server(tmp_path) as (base, proc):
        status, body = request(f"{base}/")
        assert status == 200 and b"<html" in body.lower()

        assert request(f"{base}/api/sources", {"name": "Smoke"})[0] == 201
        sources = json.loads(request(f"{base}/api/sources")[1])
        assert [s["name"] for s in sources] == ["Smoke"]

        if sys.platform == "win32":
            return
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=20) == 0, (tmp_path / "server.log").read_text()
        assert any(p.name.endswith("-shutdown.db") for p in (tmp_path / "backups").iterdir()), (
            "no snapshot written on shutdown"
        )
        assert not (tmp_path / "netlanding.pid").exists()
