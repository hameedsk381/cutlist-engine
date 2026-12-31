"""Whole-home projects: several units planned, ordered and quoted together."""
from __future__ import annotations

import copy
import io
import json
from collections import Counter

import pytest

from cutlist_engine.pipeline import ProcessConfig
from cutlist_engine.saas.home import (
    carry_order, carry_quote, home_problems, new_home_config, normalise_units, plan_home, starting_config,
)
from cutlist_engine.saas.order import build_order
from cutlist_engine.saas.quote import normalise_quote, quote_totals

from test_saas import _auth, _described_project, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture


def _part(part_id, length=700.0, width=500.0, thickness=18.0, label="", band=(0, 0, 0, 0)):
    return {"id": part_id, "label": label or part_id, "thickness": thickness, "edge_band": list(band),
            "length": length - band[0] - band[2], "width": width - band[1] - band[3],
            "finished_length": length, "finished_width": width, "material": "default", "contour": [], "holes": [],
            "confidence": 0.9}


def _unit(project_id, name, parts, quantity=1, sheets=1, cost=3000, **config):
    base = {"sheet_width": 2440.0, "sheet_height": 1220.0, "material_thickness": 18.0, "kerf": 3.0,
            "min_confidence": 0.6, "sheet_cost": cost, "currency": "INR"}
    summary = {
        "boards": parts, "extraction_report": {"confidence": 0.9},
        "sheets": [{"width": 2440.0, "height": 1220.0, "is_offcut_stock": False}] * sheets,
        "material_summary": {"total_material_cost": cost * sheets, "currency": "INR"}, "edge_banding": {"total_m": 0},
    }
    return {"project_id": project_id, "name": name, "quantity": quantity, "job_id": project_id,
            "config": {**base, **config}, "summary": summary}


def _plan(units):
    config = {k: v for k, v in new_home_config(units).items() if k not in ("home", "order", "quote")}
    return plan_home(units, ProcessConfig(**config))


# ---- the plan --------------------------------------------------------------

def test_every_part_of_every_copy_is_planned_once():
    units = [_unit(1, "Kitchen", [_part("a"), _part("b", 600, 400)]), _unit(2, "Wardrobe", [_part("a", 900, 300)], quantity=3)]
    result = _plan(units)
    placed = Counter(p.board_id for s in result.sheets for p in s.parts)
    assert set(placed) == {"p1c1_a", "p1c1_b", "p2c1_a", "p2c2_a", "p2c3_a"} and set(placed.values()) == {1}
    labels = {b.id: b.label for b in result.boards}
    assert labels["p1c1_a"] == "Kitchen: a" and labels["p2c3_a"] == "Wardrobe 3: a"


def test_sharing_sheets_saves_board():
    # Each unit fills a bit under half a sheet, so alone each buys one.
    units = [_unit(i, f"Unit {i}", [_part("a", 1100, 1100)]) for i in range(1, 5)]
    assert len(_plan(units).sheets) == 2


def test_tape_is_taken_off_once():
    result = _plan([_unit(1, "Kitchen", [_part("a", 700, 500, band=(2, 2, 2, 2))])])
    board = result.boards[0]
    assert (board.length, board.width) == (696, 496) and (board.finished_length, board.finished_width) == (700, 500)


def test_long_names_stay_whole_on_the_labels():
    name = "Master bedroom wardrobe with a sliding"
    assert _plan([_unit(1, name, [_part("a", label="Left side of the loft")])]).boards[0].label == f"{name}: Left side of the loft"


def test_units_with_different_main_boards_go_on_the_right_sheets():
    units = [_unit(1, "Kitchen", [_part("a"), _part("b"), _part("t", thickness=6.0)], sheet_prices={"6mm": 1200}),
             _unit(2, "Partition", [_part("a", thickness=12.0)], cost=2100, material_thickness=12.0)]
    config = starting_config(units)
    assert config["material_thickness"] == 18.0 and config["sheet_cost"] == 3000
    assert config["sheet_prices"] == {"6mm": 1200, "12mm": 2100}
    result = _plan(units)
    assert {b.id: b.material for b in result.boards} == {"p1c1_a": "default", "p1c1_b": "default", "p1c1_t": "6mm", "p2c1_a": "12mm"}
    assert result.material_summary.total_material_cost == 3000 + 1200 + 2100


def test_a_part_too_big_for_its_own_unit_is_not_forgotten():
    unit = _unit(1, "Kitchen", [_part("a")])
    unit["summary"]["oversize_parts"] = [_part("long", 3000, 500)]
    assert [b.id for b in _plan([unit]).oversize_boards] == ["p1c1_long"]


# ---- what a home starts with -----------------------------------------------

