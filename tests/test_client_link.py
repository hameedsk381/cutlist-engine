"""The client's link: the studio's face and the price, nothing about how the job is made."""
from __future__ import annotations

import io
import re

from cutlist_engine.saas.share_page import render_share_page

from test_quote_pdf import _png
from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture

BRAND = {"studio_name": "Rao Interiors", "phone": "+91 98765 43210", "tax_name": "GST", "tax_percent": 18,
         "terms": "50% advance.", "accent": "#aa3300", "show_breakdown": False}


def _body(page: str) -> str:
    return re.sub(r"<style>.*?</style>|base64,[^\"]+", "", page, flags=re.S)


def _shared(client, email, quote=None):  # noqa: F811
    token = _signup(client, email)["token"]
    headers, project = _auth(token), _described_project(client, token)
    base = f"/api/projects/{project['id']}"
    if quote:
        client.put(f"{base}/settings", json={"quote": quote}, headers=headers)
    return headers, project, base, client.post(f"{base}/share", headers=headers).json()


def test_the_client_sees_the_studio_and_the_same_price_as_the_pdf(client):  # noqa: F811
    import pypdf

    quote = {"labour": 4321, "margin_percent": 20, "customer": "Mrs <Rao>", "note": "Line one\nLine two"}
    headers, project, base, share = _shared(client, "client1@example.com", quote)
    client.put("/api/brand", json=BRAND, headers=headers)
    client.post("/api/brand/logo", files={"file": ("l.png", _png(), "image/png")}, headers=headers)
    assert share["has_quote"] is True
    response = client.get(share["share_url"])
    page = _body(response.text)
    assert response.headers["cache-control"] == "no-store" and "noindex" in response.headers["x-robots-tag"]
    for expected in ("Rao Interiors", "+91 98765 43210", "Mrs &lt;Rao&gt;", "50% advance.", "GST 18%", "data:image/png", "Line two"):
        assert expected in page, expected
    pdf = client.get(f"{base}/quote.pdf", headers=headers).content
    printed = pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    amounts = re.findall(r"₹([\d,]+)", page)
    assert amounts and amounts == re.findall(r"INR ([\d,]+)", printed)
    for hidden in ("4,321", "margin", "cost", "heet", "aste", "Left side", "mm", "parts"):
        assert hidden.lower() not in page.lower(), hidden


def test_no_quote_means_no_price_and_no_cost(client):  # noqa: F811
    _, _, _, share = _shared(client, "client2@example.com")
    page = _body(client.get(share["share_url"]).text)
    assert share["has_quote"] is False and "price is not ready yet" in page
    assert not re.search(r"₹|INR|\d,\d{3}", page)


def test_nothing_is_priced_while_the_plan_is_being_made_again(client):  # noqa: F811
    headers, _, base, share = _shared(client, "client3@example.com", {"labour": 1000})
    job = client.post(f"{base}/jobs", headers=headers).json()["job_id"]
    page = client.get(share["share_url"]).text
    assert "still being prepared" in page and "₹" not in page
    process_claimed_job(job)
    assert "₹" in client.get(share["share_url"]).text


def test_the_designer_can_see_and_turn_off_the_link(client):  # noqa: F811
    headers, _, base, share = _shared(client, "client4@example.com")
    assert client.get(base, headers=headers).json()["share_url"] == share["share_url"]
    client.delete(f"{base}/share", headers=headers)
    gone = client.get(share["share_url"])
    assert gone.status_code == 404 and "not available" in gone.text
    assert client.get(base, headers=headers).json()["share_url"] is None


def test_names_cannot_inject_html_in_any_state():
    evil = "<img src=x onerror=alert(1)>"
    for summary in (None, {}, {"home": {"units": [{"name": evil, "quantity": 2}]}}):
        page = render_share_page(project_name=evil, brand={**BRAND, "studio_name": evil, "terms": evil}, summary=summary)
        assert "<img src=x" not in page


def test_a_home_lists_its_units_and_the_breakdown_follows_the_studio_setting():
    totals = {"currency": "INR", "material": 6000.0, "edge_banding": 0.0, "hardware": 2000.0, "labour": 2000.0, "other": 0.0,
              "total": 12000.0, "customer": "", "note": ""}
    summary = {"home": {"units": [{"name": "Kitchen", "quantity": 1}, {"name": "Wardrobe", "quantity": 2}]}}
    plain = render_share_page(project_name="Home", brand=BRAND, summary=summary, totals=totals)
    split = render_share_page(project_name="Home", brand={**BRAND, "show_breakdown": True}, summary=summary, totals=totals)
    assert "<li>Kitchen</li><li>Wardrobe × 2</li>" in plain and "Hardware" not in plain
    assert "Hardware" in split and "₹14,160" in plain and "₹14,160" in split
