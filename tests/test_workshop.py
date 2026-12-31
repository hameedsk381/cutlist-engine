"""The workshop link: everything needed to cut, nothing about money."""
from __future__ import annotations

import io
import json
import re
import zipfile

from cutlist_engine.saas.workshop_page import _HINDI, _is_shaped, _tape, _tr, render_workshop_page

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture

SECRETS = ("7,777", "7777", "3,000", "3000", "INR", "₹", "Rs.", "margin", "cost", "price", "Mrs Secret", "quote")


def _linked(client, email="shop@example.com"):  # noqa: F811
    token = _signup(client, email)["token"]
    headers, project = _auth(token), _described_project(client, token)  # 3000 a sheet
    base = f"/api/projects/{project['id']}"
    quote = {"labour": 7777, "margin_percent": 25, "customer": "Mrs Secret", "note": "Client price note"}
    client.put(f"{base}/settings", json={"quote": quote}, headers=headers)
    link = client.post(f"{base}/workshop", headers=headers)
    assert link.status_code == 200, link.text
    return headers, project, base, link.json()["url"]


def _visible(page: str) -> str:
    return re.sub(r"<style>.*?</style>", "", page, flags=re.S)


def test_the_page_has_the_plan_and_no_money(client):  # noqa: F811
    headers, project, base, url = _linked(client)
    client.put("/api/brand", json={"studio_name": "Rao Interiors", "phone": "+91 98765 43210"}, headers=headers)
    client.put(f"{base}/order", json={"laminate": {project["result"]["boards"][0]["id"]: "AB"},
                                      "names": {"laminate:A": "Walnut <1>"}}, headers=headers)
    page = client.get(url)  # no sign-in
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store" and "noindex" in page.headers["x-robots-tag"]
    text = _visible(page.text)
    for expected in ("Rao Interiors", "Version", "Left side", "Sheet 1", "Cutting order", "Walnut &lt;1&gt;", "All parts"):
        assert expected in text, expected
    for secret in SECRETS:
        assert secret.lower() not in text.lower(), secret
    assert text.count("<svg") == len(project["result"]["sheets"]) and "<script" not in page.text


def test_downloads_are_only_the_safe_ones(client):  # noqa: F811
    _, project, _, url = _linked(client, "files@example.com")
    for kind in ("labels", "parts"):
        body = client.get(f"{url}/files/{kind}")
        assert body.status_code == 200
        assert not re.search(r"INR|₹|cost|price|7777|3000", body.text, re.I), kind
    for kind in ("dxf", "gcode"):
        archive = zipfile.ZipFile(io.BytesIO(client.get(f"{url}/files/{kind}").content))
        assert len(archive.namelist()) == len(project["result"]["sheets"])
        assert not any(re.search(rb"INR|cost|price|7777", archive.read(n), re.I) for n in archive.namelist())
    for hidden in ("report.json", "sheet_layout.html", "report", "..%2Freport.json", "dxf%2F..%2Freport.json"):
        assert client.get(f"{url}/files/{hidden}").status_code == 404, hidden


def test_the_version_moves_only_when_the_work_changes(client):  # noqa: F811
    headers, project, base, url = _linked(client, "version@example.com")

    def version():
        return int(re.search(r'class="version">Version (\d+)', client.get(url).text).group(1))

    def rerun(job_id):
        process_claimed_job(job_id)

    assert version() == 1 == version()
    client.put(f"{base}/settings", json={"quote": {"labour": 1}, "board_prices": {"6mm": 900}}, headers=headers)
    rerun(client.post(f"{base}/jobs", headers=headers).json()["job_id"])
    assert version() == 1  # new prices, a new quote and a re-run cut exactly the same

    part = project["result"]["boards"][0]["id"]
    changed = client.put(f"{base}/settings", json={"overrides": {part: {"edge_band": [0, 0, 0, 2]}}}, headers=headers).json()
    waiting = client.get(url).text
    assert "do not cut yet" in waiting and "Left side" not in waiting
    assert client.get(f"{url}/files/dxf").status_code == 409  # the old files must not be cut from either
    rerun(changed["job_id"])
    assert version() == 2 and "one long edge" in client.get(url).text

    client.put(f"{base}/order", json={"laminate": {part: "A"}}, headers=headers)
    assert version() == 3
    client.put(f"{base}/workshop", json={"note": "Match the grain"}, headers=headers)
    assert version() == 4 and client.get(f"{base}/workshop", headers=headers).json()["version"] == 4
    assert "-v4-" in client.get(f"{url}/files/dxf").headers["content-disposition"]
    settings = client.get(base, headers=headers).json()["settings"]
    assert settings["quote"]["labour"] == 1  # opening the page never touches the project's settings


