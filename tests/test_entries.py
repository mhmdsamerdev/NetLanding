import time

import pytest


def _make(client, **fields):
    body = {"project_client_name": "Logo", "gross_amount": 100, **fields}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_applies_defaults(client):
    e = _make(client)
    assert (e["gross_currency"], e["status"]) == ("USD", "Pending")
    assert (e["platform_fee"], e["withdrawal_fee"]) == (0, 0)
    assert e["net_income"] == 100
    assert e["source"] is None and e["bank_account"] is None


def test_net_is_gross_minus_both_fees(client):
    e = _make(client, gross_amount=100.50, platform_fee=10.25, withdrawal_fee=2.25)
    assert e["net_income"] == 88.0


def test_fees_larger_than_gross_give_negative_net(client):
    assert _make(client, gross_amount=10, platform_fee=8, withdrawal_fee=5)["net_income"] == -3


def test_create_returns_nested_source_and_bank(client):
    s = client.post("/api/sources", json={"name": "Upwork"}).json()
    b = client.post("/api/bank-accounts", json={"name": "Wise"}).json()
    e = _make(client, source_id=s["id"], bank_account_id=b["id"])
    assert (e["source"]["name"], e["bank_account"]["name"]) == ("Upwork", "Wise")


@pytest.mark.parametrize("body", [
    {"gross_amount": 5},
    {"project_client_name": "x"},
    {"project_client_name": "x", "gross_amount": "abc"},
    {"project_client_name": "x", "gross_amount": 5, "date_received": "not-a-date"},
])
def test_create_rejects_invalid_body(client, body):
    assert client.post("/api/entries", json=body).status_code == 422


def test_create_with_unknown_references_is_404(client):
    r = client.post("/api/entries", json={"project_client_name": "x", "gross_amount": 1, "source_id": 999})
    assert (r.status_code, r.json()["detail"]) == (404, "Source not found")
    r = client.post("/api/entries", json={"project_client_name": "x", "gross_amount": 1, "bank_account_id": 999})
    assert (r.status_code, r.json()["detail"]) == (404, "Bank account not found")
    assert client.get("/api/entries").json() == []


def test_get_one_and_missing(client):
    e = _make(client, notes="hello")
    assert client.get(f"/api/entries/{e['id']}").json()["notes"] == "hello"
    assert client.get("/api/entries/999").status_code == 404


def test_list_is_newest_first(client):
    for name in ("first", "second", "third"):
        _make(client, project_client_name=name)
        time.sleep(0.02)  # created_at must differ between entries
    assert [e["project_client_name"] for e in client.get("/api/entries").json()] == ["third", "second", "first"]


def test_list_filters(client):
    up = client.post("/api/sources", json={"name": "Upwork"}).json()["id"]
    _make(client, project_client_name="Acme Logo", status="Pending", source_id=up, date_received="2026-03-01")
    _make(client, project_client_name="acme site", status="Available", date_received="2026-03-15")
    _make(client, project_client_name="Zed", status="Pending", date_received="2026-04-01")

    def names(**params):
        return sorted(e["project_client_name"] for e in client.get("/api/entries", params=params).json())

    assert names(status="Pending") == ["Acme Logo", "Zed"]
    assert names(source_id=up) == ["Acme Logo"]
    assert names(search="ACME") == ["Acme Logo", "acme site"]
    assert names(search="cm") == ["Acme Logo", "acme site"]
    assert names(date_from="2026-03-15") == ["Zed", "acme site"]
    assert names(date_to="2026-03-15") == ["Acme Logo", "acme site"]
    assert names(date_from="2026-03-02", date_to="2026-03-31") == ["acme site"]
    assert names(status="Pending", search="acme") == ["Acme Logo"]
    assert names(status="Withdrawn") == []


def test_update_changes_only_sent_fields(client):
    e = _make(client, gross_amount=200, platform_fee=20, notes="keep", status="Pending")
    r = client.put(f"/api/entries/{e['id']}", json={"status": "Available", "date_available": "2026-03-14"})
    assert r.status_code == 200
    u = r.json()
    assert (u["status"], u["date_available"]) == ("Available", "2026-03-14")
    assert (u["gross_amount"], u["platform_fee"], u["notes"]) == (200, 20, "keep")
    assert u["updated_at"] >= e["updated_at"]


def test_update_recomputes_net(client):
    e = _make(client, gross_amount=100)
    u = client.put(f"/api/entries/{e['id']}", json={"withdrawal_fee": 7.5}).json()
    assert u["net_income"] == 92.5


def test_update_null_clears_optional_field(client):
    e = _make(client, notes="x", date_expiry="2026-05-01")
    u = client.put(f"/api/entries/{e['id']}", json={"notes": None, "date_expiry": None}).json()
    assert (u["notes"], u["date_expiry"]) == (None, None)


def test_update_can_move_an_entry_to_another_source_and_bank(client):
    up = client.post("/api/sources", json={"name": "Upwork"}).json()
    fv = client.post("/api/sources", json={"name": "Fiverr"}).json()
    wise = client.post("/api/bank-accounts", json={"name": "Wise"}).json()
    e = _make(client, source_id=up["id"])
    u = client.put(f"/api/entries/{e['id']}", json={"source_id": fv["id"], "bank_account_id": wise["id"]})
    assert u.status_code == 200
    assert (u.json()["source"]["name"], u.json()["bank_account"]["name"]) == ("Fiverr", "Wise")
    cleared = client.put(f"/api/entries/{e['id']}", json={"source_id": None, "bank_account_id": None}).json()
    assert (cleared["source"], cleared["bank_account"]) == (None, None)


def test_entry_stored_without_fees_reads_back_as_zero(client):
    from netlanding import models
    from netlanding.database import SessionLocal

    with SessionLocal() as db:
        db.add(models.Entry(project_client_name="legacy", gross_amount=10, platform_fee=None, withdrawal_fee=None))
        db.commit()
    e = client.get("/api/entries").json()[0]
    assert (e["platform_fee"], e["withdrawal_fee"], e["net_income"]) == (0, 0, 10)


def test_update_unknown_references_and_missing_entry(client):
    e = _make(client)
    assert client.put(f"/api/entries/{e['id']}", json={"source_id": 999}).status_code == 404
    assert client.put(f"/api/entries/{e['id']}", json={"bank_account_id": 999}).status_code == 404
    assert client.put("/api/entries/999", json={"notes": "x"}).status_code == 404


@pytest.mark.parametrize("field", ["project_client_name", "gross_amount", "gross_currency", "status"])
def test_update_null_on_required_field_is_rejected(client, field):
    e = _make(client)
    r = client.put(f"/api/entries/{e['id']}", json={field: None})
    assert r.status_code == 422
    assert client.get(f"/api/entries/{e['id']}").json()[field] == e[field]


def test_delete(client):
    e = _make(client)
    assert client.delete(f"/api/entries/{e['id']}").status_code == 204
    assert client.get(f"/api/entries/{e['id']}").status_code == 404
    assert client.delete(f"/api/entries/{e['id']}").status_code == 404


@pytest.mark.parametrize("code", ["banana", "usd", "US", "U1D", ""])
def test_malformed_currency_code_is_rejected(client, code):
    assert client.post("/api/entries", json={"project_client_name": "x", "gross_amount": 1, "gross_currency": code}).status_code == 422
    assert client.put("/api/settings", json={"base_currency": code}).status_code == 422
