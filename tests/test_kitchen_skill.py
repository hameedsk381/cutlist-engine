"""The kitchen skill: a room in, a kitchen whose cabinets fit it and can be cut out."""
from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path

import pytest

from cutlist_engine import ai, kitchen
from cutlist_engine.parsers import load_model
from cutlist_engine.pipeline import ProcessConfig, process_triangles
from cutlist_engine.saas.order import suggested_hardware
from cutlist_engine.skills import kitchen as skill
from cutlist_engine.skills.kitchen import RULES, brief_from_words, plan, read_brief, review
from test_ai_layer import provider  # noqa: F401 - pytest fixture
from test_design import _finished, designer  # noqa: F401 - pytest fixture
from test_saas import client  # noqa: F401 - pytest fixture

ROOM = {"walls": {"left": 2400, "back": 3000}}
LAYOUTS = [
    {"walls": {"back": 3600}}, ROOM, {"walls": {"back": 3300, "right": 2400}},
    {"walls": {"left": 2700, "right": 2700}, "room_width": 2400}, {"walls": {"left": 3000, "back": 3000, "right": 3000}},
]


def _planned(**brief):
    return plan(read_brief({**ROOM, **brief}))["design"]


def _overlapping(parts):
    parts = sorted(parts, key=lambda p: p["box"][0])
    found = []
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            if b["box"][0] >= a["box"][3] - 0.6:
                break
            if all(a["box"][k] < b["box"][k + 3] - 0.6 and b["box"][k] < a["box"][k + 3] - 0.6 for k in (1, 2)):
                found.append((a["name"], b["name"]))
    return found


def _rules(design):
    return {f.rule: f for f in review(kitchen.read(design))}


# ---- planning ----------------------------------------------------------------

def test_planned_kitchens_can_be_built_and_nothing_collides():
    made = 0
    for seed in range(150):
        r = random.Random(seed)
        room = copy.deepcopy(r.choice(LAYOUTS))
        room["walls"] = {w: length + r.randrange(-700, 1400) for w, length in room["walls"].items()}
        wall = r.choice(list(room["walls"]))
        brief = {
            **room, "fridge": r.choice([0, 600, 900]), "dishwasher": r.random() < 0.3, "tall": r.randrange(3), "drawer_units": r.randrange(5),
            "sink": r.choice([450, 800]), "hob": r.choice([600, 900]), "chimney": r.choice([600, 900]), "ceiling": r.choice([2150, 2400, 2700]),
            "thickness": r.choice([16, 18, 19, 25]), "window": {"wall": wall, "at": 300, "width": 900} if r.random() < 0.5 else None,
        }
        try:
            design = plan(read_brief(brief))["design"]
        except ValueError as exc:
            assert len(str(exc)) > 30   # a reason, not a crash
            continue
        made += 1
        built = kitchen.model(kitchen.read(design))
        assert _overlapping(built["parts"]) == [], brief
        assert built["too_big"] == [], brief
        assert kitchen.to_dict(kitchen.read(design)) == design       # saved and opened again unchanged
        roles = [u["role"] for u in design["units"]]
        assert roles.count("sink") == roles.count("hob") == 1 and roles.count("tall") == brief["tall"]
        assert [s["what"] for s in design["spaces"]] == ["fridge"] * bool(brief["fridge"]) + ["dishwasher"] * brief["dishwasher"]
        assert all(u["width"] >= 299 for u in design["units"])
    assert made > 90


@pytest.mark.parametrize("room", LAYOUTS)
def test_a_roomy_kitchen_has_nothing_to_fix(room):
    found = review(kitchen.read(plan(read_brief(room))["design"]))
    assert [f for f in found if f.level == "fix"] == []


def test_base_units_fill_the_wall_with_no_gaps():
    design = plan(read_brief({"walls": {"back": 3600}}))["design"]
    taken = sorted((x["at"], x["at"] + x["width"]) for x in [*design["spaces"], *(u for u in design["units"] if u["z"] == 0)])
    assert taken[0][0] == 0 and taken[-1][1] == 3600
    assert all(abs(a[1] - b[0]) < 0.2 for a, b in zip(taken, taken[1:]))


