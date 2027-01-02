"""Teams: who can join, what each role can do, and that staff never see money."""
from __future__ import annotations

import io
import json
import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from cutlist_engine.saas import emailer, team
from cutlist_engine.saas.db import SessionLocal
from cutlist_engine.saas.models import TeamInvite, User, utcnow
from cutlist_engine.saas.security import get_current_user, get_member_firm

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture

# Every work route staff may use. Adding one is a decision: make sure it returns no money first.
STAFF_OPEN = {
    ("GET", "/api/tools/ai"), ("POST", "/api/tools/ai/transcribe"), ("POST", "/api/tools/ai/sketch"), ("POST", "/api/tools/linear"),
    ("GET", "/api/tools/skills/wardrobe"), ("POST", "/api/tools/skills/wardrobe/plan"), ("POST", "/api/tools/skills/wardrobe/brief"),
    ("GET", "/api/tools/skills/kitchen"), ("POST", "/api/tools/skills/kitchen/plan"), ("POST", "/api/tools/skills/kitchen/brief"),
    ("POST", "/api/tools/design"), ("POST", "/api/projects/design"), ("PUT", "/api/projects/{project_id}/design"),
    ("POST", "/api/tools/skp/check"), ("POST", "/api/projects/skp"),
    ("GET", "/api/projects"), ("POST", "/api/projects"), ("POST", "/api/projects/describe"), ("POST", "/api/projects/home"),
    ("GET", "/api/projects/{project_id}"), ("PUT", "/api/projects/{project_id}/home"), ("PUT", "/api/projects/{project_id}/settings"),
    ("POST", "/api/projects/{project_id}/jobs"), ("GET", "/api/projects/{project_id}/download/{filename:path}"),
    ("GET", "/api/offcuts"), ("POST", "/api/projects/{project_id}/offcuts"),
    ("GET", "/api/projects/{project_id}/order"), ("PUT", "/api/projects/{project_id}/order"), ("GET", "/api/projects/{project_id}/order.csv"),
    ("GET", "/api/projects/{project_id}/workshop"), ("POST", "/api/projects/{project_id}/workshop"), ("PUT", "/api/projects/{project_id}/workshop"),
    ("GET", "/api/client-jobs"), ("GET", "/api/client-jobs/{job_id}"),
    ("GET", "/api/client-jobs/{job_id}/purchases"), ("POST", "/api/client-jobs/{job_id}/purchases"),
    ("PUT", "/api/client-jobs/{job_id}/purchases/{order_id}/received"),
    ("GET", "/api/client-jobs/{job_id}/site"), ("POST", "/api/client-jobs/{job_id}/site/items"), ("PUT", "/api/client-jobs/{job_id}/site/items/{item_id}"),
    ("POST", "/api/client-jobs/{job_id}/site/photos"), ("PUT", "/api/client-jobs/{job_id}/site/photos/{photo_id}"),
    ("GET", "/api/client-jobs/{job_id}/site/photos/{photo_id}"),
}
# Planted amounts that cannot turn up by chance in sizes or dates.
SHEET, THIN, LABOUR, RATE, COST, FEE, VENDOR_RATE, EXTRA, PAID_IN, PAID_OUT = (
    31337, 21214, 41417, 51519, 61613, 71711, 81818, 91919, 12121, 13131)


def _signed_in_routes():
    """(method, path, dependencies) of every route that needs a sign-in, wherever it was added."""
    from cutlist_engine import server

    def calls(dependant):
        for child in dependant.dependencies:
            yield child.call
            yield from calls(child)

    found = []
    stack = list(server.app.routes)
    while stack:
        route = stack.pop()
        for inner in (getattr(route, "routes", None), getattr(getattr(route, "original_router", None), "routes", None)):
            stack += list(inner or [])
        if getattr(route, "dependant", None) is not None:
            uses = set(calls(route.dependant))
            if get_current_user in uses:
                found += [(method, route.path, uses) for method in route.methods - {"HEAD"}]
    return found


