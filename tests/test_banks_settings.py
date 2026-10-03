import pytest


def _bank(client, name):
    r = client.post("/api/bank-accounts", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _entry_on(client, bank_id):
    r = client.post("/api/entries", json={"project_client_name": "x", "gross_amount": 1, "bank_account_id": bank_id})
    assert r.status_code == 201, r.text


def test_create_and_list_sorted_by_name(client):
    for name in ("Wise", "Chase", "Monzo"):
        _bank(client, name)
    assert [b["name"] for b in client.get("/api/bank-accounts").json()] == ["Chase", "Monzo", "Wise"]


def test_duplicate_name_is_rejected(client):
    _bank(client, "Wise")
    r = client.post("/api/bank-accounts", json={"name": "Wise"})
    assert r.status_code == 400
    assert len(client.get("/api/bank-accounts").json()) == 1


def test_create_requires_name(client):
    assert client.post("/api/bank-accounts", json={}).status_code == 422


def test_delete_unused_account(client):
    b = _bank(client, "Wise")
    assert client.delete(f"/api/bank-accounts/{b['id']}").status_code == 204
    assert client.get("/api/bank-accounts").json() == []
    assert client.delete(f"/api/bank-accounts/{b['id']}").status_code == 404


@pytest.mark.parametrize("count, wording", [(1, "1 entry"), (2, "2 entries")])
def test_delete_account_in_use_is_blocked(client, count, wording):
    b = _bank(client, "Wise")
    for _ in range(count):
        _entry_on(client, b["id"])
    r = client.delete(f"/api/bank-accounts/{b['id']}")
    assert r.status_code == 409 and wording in r.json()["detail"]
    assert len(client.get("/api/bank-accounts").json()) == 1


def test_account_can_be_deleted_once_its_entries_are_gone(client):
    b = _bank(client, "Wise")
    _entry_on(client, b["id"])
    entry_id = client.get("/api/entries").json()[0]["id"]
    client.delete(f"/api/entries/{entry_id}")
    assert client.delete(f"/api/bank-accounts/{b['id']}").status_code == 204


def test_settings_default_to_usd(client):
    assert client.get("/api/settings").json()["base_currency"] == "USD"


def test_settings_update_persists(client):
    r = client.put("/api/settings", json={"base_currency": "EUR"})
    assert r.status_code == 200 and r.json()["base_currency"] == "EUR"
    assert client.get("/api/settings").json()["base_currency"] == "EUR"


def test_settings_update_requires_currency(client):
    assert client.put("/api/settings", json={}).status_code == 422


def test_settings_row_is_created_when_missing(client):
    from netlanding import models
    from netlanding.database import SessionLocal

    with SessionLocal() as db:
        db.query(models.Settings).delete()
        db.commit()
    assert client.get("/api/settings").json()["base_currency"] == "USD"
    with SessionLocal() as db:
        assert db.query(models.Settings).count() == 1