def test_different_laminates_stay_apart_and_the_same_one_is_shared():
    def order(name):
        return {"laminate": {"a": "AB"}, "names": {"laminate:A": name, "board:default": "Century BWP"}}

    units = [_unit(1, "Kitchen", [_part("a")], order=order("Walnut")), _unit(2, "Study", [_part("a")], order=order("Grey")),
             _unit(3, "Bedroom", [_part("a")], order=order("walnut"), quantity=2)]
    config = new_home_config(units)
    settings = config["order"]
    walnut, grey = settings["laminate"]["p1c1_a"], settings["laminate"]["p2c1_a"]
    assert walnut != grey and walnut[1] == grey[1] == "B"  # the unnamed inner laminate is shared
    assert settings["laminate"]["p3c1_a"] == settings["laminate"]["p3c2_a"] == walnut
    assert settings["names"][f"laminate:{walnut[0]}"] == "Walnut" and settings["names"][f"laminate:{grey[0]}"] == "Grey"
    assert settings["names"]["board:default"] == "Century BWP"

    from cutlist_engine.server import _serialize_result
    rows = build_order(_serialize_result(_plan(units)), settings)["laminates"]
    assert {r["name"]: r["faces"] for r in rows} == {"Walnut": 3, "Grey": 1, "Inner laminate": 4}


def test_changing_units_keeps_what_was_set_on_the_home():
    kitchen = _unit(1, "Kitchen", [_part("a")], order={"laminate": {"a": "A"}})
    study = _unit(2, "Study", [_part("a")], order={"laminate": {"a": "B"}})
    settings, _ = carry_order([kitchen, study], {"laminate": {"p1c1_a": "BB"}, "spare": {"board:default": 2}})
    assert settings["laminate"] == {"p1c1_a": "BB", "p2c1_a": "B"} and settings["spare"] == {"board:default": 2}


def test_hardware_is_added_up_across_copies():
    own = {"hardware": [{"item": "Handles", "detail": "", "quantity": 4}]}
    units = [_unit(1, "Wardrobe", [_part("a")], quantity=2, order=own), _unit(2, "Kitchen", [_part("s", 700, 400, label="Shutter 1")])]
    assert carry_order(units)[0]["hardware"] == [
        {"item": "Handles", "detail": "", "quantity": 8}, {"item": "Hinges", "detail": "", "quantity": 2}]


def test_a_unit_name_is_not_mistaken_for_hardware():
    summary = {"boards": [{**_part("a", label="Drawer unit: Left side")}, {**_part("b", label="Door panels: Shelf")}],
               "sheets": [], "home": {"units": []}}
    assert build_order(summary, None)["hardware"] == []


def test_the_combined_quote_keeps_the_units_price():
    kitchen = _unit(1, "Kitchen", [_part("a")], quote=normalise_quote({"labour": 5000, "margin_percent": 50}))
    study = _unit(2, "Study", [_part("a")], quantity=2, quote=normalise_quote({"labour": 1000, "margin_percent": 10}))
    apart = sum(quote_totals(u["summary"], u["config"]["quote"])["total"] * u["quantity"] for u in (kitchen, study))
    quote, notes = carry_quote([kitchen, study])
    assert quote["labour"] == 7000 and not notes
    same_material = {"material_summary": {"total_material_cost": 9000}, "edge_banding": {"total_m": 0}}
    assert quote_totals(same_material, quote)["total"] == pytest.approx(apart, abs=2)


def test_area_quotes_list_every_copy():
    area = {"pricing": "area", "areas": [{"name": "", "width": 1000, "height": 2000, "rate": 1500}]}
    units = [_unit(1, "Wardrobe", [_part("a")], quantity=2, quote=normalise_quote(area)),
             _unit(2, "Loft", [_part("a")], quote=normalise_quote(area))]
    quote, _ = carry_quote(units)
    assert quote["pricing"] == "area" and [a["name"] for a in quote["areas"]] == ["Wardrobe 1", "Wardrobe 2", "Loft"]


def test_a_partial_quote_is_not_copied():
    units = [_unit(1, "Kitchen", [_part("a")], quote=normalise_quote({"labour": 5000})), _unit(2, "Study", [_part("a")])]
    quote, notes = carry_quote(units)
    assert quote is None and "Study" in notes[0]


def test_unit_problems_carry_over_but_single_model_checks_do_not():
    unit = _unit(1, "Kitchen", [_part("a")])
    unit["summary"]["model_problems"] = {"items": [{"code": "inferred", "severity": "medium", "title": "Many sizes"}]}
    found = home_problems([unit], {"items": [{"code": "many_thicknesses", "severity": "medium", "title": "x"}]})
    assert found["severity"] == "medium" and [i["title"] for i in found["items"]] == ["Kitchen: Many sizes"]