@pytest.fixture()
def firm(client, monkeypatch):  # noqa: F811
    """An owner, a partner and a staff member, with a job that has money in every place it can be."""
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    sent: list = []
    monkeypatch.setattr(emailer, "send_email", lambda to, subject, body: sent.append((to, subject, body)))
    owner_token = _signup(client, "owner@example.com")["token"]
    owner = _auth(owner_token)
    client.put("/api/brand", json={"studio_name": "Rao Interiors", "tax_percent": 18}, headers=owner)

    def join(email, role):
        made = client.post("/auth/team/invites", json={"email": email, "role": role}, headers=owner)
        assert made.status_code == 201, made.text
        link = next(i["link"] for i in made.json()["invites"] if i["email"] == email)
        answer = client.post("/auth/join", data={"token": link.split("=", 1)[1], "password": "workshop123"})
        assert answer.status_code == 200, answer.text
        return _auth(answer.json()["token"])

    project = _described_project(client, owner_token)
    base = f"/api/projects/{project['id']}"
    client.put(f"{base}/settings", json={"quote": {"labour": LABOUR, "margin_percent": 20}, "board_prices": {"default": SHEET, "6mm": THIN}}, headers=owner)
    data = {"client": "Mrs Mehta", "phone": "98765", "address": "12 MG Road", "note": f"Booking {FEE}", "fee": {"mode": "fixed", "value": FEE},
            "rooms": [{"name": "Hall", "units": [{"project_id": project["id"], "quantity": 1}],
                       "items": [{"description": "Ceiling", "unit": "sqft", "quantity": 10, "rate": RATE, "cost": COST}]}]}
    job = client.post("/api/client-jobs", json={"name": "Mehta flat", "data": data}, headers=owner).json()
    url = f"/api/client-jobs/{job['id']}"
    line = {"group": "Other", "item": "Fevicol", "unit": "kg", "quantity": 7, "rate": VENDOR_RATE}
    order = client.post(f"{url}/purchases", json={"vendor": "Ravi", "extra": EXTRA, "lines": [line]}, headers=owner).json()["orders"][0]["id"]
    client.post(f"{url}/purchases/{order}/place", headers=owner)
    for direction, amount in (("in", PAID_IN), ("out", PAID_OUT)):
        pay = {"direction": direction, "amount": amount, "date": date.today().isoformat(), "party": "x"}
        assert client.post(f"{url}/payments", json=pay, headers=owner).status_code == 201
    share = client.post(f"{url}/versions", headers=owner).json()["share_url"]
    client.post(share, data={"version": 1, "decision": "approve", "name": "Mehta"})
    sent_before = len(sent)
    return SimpleNamespace(client=client, owner=owner, partner=join("partner@example.com", "partner"), staff=join("staff@example.com", "staff"),
                           join=join, project=project, base=base, job=url, order=order, sent=sent[sent_before:], all_sent=sent, share=share)


# ---- staff and money -------------------------------------------------------

def test_every_work_route_is_closed_to_staff_unless_it_is_on_the_list(firm):
    routes = _signed_in_routes()
    work = [(m, p, uses) for m, p, uses in routes if p.startswith("/api/")]
    assert len(work) > 50, "the routes were not found, so this test would prove nothing"
    assert STAFF_OPEN <= {(m, p) for m, p, _ in work}
    for method, path, uses in work:
        # A work route that only knew the person would show a member an empty account.
        assert get_member_firm in uses, f"{method} {path} does not use the firm's account"
        if (method, path) in STAFF_OPEN:
            continue
        real = path.replace("{project_id}", firm.base.split("/")[-1]).replace("{job_id}", firm.job.split("/")[-1])
        real = re.sub(r"\{[^}]+\}", "1", real)
        kwargs = {"files": {"file": ("a.png", b"x", "image/png")}} if path.endswith("/logo") and method == "POST" else {"json": {}}
        answer = firm.client.request(method, real, headers=firm.staff, **kwargs)
        assert answer.status_code == 403, f"{method} {path} answered {answer.status_code} to staff"


def _staff_can_read(firm):
    """Everything staff can open, as text."""
    c, out = firm.client, {}
    for path in ("/auth/me", "/api/projects", firm.base, f"{firm.base}/order", f"{firm.base}/order.csv", f"{firm.base}/workshop", "/api/offcuts",
                 "/api/client-jobs", firm.job, f"{firm.job}/purchases", f"{firm.job}/site", "/api/tools/ai"):
        answer = c.get(path, headers=firm.staff)
        assert answer.status_code == 200, (path, answer.text)
        out[path] = answer.text
    artifacts = c.get(firm.base, headers=firm.staff).json()["job"]["artifacts"]
    assert len(artifacts) >= 4
    for a in artifacts:
        answer = c.get(f"{firm.base}/download/{a['path']}", headers=firm.staff)
        assert answer.status_code == 200, a
        out[a["path"]] = answer.text
    out["workshop"] = c.get(c.post(f"{firm.base}/workshop", headers=firm.staff).json()["url"]).text
    return out


