"""The material order list: what to buy for a plan."""
from __future__ import annotations

import csv
import io
import json
import math
import time

import pytest

from cutlist_engine.saas.order import build_order, normalise_order, order_csv, order_rows

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture


def _board(board_id, length, width, thickness=18.0, material="default", label="", **extra):
    return {"id": board_id, "label": label or board_id, "length": length, "width": width,
            "thickness": thickness, "material": material, "edge_band": [0, 0, 0, 0],
            "grain_locked": False, "finished_length": length, "finished_width": width, **extra}


def _sheet(material="default", offcut=False, size=(2440.0, 1220.0)):
    return {"material": material, "width": size[0], "height": size[1], "is_offcut_stock": offcut}


def _summary(boards, sheets, **extra):
    return {"boards": boards, "sheets": sheets, **extra}


# ---- boards ----------------------------------------------------------------

def test_boards_are_counted_per_thickness_without_adding_waste_twice():
    summary = _summary(
        [_board("a", 700, 500), _board("b", 700, 500, 6.0, "6mm")],
        [_sheet(), _sheet(), _sheet("6mm")],
    )
    order = build_order(summary, {"spare": {"board:default": 1}})
    assert [(b["name"], b["planned"], b["quantity"]) for b in order["boards"]] == [
        ("18 mm board", 2, 3), ("6 mm board", 1, 1),
    ]
    assert order["boards"][0]["size"] == "2440 x 1220 mm (8 x 4 ft)"


@pytest.mark.parametrize("typed, sent", [
    ("Century BWP", "18 mm Century BWP"), ("Century 18 mm", "Century 18 mm"), ("18mm Greenply", "18mm Greenply"),
    ("IS 1800 ply", "18 mm IS 1800 ply"), ("", "18 mm board"),
])
def test_the_dealer_always_sees_the_thickness(typed, sent):
    order = build_order(_summary([_board("a", 700, 500)], [_sheet()]), {"names": {"board:default": typed}})
    assert order["boards"][0]["name"] == sent


def test_offcuts_from_the_shelf_are_not_bought():
    order = build_order(_summary([_board("a", 700, 500)], [_sheet(offcut=True, size=(900, 600))]), None)
    assert order["boards"][0]["quantity"] == 0 and order["boards"][0]["from_offcuts"] == 1
    assert order_rows(order) == []  # nothing to order, so no zero lines are sent to the dealer


# ---- laminate --------------------------------------------------------------

def test_laminate_is_packed_onto_whole_sheets_per_face():
    # Each panel is nearly half a sheet: two fit on one laminate sheet.
    boards = [_board(str(i), 1150, 1150) for i in range(4)]
    one = build_order(_summary(boards, [_sheet()] * 2), {"laminate": {str(i): "A" for i in range(4)}})
    both = build_order(_summary(boards, [_sheet()] * 2), {"laminate": {str(i): "AA" for i in range(4)}})
    split = build_order(_summary(boards, [_sheet()] * 2), {"laminate": {str(i): "AB" for i in range(4)}})
    assert [(r["key"], r["quantity"]) for r in one["laminates"]] == [("laminate:A", 2)]
    assert [(r["key"], r["quantity"]) for r in both["laminates"]] == [("laminate:A", 4)]
    assert [(r["key"], r["quantity"]) for r in split["laminates"]] == [("laminate:A", 2), ("laminate:B", 2)]


def test_a_panel_as_big_as_the_laminate_still_fits_and_a_bigger_one_is_reported():
    boards = [_board("full", 2440, 1220), _board("tall", 1220, 2440), _board("long", 2700, 400, label="Tall side")]
    order = build_order(_summary(boards, [_sheet()] * 3), {"laminate": {"full": "A", "tall": "A", "long": "A"}})
    assert order["laminates"][0]["quantity"] == 2
    assert any("Tall side" in w for w in order["warnings"])


def test_locked_grain_is_never_turned_on_the_laminate():
    # 1300 long across a 1220 sheet cannot be turned, so only one fits beside another by length.
    free = [_board(str(i), 600, 1200) for i in range(4)]
    locked = [dict(b, grain_locked=True, length=1300, width=300) for b in free]
    order = build_order(_summary(locked, [_sheet()]), {"laminate": {str(i): "A" for i in range(4)}})
    assert order["laminates"][0]["quantity"] == math.ceil(4 / 3)
    turned_only = [_board("x", 1000, 2000, grain_locked=True)]
    order = build_order(_summary(turned_only, [_sheet()]), {"laminate": {"x": "A"}})
    assert not order["laminates"] and order["warnings"]


def test_choices_for_parts_no_longer_in_the_plan_are_ignored():
    order = build_order(_summary([_board("a", 700, 500)], [_sheet()]), {"laminate": {"gone": "AA"}})
    assert order["laminates"] == []


def test_a_big_job_is_quick_enough_for_a_web_request():
    boards = [_board(str(i), 300 + i % 37 * 25, 200 + i % 11 * 35) for i in range(400)]
    start = time.perf_counter()
    build_order(_summary(boards, [_sheet()]), {"laminate": {b["id"]: "AB" for b in boards}})
    assert time.perf_counter() - start < 10


# ---- tape and hardware -----------------------------------------------------

