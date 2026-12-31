"""Payment stages, money in and out, what is due and what the designer keeps."""
from __future__ import annotations

import io
import json
import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from cutlist_engine.saas.job_money import normalise_entry, normalise_stages, profit, stage_amounts, standing

from test_approval import _data, _decide, _edit, _page, _send, studio  # noqa: F401 - pytest fixtures
from test_saas import _auth, _signup, client  # noqa: F401 - pytest fixture

STAGES = [{"label": "Advance", "percent": 50}, {"label": "Delivery", "percent": 40}, {"label": "Handover", "percent": 10}]


def _approved(payments, grand=None, total=1000, tax=180):
    copy = {"payments": payments, "grand": grand or sum(p["amount"] for p in payments), "total": total, "tax": tax}
    return SimpleNamespace(snapshot_json=json.dumps(copy))


def _job(*reached):
    return SimpleNamespace(reached_json=json.dumps(list(reached)))


def _entry(direction, rupees):
    return SimpleNamespace(direction=direction, paise=round(rupees * 100))


# ---- stages ----------------------------------------------------------------

@pytest.mark.parametrize("grand", [1, 99, 11210, 110031, 9_999_999])
def test_stage_amounts_always_add_up(grand):
    thirds = [{"label": x, "percent": p} for x, p in (("a", 33.33), ("b", 33.33), ("c", 33.34))]
    assert sum(r["amount"] for r in stage_amounts(thirds, grand, None, None)) == grand


def test_an_extra_is_its_own_line_and_leaves_the_advance_alone():
    before = stage_amounts(STAGES, 100_000, None, None)
    after = stage_amounts(STAGES, 120_000, 100_000, 1)
    assert after[:3] == before and after[3] == {"label": "Changes since version 1", "amount": 20_000}


def test_a_reduction_comes_off_the_last_stages():
    assert stage_amounts(STAGES, 85_000, 100_000, 1) == [{"label": "Advance", "amount": 50_000}, {"label": "Delivery", "amount": 35_000}]


@pytest.mark.parametrize("bad", [
    "x", [1], [{"label": "a", "percent": 50}], [{"label": "", "percent": 100}], [{"label": "a", "percent": "x"}],
    [{"label": "a", "percent": 150}, {"label": "b", "percent": -50}], [{"label": "a", "percent": 50}, {"label": "A", "percent": 50}],
    [{"label": "a", "percent": "nan"}], [{"label": str(i), "percent": 7} for i in range(13)],
])
def test_bad_stages_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_stages(bad)


# ---- what is due -----------------------------------------------------------

ROWS = [{"label": "Advance", "amount": 500}, {"label": "Delivery", "amount": 400}, {"label": "Handover", "amount": 100}]


@pytest.mark.parametrize("reached, received, due, states", [
    ((), 0, 0, ["later", "later", "later"]),
    (("Advance",), 0, 500, ["due", "later", "later"]),
    (("Advance",), 200.5, 299.5, ["due", "later", "later"]),
    (("Advance",), 500, 0, ["paid", "later", "later"]),
    (("Advance",), 600, 0, ["paid", "part", "later"]),  # paid ahead
    (("Advance", "Delivery"), 600, 300, ["paid", "due", "later"]),
    (("Delivery",), 400, 0, ["later", "paid", "later"]),  # money settles what is due before what is not
    ((), 1000, 0, ["paid", "paid", "paid"]),
])
def test_what_is_due(reached, received, due, states):
    stands = standing(_job(*reached), _approved(ROWS), [_entry("in", received), _entry("out", 9999)] if received else [])
    assert stands["due"] == due and [s["state"] for s in stands["stages"]] == states
    assert stands["balance"] == 1000 - received and stands["extra"] == 0


def test_paying_too_much_is_noticed():
    stands = standing(_job(), _approved(ROWS), [_entry("in", 1200)])
    assert stands["extra"] == 200 and stands["balance"] == 0 and stands["due"] == 0


def test_without_stages_the_whole_amount_is_one_payment():
    copy = SimpleNamespace(snapshot_json=json.dumps({"payments": [], "grand": 1180}))
    assert [s["amount"] for s in standing(_job("Full payment"), copy, [])["stages"]] == [1180]


def test_profit_leaves_tax_out_and_follows_real_spending_once_it_passes_the_plan():
    under = profit(_approved(ROWS), [_entry("in", 500), _entry("out", 300)], planned_cost=600)
    assert under["expected"] == 400 and under["in_hand"] == 200 and under["over_plan"] == 0
    over = profit(_approved(ROWS), [_entry("out", 1100.25)], planned_cost=600)
    assert over["expected"] == -100.25 and over["over_plan"] == 500.25
    assert profit(None, [], 600)["expected"] is None


@pytest.mark.parametrize("bad", [
    {}, {"direction": "up"}, {"amount": 0}, {"amount": -5}, {"amount": "nan"}, {"amount": "inf"}, {"amount": 1e12}, {"amount": 0.001},
    {"date": "31/12/2026"}, {"date": ""}, {"date": (date.today() + timedelta(days=5)).isoformat()}, {"date": "1999-01-01"},
    {"method": "gold"}, {"direction": "out", "party": " "},
])
def test_bad_entries_are_refused(bad):
    good = {"direction": "in", "amount": 100, "date": date.today().isoformat(), "method": "upi"}
    with pytest.raises(ValueError):
        normalise_entry({**good, **bad} if bad else {})
    assert normalise_entry({**good, "amount": "1234.56"})["paise"] == 123456


