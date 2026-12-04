from datetime import date, timedelta

import pytest

# Hand-computed fixture for March 2026 (gross / platform / withdrawal -> net):
#   A Upwork  1000 / 100 / 20 -> 880  In Bank   rec 03-02  withdrawn 03-10  cleared 03-15
#   B Upwork   500 /  50 /  0 -> 450  Withdrawn rec 03-05  withdrawn 03-20
#   C Fiverr   200 /  40 /  0 -> 160  Available rec 03-12  available 03-14
#   D Fiverr   300 /  30 / 10 -> 260  Pending   rec 02-20  (before March)
#   E (none)   100 /   0 /  0 -> 100  In Bank   rec 04-01  withdrawn 04-01  cleared 04-05 (after March)
#   F Fiverr    50 /   0 /  0 ->  50  Pending   rec 03-01  (first day of March)
#   G Upwork    10 /   0 /  0 ->  10  Pending   rec 03-31  (last day of March)
ENTRIES = [
    ("A", "Upwork", 1000, 100, 20, "In Bank", "2026-03-02", {"date_withdrawn": "2026-03-10", "date_cleared": "2026-03-15"}),
    ("B", "Upwork", 500, 50, 0, "Withdrawn", "2026-03-05", {"date_withdrawn": "2026-03-20"}),
    ("C", "Fiverr", 200, 40, 0, "Available", "2026-03-12", {"date_available": "2026-03-14"}),
    ("D", "Fiverr", 300, 30, 10, "Pending", "2026-02-20", {}),
    ("E", None, 100, 0, 0, "In Bank", "2026-04-01", {"date_withdrawn": "2026-04-01", "date_cleared": "2026-04-05"}),
    ("F", "Fiverr", 50, 0, 0, "Pending", "2026-03-01", {}),
    ("G", "Upwork", 10, 0, 0, "Pending", "2026-03-31", {}),
]


def _post(client, **fields):
    r = client.post("/api/entries", json=fields)
    assert r.status_code == 201, r.text
    return r.json()


def _dash(client, month="2026-03"):
    r = client.get("/api/dashboard", params={"month": month} if month else {})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def march(client):
    ids = {n: client.post("/api/sources", json={"name": n}).json()["id"] for n in ("Upwork", "Fiverr")}
    for title, src, gross, pf, wf, status, rec, extra in ENTRIES:
        _post(client, project_client_name=title, source_id=ids.get(src), gross_amount=gross,
              platform_fee=pf, withdrawal_fee=wf, status=status, date_received=rec, **extra)
    return client


def test_empty_database_is_all_zeros(client):
    d = _dash(client)
    assert (d["total_gross_all_time"], d["total_net_all_time"], d["total_fees_all_time"]) == (0, 0, 0)
    assert d["status_counts"] == {"pending": 0, "available": 0, "withdrawn": 0, "in_bank": 0}
    assert (d["per_source_breakdown"], d["available_entries"], d["expiry_warnings"]) == ([], [], [])
    assert (d["month_ready_source"], d["avg_days_to_clear"], d["month_entry_count"]) == (None, 0, 0)
    assert (d["avg_days_earned_to_bank"], d["available_overdue_days"], d["available_overdue_amount"]) == (0, 0, 0)
    assert (d["month_pending_net"], d["month_available_net"], d["month_withdrawn_net"], d["month_in_bank_net"]) == (0, 0, 0, 0)


def test_all_time_totals(march):
    d = _dash(march)
    assert d["total_gross_all_time"] == 2160
    assert d["total_fees_all_time"] == 250
    assert d["total_net_all_time"] == 1910


def test_month_totals_include_first_and_last_day_and_exclude_neighbours(march):
    d = _dash(march)
    assert d["month"] == "2026-03"
    assert d["month_entry_count"] == 5
    assert (d["gross_this_month"], d["fees_this_month"], d["net_this_month"]) == (1760, 210, 1550)
    assert (d["platform_fees_this_month"], d["withdrawal_fees_this_month"]) == (190, 20)
    assert (d["month_platform_fees"], d["month_withdrawal_fees"]) == (190, 20)


