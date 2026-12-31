"""Fixed quote versions and the client's decision on them."""
from __future__ import annotations

import io
import json
import re
from datetime import timedelta

import pytest

from cutlist_engine.saas import approval, emailer, ratelimit
from cutlist_engine.saas.db import SessionLocal
from cutlist_engine.saas.models import QuoteVersion, utcnow

from test_saas import _auth, _signup, client  # noqa: F401 - pytest fixture


def _data(rate=95, extra=()):
    return {"client": "Mrs Rao", "note": "No appliances", "rooms": [
        {"name": "Hall", "items": [{"description": "False ceiling", "unit": "sqft", "quantity": 100, "rate": rate, "cost": 61}, *extra]}]}


@pytest.fixture()
def studio(client, monkeypatch):  # noqa: F811
    """A designer with a job worth 9,500 before 18% tax, and a list that collects the emails sent."""
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    sent: list = []
    monkeypatch.setattr(emailer, "send_email", lambda to, subject, body: sent.append((to, subject, body)))
    headers = _auth(_signup(client, "studio@example.com")["token"])
    sent.clear()
    client.put("/api/brand", json={"studio_name": "Rao Interiors", "tax_percent": 18, "terms": "50% advance", "validity_days": 15}, headers=headers)
    job = client.post("/api/client-jobs", json={"name": "Rao home", "data": _data()}, headers=headers).json()
    return client, headers, f"/api/client-jobs/{job['id']}", sent