def test_no_amount_reaches_staff_by_any_road(firm):
    c = firm.client
    owner_sees = c.get(firm.job, headers=firm.owner).text + c.get(firm.base, headers=firm.owner).text + c.get(f"{firm.job}/purchases", headers=firm.owner).text
    planted = (SHEET, THIN, LABOUR, RATE, COST, FEE, VENDOR_RATE, EXTRA, PAID_IN, PAID_OUT)
    for amount in planted:
        assert str(amount) in owner_sees, f"{amount} was never planted, so looking for it proves nothing"

    seen = _staff_can_read(firm)
    # What staff can change answers with a view too.
    part = firm.project["result"]["boards"][0]["id"]
    seen["settings"] = c.put(f"{firm.base}/settings", json={"overrides": {part: {"grain_locked": True}}}, headers=firm.staff).text
    seen["received"] = c.put(f"{firm.job}/purchases/{firm.order}/received", json={"received": [3]}, headers=firm.staff).text
    seen["ask"] = c.post(f"{firm.job}/purchases", json={"vendor": "Any", "extra": 5, "lines": [{"item": "Screws", "quantity": 2, "rate": 9}]}, headers=firm.staff).text
    for where, text in seen.items():
        for amount in planted:
            assert str(amount) not in text and f"{amount:,}" not in text, f"{amount} is in {where}"
        if text.startswith(("{", "[")) and where != "/auth/me":
            keys = set(re.findall(r'"(\w+)":', text))
            assert not {k for k in keys if re.search("cost|price|margin|profit|quote|rate$|paid|owed|amount|share_url|total$", k)}, where
    draft = next(o for o in c.get(f"{firm.job}/purchases", headers=firm.owner).json()["orders"] if o["vendor"] == "Any")
    assert draft["value"] == 0 and draft["state"] == "draft"  # a rate typed by staff is not taken


def test_staff_cannot_fetch_the_files_that_hold_costs(firm):
    for path in ("artifacts/report.json", "artifacts/sheet_layout.html", "artifacts/dxf/../report.json", "artifacts/dxf%2F..%2Freport.json",
                 "artifacts/./report.json", "ARTIFACTS/report.json", "model.obj", "artifacts//report.json"):
        answer = firm.client.get(f"{firm.base}/download/{path}", headers=firm.staff)
        assert answer.status_code in (403, 404) and str(SHEET) not in answer.text, path
    assert str(SHEET) in firm.client.get(f"{firm.base}/download/artifacts/report.json", headers=firm.owner).text


def test_staff_cannot_change_prices_or_quotes(firm):
    for body in ({"quote": {"labour": 1}}, {"board_prices": {"default": 1}}, {"overrides": {}, "quote": None}):
        assert firm.client.put(f"{firm.base}/settings", json=body, headers=firm.staff).status_code == 403
    assert firm.client.get(firm.base, headers=firm.owner).json()["settings"]["quote"]["labour"] == LABOUR


def test_a_plan_made_by_staff_uses_the_firms_own_price_and_belongs_to_the_firm(firm):
    c = firm.client
    made = c.post("/api/projects/describe", data={"description": "Bookshelf 1200 high, 800 wide, 300 deep, 1 shelf", "sheet_cost": 1}, headers=firm.staff)
    assert made.status_code == 201 and str(SHEET) not in made.text
    process_claimed_job(made.json()["job_id"])
    plan = c.get(f"/api/projects/{made.json()['project']['id']}", headers=firm.owner).json()
    assert {b["key"]: b["price"] for b in plan["board_prices"]}["default"] == SHEET


def test_staff_cannot_decide_what_the_client_sees(firm):
    c = firm.client
    item = c.post(f"{firm.job}/site/items", json={"kind": "snag", "title": "Mess", "shared": True}, headers=firm.staff).json()["items"][0]
    assert item["shared"] is False
    url = f"{firm.job}/site/items/{item['id']}"
    assert c.put(url, json={**item, "shared": True}, headers=firm.staff).json()["items"][0]["shared"] is False
    c.put(url, json={**item, "shared": True}, headers=firm.owner)
    kept = c.put(url, json={**item, "shared": False, "title": "Dust"}, headers=firm.staff).json()["items"][0]
    assert kept["shared"] is True and kept["title"] == "Dust"  # nor take back what the owner showed

    from test_site import _phone_photo
    photo = c.post(f"{firm.job}/site/photos", files={"file": ("a.jpg", _phone_photo((200, 150)), "image/jpeg")}, data={"shared": "true"},
                   headers=firm.staff).json()["photos"][0]
    assert photo["shared"] is False
    assert c.put(f"{firm.job}/site/photos/{photo['id']}", json={"shared": True}, headers=firm.staff).json()["photos"][0]["shared"] is False