def test_month_net_by_status(march):
    d = _dash(march)
    assert (d["month_pending_net"], d["month_available_net"]) == (60, 160)
    assert (d["month_withdrawn_net"], d["month_in_bank_net"]) == (450, 880)
    assert d["month_ready_source"] == "Fiverr"


def test_cleared_this_month_uses_clearing_date_not_received_date(march):
    assert _dash(march)["cleared_this_month"] == 880
    assert _dash(march, "2026-04")["cleared_this_month"] == 100


def test_status_counts_and_net(march):
    d = _dash(march)
    assert d["status_counts"] == {"pending": 3, "available": 1, "withdrawn": 1, "in_bank": 2}
    assert (d["pending_net"], d["available_net"], d["withdrawn_net"], d["in_bank_net"]) == (320, 160, 450, 980)
    assert d["pending_net"] + d["available_net"] + d["withdrawn_net"] + d["in_bank_net"] == d["total_net_all_time"]


def test_per_source_breakdown(march):
    by_name = {s["source_name"]: s for s in _dash(march)["per_source_breakdown"]}
    assert by_name["Upwork"] == {"source_name": "Upwork", "total_gross": 1510, "total_net": 1340,
                                 "entry_count": 3, "total_fees": 170, "fee_pct": 11.3}
    assert by_name["Fiverr"] == {"source_name": "Fiverr", "total_gross": 550, "total_net": 470,
                                 "entry_count": 3, "total_fees": 80, "fee_pct": 14.5}
    assert by_name["Unknown"] == {"source_name": "Unknown", "total_gross": 100, "total_net": 100,
                                  "entry_count": 1, "total_fees": 0, "fee_pct": 0}


def test_clearing_time_averages(march):
    d = _dash(march)
    assert d["avg_days_to_clear"] == 4.5
    assert {s["source_name"]: s["avg_days"] for s in d["avg_days_per_source"]} == {"Upwork": 5.0, "Unknown": 4.0}
    assert d["avg_days_earned_to_bank"] == 8.5


def test_available_entries_and_overdue(march):
    waiting = (date.today() - date(2026, 3, 14)).days
    d = _dash(march)
    assert d["available_overdue_amount"] == 160
    assert d["available_overdue_days"] == waiting
    assert [(a["title"], a["source_name"], a["amount"], a["days_available"]) for a in d["available_entries"]] == [
        ("C", "Fiverr", 160, waiting)
    ]


def test_oldest_available_entry_sets_overdue_days_and_sorts_first(client):
    today = date.today()
    _post(client, project_client_name="newer", gross_amount=10, status="Available", date_available=str(today - timedelta(days=3)))
    _post(client, project_client_name="older", gross_amount=20, status="Available", date_available=str(today - timedelta(days=9)))
    # no availability date: falls back to the received date
    _post(client, project_client_name="fallback", gross_amount=5, status="Available", date_received=str(today - timedelta(days=1)))
    d = _dash(client, None)
    assert d["available_overdue_amount"] == 35
    assert d["available_overdue_days"] == 9
    assert [(a["title"], a["days_available"]) for a in d["available_entries"]] == [("older", 9), ("newer", 3), ("fallback", 1)]


def test_expiry_warnings_window_and_status(client):
    today = date.today()

    def expiring(name, days, status="Pending", **kw):
        _post(client, project_client_name=name, gross_amount=100, platform_fee=10, status=status,
              date_expiry=str(today + timedelta(days=days)), **kw)

    expiring("in 30 days", 30)
    expiring("today", 0, "Available", gross_currency="EUR", fx_rate=1.1)
    expiring("in 31 days", 31)
    expiring("expired", -1)
    expiring("already withdrawn", 5, "Withdrawn")
    warnings = _dash(client, None)["expiry_warnings"]
    assert [(w["label"], w["net"], w["currency"]) for w in warnings] == [("expired", 90, "USD"), ("today", 99, "USD"), ("in 30 days", 90, "USD")]
    assert [w["date"] for w in warnings] == [str(today - timedelta(days=1)), str(today), str(today + timedelta(days=30))]


