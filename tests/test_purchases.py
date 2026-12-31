"""Buying for a client job: the need, vendor orders, deliveries and what is owed."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from cutlist_engine.saas.purchases import counted, line_key, message, normalise_order, normalise_received, owed_paise, value_paise

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture

PLY = {"group": "Board", "item": "18 mm board", "detail": "8 x 4", "unit": "sheets", "quantity": 10, "rate": 3000}


def _order(status="ordered", received=0, extra=0, **line):
    fields = normalise_order({"vendor": "Ravi Ply", "extra": extra, "lines": [{**PLY, **line}]})
    lines = json.loads(fields["lines_json"])
    lines[0]["received"] = received
    return SimpleNamespace(**{**fields, "lines_json": json.dumps(lines)}, id=1, job_id=4, number=2, status=status)


# ---- money and counting ----------------------------------------------------

@pytest.mark.parametrize("status, received, value, amount", [
    ("draft", 0, 31500, 10), ("ordered", 0, 31500, 10), ("ordered", 10, 31500, 10),
    ("cancelled", 0, 0, 0), ("cancelled", 4, 13500, 4),  # what came still costs, with its transport
])
def test_what_an_order_costs_and_covers(status, received, value, amount):
    order = _order(status, received, extra=1500)
    assert value_paise(order) == value * 100 and counted(order)[0][1] == amount


def test_what_is_owed_ignores_drafts_and_never_goes_below_zero():
    paid = SimpleNamespace(purchase_id=1, paise=1_000_000)
    assert owed_paise([_order()], [paid]) == 2_000_000
    assert owed_paise([_order("draft")], []) == 0
    assert owed_paise([_order()], [SimpleNamespace(purchase_id=1, paise=9_999_999)]) == 0
    assert owed_paise([_order()], [SimpleNamespace(purchase_id=None, paise=500)]) == 3_000_000


def test_the_message_has_what_a_vendor_needs():
    order = _order(extra=1500.5)
    order.expected, order.note = "2027-01-05", "Call first"
    text = message(order, "12 MG Road", {"studio_name": "Rao Interiors", "phone": "98765"})
    assert text.splitlines() == [
        "Order PO-4-2", "To: Ravi Ply", "", "- 18 mm board, 8 x 4: 10 sheets at ₹3,000", "Tax and transport: ₹1,500.50", "Total: ₹31,500.50",
        "", "Deliver to: 12 MG Road", "Needed by: 05 Jan 2027", "Note: Call first", "", "Rao Interiors, 98765"]
    assert "Total" not in message(_order(rate=0), "", {}) and "₹12,34,567" in message(_order(quantity=1, rate=1234567), "", {})


def test_names_match_whatever_their_case_and_spacing():
    assert line_key("Board", " Century  BWP", "8 x 4", "sheets") == line_key("board", "century bwp", "8 X 4", "Sheets")


@pytest.mark.parametrize("bad", [
    [], {"lines": [PLY]}, {"vendor": "R", "lines": []}, {"vendor": "R", "lines": "x"}, {"vendor": "R", "lines": [1]},
    {"vendor": "R", "lines": [{**PLY, "quantity": 0}]}, {"vendor": "R", "lines": [{**PLY, "item": ""}]},
    {"vendor": "R", "lines": [{**PLY, "quantity": -1}]}, {"vendor": "R", "lines": [{**PLY, "rate": "nan"}]},
    {"vendor": "R", "lines": [PLY] * 201}, {"vendor": "R", "lines": [PLY], "expected": "soon"}, {"vendor": "R", "lines": [PLY], "extra": "inf"},
])
def test_bad_orders_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_order(bad)


@pytest.mark.parametrize("bad", [None, [], [1, 2], [-1], ["x"]])
def test_bad_deliveries_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_received(bad, [dict(PLY)])


# ---- the API ---------------------------------------------------------------

@pytest.fixture()
def shop(client, monkeypatch):  # noqa: F811
    """A job with two of one bookshelf, which needs 18 mm and 6 mm board."""
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    token = _signup(client, "buyer@example.com")["token"]
    headers, project = _auth(token), _described_project(client, token)
    client.put(f"/api/projects/{project['id']}/settings", json={"quote": {"labour": 1000}}, headers=headers)
    data = {"client": "Mrs Secret", "address": "12 MG Road", "rooms": [{"name": "Study", "units": [{"project_id": project["id"], "quantity": 2}]}]}
    job = client.post("/api/client-jobs", json={"name": "Secret residence", "data": data}, headers=headers).json()
    return SimpleNamespace(client=client, headers=headers, project=project, job=f"/api/client-jobs/{job['id']}",
                           base=f"/api/client-jobs/{job['id']}/purchases")


def _call(shop, method, path="", body=None, ok=(200, 201)):
    response = shop.client.request(method, shop.base + path, json=body, headers=shop.headers)
    assert response.status_code in ok, response.text
    return response.json()


def test_an_order_from_need_to_paid(shop):
    view = _call(shop, "GET")
    need = {r["item"]: r for r in view["need"]}
    alone = shop.client.get(f"/api/projects/{shop.project['id']}/order", headers=shop.headers).json()
    for board in alone["boards"]:
        assert need[board["name"]]["quantity"] == board["quantity"] * 2
    groups = [r["group"] for r in view["need"]]
    assert groups == sorted(groups, key=["Board", "Laminate", "Edge tape", "Hardware"].index)
    ply = need["18 mm board"]
    assert ply["rate"] == 3000 and need["6 mm board"]["rate"] is None  # no price was entered for the thin board
    assert any("on its own sheets" in note for note in view["notes"])

    draft = {"vendor": "Ravi Ply", "phone": "98765", "extra": 500, "lines": [
        {**{k: ply[k] for k in ("group", "item", "detail", "unit")}, "quantity": ply["quantity"], "rate": 3100},
        {"item": "Fevicol", "unit": "kg", "quantity": 50, "rate": 200}]}
    view = _call(shop, "POST", "", draft)
    order = view["orders"][0]
    value = ply["quantity"] * 3100 + 10000 + 500
    assert order["state"] == "draft" and order["value"] == value and order["owed"] == 0
    assert next(r for r in view["need"] if r["item"] == "18 mm board")["left"] == 0  # a draft already covers the need
    assert "12 MG Road" in order["message"] and "Secret" not in order["message"]
    assert view["vendors"] == [{"name": "Ravi Ply", "phone": "98765"}] and not view["unmatched"]

    def profit():
        return shop.client.get(shop.job, headers=shop.headers).json()["money"]["profit"]

    path = f"/{order['id']}"
    pay = {"direction": "out", "amount": 5000, "date": date.today().isoformat(), "method": "upi", "party": "Ravi Ply", "purchase_id": order["id"]}
    assert shop.client.post(f"{shop.job}/payments", json=pay, headers=shop.headers).status_code == 409  # still a draft
    assert profit()["owed"] == 0
    _call(shop, "POST", f"{path}/place")
    assert profit()["owed"] == value
    _call(shop, "PUT", path, draft, ok=(409,))
    _call(shop, "DELETE", path, ok=(409,))
    assert shop.client.post(f"{shop.job}/payments", json=pay, headers=shop.headers).status_code == 201
    assert profit()["owed"] == value - 5000 and profit()["spent"] == 5000

    assert _call(shop, "PUT", f"{path}/received", {"received": [1, 0]})["orders"][0]["state"] == "part"
    assert _call(shop, "PUT", f"{path}/received", {"received": [ply["quantity"], 50]})["orders"][0]["state"] == "received"
    _call(shop, "PUT", f"{path}/received", {"received": [1]}, ok=(422,))


def test_cancelling_frees_what_did_not_come(shop):
    ply = next(r for r in _call(shop, "GET")["need"] if r["item"] == "18 mm board")
    line = {**{k: ply[k] for k in ("group", "item", "detail", "unit")}, "quantity": ply["quantity"], "rate": 3000}
    path = f"/{_call(shop, 'POST', '', {'vendor': 'Ravi', 'lines': [line]})['orders'][0]['id']}"
    _call(shop, "POST", f"{path}/cancel", ok=(409,))
    _call(shop, "POST", f"{path}/place")
    _call(shop, "PUT", f"{path}/received", {"received": [1]})
    view = _call(shop, "POST", f"{path}/cancel")
    assert view["orders"][0]["value"] == 3000
    assert next(r for r in view["need"] if r["key"] == ply["key"])["left"] == ply["quantity"] - 1


def test_a_home_of_the_same_units_is_used_and_not_added_on_top(shop):
    apart = sum(r["quantity"] for r in _call(shop, "GET")["need"] if r["group"] == "Board")
    unit = {"project_id": shop.project["id"], "name": "Shelf", "quantity": 2}
    home = shop.client.post("/api/projects/home", json={"name": "Rao home", "units": [unit]}, headers=shop.headers).json()
    assert any("not ready" in n for n in _call(shop, "GET")["notes"])
    process_claimed_job(home["job_id"])
    view = _call(shop, "GET")
    together = shop.client.get(f"/api/projects/{home['project']['id']}/order", headers=shop.headers).json()
    boards = sum(r["quantity"] for r in view["need"] if r["group"] == "Board")
    assert boards == sum(b["quantity"] for b in together["boards"]) <= apart
    assert any("Counted from Rao home" in n for n in view["notes"])

    process_claimed_job(shop.client.post(f"/api/projects/{shop.project['id']}/jobs", headers=shop.headers).json()["job_id"])
    stale = _call(shop, "GET")
    assert any("a unit has changed since" in n for n in stale["notes"])
    assert sum(r["quantity"] for r in stale["need"] if r["group"] == "Board") == apart


def test_a_renamed_board_is_pointed_out(shop):
    ply = next(r for r in _call(shop, "GET")["need"] if r["item"] == "18 mm board")
    _call(shop, "POST", "", {"vendor": "Ravi", "lines": [{**{k: ply[k] for k in ("group", "item", "detail", "unit")}, "quantity": 2}]})
    shop.client.put(f"/api/projects/{shop.project['id']}/order", json={"names": {"board:default": "Century BWP"}}, headers=shop.headers)
    view = _call(shop, "GET")
    assert view["unmatched"] and view["unmatched"][0].startswith("18 mm board")
    assert next(r for r in view["need"] if r["item"] == "18 mm Century BWP")["ordered"] == 0


def test_missing_plans_are_said_out_loud(shop):
    shop.client.delete(f"/api/projects/{shop.project['id']}", headers=shop.headers)
    view = _call(shop, "GET")
    assert view["need"] == [] and any("deleted" in n for n in view["notes"])


def test_orders_are_private_and_stay_with_their_job(shop):
    order = _call(shop, "POST", "", {"vendor": "Ravi", "lines": [PLY]})["orders"][0]["id"]
    other = _auth(_signup(shop.client, "other@example.com")["token"])
    for method, path in (("GET", ""), ("POST", ""), ("PUT", f"/{order}"), ("DELETE", f"/{order}"), ("POST", f"/{order}/place"),
                         ("POST", f"/{order}/cancel"), ("PUT", f"/{order}/received")):
        assert shop.client.request(method, shop.base + path, json={}, headers=other).status_code == 404, (method, path)
    second = shop.client.post("/api/client-jobs", json={"name": "Two"}, headers=shop.headers).json()["id"]
    assert shop.client.post(f"/api/client-jobs/{second}/purchases/{order}/place", headers=shop.headers).status_code == 404
    pay = {"direction": "out", "amount": 5, "date": date.today().isoformat(), "party": "Ravi", "purchase_id": order}
    assert shop.client.post(f"/api/client-jobs/{second}/payments", json=pay, headers=shop.headers).status_code == 422
    assert _call(shop, "DELETE", f"/{order}")["orders"] == []
    _call(shop, "POST", "", {"vendor": "Ravi", "lines": [PLY]})
    assert shop.client.delete(shop.job, headers=shop.headers).status_code == 200