def _send(studio):
    client, headers, base, _ = studio  # noqa: F811
    response = client.post(f"{base}/versions", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _edit(studio, data):
    client, headers, base, _ = studio  # noqa: F811
    return client.put(base, json={"name": "Rao home", "data": data}, headers=headers).json()


def _decide(client, url, version, decision="approve", name="Sita Rao", message="", follow=True):  # noqa: F811
    return client.post(url, data={"version": version, "decision": decision, "name": name, "message": message}, follow_redirects=follow)


def _page(client, url):  # noqa: F811
    return re.sub(r"<style>.*?</style>", "", client.get(url).text, flags=re.S)


def test_what_was_sent_never_changes(studio):
    client, headers, base, _ = studio  # noqa: F811
    url = _send(studio)["share_url"]
    assert "Approve ₹11,210" in _page(client, url)
    edited = _edit(studio, _data(rate=500))
    client.put("/api/brand", json={"tax_percent": 28, "terms": "100% advance", "studio_name": "Rao Interiors"}, headers=headers)
    page = _page(client, url)
    assert "₹11,210" in page and "50% advance" in page and "GST 18%" in page and "59,000" not in page and "100% advance" not in page
    assert edited["approval"]["changed"] is True and edited["approval"]["client_sees"] == 1


def test_approving_is_recorded_once_with_name_and_time_and_the_designer_is_told(studio):
    pypdf = pytest.importorskip("pypdf")
    client, headers, base, sent = studio  # noqa: F811
    url = _send(studio)["share_url"]
    assert _decide(client, url, 1, follow=False).status_code == 303
    first = client.get(base, headers=headers).json()["approval"]["versions"][0]
    assert first["status"] == "approved" and first["by"] == "Sita Rao" and re.match(r"\d\d \w{3} \d{4}, \d\d:\d\d [AP]M", first["decided"])
    _decide(client, url, 1, name="Somebody Else")  # pressed again, by someone else
    _decide(client, url, 1, "changes", "Somebody Else", "Cheaper please")
    again = client.get(base, headers=headers).json()["approval"]["versions"][0]
    assert again == first and len(sent) == 1
    assert sent[0][0] == "studio@example.com" and sent[0][1] == "Sita Rao approved version 1 of Rao home"
    page = _page(client, url)
    assert "Approved" in page and "Sita Rao" in page and "<form" not in page
    text = pypdf.PdfReader(io.BytesIO(client.get(f"{base}/quote.pdf?version=1", headers=headers).content)).pages[0].extract_text()
    assert "Approved by Sita Rao on" in text and "J-0001 v1" in text and "INR 11,210" in text
    assert client.post(f"{base}/versions/1/withdraw", headers=headers).status_code == 409


def test_an_old_page_cannot_approve_a_replaced_version(studio):
    client, headers, base, sent = studio  # noqa: F811
    url = _send(studio)["share_url"]
    _edit(studio, _data(rate=120))
    assert [v["status"] for v in _send(studio)["approval"]["versions"]] == ["sent", "replaced"]
    late = _decide(client, url, 1)
    assert late.status_code == 409 and "newer version" in late.text and "Approve ₹14,160" in late.text
    assert not sent and client.get(base, headers=headers).json()["approval"]["approved_number"] is None


def test_the_decision_itself_refuses_a_version_overtaken_at_the_last_moment(studio):
    _send(studio)
    with SessionLocal() as db, SessionLocal() as designer:
        seen = db.query(QuoteVersion).one()
        designer.query(QuoteVersion).update({QuoteVersion.status: "replaced"})
        designer.commit()
        assert approval.decide(seen, True, "Sita Rao", "", db) is False
        assert seen.status == "replaced" and seen.decided_by is None


def test_later_changes_are_shown_as_priced_extras(studio):
    client, headers, base, _ = studio  # noqa: F811
    url = _send(studio)["share_url"]
    _decide(client, url, 1)
    job = _edit(studio, _data(rate=100, extra=[{"description": "Painting", "unit": "lump", "rate": 5000}]))
    since = job["approval"]["since_approved"]
    assert [(r["kind"], r["now"] - r["was"]) for r in since["rows"]] == [("changed", 500), ("added", 5000)]
    assert since["by"] == round(5500 * 1.18)
    _send(studio)
    page = _page(client, url)
    assert "What changed since version 1" in page and "+₹5,000" in page and "+₹6,490" in page
    assert "version 1 stays agreed" in page and "Approve ₹17,700" in page
    # Saying no to the new version leaves the approved one standing.
    _decide(client, url, 2, "changes", message="Skip the painting <b>")
    state = client.get(base, headers=headers).json()["approval"]
    assert state["approved_number"] == 1 and state["versions"][0]["message"] == "Skip the painting <b>"
    assert "Skip the painting &lt;b&gt;" in _page(client, url)
    assert _decide(client, url, 2).status_code == 200  # and they may still change their mind
    assert client.get(base, headers=headers).json()["approval"]["approved_number"] == 2


def test_removed_work_and_new_terms_are_pointed_out():
    def copy(lines, **extra):
        return {"lines": [["Hall", None], *lines], "keys": ["room:Hall#0", *(f"Hall/work {label}#0" for label, _ in lines)],
                "grand": sum(a for _, a in lines), "terms": "a", "note": "", "tax_name": "GST", "tax_percent": 18.0, **extra}

    found = approval.difference(copy([["Ceiling", 100], ["Paint", 50]]), copy([["Ceiling", 100]], terms="b"))
    assert found["rows"] == [{"kind": "removed", "room": "Hall", "label": "Paint", "was": 50, "now": 0}]
    assert found["by"] == -50 and found["also"] == ["terms"]


def test_an_expired_price_cannot_be_approved_and_can_be_sent_again(studio):
    client, headers, base, _ = studio  # noqa: F811
    url = _send(studio)["share_url"]
    assert client.post(f"{base}/versions", headers=headers).status_code == 409  # nothing has changed
    with SessionLocal() as db:
        db.query(QuoteVersion).update({QuoteVersion.created_at: utcnow() - timedelta(days=16)})
        db.commit()
    assert "This price was valid until" in _page(client, url) and "<form" not in _page(client, url)
    assert _decide(client, url, 1).status_code == 409
    assert client.get("/api/client-jobs", headers=headers).json()[0]["status"] == "expired"
    assert _send(studio)["approval"]["versions"][0]["number"] == 2


def test_taking_a_version_back_hides_every_price_until_the_next(studio):
    client, headers, base, _ = studio  # noqa: F811
    url = _send(studio)["share_url"]
    assert client.post(f"{base}/versions/1/withdraw", headers=headers).json()["approval"]["client_sees"] is None
    assert "price is not ready yet" in _page(client, url) and "₹" not in _page(client, url)
    assert _decide(client, url, 1).status_code == 409


@pytest.mark.parametrize("form, status", [
    ({"name": " "}, 422), ({"decision": "changes"}, 422), ({"decision": "steal"}, 422), ({"version": 7}, 409),
])
def test_incomplete_answers_are_refused_and_change_nothing(studio, form, status):
    client, headers, base, sent = studio  # noqa: F811
    url = _send(studio)["share_url"]
    answer = client.post(url, data={"version": 1, "decision": "approve", "name": "Sita", "message": "", **form})
    assert answer.status_code == status
    assert client.get(base, headers=headers).json()["approval"]["versions"][0]["status"] == "sent" and not sent


def test_nobody_without_the_link_or_the_account_can_touch_it(studio):
    client, headers, base, _ = studio  # noqa: F811
    url = _send(studio)["share_url"]
    other = _auth(_signup(client, "other@example.com")["token"])
    for method, path in (("POST", "/versions"), ("POST", "/versions/1/withdraw"), ("GET", "/quote.pdf?version=1")):
        assert client.request(method, base + path, headers=other).status_code == 404
    client.delete(f"{base}/share", headers=headers)
    assert client.get(url).status_code == 404 and _decide(client, url, 1).status_code == 404


def test_the_clients_page_never_has_costs(studio):
    client, headers, base, _ = studio  # noqa: F811
    sent = _send(studio)
    with SessionLocal() as db:
        stored = db.query(QuoteVersion).one().snapshot_json
    for text in (_page(client, sent["share_url"]), json.dumps(json.loads(stored))):
        assert "6100" not in text and "6,100" not in text and "cost" not in text and "profit" not in text


def test_an_incomplete_job_cannot_be_sent(studio):
    client, headers, base, _ = studio  # noqa: F811
    _edit(studio, {"rooms": [{"name": "Hall", "units": [{"project_id": 999}]}]})
    assert client.post(f"{base}/versions", headers=headers).status_code == 409


def test_a_mail_failure_does_not_lose_the_approval(studio, monkeypatch):
    client, headers, base, _ = studio  # noqa: F811

    def broken(*_args):
        raise OSError("mail server is down")

    monkeypatch.setattr(emailer, "send_email", broken)
    url = _send(studio)["share_url"]
    assert _decide(client, url, 1).status_code == 200
    assert client.get(base, headers=headers).json()["approval"]["approved_number"] == 1


def test_decisions_are_rate_limited(studio, monkeypatch):
    client, _, _, _ = studio  # noqa: F811
    url = _send(studio)["share_url"]
    monkeypatch.setenv("CUTLIST_RATE_LIMIT", "on")
    ratelimit.reset()
    codes = [_decide(client, url, 1, name="").status_code for _ in range(21)]
    ratelimit.reset()
    assert codes[:20] == [422] * 20 and codes[20] == 429
