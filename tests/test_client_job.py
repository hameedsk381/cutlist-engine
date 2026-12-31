"""Client jobs: a whole interior priced room by room."""
from __future__ import annotations

import copy
import io
import re

import pytest

from cutlist_engine.saas.client_job import client_totals, normalise_job, price_job
from cutlist_engine.saas.quote_pdf import price_lines

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture


def _project(total=50000.4, cost=30000.0, state="ready", name="Wardrobe", inside=(), currency="INR"):
    info = {"state": state, "name": name, "inside": list(inside), "currency": currency}
    return info | ({"total": total, "cost": cost} if state == "ready" else {})


def _job(**extra):
    return normalise_job({
        "client": "Mrs Rao",
        "rooms": [
            {"name": "Bedroom", "units": [{"project_id": 1, "quantity": 2}],
             "items": [{"description": "Painting", "unit": "sqft", "quantity": 400, "rate": 22.5, "cost": 15}]},
            {"name": "Hall", "items": [{"description": "Civil work", "unit": "lump", "quantity": 7, "rate": 20000}]},
        ], **extra,
    })


# ---- pricing ---------------------------------------------------------------

def test_the_total_is_rooms_plus_fee_less_discount():
    priced = price_job(_job(fee={"mode": "percent", "value": 10}, discount=2900), {1: _project()})
    assert [r["subtotal"] for r in priced["rooms"]] == [109000, 20000]  # 2 x 50,000 + 9,000; a lump sum is one
    assert priced["fee"] == 12900 and priced["total"] == 129000 + 12900 - 2900
    assert priced["cost"] == 66000 and priced["profit"] == priced["total"] - 66000 and priced["uncosted"] == 1


@pytest.mark.parametrize("fee, amount", [
    ({"mode": "none", "value": 99}, 0), ({"mode": "fixed", "value": 75000}, 75000), ({"mode": "sqft", "value": 60, "area": 1200}, 72000),
])
def test_ways_to_charge_a_fee(fee, amount):
    assert price_job(_job(fee=fee), {1: _project()})["fee"] == amount


@pytest.mark.parametrize("project", [
    _project(state="no_quote"), _project(state="not_ready"), _project(state="deleted", name=""), _project(currency="USD"),
])
def test_a_unit_without_a_price_leaves_no_total(project):
    data = _job()
    priced = price_job(data, {1: project})
    assert priced["total"] is None and priced["profit"] is None and len(priced["missing"]) == 1
    assert client_totals(data, priced) is None  # the client must not see a total that is too low


def test_a_unit_counted_twice_through_a_home_is_pointed_out():
    data = normalise_job({"rooms": [{"name": "All", "units": [{"project_id": 1}, {"project_id": 2}]}]})
    priced = price_job(data, {1: _project(), 2: _project(name="Rao home", inside=[1, 9])})
    assert "Wardrobe is already inside Rao home" in priced["warnings"][0]


def test_a_discount_cannot_make_the_price_negative():
    priced = price_job(_job(discount=9_999_999), {1: _project()})
    assert priced["total"] == 0 and priced["warnings"]


def test_what_the_client_reads_adds_up_and_hides_costs():
    data = _job(fee={"mode": "fixed", "value": 5000}, discount=1000, note="No appliances")
    totals = client_totals(data, price_job(data, {1: _project()}))
    assert totals["lines"] == [
        ("Bedroom", None), ("Wardrobe x 2", 100000), ("Painting: 400 sq ft at INR 22.50 per sq ft", 9000),
        ("Hall", None), ("Civil work", 20000), ("Fee and discount", None), ("Design fee", 5000), ("Discount", -1000)]
    shown = price_lines(totals, breakdown=False, tax_percent=18)
    assert sum(a for _, a in shown["lines"] if a) == shown["total"] == 133000 and shown["grand"] == 156940
    assert "cost" not in str(totals) and "66000" not in str(totals) and "profit" not in str(totals)
    plain = client_totals({**data, "show_rates": False}, price_job(data, {1: _project()}))
    assert ("Painting", 9000) in plain["lines"]


def test_an_empty_job_has_nothing_to_show():
    data = normalise_job({"rooms": [{"name": "Hall"}]})
    priced = price_job(data, {})
    assert priced["empty"] and client_totals(data, priced) is None


@pytest.mark.parametrize("bad", [
    [], {"rooms": "x"}, {"rooms": [1]}, {"rooms": [{}] * 41}, {"rooms": [{"units": [{"project_id": "1"}]}]},
    {"rooms": [{"units": [{"project_id": 1, "quantity": 0}]}]}, {"rooms": [{"units": [{"project_id": 1, "quantity": 1.5}]}]},
    {"rooms": [{"items": [{"description": "a", "rate": -1}]}]}, {"rooms": [{"items": [{"description": "a", "rate": "nan"}]}]},
    {"rooms": [{"items": [{"description": "a", "unit": "kg", "rate": 1}]}]}, {"rooms": [{"items": [{"rate": 5}]}]},
    {"rooms": [{"items": [{"description": "a", "rate": 1}] * 501}]}, {"fee": {"mode": "tip"}}, {"fee": {"mode": "percent", "value": 101}},
    {"discount": "x"}, {"note": "x" * 1001},
])
def test_bad_jobs_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_job(copy.deepcopy(bad))


# ---- the API ---------------------------------------------------------------

