import csv
import io
import json
import random
from datetime import date, timedelta

import pytest

from netlanding import models
from netlanding.database import SessionLocal

STATUSES = ["Pending", "Available", "Withdrawn", "In Bank"]
NASTY_NAMES = ["&", "<b>", "O'Neil", "x"]
NASTY_NOTES =[None, "", "plain", 'say "hi", then leave', "line one\nline two", "ünïcödé — 日本語 ✓", "a,b;c\td"]


@pytest.fixture
def populated(client):
    rng = random.Random(1234)
    sources = [
        client.post("/api/sources", json={"name": n, "default_fee_percent": f, "clearing_days": d}).json()["id"]
        for n, f, d in (("Upwork", 10, 14), ("Fiverr", 20, None), ("Direct", None, None))
    ]
    banks = [client.post("/api/bank-accounts", json={"name": n}).json()["id"] for n in ("Wise", "Chase")]
    client.put("/api/settings", json={"base_currency": "EUR"})

    def day():
        return str(date(2026, 1, 1) + timedelta(days=rng.randrange(0, 300)))

    for i in range(40):
        r = client.post("/api/entries", json={
            "project_client_name": f"Client {i} {rng.choice(NASTY_NAMES)}",
            "gross_amount": round(rng.uniform(1, 5000), 2),
            "gross_currency": rng.choice(["USD", "EUR", "GBP"]),
            "fx_rate": round(rng.uniform(0.5, 2), 4),
            "platform_fee": round(rng.uniform(0, 100), 2),
            "withdrawal_fee": round(rng.uniform(0, 30), 2),
            "source_id": rng.choice(sources + [None]),
            "bank_account_id": rng.choice(banks + [None]),
            "status": STATUSES[i % 4],
            "date_received": day(), "date_available": day(), "date_expiry": day(),
            "date_withdrawn": day(), "date_cleared": day(),
            "current_location": rng.choice([None, "PayPal", "Wise"]),
            "invoice_ref": rng.choice([None, f"INV-{i:04d}"]),
            "notes": rng.choice(NASTY_NOTES),
        })
        assert r.status_code == 201, r.text
    # leave gaps in the entry ids: a restore must keep ids, not renumber them
    for entry in client.get("/api/entries").json():
        if entry["id"] % 7 == 3:
            assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    return client


def _snapshot(client):
    export = client.get("/api/data/export.json").json()
    export.pop("exported_at")
    return export


def _wipe():
    with SessionLocal() as db:
        for m in (models.Entry, models.Source, models.BankAccount, models.Settings):
            db.query(m).delete()
        db.commit()


def _import(client, raw, mode):
    p = client.post("/api/data/import/preview", content=raw)
    assert p.status_code == 200, p.text
    r = client.post("/api/data/import/apply", json={"token": p.json()["token"], "mode": mode})
    assert r.status_code == 200, r.text


def _content(client):
    """Entries as the user sees them: no ids, timestamps or other row bookkeeping."""
    rows = []
    for e in client.get("/api/entries").json():
        for k in ("id", "created_at", "updated_at", "source_id", "bank_account_id"):
            e.pop(k)
        for nested in ("source", "bank_account"):
            if e[nested]:
                e[nested] = e[nested]["name"]
        rows.append(e)
    return sorted(rows, key=lambda e: json.dumps(e, sort_keys=True))


def _without_row_ids(dash):
    waiting = [{k: v for k, v in a.items() if k != "id"} for a in dash["available_entries"]]
    return {**dash, "base_currency": None, "available_entries": waiting}


def test_replace_restores_everything_exactly(populated):
    client = populated
    raw = client.get("/api/data/export.json").content
    before, dash_before = _snapshot(client), client.get("/api/dashboard", params={"month": "2026-06"}).json()
    assert len(before["entries"]) == 34
    assert [e["id"] for e in before["entries"]][:4] == [1, 2, 4, 5]  # id 3 was deleted

    _wipe()
    _import(client, raw, "replace")

    assert _snapshot(client) == before
    assert client.get("/api/dashboard", params={"month": "2026-06"}).json() == dash_before


def test_merge_into_empty_database_restores_the_same_content(populated):
    client = populated
    raw = client.get("/api/data/export.json").content
    content_before = _content(client)
    dash_before = client.get("/api/dashboard", params={"month": "2026-06"}).json()

    _wipe()
    client.put("/api/settings", json={"base_currency": "EUR"})  # same base as the export, so rates carry over
    _import(client, raw, "merge")

    assert _content(client) == content_before
    # merge leaves the current settings alone and assigns new ids, so only those may differ
    dash_after = client.get("/api/dashboard", params={"month": "2026-06"}).json()
    assert _without_row_ids(dash_after) == _without_row_ids(dash_before)


def test_importing_the_same_export_twice_changes_nothing(populated):
    client = populated
    raw = client.get("/api/data/export.json").content
    before = _snapshot(client)
    _import(client, raw, "merge")
    assert _snapshot(client) == before


def test_csv_export_matches_entries(populated):
    client = populated
    entries = {e["id"]: e for e in client.get("/api/entries").json()}
    text = client.get("/api/data/export.csv").content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    assert len(rows) == len(entries) == 34
    for row in rows:
        e = entries[int(row["id"])]
        assert row["project_client_name"] == e["project_client_name"]
        assert float(row["net_income"]) == pytest.approx(e["net_income"])
        assert row["notes"] == (e["notes"] or "")
        assert row["source"] == (e["source"]["name"] if e["source"] else "")
        assert row["bank_account"] == (e["bank_account"]["name"] if e["bank_account"] else "")


def test_json_export_is_valid_and_labelled(populated):
    export = json.loads(populated.get("/api/data/export.json").content)
    assert (export["format"], export["version"]) == ("netlanding-export", 1)
    assert [s["name"] for s in export["sources"]] == ["Upwork", "Fiverr", "Direct"]
    assert export["settings"][0]["base_currency"] == "EUR"


def test_merge_into_a_different_base_currency_drops_rates(client):
    raw = json.dumps({
        "format": "netlanding-export", "version": 1, "settings": [{"id": 1, "base_currency": "EUR"}],
        "sources": [], "bank_accounts": [],
        "entries": [{"id": 1, "project_client_name": "p", "gross_amount": 100, "gross_currency": "USD", "fx_rate": 0.9}],
    }).encode()
    _import(client, raw, "merge")  # current base is USD
    assert client.get("/api/entries").json()[0]["fx_rate"] is None