def test_the_sink_and_hob_go_where_the_pipes_are():
    design = _planned(sink_at={"wall": "back", "at": 1700}, hob_at={"wall": "left", "at": 900})
    for role, wall, at in (("sink", "back", 1700), ("hob", "left", 900)):
        unit = next(u for u in design["units"] if u["role"] == role)
        assert unit["wall"] == wall and abs(unit["at"] + unit["width"] / 2 - at) <= skill.MOVE


def test_the_window_gets_the_sink_and_no_wall_units_or_hob():
    window = {"wall": "back", "at": 1200, "width": 900}
    design = _planned(window=window)
    sink = next(u for u in design["units"] if u["role"] == "sink")
    hob = next(u for u in design["units"] if u["role"] == "hob")
    assert sink["wall"] == "back" and 1200 < sink["at"] + sink["width"] / 2 < 2100
    over = [u for u in design["units"] if u["z"] and u["wall"] == "back" and u["at"] < 2099 and u["at"] + u["width"] > 1201]
    assert over == [] and not (hob["wall"] == "back" and hob["at"] < 2100 and hob["at"] + hob["width"] > 1200)


def test_the_chimney_has_its_space():
    design = _planned(hob=600, chimney=900)
    hob = next(u for u in design["units"] if u["role"] == "hob")
    low, high = hob["at"] + hob["width"] / 2 - 450, hob["at"] + hob["width"] / 2 + 450
    assert not [u for u in design["units"] if u["z"] and u["wall"] == hob["wall"] and u["at"] < high - 1 and u["at"] + u["width"] > low + 1]


def test_the_counter_follows_the_cook():
    assert _planned()["counter"] == 860
    assert _planned(elbow=980)["counter"] == 880
    assert _planned(elbow=1200)["counter"] == 915        # nobody else could use it
    design = _planned(elbow=980)
    assert {u["height"] for u in design["units"] if u["role"] == "base"} == {860}      # under a 20 mm slab
    assert min(u["z"] for u in design["units"] if u["z"]) == 880 + 600


def test_the_fridge_and_tall_units_stand_at_an_end():
    design = plan(read_brief({"walls": {"back": 4200}, "tall": 1}))["design"]
    fridge, tall = design["spaces"][0], next(u for u in design["units"] if u["role"] == "tall")
    assert {0, 4200} & {tall["at"], tall["at"] + tall["width"]}      # never between two counters
    assert fridge["at"] in (tall["at"] + tall["width"], tall["at"] - fridge["width"])


def test_drawers_go_beside_the_hob_first():
    design = plan(read_brief({"walls": {"back": 4200}, "drawer_units": 1}))["design"]
    hob = next(u for u in design["units"] if u["role"] == "hob")
    drawers = [u for u in design["units"] if u["drawers"]]
    assert len(drawers) == 1 and drawers[0]["shutters"] == 0
    assert min(abs(drawers[0]["at"] + drawers[0]["width"] - hob["at"]), abs(hob["at"] + hob["width"] - drawers[0]["at"])) < 1


def test_wall_units_stay_under_a_low_ceiling():
    assert max(u["z"] + u["height"] for u in _planned(ceiling=2700)["units"]) == 2180
    low = [u for u in _planned(ceiling=2000, elbow=1200)["units"] if u["role"].startswith("wall")]
    assert low and all(u["z"] + u["height"] == 1950 and u["height"] > 400 for u in low)
    assert not [u for u in _planned(wall_units=False)["units"] if u["z"]]