# ---- partners and owners ---------------------------------------------------

def test_a_partner_sees_what_the_owner_sees_but_does_not_manage_the_team(firm):
    c = firm.client
    for path in ("/api/projects", firm.base, firm.job, f"{firm.job}/purchases", "/api/brand", "/api/client-jobs"):
        assert c.get(path, headers=firm.partner).json() == c.get(path, headers=firm.owner).json(), path
    assert c.put(firm.job, json={"name": "Mehta flat 2", "data": {}}, headers=firm.partner).status_code == 200
    for person in (firm.partner, firm.staff):
        assert c.get("/auth/team", headers=person).status_code == 403
        assert c.post("/auth/team/invites", json={"email": "x@example.com", "role": "partner"}, headers=person).status_code == 403
        me = c.get("/auth/me", headers=person).json()
        assert me["firm"] == "Rao Interiors"
        for method, path in (("PUT", f"/auth/team/members/{me['id']}"), ("DELETE", f"/auth/team/members/{me['id']}")):
            assert c.request(method, path, json={"role": "partner"}, headers=person).status_code == 403
    assert c.post("/auth/api-keys", headers=firm.staff).status_code == 403
    assert c.get("/auth/me", headers=firm.owner).json()["role"] == "owner"


def test_changing_a_role_and_removing_someone_take_effect_at_once(firm):
    c = firm.client
    people = {m["email"]: m for m in c.get("/auth/team", headers=firm.owner).json()["members"]}
    key = c.post("/auth/api-keys", headers=firm.partner).json()["key"]
    assert c.get(firm.job, headers=_auth(key)).status_code == 200
    partner = f"/auth/team/members/{people['partner@example.com']['id']}"
    c.put(partner, json={"role": "staff"}, headers=firm.owner)
    assert c.get(f"{firm.base}/quote.pdf", headers=firm.partner).status_code == 403
    assert "money" not in c.get(firm.job, headers=_auth(key)).json()
    c.delete(partner, headers=firm.owner)
    assert c.get(firm.job, headers=firm.partner).status_code == 404 and c.get("/api/projects", headers=firm.partner).json() == []
    assert c.get("/api/projects", headers=_auth(key)).status_code == 401
    assert c.get(firm.job, headers=firm.owner).status_code == 200


def test_an_unknown_role_sees_least(firm):
    with SessionLocal() as db:
        db.query(User).filter(User.email == "partner@example.com").update({User.team_role: "boss"})
        db.commit()
    assert firm.client.get(f"{firm.base}/quote.pdf", headers=firm.partner).status_code == 403
    assert "money" not in firm.client.get(firm.job, headers=firm.partner).json()


def test_two_firms_stay_apart(firm):
    c = firm.client
    other = _auth(_signup(c, "rival@example.com")["token"])
    member = next(m["id"] for m in c.get("/auth/team", headers=firm.owner).json()["members"])
    assert c.put(f"/auth/team/members/{member}", json={"role": "partner"}, headers=other).status_code == 404
    assert c.delete(f"/auth/team/members/{member}", headers=other).status_code == 404
    assert c.get(firm.job, headers=other).status_code == 404 and c.get("/auth/team", headers=other).json()["members"] == []


def test_leaving_and_deleting_accounts(firm):
    c = firm.client
    assert c.post("/auth/team/leave", headers=firm.owner).status_code == 409
    assert c.post("/auth/team/leave", headers=firm.partner).json()["role"] == "owner"
    assert c.get(firm.job, headers=firm.partner).status_code == 404
    # A member deleting their own account must not touch the firm's work.
    c.request("DELETE", "/auth/me", data={"password": "workshop123"}, headers=firm.staff)
    assert c.get(firm.job, headers=firm.owner).status_code == 200 and c.get("/api/projects", headers=firm.owner).json()
    last = firm.join("last@example.com", "staff")
    c.request("DELETE", "/auth/me", data={"password": "workshop123"}, headers=firm.owner)
    me = c.get("/auth/me", headers=last).json()
    assert me["role"] == "owner" and me["firm"] is None and c.get("/api/projects", headers=last).json() == []