# ---- the API ---------------------------------------------------------------

def _pay(studio, amount, direction="in", party="", **extra):  # noqa: F811
    client, headers, base, _ = studio  # noqa: F811
    body = {"direction": direction, "amount": amount, "date": date.today().isoformat(), "method": "upi", "party": party, **extra}
    response = client.post(f"{base}/payments", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["money"]


def test_a_job_is_paid_from_advance_to_extras(studio):  # noqa: F811
    pypdf = pytest.importorskip("pypdf")
    client, headers, base, _ = studio  # noqa: F811
    _edit(studio, {**_data(), "stages": STAGES})  # 9,500 + 18% = 11,210
    assert client.put(f"{base}/reached", json={"stages": ["Advance"]}, headers=headers).status_code == 409  # nothing approved yet
    url = _send(studio)["share_url"]
    assert "How you pay (with tax)" in _page(client, url) and "₹5,605" in _page(client, url)
    text = pypdf.PdfReader(io.BytesIO(client.get(f"{base}/quote.pdf?version=1", headers=headers).content)).pages[0].extract_text()
    assert "PAYMENT STAGES (WITH TAX)" in text and "INR 5,605" in text and "INR 4,484" in text and "INR 1,121" in text
    _decide(client, url, 1)

    money = client.put(f"{base}/reached", json={"stages": ["Advance"]}, headers=headers).json()["money"]
    assert money["agreed"] == 11210 and money["due"] == 5605
    assert client.get("/api/client-jobs", headers=headers).json()[0]["due"] == 5605
    assert "Due now: ₹5,605" in _page(client, url)
    assert _pay(studio, 5605)["due"] == 0
    money = _pay(studio, 4321.5, "out", "Secret Vendor", note="ply bill")
    assert money["profit"]["spent"] == 4321.5 and money["profit"]["planned_cost"] == 6100 and money["profit"]["expected"] == 3400
    assert money["profit"]["in_hand"] == 1283.5

    page = _page(client, url)
    assert "Received from you" in page and "Still to pay" in page and page.count("How you pay") == 0
    for secret in ("Secret Vendor", "4,321", "ply bill", "6,100", "3,400", "profit"):
        assert secret not in page, secret

    # An approved extra must not reopen the advance that was paid in full.
    _edit(studio, {**_data(extra=[{"description": "Painting", "unit": "lump", "rate": 5000}]), "stages": STAGES})
    _send(studio)
    waiting = client.get(base, headers=headers).json()["money"]
    assert waiting["agreed"] == 11210  # not agreed until it is approved
    assert "Your payments (version 1, approved)" in _page(client, url)
    _decide(client, url, 2)
    money = client.get(base, headers=headers).json()["money"]
    assert money["agreed"] == 17110 and money["due"] == 0 and money["stages"][0]["state"] == "paid"
    assert money["stages"][-1] == {"label": "Changes since version 1", "amount": 5900, "reached": False, "paid": 0, "state": "later"}
    assert client.get(base, headers=headers).json()["approval"]["changed"] is False


def test_entries_can_be_removed_and_belong_to_one_job(studio):  # noqa: F811
    client, headers, base, _ = studio  # noqa: F811
    first = _pay(studio, 100)["entries"][0]["id"]
    second_job = client.post("/api/client-jobs", json={"name": "Other", "data": {}}, headers=headers).json()["id"]
    assert client.delete(f"/api/client-jobs/{second_job}/payments/{first}", headers=headers).status_code == 404
    other = _auth(_signup(client, "other@example.com")["token"])
    for method, path in (("POST", "/payments"), ("DELETE", f"/payments/{first}"), ("PUT", "/reached")):
        assert client.request(method, base + path, json={}, headers=other).status_code == 404
    assert client.delete(f"{base}/payments/{first}", headers=headers).json()["money"]["entries"] == []
    _pay(studio, 100)
    assert client.delete(base, headers=headers).status_code == 200  # its records go with it


def test_a_stage_that_was_not_agreed_cannot_be_marked(studio):  # noqa: F811
    client, headers, base, _ = studio  # noqa: F811
    _decide(client, _send(studio)["share_url"], 1)
    assert client.put(f"{base}/reached", json={"stages": ["Bonus"]}, headers=headers).status_code == 422
    assert client.put(f"{base}/reached", json={"stages": "Full payment"}, headers=headers).status_code == 422
    assert client.put(f"{base}/reached", json={"stages": ["Full payment"]}, headers=headers).json()["money"]["due"] == 11210


def test_changing_only_the_stages_needs_a_new_version(studio):  # noqa: F811
    client, headers, base, _ = studio  # noqa: F811
    _decide(client, _send(studio)["share_url"], 1)
    approval = _edit(studio, {**_data(), "stages": STAGES})["approval"]
    assert approval["changed"] is True and approval["since_approved"]["also"] == ["payment stages"] and approval["since_approved"]["by"] == 0
    page = _page(client, _send(studio)["share_url"])
    assert re.search("Also changed: payment stages", page)
    assert "Your payments" not in page  # nothing paid or due yet, so only the new stages are shown
