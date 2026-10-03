import os
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import reset_db

from netlanding import backup, models
from netlanding.database import SessionLocal
from netlanding.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def seed():
    reset_db()
    with SessionLocal() as db:
        s = models.Source(name="Upwork, Inc.")
        db.add(s)
        db.flush()
        db.add(models.Entry(project_client_name="Acme", gross_amount=100, platform_fee=10,
                            withdrawal_fee=5, source_id=s.id))
        db.commit()


def test_snapshot_is_valid_and_complete():
    path = backup.create_snapshot("manual")
    con = sqlite3.connect(path)
    assert con.execute("select count(*) from entries").fetchone()[0] == 1
    assert con.execute("pragma integrity_check").fetchone()[0] == "ok"


def test_snapshot_if_due_respects_interval():
    assert backup.snapshot_if_due() is not None
    assert backup.snapshot_if_due() is None


NOW = datetime(2026, 6, 30, 12, 0)


def _snapshot_at(ts: datetime) -> str:
    """A snapshot file whose name and modified time both say it was taken at `ts`."""
    name = f"netlanding-{ts:%Y%m%d-%H%M%S}.db"
    path = backup.backups_dir() / name
    path.write_bytes(b"x")
    os.utime(path, (ts.timestamp(), ts.timestamp()))
    return name


def clear_all():
    for p in backup.backups_dir().iterdir():
        p.unlink()


def _prune(*taken: datetime):
    """Create snapshots at the given times, prune as of NOW, return (removed, kept) name sets."""
    names = {ts: _snapshot_at(ts) for ts in taken}
    removed = set(backup.prune(NOW))
    kept = {s["name"] for s in backup.list_snapshots()}
    assert removed.isdisjoint(kept) and removed | kept == set(names.values())
    return {t: n in kept for t, n in names.items()}


def test_prune_keeps_every_snapshot_within_a_week():
    first, same_day, three_days, week = NOW, NOW - timedelta(hours=2), NOW - timedelta(days=3), NOW - timedelta(days=7)
    assert _prune(first, same_day, three_days, week) == {first: True, same_day: True, three_days: True, week: True}


def test_prune_keeps_newest_per_day_between_one_and_four_weeks():
    fresh = NOW
    morning, evening = datetime(2026, 6, 20, 10), datetime(2026, 6, 20, 18)
    next_day = datetime(2026, 6, 21, 12)
    assert _prune(fresh, morning, evening, next_day) == {fresh: True, morning: False, evening: True, next_day: True}


def test_prune_keeps_newest_per_month_beyond_a_month():
    fresh = NOW
    may_old, may_new = datetime(2026, 5, 11, 9), datetime(2026, 5, 16, 9)
    april = datetime(2026, 4, 21, 9)
    assert _prune(fresh, may_old, may_new, april) == {fresh: True, may_old: False, may_new: True, april: True}


def test_prune_never_removes_the_newest_snapshot():
    old = NOW - timedelta(days=400)
    assert _prune(old) == {old: True}


@pytest.mark.parametrize("age", [timedelta(days=7), timedelta(days=30)], ids=["keep-all-limit", "daily-limit"])
def test_prune_age_limits_are_inclusive(age):
    # a snapshot exactly at the limit and one an hour older land in different retention buckets, so both survive
    fresh, at_limit, just_older = NOW, NOW - age, NOW - age - timedelta(hours=1)
    assert _prune(fresh, at_limit, just_older) == {fresh: True, at_limit: True, just_older: True}


def test_export_json():
    body = client.get("/api/data/export.json").json()
    assert body["format"] == "netlanding-export" and body["version"] == 1
    assert len(body["entries"]) == 1 and body["sources"][0]["name"] == "Upwork, Inc."


def test_export_csv():
    r = client.get("/api/data/export.csv")
    text = r.content.decode("utf-8-sig")
    lines = text.strip().splitlines()
    assert lines[0].startswith("id,project_client_name")
    assert '"Upwork, Inc."' in lines[1] and ",85.0," in lines[1]


def test_backup_can_be_created_listed_and_downloaded():
    created = client.post("/api/data/backups")
    assert created.status_code == 201
    name = created.json()["name"]
    assert [b["name"] for b in client.get("/api/data/backups").json()["backups"]] == [name]
    r = client.get(f"/api/data/backups/{name}")
    assert r.status_code == 200 and r.content.startswith(b"SQLite format 3")


def test_download_of_unknown_backup_is_404():
    assert client.get("/api/data/backups/netlanding-20200101-000000.db").status_code == 404
    assert client.get("/api/data/backups/nope.db").status_code == 404