def test_december_rolls_into_next_year(client):
    _post(client, project_client_name="last day", gross_amount=10, date_received="2026-12-31")
    _post(client, project_client_name="next year", gross_amount=99, date_received="2027-01-01")
    d = _dash(client, "2026-12")
    assert (d["month_entry_count"], d["gross_this_month"]) == (1, 10)


def test_month_defaults_to_current_month(client):
    today = date.today()
    _post(client, project_client_name="now", gross_amount=42, date_received=str(today))
    d = _dash(client, None)
    assert d["month"] == f"{today:%Y-%m}"
    assert d["gross_this_month"] == 42


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "2026-3", "26-03", "march", "2026-03-01"])
def test_invalid_month_is_rejected(client, month):
    assert client.get("/api/dashboard", params={"month": month}).status_code == 422


def test_floating_point_noise_is_rounded_away(client):
    _post(client, project_client_name="a", gross_amount=0.1, date_received="2026-03-01")
    _post(client, project_client_name="b", gross_amount=0.2, date_received="2026-03-01")
    d = _dash(client)
    assert d["total_gross_all_time"] == 0.3 and d["gross_this_month"] == 0.3


def test_base_currency_follows_settings(client):
    assert _dash(client)["base_currency"] == "USD"
    client.put("/api/settings", json={"base_currency": "EUR"})
    assert _dash(client)["base_currency"] == "EUR"


def test_cleared_this_month_boundaries(client):
    for net, cleared in ((1, "2026-02-28"), (10, "2026-03-01"), (100, "2026-03-31"), (1000, "2026-04-01")):
        _post(client, project_client_name="c", gross_amount=net, status="In Bank", date_cleared=cleared)
    assert _dash(client)["cleared_this_month"] == 110


def test_clearing_time_counts_same_day_and_ignores_negative_gaps(client):
    for cleared in ("2026-03-10", "2026-03-14", "2026-03-05"):  # 0 days, 4 days, and "before it was withdrawn"
        _post(client, project_client_name="c", gross_amount=1, status="Withdrawn",
              date_withdrawn="2026-03-10", date_cleared=cleared)
    assert _dash(client)["avg_days_to_clear"] == 2.0


def test_average_days_per_source_uses_every_entry(client):
    sid = client.post("/api/sources", json={"name": "Upwork"}).json()["id"]
    for cleared in ("2026-03-15", "2026-03-13"):  # 5 and 3 days
        _post(client, project_client_name="c", gross_amount=1, source_id=sid, status="In Bank",
              date_withdrawn="2026-03-10", date_cleared=cleared)
    assert _dash(client)["avg_days_per_source"] == [{"source_name": "Upwork", "avg_days": 4.0}]


def test_days_from_earning_to_bank_never_go_negative(client):
    for received, cleared in (("2026-03-10", "2026-03-05"), ("2026-03-01", "2026-03-11")):  # clamped to 0, and 10
        _post(client, project_client_name="c", gross_amount=1, status="In Bank",
              date_received=received, date_cleared=cleared)
    assert _dash(client)["avg_days_earned_to_bank"] == 5.0


def test_future_availability_date_counts_as_zero_days_waiting(client):
    _post(client, project_client_name="soon", gross_amount=5, status="Available",
          date_available=str(date.today() + timedelta(days=5)))
    assert _dash(client, None)["available_entries"][0]["days_available"] == 0


def test_ready_source_is_the_one_with_the_most_available_money_this_month(client):
    up = client.post("/api/sources", json={"name": "Upwork"}).json()["id"]
    fv = client.post("/api/sources", json={"name": "Fiverr"}).json()["id"]
    for source, gross in ((fv, 60), (fv, 50), (up, 100)):  # Fiverr 110 across two entries beats Upwork 100
        _post(client, project_client_name="r", gross_amount=gross, source_id=source,
              status="Available", date_received="2026-03-05")
    assert _dash(client)["month_ready_source"] == "Fiverr"


def test_source_with_zero_gross_has_zero_fee_percentage(client):
    sid = client.post("/api/sources", json={"name": "Gift"}).json()["id"]
    _post(client, project_client_name="free", gross_amount=0, source_id=sid)
    assert _dash(client)["per_source_breakdown"] == [
        {"source_name": "Gift", "total_gross": 0, "total_net": 0, "entry_count": 1, "total_fees": 0, "fee_pct": 0}
    ]