def test_tape_is_split_by_board_thickness_and_has_ten_percent_extra():
    boards = [_board("a", 1000, 500, edge_band=[2, 2, 2, 2]), _board("b", 1000, 500, 25.0, "25mm", edge_band=[0, 0, 0, 2])]
    tape = build_order(_summary(boards, []), None)["tape"]
    assert [(t["board_thickness"], t["planned_m"], t["quantity"]) for t in tape] == [(25.0, 1.0, 2), (18.0, 3.0, 4)]


def test_hardware_is_suggested_from_names_until_the_user_saves_their_own():
    boards = [
        _board("a", 2000, 400, label="Shutter 1"), _board("b", 700, 400, label="Left door"),
        _board("c", 2000, 400, label="Sliding door"), _board("d", 400, 150, label="Drawer front"),
        _board("e", 450, 120, label="Drawer 1 side L"), _board("f", 450, 120, label="Drawer 1 side R"),
        _board("g", 700, 500, label="Left side"),
    ]
    order = build_order(_summary(boards, []), None)
    assert order["hardware_is_suggested"]
    assert [(h["item"], h["quantity"]) for h in order["hardware"]] == [("Hinges", 6), ("Drawer channels (pairs)", 1)]
    assert "please check" in order["text"]
    own = build_order(_summary(boards, []), {"hardware": [{"item": "Hinges", "detail": "Soft close", "quantity": 8}]})
    assert not own["hardware_is_suggested"] and "- Hinges, Soft close: 8 nos" in own["text"]
    # An emptied list stays empty instead of filling itself up again.
    assert build_order(_summary(boards, []), {"hardware": []})["hardware"] == []


# ---- warnings and files ----------------------------------------------------

def test_it_warns_when_the_count_cannot_be_trusted():
    summary = _summary([_board("a", 700, 500)], [_sheet()], oversize_parts=[_board("z", 3000, 500)],
                       model_problems={"severity": "high", "items": []})
    warnings = " ".join(build_order(summary, None)["warnings"])
    assert "bigger than the sheet" in warnings and "problems" in warnings


def test_the_csv_opens_safely_in_a_spreadsheet():
    settings = {"hardware": [{"item": "=HYPERLINK(1)", "quantity": 1}, {"item": "हैंडल", "quantity": 4}]}
    raw = order_csv(build_order(_summary([_board("a", 700, 500)], [_sheet()]), settings))
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0] == ["Group", "Item", "Detail", "Quantity", "Unit"]
    assert rows[2][1] == "'=HYPERLINK(1)" and rows[3][1] == "हैंडल"


@pytest.mark.parametrize("bad", [
    [], {"laminate": {"a": "a"}}, {"laminate": {"a": "ABC"}}, {"laminate": {"a": 1}}, {"laminate": []}, {"spare": {"board:default": -1}}, {"spare": {"board:default": 1.5}},
    {"spare": {"board:default": "nan"}}, {"spare": {"board:default": "inf"}},
    {"hardware": "x"}, {"hardware": [1]}, {"hardware": [{"item": "a", "quantity": "x"}]},
])
def test_bad_settings_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_order(bad)


# ---- the API ---------------------------------------------------------------

def test_order_over_the_api_survives_a_rerun_and_stays_private(client, monkeypatch):  # noqa: F811
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    token = _signup(client, "order@example.com")["token"]
    project = _described_project(client, token)
    url, headers = f"/api/projects/{project['id']}/order", _auth(token)

    first = client.get(url, headers=headers)
    assert first.status_code == 200, first.text
    sheets = [s for s in project["result"]["sheets"] if not s["is_offcut_stock"]]
    assert sum(b["quantity"] for b in first.json()["boards"]) == len(sheets)

    choices = {b["id"]: "AB" for b in project["result"]["boards"]}
    saved = client.put(url, json={"laminate": choices, "names": {"laminate:A": "Walnut 1 mm"}}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert [r["name"] for r in saved.json()["laminates"]] == ["Walnut 1 mm", "Inner laminate"]
    assert client.put(url, json={"laminate": {"a": "?"}}, headers=headers).status_code == 422

    # Saved choices must not leak into the engine's settings and break the next run.
    rerun = client.post(f"/api/projects/{project['id']}/jobs", headers=headers).json()
    assert client.get(url, headers=headers).status_code == 409
    process_claimed_job(rerun["job_id"])
    again = client.get(url, headers=headers)
    assert again.status_code == 200, again.text
    assert again.json()["laminates"][0]["name"] == "Walnut 1 mm"

    download = client.get(f"{url}.csv", headers=headers)
    assert download.status_code == 200 and "Walnut 1 mm" in download.content.decode("utf-8-sig")
    other = _auth(_signup(client, "stranger@example.com")["token"])
    assert client.get(url, headers=other).status_code == 404
    assert client.put(url, json={}, headers=other).status_code == 404
    assert client.get(f"{url}.csv", headers=other).status_code == 404


def test_the_laminate_and_saved_quote_do_not_disturb_each_other(client):  # noqa: F811
    token = _signup(client, "both@example.com")["token"]
    project = _described_project(client, token)
    base, headers = f"/api/projects/{project['id']}", _auth(token)
    client.put(f"{base}/order", json={"spare": {"board:default": 2}}, headers=headers)
    client.put(f"{base}/settings", json={"quote": {"labour": 100}}, headers=headers)
    assert client.get(f"{base}/order", headers=headers).json()["settings"]["spare"] == {"board:default": 2}
    assert json.loads(client.get(base, headers=headers).text)["settings"]["quote"]["labour"] == 100
