import json
import sqlite3

import pytest
from fastapi.testclient import TestClient
from helpers import reset_db

from netlanding import backup, models
from netlanding.database import SessionLocal
from netlanding.main import app

client = TestClient(app)


def _reset(rows=2):
    reset_db("EUR")
    with SessionLocal() as db:
        s = models.Source(name="Upwork")
        b = models.BankAccount(name="Wise")
        db.add_all([s, b])
        db.flush()
        for i in range(rows):
            db.add(models.Entry(project_client_name=f"Client {i}", gross_amount=100 + i,
                                platform_fee=10, source_id=s.id, bank_account_id=b.id))
        db.commit()


def _counts():
    with SessionLocal() as db:
        return db.query(models.Entry).count(), db.query(models.Source).count()


def _preview(raw):
    return client.post("/api/data/import/preview", content=raw)


def _apply(token, mode):
    return client.post("/api/data/import/apply", json={"token": token, "mode": mode})


@pytest.fixture(autouse=True)
def fresh():
    _reset()


def test_replace_roundtrip_restores_everything():
    export = client.get("/api/data/export.json").content
    _reset(rows=0)
    p = _preview(export).json()
    assert p["file"]["entries"] == 2 and p["current"]["entries"] == 0 and p["merge"]["new"] == 2
    r = _apply(p["token"], "replace").json()
    assert r["added"] == 2
    assert _counts() == (2, 1)
    assert client.get("/api/settings").json()["base_currency"] == "EUR"


def test_merge_is_idempotent_and_keeps_repeated_rows():
    with SessionLocal() as db:
        db.add(models.Entry(project_client_name="Client 0", gross_amount=100, platform_fee=10,
                            source_id=db.query(models.Source).first().id))
        db.commit()  # genuine repeat of Client 0
    export = client.get("/api/data/export.json").content
    assert _counts()[0] == 3
    p = _preview(export).json()
    assert p["merge"] == {"new": 0, "duplicates": 3}
    assert _apply(p["token"], "merge").json()["added"] == 0
    assert _counts()[0] == 3


def test_merge_adds_only_missing_and_maps_sources():
    export = json.loads(client.get("/api/data/export.json").content)
    export["sources"].append({"id": 99, "name": "Fiverr", "created_at": None})
    export["entries"].append({"id": 77, "project_client_name": "New", "gross_amount": 5,
                              "gross_currency": "USD", "source_id": 99, "status": "Pending"})
    p = _preview(json.dumps(export).encode()).json()
    assert p["merge"]["new"] == 1
    assert _apply(p["token"], "merge").json() == {"added": 1, "skipped": 2, "safety_snapshot": _snap()}
    assert _counts() == (3, 2)


def _snap():
    return backup.list_snapshots()[0]["name"]


def _preview_apply(payload: dict, mode: str):
    p = _preview(json.dumps(payload).encode())
    assert p.status_code == 200, p.text
    r = _apply(p.json()["token"], mode)
    assert r.status_code == 200, r.text


def _entry_names():
    with SessionLocal() as db:
        return sorted(e.project_client_name for e in db.query(models.Entry))


def test_restore_from_snapshot_then_undo_via_safety_snapshot():
    snap = backup.create_snapshot("manual").name  # holds the two seeded entries
    with SessionLocal() as db:
        db.query(models.Entry).delete()
        db.commit()
    assert _entry_names() == []

    p = client.post(f"/api/data/import/preview?snapshot={snap}").json()
    r = _apply(p["token"], "replace").json()
    assert _entry_names() == ["Client 0", "Client 1"]
    assert r["safety_snapshot"].endswith("-preimport.db")

    # undo: the safety snapshot was taken right before the import, when there were no entries
    u = client.post(f"/api/data/import/preview?snapshot={r['safety_snapshot']}").json()
    _apply(u["token"], "replace")
    assert _entry_names() == []


def test_sqlite_upload():
    path = backup.create_snapshot("manual")
    p = _preview(path.read_bytes()).json()
    assert p["kind"] == "sqlite" and p["file"]["entries"] == 2


