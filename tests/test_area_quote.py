"""Pricing a quote by square feet of front area."""
from __future__ import annotations

import io

import pytest

from cutlist_engine.assistant import plan_facts, resolve_actions
from cutlist_engine.saas.quote import normalise_quote, price_areas, quote_totals
from cutlist_engine.saas.quote_pdf import price_lines

from test_saas import _auth, _described_project, _signup, client  # noqa: F401 - pytest fixture

SUMMARY = {"material_summary": {"total_material_cost": 20000, "currency": "INR"}, "edge_banding": {"total_m": 0}}
WARDROBE = {"name": "Wardrobe", "width": 2438.4, "height": 2133.6, "rate": 1500}  # 8 x 7 ft = 56 sq ft


def _area_quote(**extra):
    return normalise_quote({"pricing": "area", "areas": [WARDROBE], "labour": 15000, "hardware": 5000, **extra})


def test_price_is_area_times_rate_and_the_margin_is_what_is_left():
    totals = quote_totals(SUMMARY, _area_quote(margin_percent=50))
    assert totals["area_sqft"] == 56 and totals["total"] == 84000
    assert totals["subtotal"] == 40000 and totals["margin"] == 44000  # margin_percent plays no part


def test_a_rate_below_cost_shows_a_loss():
    totals = quote_totals(SUMMARY, _area_quote(areas=[{**WARDROBE, "rate": 500}]))
    assert totals["total"] == 28000 and totals["margin"] == -12000


def test_each_line_can_be_checked_by_hand():
    rows = [{"name": "", "width": 2100, "height": 1200, "rate": 1650.5}, {"name": "Loft", "width": 2100, "height": 600, "rate": 900}]
    priced = price_areas(rows)
    assert [(a["sqft"], a["amount"]) for a in priced] == [(27.13, 44778), (13.56, 12204)]
    totals = quote_totals(SUMMARY, normalise_quote({"pricing": "area", "areas": rows}))
    shown = price_lines(totals, breakdown=False, tax_percent=18)  # shown even with the breakdown switched off
    assert sum(amount for _, amount in shown["lines"]) == shown["total"] == totals["total"]
    assert "27.13 sq ft at INR 1,650.50 per sq ft" in shown["lines"][0][0]


def test_older_quotes_keep_their_price():
    old = {"labour": 1000.0, "hardware": 0.0, "other": 0.0, "edge_band_rate": 0.0, "margin_percent": 10.0}
    assert quote_totals(SUMMARY, old)["total"] == 23100
    assert quote_totals(SUMMARY, normalise_quote(old))["total"] == 23100


@pytest.mark.parametrize("bad", [
    {"pricing": "weight"}, {"pricing": "area"}, {"pricing": "area", "areas": [{}]}, {"pricing": "area", "areas": "x"},
    {"pricing": "area", "areas": [{**WARDROBE, "rate": 0}]}, {"pricing": "area", "areas": [{**WARDROBE, "width": -1}]},
    {"pricing": "area", "areas": [{**WARDROBE, "height": "nan"}]}, {"areas": [{"width": 100}]}, {"areas": [WARDROBE] * 51},
])
def test_bad_areas_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_quote(bad)


def test_the_assistant_keeps_the_areas_and_does_not_offer_a_useless_margin():
    saved, summary = _area_quote(), {**SUMMARY, "cutlist": []}
    [proposal] = resolve_actions([{"type": "quote", "labour": 18000, "margin_percent": 30}], summary, {}, saved)
    assert proposal["quote"]["areas"] == saved["areas"] and proposal["quote"]["pricing"] == "area"
    assert "labour" in proposal["title"] and "margin" not in proposal["title"]
    assert resolve_actions([{"type": "quote", "margin_percent": 30}], summary, {}, saved) == []
    assert "PRICED BY FRONT AREA" in plan_facts(summary, quote_totals(SUMMARY, saved))


def test_the_model_is_measured_and_the_client_sees_area_and_rate_only(client):  # noqa: F811
    pypdf = pytest.importorskip("pypdf")
    token = _signup(client, "area@example.com")["token"]
    headers, project = _auth(token), _described_project(client, token)  # 1800 high, 800 wide, 300 deep
    x, y, z = project["result"]["model_size"]
    assert (x, z) == (800, 1800) and 290 <= y <= 330

    base = f"/api/projects/{project['id']}"
    quote = {"pricing": "area", "labour": 7654, "areas": [{"name": "Bookshelf <b>", "width": 800, "height": 1800, "rate": 1400}]}
    saved = client.put(f"{base}/settings", json={"quote": quote}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["rerun"] is False and saved.json()["project"]["quote_totals"]["total"] == 21700  # 15.5 sq ft

    pdf = client.get(f"{base}/quote.pdf", headers=headers)
    assert pdf.status_code == 200, pdf.text
    text = " ".join("\n".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf.content)).pages).split())
    assert "15.5 sq ft at INR 1,400 per sq ft" in text and "INR 21,700" in text

    page = client.get(client.post(f"{base}/share", headers=headers).json()["share_url"]).text
    assert "15.5 sq ft at ₹1,400 per sq ft" in page and "₹21,700" in page and "Bookshelf &lt;b&gt;" in page
    for hidden in ("7654", "7,654", "margin"):
        assert hidden not in text and hidden not in page.split("</style>")[1]

    quote["areas"][0]["name"] = "अलमारी"
    client.put(f"{base}/settings", json={"quote": quote}, headers=headers)
    refused = client.get(f"{base}/quote.pdf", headers=headers)
    assert refused.status_code == 422 and "front area" in refused.json()["detail"]