@pytest.mark.parametrize("bad", [
    None, [], [1], [{"project_id": "1"}], [{"project_id": 1, "quantity": 0}], [{"project_id": 1, "quantity": 1.5}],
    [{"project_id": 1}, {"project_id": 1}], [{"project_id": i} for i in range(31)], [{"project_id": True}],
])
def test_bad_unit_lists_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_units(copy.deepcopy(bad))


# ---- the API ---------------------------------------------------------------

def test_a_home_from_start_to_finish(client):  # noqa: F811
    pypdf = pytest.importorskip("pypdf")
    token = _signup(client, "home@example.com")["token"]
    headers = _auth(token)
    first, second = _described_project(client, token), _described_project(client, token)
    units = [{"project_id": first["id"], "name": "Study: shelf", "quantity": 2}, {"project_id": second["id"], "name": "Hall shelf"}]

    made = client.post("/api/projects/home", json={"name": "Rao residence", "units": units}, headers=headers)
    assert made.status_code == 201, made.text
    base = f"/api/projects/{made.json()['project']['id']}"
    process_claimed_job(made.json()["job_id"])
    home = client.get(base, headers=headers).json()
    assert home["job"]["status"] == "done", home["job"]["error"]
    assert home["is_home"] and home["home"]["up_to_date"]
    assert len(home["result"]["boards"]) == 3 * len(first["result"]["boards"])
    apart = 3 * sum(not s["is_offcut_stock"] for s in first["result"]["sheets"])
    assert home["home"]["sheets_apart"] == apart and home["home"]["sheets_together"] <= apart
    assert {b["label"].split(": ")[0] for b in home["result"]["boards"]} == {"Study shelf 1", "Study shelf 2", "Hall shelf"}
    assert any(a["name"] == "labels.html" for a in home["job"]["artifacts"])

    # The tools made for one project work on the home.
    order = client.get(f"{base}/order", headers=headers).json()
    assert sum(b["quantity"] for b in order["boards"]) == home["home"]["sheets_together"]
    assert client.get(f"{base}/vendor-check", headers=headers).status_code == 200
    client.put(f"{base}/settings", json={"quote": {"labour": 1000}}, headers=headers)
    pdf = client.get(f"{base}/quote.pdf", headers=headers)
    assert "Study shelf x 2, Hall shelf." in pypdf.PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()

    # A unit that is planned again makes the home out of date, and planning the home again fixes that.
    rerun = client.post(f"/api/projects/{first['id']}/jobs", headers=headers).json()
    assert client.post(f"{base}/jobs", headers=headers).status_code == 422  # not while the unit is unfinished
    process_claimed_job(rerun["job_id"])
    stale = client.get(base, headers=headers).json()["home"]
    assert not stale["up_to_date"] and [u["state"] for u in stale["units"]] == ["changed", "ok"]
    process_claimed_job(client.post(f"{base}/jobs", headers=headers).json()["job_id"])
    assert client.get(base, headers=headers).json()["home"]["up_to_date"]

    # Deleting a unit leaves the finished plan alone.
    client.delete(f"/api/projects/{second['id']}", headers=headers)
    left = client.get(base, headers=headers).json()
    assert left["result"] and left["home"]["units"][1]["state"] == "deleted"
    refused = client.post(f"{base}/jobs", headers=headers)
    assert refused.status_code == 422 and "Hall shelf" in refused.json()["detail"]
    changed = client.put(f"{base}/home", json={"units": units[:1]}, headers=headers)
    process_claimed_job(changed.json()["job_id"])
    final = client.get(base, headers=headers).json()
    assert final["home"]["up_to_date"] and len(final["result"]["boards"]) == 2 * len(first["result"]["boards"])
    assert final["settings"]["quote"]["labour"] == 1000 and final["home"]["notes"]


def test_only_your_own_finished_units_can_join(client):  # noqa: F811
    mine, theirs = (_signup(client, f"{n}@example.com")["token"] for n in ("mine", "theirs"))
    other = _described_project(client, theirs)
    ours = _described_project(client, mine)

    def make(project_id):
        return client.post("/api/projects/home", json={"units": [{"project_id": project_id}]}, headers=_auth(mine))

    stolen = make(other["id"])
    assert stolen.status_code == 422 and "Bookshelf" not in stolen.text
    home = make(ours["id"]).json()
    process_claimed_job(home["job_id"])
    nested = make(home["project"]["id"])
    assert nested.status_code == 422 and "whole home itself" in nested.json()["detail"]
    assert client.put(f"/api/projects/{ours['id']}/home", json={"units": [{"project_id": ours["id"]}]},
                      headers=_auth(mine)).status_code == 409
    assert json.loads(client.get("/api/projects", headers=_auth(mine)).text)[0]["is_home"] is True