@pytest.mark.parametrize("raw", [b"", b"hello", b"[]", b"[1, 2]", b"null", b'"text"', b"42", b'{"format": "other"}',
                                 json.dumps({"format": "netlanding-export", "version": 99}).encode()])
def test_bad_files_rejected(raw):
    assert _preview(raw).status_code == 400


def test_invalid_row_rejected_at_preview():
    export = json.loads(client.get("/api/data/export.json").content)
    export["entries"].append({"id": 50, "project_client_name": "Bad", "gross_amount": "abc"})
    r = _preview(json.dumps(export).encode())
    assert r.status_code == 400 and "Nothing was imported" in r.json()["detail"]


def test_apply_failure_rolls_back():
    from netlanding import importer

    data = importer.load_upload(client.get("/api/data/export.json").content)
    token = importer.stage(data)
    data["entries"][1]["gross_amount"] = "abc"  # corrupt after validation
    r = _apply(token, "replace")
    assert r.status_code == 400
    assert _counts() == (2, 1)


def test_bad_snapshot_name_and_expired_token():
    assert client.post("/api/data/import/preview?snapshot=../../etc/passwd").status_code == 400
    assert _apply("nope", "merge").status_code == 400


def test_sqlite_file_missing_table_rejected(tmp_path):
    f = tmp_path / "x.db"
    sqlite3.connect(f).execute("create table t(a)").connection.commit()
    assert _preview(f.read_bytes()).status_code == 400


# ── Expiry and size limits ──────────────────────────────────────────────────
class _Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    from netlanding import importer

    c = _Clock()
    monkeypatch.setattr(importer, "time", c)
    return c


def test_staged_import_is_valid_for_exactly_fifteen_minutes(clock):
    export = client.get("/api/data/export.json").content
    token = _preview(export).json()["token"]
    clock.now += 15 * 60
    assert _apply(token, "merge").status_code == 200
    clock.now += 1
    r = _apply(token, "merge")
    assert r.status_code == 400 and "expired" in r.json()["detail"]


def test_staging_a_new_import_discards_expired_tokens(clock):
    from netlanding import importer

    old = importer.stage({"entries": []})
    clock.now += 15 * 60
    importer.stage({"entries": []})
    assert old in importer._staged  # exactly at the limit is not yet expired
    clock.now += 1
    fresh = importer.stage({"entries": []})
    assert old not in importer._staged and fresh in importer._staged


def test_upload_size_limit_is_inclusive(monkeypatch):
    from netlanding import importer

    monkeypatch.setattr(importer, "MAX_BYTES", 100)
    at_limit = _preview(b"x" * 100)
    assert at_limit.status_code == 400 and "too large" not in at_limit.json()["detail"]
    over = _preview(b"x" * 101)
    assert over.status_code == 400 and "too large" in over.json()["detail"]


# ── Preview details ─────────────────────────────────────────────────────────
def _file(entries=(), sources=(), banks=()):
    return {"format": "netlanding-export", "version": 1, "settings": [], "sources": list(sources),
            "bank_accounts": list(banks), "entries": list(entries)}


def _entry(i=1, **kw):
    return {"id": i, "project_client_name": f"P{i}", "gross_amount": 10, **kw}


def test_preview_reports_first_and_last_received_date():
    entries = [_entry(1, date_received="2026-03-05"), _entry(2, date_received="2026-01-02"),
               _entry(3), _entry(4, date_received="2026-02-10")]
    f = _preview(json.dumps(_file(entries)).encode()).json()["file"]
    assert (f["first_date"], f["last_date"]) == ("2026-01-02", "2026-03-05")


def test_preview_without_dates_reports_none():
    f = _preview(json.dumps(_file([_entry(1)])).encode()).json()["file"]
    assert (f["first_date"], f["last_date"]) == (None, None)


def test_snapshot_with_valid_name_but_no_file_is_rejected():
    r = client.post("/api/data/import/preview?snapshot=netlanding-20200101-000000.db")
    assert r.status_code == 400