@pytest.mark.parametrize("change, words", [
    ({"walls": {"back": 1500}}, "not enough wall"), ({"walls": {"left": 2000}}, "Choose the walls"), ({"walls": {"back": 300}}, "from 900 to 8000"),
    ({"walls": None}, "length of each wall"), ({"walls": {"left": 2400, "right": 2400}, "room_width": 1700}, "500 mm would be left"),
    ({"walls": {"left": 2400, "right": 2400}}, "between the two walls"), ({"walls": {"back": 2400}, "tall": 2}, "without the tall units"),
    ({"sink_at": {"wall": "back", "at": 50}}, "sink does not fit at 50 mm"), ({"sink_at": {"wall": "right", "at": 50}}, "which wall"),
    ({"window": {"wall": "back", "at": 2500, "width": 900}}, "past the end"), ({"fridge": 200}, "at least 400"), ({"tall": 1.5}, "whole number"),
    ({"cooks": 0}, "from 1 to 2"), ({"hob": "big"}, "hob width"), ({"elbow": 300}, "elbow"),
])
def test_a_room_that_cannot_be_planned_says_why(change, words):
    with pytest.raises(ValueError, match=words):
        plan(read_brief({**ROOM, **change}))


# ---- building ------------------------------------------------------------------

def test_the_cutting_plan_gets_every_board_at_its_size(tmp_path):
    built = kitchen.model(kitchen.read(_planned(dishwasher=True)))
    path = tmp_path / built["filename"]
    path.write_text(built["obj"], encoding="utf-8")
    result = process_triangles(load_model(path), ProcessConfig(min_part_length=10, min_part_width=10, min_confidence=0.6))
    assert sorted((b.label, round(b.length, 1), round(b.width, 1), round(b.thickness, 1)) for b in result.boards) == \
        sorted((p["name"], p["length"], p["width"], p["thickness"]) for p in built["parts"])
    assert result.model_fix_report is None or result.model_fix_report.passes_gate


def test_a_corner_unit_opens_beside_its_hidden_part():
    design = _planned()
    parts = {p["name"]: p for p in kitchen.model(kitchen.read(design))["parts"]}
    corner = next(u for u in design["units"] if u["role"] == "corner")
    hidden = corner["blind_left"] + corner["blind_right"]
    shutter = parts[f"{corner['name']}: Shutter"]
    assert hidden == 560 + 18 + 2 + 75 and abs(shutter["width"] - (corner["width"] - hidden - 6)) < 1
    assert f"{corner['name']}: Corner panel" in parts and f"{corner['name']}: Partition" not in parts
    assert sum(u["strip_left"] + u["strip_right"] > 0 for u in design["units"] if u["z"] == 0) == 1


def test_sink_and_hob_units_are_open_on_top():
    design = _planned()
    names = {p["name"] for p in kitchen.model(kitchen.read(design))["parts"]}
    for u in design["units"]:
        assert (f"{u['name']}: Top" in names) != (u["role"] in ("sink", "hob"))
        assert (f"{u['name']}: Top rail front" in names) == (u["role"] in ("sink", "hob"))


def test_hinges_and_channels_are_counted_the_same_from_the_plan():
    built = kitchen.model(kitchen.read(_planned(drawer_units=2)))
    boards = [{"label": p["name"], "length": p["length"], "width": p["width"]} for p in built["parts"]]
    order = {h["item"]: h["quantity"] for h in suggested_hardware({"boards": boards})}
    ours = {h["item"]: h["quantity"] for h in built["hardware"]}
    assert order["Hinges"] == ours["Hinges"] and order["Drawer channels (pairs)"] == 6 == ours["Drawer channels 500 mm (pairs)"]


def test_fronts_leave_out_what_the_corner_hides():
    design = _planned()
    rows = {f["name"]: f for f in kitchen.fronts(kitchen.read(design))}
    base = [u for u in design["units"] if u["z"] == 0]
    corner = next(u for u in base if u["role"] == "corner")
    assert rows["Base units"]["width"] == round(sum(u["width"] for u in base) - 655 + 75) and corner["width"] > 655
    assert set(rows) == {"Base units", "Wall units"}