@pytest.mark.parametrize("name", [
    "netlanding-20260101-000000.db",
    "netlanding-20260101-000000-manual.db",
    "netlanding-20260101-000000-preimport-2.db",
])
def test_valid_backup_names(name):
    assert backup.is_valid_name(name)


@pytest.mark.parametrize("name", [
    "", "nope.db", "../../etc/passwd", "netlanding-20260101-000000.db/../x", "/netlanding-20260101-000000.db",
    "..\\netlanding-20260101-000000.db", "netlanding-20260101-000000.db\n", "netlanding-20260101-000000.db\x00.txt",
    "netlanding-\u0662\u0660\u0662\u0666\u0660\u0661\u0660\u0661-000000.db", "netlanding-2026-01-01.db","netlanding-20260101-000000.sqlite", "NETLANDING-20260101-000000.db",
    "netlanding-20260101-000000-Manual.db", "../netlanding-20260101-000000.db",
])
def test_invalid_backup_names(name):
    assert not backup.is_valid_name(name)


@pytest.mark.parametrize("path", [
    "..%2Fsecret.db", "..%2fsecret.db", "%2e%2e%2fsecret.db", "..%5Csecret.db", "....%2F%2Fsecret.db",
    "..%2F..%2Fsecret.db", "../secret.db", "%252e%252e%252fsecret.db",
])
def test_download_cannot_escape_the_backups_folder(path):
    secret = backup.backups_dir().parent / "secret.db"
    secret.write_bytes(b"TOP-SECRET")
    try:
        r = client.get(f"/api/data/backups/{path}")
    finally:
        secret.unlink()
    assert b"TOP-SECRET" not in r.content


def test_snapshots_taken_in_the_same_second_get_numbered_suffixes(monkeypatch):
    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 6, 30, 12, 0, 0)

    monkeypatch.setattr(backup, "datetime", FrozenClock)
    names = [backup.create_snapshot("preimport").name for _ in range(3)]
    assert names == [
        "netlanding-20260630-120000-preimport.db",
        "netlanding-20260630-120000-preimport-2.db",
        "netlanding-20260630-120000-preimport-3.db",
    ]
    assert all(backup.is_valid_name(n) for n in names)


@pytest.mark.parametrize("hours_ago, due", [(23, False), (25, True)])
def test_automatic_snapshot_is_due_after_24_hours(hours_ago, due):
    path = backup.create_snapshot("manual")
    t = (datetime.now() - timedelta(hours=hours_ago)).timestamp()
    os.utime(path, (t, t))
    made = backup.snapshot_if_due()
    assert (made is not None) is due
    if due:
        assert made.name.endswith("-auto.db")


def test_listing_ignores_foreign_files_and_lists_newest_first():
    d = backup.backups_dir()
    older, newer = "netlanding-20260101-000000.db", "netlanding-20260102-000000.db"
    (d / older).write_bytes(b"x")
    (d / newer).write_bytes(b"x")
    (d / "notes.txt").write_text("not a backup")
    folder = d / "netlanding-20260103-000000.db"  # a folder with a valid-looking name
    folder.mkdir()
    try:
        assert [s["name"] for s in backup.list_snapshots()] == [newer, older]
    finally:
        folder.rmdir()


def test_backup_failure_is_reported_as_a_500(monkeypatch):
    def boom(reason=""):
        raise RuntimeError("disk full")

    monkeypatch.setattr(backup, "create_snapshot", boom)
    r = client.post("/api/data/backups")
    assert r.status_code == 500 and r.json()["detail"] == "disk full"


def test_prune_week_limit_is_seven_days():
    # two snapshots on one calendar day are thinned only once both are older than a week
    fresh = NOW
    under_new, under_old = datetime(2026, 6, 23, 14), datetime(2026, 6, 23, 13)
    assert _prune(fresh, under_new, under_old) == {fresh: True, under_new: True, under_old: True}
    clear_all()
    over_new, over_old = datetime(2026, 6, 23, 11), datetime(2026, 6, 23, 10)
    assert _prune(fresh, over_new, over_old) == {fresh: True, over_new: True, over_old: False}


def test_prune_daily_limit_is_thirty_days():
    # two days of one month stay separate while under 30 days old and merge into one bucket after that
    fresh = NOW
    under_new, under_old = datetime(2026, 6, 3, 9), datetime(2026, 6, 2, 9)
    assert _prune(fresh, under_new, under_old) == {fresh: True, under_new: True, under_old: True}
    clear_all()
    over_new, over_old = datetime(2026, 5, 30, 9), datetime(2026, 5, 29, 9)
    assert _prune(fresh, over_new, over_old) == {fresh: True, over_new: True, over_old: False}