# ── Validation ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("extras", [
    {"default_fee_percent": -0.1}, {"default_fee_percent": 100.1}, {"default_fee_percent": "abc"},
    {"default_fee_percent": float("nan")}, {"clearing_days": -1}, {"clearing_days": 1.5},
    {"clearing_days": True}, {"clearing_days": "5"},
])
def test_import_rejects_invalid_source_defaults(extras):
    raw = json.dumps(_file(sources=[{"id": 1, "name": "S", **extras}])).encode()
    r = _preview(raw)
    assert r.status_code == 400 and "Nothing was imported" in r.json()["detail"]


@pytest.mark.parametrize("extras, expected", [
    ({"default_fee_percent": 0, "clearing_days": 0}, (0, 0)),
    ({"default_fee_percent": 100, "clearing_days": 30}, (100, 30)),
    ({"default_fee_percent": 12.5, "clearing_days": 5.0}, (12.5, 5)),
])
def test_import_accepts_boundary_source_defaults(extras, expected):
    _preview_apply(_file(sources=[{"id": 1, "name": "Edge", **extras}]), "replace")
    got = client.get("/api/sources").json()[0]
    assert (got["default_fee_percent"], got["clearing_days"]) == expected


@pytest.mark.parametrize("row", [{"id": 1, "name": "  "}, {"id": 1}, {"id": "x", "name": "A"}, {"name": "A"}])
@pytest.mark.parametrize("table", ["sources", "bank_accounts"])
def test_import_rejects_unnamed_or_unnumbered_rows(table, row):
    data = _file()
    data[table] = [row]
    r = _preview(json.dumps(data).encode())
    assert r.status_code == 400 and "no name" in r.json()["detail"]


def test_import_accepts_timestamps_in_date_fields():
    _preview_apply(_file([_entry(1, date_received="2026-03-05T10:30:00", date_cleared="2026-03-09T00:00:00")]), "replace")
    e = client.get("/api/entries").json()[0]
    assert (e["date_received"], e["date_cleared"]) == ("2026-03-05", "2026-03-09")


def test_import_defaults_missing_fees_to_zero():
    _preview_apply(_file([_entry(1)]), "replace")
    e = client.get("/api/entries").json()[0]
    assert (e["platform_fee"], e["withdrawal_fee"], e["net_income"]) == (0, 0, 10)


# ── Merge and replace semantics ─────────────────────────────────────────────
def test_replace_reports_added_and_skipped():
    p = _preview(json.dumps(_file([_entry(1), _entry(2)])).encode()).json()
    r = _apply(p["token"], "replace").json()
    assert (r["added"], r["skipped"]) == (2, 0)


def test_replace_keeps_entry_ids_even_when_they_are_not_contiguous():
    _preview_apply(_file([_entry(7), _entry(42)]), "replace")
    assert sorted(e["id"] for e in client.get("/api/entries").json()) == [7, 42]


def test_merge_gives_new_ids_when_file_ids_collide_with_existing_rows():
    with SessionLocal() as db:
        existing_ids = sorted(e.id for e in db.query(models.Entry))
    assert len(existing_ids) == 2
    incoming = [_entry(existing_ids[0], project_client_name="Other A"), _entry(existing_ids[1], project_client_name="Other B")]
    _preview_apply(_file(incoming), "merge")
    assert _entry_names() == ["Client 0", "Client 1", "Other A", "Other B"]


def test_duplicate_detection_ignores_case_spacing_and_sub_cent_amounts():
    _reset(rows=0)
    client.post("/api/entries", json={"project_client_name": "Acme", "gross_amount": 100, "gross_currency": "USD"})

    def dup_count(**changes):
        fields = {"project_client_name": "  ACME ", "gross_amount": 100.004, "gross_currency": "USD", **changes}
        return _preview(json.dumps(_file([_entry(1, **fields)])).encode()).json()["merge"]

    assert dup_count() == {"new": 0, "duplicates": 1}
    assert dup_count(gross_currency="EUR") == {"new": 1, "duplicates": 0}
    assert dup_count(invoice_ref="INV-1") == {"new": 1, "duplicates": 0}
    assert dup_count(date_received="2026-03-01") == {"new": 1, "duplicates": 0}