@pytest.mark.parametrize("break_it, words", [
    (lambda d: d["units"][1].update(at=d["units"][0]["at"]), "same place"), (lambda d: d["units"][0].update(at=2300), "past the end"),
    (lambda d: d.update(thickness=25), "thickness has changed"), (lambda d: d.update(units=[]), "Plan the kitchen first"),
    (lambda d: d["units"][0].update(name="../x"), "short name"), (lambda d: d["units"][0].update(name=d["units"][1]["name"]), "short name"),
    (lambda d: d["units"][0].update(role="island"), "not valid"), (lambda d: d["units"][0].update(width=float("nan")), "width"),
    (lambda d: d["units"][0].update(shelves=30), "Too many shelves"),
    (lambda d: next(u for u in d["units"] if u["role"] == "corner").update(shutters=0, drawers=3), "corner unit cannot have"),
    (lambda d: d.update(units=d["units"] * 9), "at most"), (lambda d: d.update(spaces=[{"what": "jacuzzi", "wall": "back", "at": 0, "width": 600}]), "not valid"),
])
def test_a_changed_kitchen_is_checked_again(break_it, words):
    design = copy.deepcopy(_planned())
    break_it(design)
    with pytest.raises(ValueError, match=words):
        kitchen.model(kitchen.read(design))


# ---- the designer's check ------------------------------------------------------

def test_the_check_finds_what_a_tight_kitchen_gives_up():
    tight = _rules(plan(read_brief({"walls": {"back": 1800}, "fridge": 0}))["design"])
    assert tight["hob_other"].level == "fix" and {"sink_main", "sink_other", "leg_min"} <= set(tight)
    narrow = plan(read_brief({"walls": {"left": 2700, "right": 2700}, "room_width": 2200}))["design"]
    assert _rules(narrow)["aisle_one"].values == {"got": 1000, "need": 1070}
    wide = plan(read_brief({"walls": {"left": 2700, "right": 2700}, "room_width": 2300}))["design"]
    assert "aisle_one" not in _rules(wide)
    wide["brief"]["cooks"] = 2
    assert _rules(wide)["aisle_two"].level == "fix"
    for finding in (*tight.values(), *_rules(narrow).values()):
        assert "{" not in finding.text.format(**finding.values)


def test_the_check_follows_changes_to_single_cabinets():
    design = _planned()
    sink = next(u for u in design["units"] if u["role"] == "sink")
    sink.update(drawers=3, shutters=0)
    assert _rules(design)["sink_unit"].values == {"unit": sink["name"]}
    sink.update(drawers=0, shutters=1)
    assert _rules(design)["shutter_width"].values["got"] == round(sink["width"])
    design["units"][0].update(drawers=0, shutters=0)
    assert _rules(design)["open_unit"].level == "consider"


def test_a_hob_forced_in_front_of_a_window_is_reported():
    design = _planned(window={"wall": "back", "at": 1000, "width": 1300}, hob_at={"wall": "back", "at": 1600})
    assert _rules(design)["hob_window"].level == "fix"


# ---- rules -------------------------------------------------------------------

def test_every_rule_has_a_reason_and_a_source():
    for rule in RULES.values():
        assert rule.why and rule.source and rule.url.startswith("https://") and rule.value > 0
    used = {r for room in LAYOUTS for r in plan(read_brief(room))["used_rules"]}
    assert used <= set(RULES)


def test_everything_the_skill_says_is_translated():
    hindi = (Path(__file__).parent.parent / "frontend" / "src" / "i18n.ts").read_text(encoding="utf-8")
    code = Path(skill.__file__).read_text(encoding="utf-8")
    said = [s for s in re.findall(r'"([^"\n]+)"', code) if "{got}" in s or s.startswith("{unit}") or s.startswith("The hob is in front")]
    assert len(said) == 19
    for text in [*said, *(r.says for r in RULES.values()), *(r.why for r in RULES.values())]:
        assert f"'{text}':" in hindi, text


# ---- the AI only takes notes ------------------------------------------------------

def test_what_a_model_read_is_checked_and_gaps_are_asked_about():
    brief, ask = brief_from_words({
        "walls": {"left": 2400, "back": "ten feet", "door": 900}, "fridge": 50, "cooks": 2, "tall": 9, "dishwasher": "yes",
        "elbow": True, "window_known": True, "design": {"units": []},
    })
    assert brief == {"walls": {"left": 2400}, "cooks": 2}
    assert ask == ["walls", "water", "gas"]
    assert brief_from_words({"walls": {"left": 2400, "right": 2400}})[1][0] == "room_width"
    assert brief_from_words({}) == ({}, ["walls", "water", "gas", "window"])
    assert brief_from_words({"walls": {"back": 3000}, "no_fridge": True})[0]["fridge"] == 0