def test_money_is_rounded_to_cents_and_percentages_to_one_decimal(client):
    sid = client.post("/api/sources", json={"name": "S"}).json()["id"]
    _post(client, project_client_name="a", gross_amount=0.004, date_received="2026-03-01")
    _post(client, project_client_name="b", gross_amount=0.004, date_received="2026-03-01")
    assert _dash(client)["total_gross_all_time"] == 0.01

    _post(client, project_client_name="avail", gross_amount=0.126, status="Available", source_id=sid)
    assert _dash(client)["available_entries"][0]["amount"] == 0.13

    _post(client, project_client_name="fees", gross_amount=3, platform_fee=1, source_id=sid)
    by_name = {s["source_name"]: s for s in _dash(client)["per_source_breakdown"]}
    assert by_name["S"]["fee_pct"] == 32.0  # 1 / 3.126 = 31.99 %, shown to one decimal
    assert by_name["S"]["total_fees"] == 1.0


# ── Currency: totals are in the base currency, converted by each entry's rate ──
def test_foreign_entry_is_converted_by_its_rate(client):
    _post(client, project_client_name="usd", gross_amount=100, platform_fee=10)
    _post(client, project_client_name="eur", gross_amount=200, platform_fee=20, withdrawal_fee=10,
          gross_currency="EUR", fx_rate=1.5)
    d = _dash(client, None)
    # eur: gross 300, fees 45 -> net 255; usd: gross 100, fee 10 -> net 90
    assert (d["total_gross_all_time"], d["total_fees_all_time"], d["total_net_all_time"]) == (400, 55, 345)
    assert d["missing_rate_count"] == 0


def test_foreign_entry_without_rate_is_excluded_and_counted(client):
    _post(client, project_client_name="usd", gross_amount=100)
    _post(client, project_client_name="eur", gross_amount=999, gross_currency="EUR")
    d = _dash(client, None)
    assert d["total_gross_all_time"] == 100
    assert d["missing_rate_count"] == 1


def test_rate_is_ignored_for_base_currency_entries(client):
    _post(client, project_client_name="usd", gross_amount=100, fx_rate=5)
    assert _dash(client, None)["total_gross_all_time"] == 100


def test_changing_base_currency_is_blocked_while_rates_are_saved(client):
    _post(client, project_client_name="eur", gross_amount=100, gross_currency="EUR", fx_rate=1.5)
    r = client.put("/api/settings", json={"base_currency": "GBP"})
    assert r.status_code == 409
    assert client.get("/api/settings").json()["base_currency"] == "USD"
    assert client.get("/api/entries").json()[0]["fx_rate"] == 1.5


def test_changing_base_currency_without_saved_rates_recounts_entries(client):
    _post(client, project_client_name="eur", gross_amount=100, gross_currency="EUR")
    _post(client, project_client_name="usd", gross_amount=50)
    assert client.put("/api/settings", json={"base_currency": "EUR"}).status_code == 200
    d = _dash(client, None)
    assert (d["total_gross_all_time"], d["missing_rate_count"]) == (100, 1)  # EUR counts at 1, USD now needs a rate


def test_rate_on_base_currency_entry_does_not_survive_a_base_change(client):
    _post(client, project_client_name="usd", gross_amount=50, fx_rate=5)  # ignored while USD is the base
    client.put("/api/settings", json={"base_currency": "EUR"})
    assert client.get("/api/entries").json()[0]["fx_rate"] is None


def test_saving_same_base_currency_keeps_rates(client):
    _post(client, project_client_name="eur", gross_amount=100, gross_currency="EUR", fx_rate=1.5)
    client.put("/api/settings", json={"base_currency": "USD"})
    assert client.get("/api/entries").json()[0]["fx_rate"] == 1.5


@pytest.mark.parametrize("rate", [0, -1])
def test_non_positive_rate_is_rejected(client, rate):
    r = client.post("/api/entries", json={"project_client_name": "x", "gross_amount": 1, "fx_rate": rate})
    assert r.status_code == 422