def test_a_job_from_start_to_finish(client, monkeypatch):  # noqa: F811
    pypdf = pytest.importorskip("pypdf")
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    token = _signup(client, "studio@example.com")["token"]
    headers, project = _auth(token), _described_project(client, token)
    client.put("/api/brand", json={"studio_name": "Rao Interiors", "tax_percent": 18}, headers=headers)

    made = client.post("/api/client-jobs", json={"name": "Rao residence", "data": {}}, headers=headers)
    assert made.status_code == 201, made.text
    base = f"/api/client-jobs/{made.json()['id']}"
    data = {"client": "Mrs Rao", "phone": "98765", "note": "No appliances", "rooms": [
        {"name": "Study", "units": [{"project_id": project["id"], "quantity": 1, "label": "Bookshelf <b>"}],
         "items": [{"description": "False ceiling", "unit": "sqft", "quantity": 120, "rate": 95, "cost": 61}]}]}
    saved = client.put(base, json={"name": "Rao residence", "data": data}, headers=headers).json()
    assert saved["priced"]["missing"] == ["Bookshelf <b>"] and saved["priced"]["total"] is None

    # Not finished: neither the PDF nor the client's page gives a number.
    url = client.post(f"{base}/share", headers=headers).json()["share_url"]
    refused = client.get(f"{base}/quote.pdf", headers=headers)
    assert refused.status_code == 409 and "Bookshelf" in refused.json()["detail"]
    assert "price is not ready yet" in client.get(url).text and "11,400" not in client.get(url).text

    client.put(f"/api/projects/{project['id']}/settings", json={"quote": {"labour": 4321, "margin_percent": 20}}, headers=headers)
    job = client.get(base, headers=headers).json()
    assert job["priced"]["total"] == 12385 + 11400 and job["priced"]["cost"] == 10321 + 7320
    assert client.get("/api/client-jobs", headers=headers).json()[0]["total"] == 23785

    page = re.sub(r"<style>.*?</style>", "", client.get(url).text, flags=re.S)
    text = pypdf.PdfReader(io.BytesIO(client.get(f"{base}/quote.pdf", headers=headers).content)).pages[0].extract_text()
    assert "False ceiling: 120 sq ft at ₹95 per sq ft" in page and "Bookshelf &lt;b&gt;" in page and "No appliances" in page
    assert "J-0001" in text and "Study" in text and "INR 95 per sq ft" in text
    assert re.findall(r"₹([\d,]+)</td>", page) == re.findall(r"INR ([\d,]+)\n", text + "\n") == ["12,385", "11,400", "23,785", "4,281", "28,066"]
    for secret in ("7,320", "61", "10,321", "98765", "cost", "profit"):
        assert secret not in page and secret not in text, secret

    # While a unit is being planned again its price is not certain, so the total goes away.
    rerun = client.post(f"/api/projects/{project['id']}/jobs", headers=headers).json()
    assert client.get(base, headers=headers).json()["priced"]["total"] is None
    process_claimed_job(rerun["job_id"])
    client.delete(f"{base}/share", headers=headers)
    assert client.get(url).status_code == 404
    client.delete(base, headers=headers)
    assert client.get(base, headers=headers).status_code == 404
    assert client.get(f"/api/projects/{project['id']}", headers=headers).status_code == 200  # the plan is kept


def test_jobs_are_private_and_cannot_price_someone_elses_project(client):  # noqa: F811
    owner, other = (_auth(_signup(client, f"{n}@example.com")["token"]) for n in ("owner", "other"))
    theirs = _described_project(client, owner["Authorization"].split()[1])
    client.put(f"/api/projects/{theirs['id']}/settings", json={"quote": {"labour": 1}}, headers=owner)
    job = client.post("/api/client-jobs", json={"name": "x"}, headers=owner).json()["id"]
    for method, path in (("GET", ""), ("PUT", ""), ("DELETE", ""), ("POST", "/share"), ("DELETE", "/share"), ("GET", "/quote.pdf")):
        assert client.request(method, f"/api/client-jobs/{job}{path}", json={}, headers=other).status_code == 404, (method, path)
    assert client.get("/api/client-jobs", headers=other).json() == []
    stolen = client.post("/api/client-jobs", json={"data": {"rooms": [{"units": [{"project_id": theirs["id"]}]}]}}, headers=other).json()
    line = stolen["priced"]["rooms"][0]["lines"][0]
    assert line["state"] == "deleted" and line["amount"] is None and "Bookshelf" not in str(stolen)


def test_deleting_the_account_removes_its_jobs(client):  # noqa: F811
    headers = _auth(_signup(client, "leaving@example.com")["token"])
    url = client.post(f"/api/client-jobs/{client.post('/api/client-jobs', json={'name': 'x'}, headers=headers).json()['id']}/share",
                      headers=headers).json()["share_url"]
    assert client.get(url).status_code == 200
    client.request("DELETE", "/auth/me", data={"password": "workshop123"}, headers=headers)
    assert client.get(url).status_code == 404


def test_text_the_pdf_cannot_print_is_named(client):  # noqa: F811
    headers = _auth(_signup(client, "hindi-job@example.com")["token"])
    data = {"rooms": [{"name": "Hall", "items": [{"description": "पेंटिंग", "rate": 100}]}]}
    job = client.post("/api/client-jobs", json={"name": "x", "data": data}, headers=headers).json()["id"]
    refused = client.get(f"/api/client-jobs/{job}/quote.pdf", headers=headers)
    assert refused.status_code == 422 and "पेंटिंग" in refused.json()["detail"]