def test_a_kitchen_from_words_to_quote(designer, provider):  # noqa: F811
    c, head = designer
    fake = provider(json.dumps({"walls": {"back": 3048, "left": 2438}, "cooks": 2, "gas_known": True}))
    words = "L shape, 10 by 8, gas is on the left wall"
    answer = c.post("/api/tools/skills/kitchen/brief", json={"words": words}, headers=head).json()
    assert answer == {"brief": {"walls": {"left": 2438, "back": 3048}, "cooks": 2}, "ask": ["water", "window"]}
    assert fake.requests[0]["messages"][1]["content"] == words and "Never guess" in fake.requests[0]["messages"][0]["content"]

    made = c.post("/api/tools/skills/kitchen/plan", json=answer["brief"], headers=head).json()
    assert made["used_rules"][0]["id"] == "counter"
    shown = c.post("/api/tools/design", json={"design": made["design"]}, headers=head).json()
    assert shown["title"] == "Kitchen 2438 x 3048" and not [a for a in shown["advice"] if a["level"] == "fix"]
    assert {"counter", "sink", "hob", "chimney", "fridge"} <= {p["what"] for p in shown["props"]}
    assert {i["name"] for i in shown["floor_plan"]["items"] if i["name"]} == {u["name"] for u in made["design"]["units"]}

    project = c.post("/api/projects/design", json={"design": made["design"]}, headers=head).json()["project"]["id"]
    done = _finished(c, head, project)
    assert sorted(b["label"] for b in done["result"]["boards"]) == sorted(p["name"] for p in shown["parts"])
    assert [f["name"] for f in done["result"]["fronts"]] == ["Base units", "Wall units"]
    assert done["design"]["brief"]["cooks"] == 2      # the answers are still there to change

    order = c.get(f"/api/projects/{project}/order", headers=head).json()["hardware"]
    hinges = next(h["quantity"] for h in order if h["item"] == "Hinges")
    assert hinges == next(h["quantity"] for h in shown["hardware"] if h["item"] == "Hinges")
    home = c.post("/api/projects/home", json={"name": "Flat", "units": [{"project_id": project, "quantity": 2}]}, headers=head).json()["project"]["id"]
    flat = _finished(c, head, home)
    assert flat["result"]["home"]["units"][0]["fronts"] == done["result"]["fronts"]
    order = c.get(f"/api/projects/{home}/order", headers=head).json()["hardware"]
    assert next(h["quantity"] for h in order if h["item"] == "Hinges") == 2 * hinges

    changed = copy.deepcopy(done["design"])
    unit = next(u for u in changed["units"] if u["role"] == "base" and not u["drawers"])
    unit.update(drawers=3, shutters=0, shelves=0)
    assert c.put(f"/api/projects/{project}/design", json={"design": changed}, headers=head).status_code == 200
    again = _finished(c, head, project)
    assert sum(unit["name"] + ": Drawer" in b["label"] for b in again["result"]["boards"]) == 18


def test_planning_works_with_no_ai(designer, monkeypatch):  # noqa: F811
    c, head = designer
    monkeypatch.setattr(ai, "llm_available", lambda: False)
    assert c.post("/api/tools/skills/kitchen/brief", json={"words": "a kitchen"}, headers=head).status_code == 503
    assert c.post("/api/tools/skills/kitchen/brief", json={"words": " "}, headers=head).status_code == 400
    assert c.post("/api/tools/skills/kitchen/plan", json=ROOM).status_code == 401
    assert c.post("/api/tools/skills/kitchen/plan", json={"walls": {"back": 1000}}, headers=head).status_code == 422
    assert len(c.get("/api/tools/skills/kitchen", headers=head).json()["rules"]) == len(RULES)
    assert c.post("/api/tools/design", json={"design": {"kind": "kitchen"}}, headers=head).status_code == 422