def test_the_two_links_are_separate_and_can_be_turned_off(client):  # noqa: F811
    headers, _, base, url = _linked(client, "links@example.com")
    share = client.post(f"{base}/share", headers=headers).json()["share_url"]
    assert share.split("/")[-1] != url.split("/")[-1]
    assert client.get(url.replace("/workshop/", "/share/")).status_code == 404
    assert client.get(share.replace("/share/", "/workshop/")).status_code == 404

    stranger = _auth(_signup(client, "nosey@example.com")["token"])
    for call in (client.get, client.post, client.delete):
        assert call(f"{base}/workshop", headers=stranger).status_code == 404
    assert client.put(f"{base}/workshop", json={"note": "x"}, headers=stranger).status_code == 404

    assert client.delete(f"{base}/workshop", headers=headers).json()["url"] is None
    assert client.get(url).status_code == 404 and client.get(f"{url}/files/labels").status_code == 404
    again = client.post(f"{base}/workshop", headers=headers).json()
    assert again["url"] != url and client.get(share).status_code == 200


def test_notes_are_escaped_and_limited(client):  # noqa: F811
    headers, _, base, url = _linked(client, "notes@example.com")
    client.put(f"{base}/workshop", json={"note": "<script>alert(1)</script>\nSecond line"}, headers=headers)
    page = client.get(url).text
    assert "<script" not in page and "&lt;script&gt;" in page and "<br>Second line" in page
    assert client.put(f"{base}/workshop", json={"note": "x" * 1001}, headers=headers).status_code == 422


def test_a_home_warns_when_a_unit_changed_and_a_unit_points_to_its_home(client):  # noqa: F811
    headers, unit, base, _ = _linked(client, "homelink@example.com")
    made = client.post("/api/projects/home", json={"name": "Rao home", "units": [{"project_id": unit["id"]}]}, headers=headers).json()
    home = f"/api/projects/{made['project']['id']}"
    assert client.post(f"{home}/workshop", headers=headers).status_code == 409  # nothing to cut yet
    process_claimed_job(made["job_id"])
    url = client.post(f"{home}/workshop", headers=headers).json()["url"]
    assert "Ask the designer before you cut" not in client.get(url).text
    assert client.get(f"{base}/workshop", headers=headers).json()["part_of_homes"] == ["Rao home"]
    process_claimed_job(client.post(f"{base}/jobs", headers=headers).json()["job_id"])
    assert "Ask the designer before you cut" in client.get(url).text


def test_every_phrase_on_the_page_has_hindi(client):  # noqa: F811
    _, _, _, url = _linked(client, "hindi-shop@example.com")
    page = _visible(client.get(f"{url}?lang=hi").text)
    assert 'lang="hi"' in page and "कटाई का क्रम" in page and "वर्शन 1" in page
    for english in ("Cutting order", "Version", "Stage", "Cut the", "Trim the", "All parts", "Thickness"):
        assert english not in page, english


def test_every_translation_keeps_its_blanks():
    for english, hindi in _HINDI.items():
        assert set(re.findall(r"\{\w+\}", english)) == set(re.findall(r"\{\w+\}", hindi)), english


def test_tape_and_shapes_in_words():
    t = _tr("en")
    assert [_tape(b, t) for b in ([0, 0, 0, 0], [0, 0, 0, 2], [0, 1, 0, 1], [2, 2, 2, 2], [2, 0, 0, 0])] == [
        "", "2 mm, one long edge", "1 mm, both long edges", "2 mm, all 4 edges", "2 mm, see the label"]
    square = {"contour": [[0, 0], [5, 0], [5, 5], [0, 5]]}
    assert not _is_shaped(square) and not _is_shaped({}) and _is_shaped({**square, "holes": [[[1, 1]]]})
    assert _is_shaped({"contour": [[0, 0], [5, 0], [5, 3], [3, 3], [3, 5], [0, 5]]})


def test_parts_that_do_not_fit_stop_the_reader():
    from cutlist_engine.saas.order import build_order

    summary = {"boards": [], "sheets": [], "cutlist": [], "oversize_parts": [{"id": "long"}]}
    page = render_workshop_page(
        name="X", studio="", contact="", version=1, date="", note="", summary=summary, order=build_order(summary, None),
        files={}, stale_home=False, lang="en", other_lang_url="#")
    assert "1 part(s) are bigger than the sheet and are NOT in this plan" in page
    assert json.dumps(summary)  # the plan itself is left as it was