# ---- invitations -----------------------------------------------------------

def _invite(firm, email="new@example.com", role="staff"):
    answer = firm.client.post("/auth/team/invites", json={"email": email, "role": role}, headers=firm.owner)
    return answer, next((i["link"].split("=", 1)[1] for i in answer.json().get("invites", []) if i["email"] == email), None)


def test_an_invitation_works_once_and_only_for_its_email(firm):
    c = firm.client
    _, token = _invite(firm)
    mail = firm.all_sent[-1]
    assert mail[0] == "new@example.com" and mail[1] == "Rao Interiors invited you to CutList" and token in mail[2]
    assert c.get(f"/auth/join/{token}").json() == {"firm": "Rao Interiors", "email": "new@example.com", "role": "staff", "has_account": False}
    joined = c.post("/auth/join", data={"token": token, "password": "workshop123", "email": "attacker@example.com", "role": "partner"}).json()
    assert joined["user"]["email"] == "new@example.com" and joined["user"]["role"] == "staff"
    assert c.post("/auth/join", data={"token": token, "password": "workshop123"}).status_code == 404
    assert c.get(f"/auth/join/{token}").status_code == 404


def test_old_replaced_and_withdrawn_invitations_stop_working(firm):
    c = firm.client
    _, first = _invite(firm)
    _, second = _invite(firm)
    assert c.get(f"/auth/join/{first}").status_code == 404 and c.get(f"/auth/join/{second}").status_code == 200
    with SessionLocal() as db:
        db.query(TeamInvite).filter(TeamInvite.token == second).update({TeamInvite.created_at: utcnow() - timedelta(days=8)})
        db.commit()
    assert c.post("/auth/join", data={"token": second, "password": "workshop123"}).status_code == 404
    answer, third = _invite(firm)
    c.delete(f"/auth/team/invites/{answer.json()['invites'][0]['id']}", headers=firm.owner)
    assert c.get(f"/auth/join/{third}").status_code == 404


def test_an_existing_account_needs_its_password_and_no_work_of_its_own(firm):
    c = firm.client
    theirs = _signup(c, "new@example.com")["token"]
    _, token = _invite(firm)
    assert c.get(f"/auth/join/{token}").json()["has_account"] is True
    assert c.post("/auth/join", data={"token": token, "password": "a-guess-123"}).status_code == 401
    job = c.post("/api/client-jobs", json={"name": "Own job"}, headers=_auth(theirs)).json()["id"]
    refused = c.post("/auth/join", data={"token": token, "password": "workshop123"})
    assert refused.status_code == 409 and "work of its own" in refused.json()["detail"]
    assert c.get(f"/api/client-jobs/{job}", headers=_auth(theirs)).status_code == 200  # untouched
    c.delete(f"/api/client-jobs/{job}", headers=_auth(theirs))
    assert c.post("/auth/join", data={"token": token, "password": "workshop123"}).status_code == 200
    _, again = _invite(firm, "staff@example.com")
    assert again is None  # already in the team


@pytest.mark.parametrize("email, role", [("owner@example.com", "staff"), ("nonsense", "staff"), ("a@example.com", "owner"), ("a@example.com", "")])
def test_bad_invitations_are_refused(firm, email, role):
    assert _invite(firm, email, role)[0].status_code == 422


def test_the_team_has_a_limit(firm):
    for n in range(team.MAX_TEAM - 2):
        assert _invite(firm, f"p{n}@example.com")[0].status_code == 201
    full = _invite(firm, "one-more@example.com")[0]
    assert full.status_code == 422 and "at most 10" in full.json()["detail"]
    assert _invite(firm, "p0@example.com")[0].status_code == 201  # inviting the same person again is not one more


def test_fields_about_money_are_dropped_at_any_depth():
    messy = {"a": [{"sheet_cost": 1, "width": 2, "deep": {"newPriceField": 3, "label": "x"}}], "quote_totals": {}, "currency": "INR"}
    assert team.without_money(messy) == {"a": [{"width": 2, "deep": {"label": "x"}}]}
    assert json.dumps(messy).count("cost") == 1 and io  # the original is not changed
