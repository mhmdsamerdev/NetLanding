import csv
import json
import socket
import sys
import threading
import time
from datetime import date

import pytest
from helpers import cli, free_port, request, server

from netlanding import __version__

pytestmark = pytest.mark.slow

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="uses POSIX signals")


def test_version():
    r = cli(".", "--version")
    assert r.returncode == 0 and r.stdout.strip() == f"netlanding {__version__}"


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_invalid_port_is_rejected(tmp_path, port):
    r = cli(tmp_path, "--no-browser", f"--port={port}")
    assert r.returncode == 2 and "invalid port" in r.stderr


def test_unknown_command_fails(tmp_path):
    assert cli(tmp_path, "bogus").returncode == 2


def test_stop_when_nothing_is_running(tmp_path):
    r = cli(tmp_path, "stop")
    assert r.returncode == 0 and "not running" in r.stdout


def test_stale_pid_file_is_ignored_and_removed(tmp_path):
    (tmp_path / "netlanding.pid").write_text(json.dumps({"pid": 2**22 + 12345, "host": "127.0.0.1", "port": 1}))
    r = cli(tmp_path, "stop")
    assert r.returncode == 0 and "not running" in r.stdout
    assert not (tmp_path / "netlanding.pid").exists()


def test_backup_without_a_database_is_an_error(tmp_path):
    r = cli(tmp_path, "backup")
    assert r.returncode == 1 and "no file-based SQLite database" in r.stderr
    assert not (tmp_path / "backups").exists() or not any((tmp_path / "backups").iterdir())


def test_backup_then_list(tmp_path):
    assert cli(tmp_path, "export").returncode == 0  # creates the database
    r = cli(tmp_path, "backup")
    assert r.returncode == 0 and "Snapshot saved:" in r.stdout
    files = list((tmp_path / "backups").glob("*.db"))
    assert len(files) == 1 and files[0].name.endswith("-manual.db")

    listing = cli(tmp_path, "backups")
    assert listing.returncode == 0 and files[0].name in listing.stdout


def test_backups_with_none_lists_nothing(tmp_path):
    r = cli(tmp_path, "backups")
    assert r.returncode == 0 and r.stdout.startswith("Backups in ")
    assert len(r.stdout.strip().splitlines()) == 1


def test_export_json_default_name_in_cwd(tmp_path):
    r = cli(tmp_path, "export")
    out = tmp_path / f"netlanding-{date.today():%Y%m%d}.json"
    assert r.returncode == 0 and out.name in r.stdout
    data = json.loads(out.read_text(encoding="utf-8"))
    assert (data["format"], data["entries"]) == ("netlanding-export", [])


def test_export_csv_to_chosen_path(tmp_path):
    out = tmp_path / "sub.csv"
    r = cli(tmp_path, "export", "--format", "csv", "-o", str(out))
    assert r.returncode == 0
    header = next(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert header[:3] == ["id", "project_client_name", "gross_amount"]


def test_export_rejects_unknown_format(tmp_path):
    assert cli(tmp_path, "export", "--format", "xml").returncode == 2


def test_port_already_in_use(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        r = cli(tmp_path, "--no-browser", f"--port={s.getsockname()[1]}")
    assert r.returncode == 1 and "already in use" in r.stderr


@posix_only
def test_second_start_detects_the_running_instance(tmp_path):
    with server(tmp_path) as (base, _):
        r = cli(tmp_path, "--no-browser", f"--port={free_port()}")
    assert r.returncode == 0 and "already running" in r.stdout and base in r.stdout


@posix_only
def test_stop_shuts_down_a_running_server(tmp_path):
    with server(tmp_path) as (base, proc):
        # the server is our child: reap it as it exits, or it lingers as a zombie that `stop` sees as alive
        threading.Thread(target=proc.wait, daemon=True).start()
        r = cli(tmp_path, "stop")
        assert r.returncode == 0 and "stopped" in r.stdout
        assert proc.wait(timeout=20) is not None
        deadline = time.monotonic() + 5
        while (tmp_path / "netlanding.pid").exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not (tmp_path / "netlanding.pid").exists()
        with pytest.raises(OSError):
            request(f"{base}/api/health")
