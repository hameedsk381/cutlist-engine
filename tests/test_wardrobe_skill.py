"""The wardrobe skill: a client's clothes in, a wardrobe that passes its own checks out."""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest

from cutlist_engine import ai
from cutlist_engine.furniture import model_from_spec, spec_from_design
from cutlist_engine.skills import rule_sheet, wardrobe
from cutlist_engine.skills.wardrobe import RULES, Brief, brief_from_words, plan, read_brief, review
from test_ai_layer import provider  # noqa: F401 - pytest fixture
from test_design import _finished, designer  # noqa: F401 - pytest fixture
from test_saas import client  # noqa: F401 - pytest fixture

FAMILY = {"width": 2400, "height": 2100, "depth": 600, "thickness": 18, "long": 6, "short": 12, "sarees": 8, "folded": "some", "drawers": 3}


def _reviewed(**section):
    spec = {"kind": "wardrobe", "width": 1000, "height": 2100, "depth": 600, "thickness": 18, "plinth": 75, "shutters": 2, **section.pop("unit", {})}
    return {f.rule: f for f in review(spec_from_design({**spec, "sections": [section]}))}


# ---- planning ----------------------------------------------------------------

def test_every_plan_can_be_built_and_passes_its_own_check():
    made = 0
    for w, h, long, short, folded, drawers in itertools.product(
        (900, 1500, 1800, 2400), (1950, 2100, 2400, 2700), (0, 8, 40), (0, 10, 60), ("none", "some", "lots"), (0, 3)
    ):
        try:
            found = plan(Brief(w, h, 600, 18, long, short, 0, folded, drawers))
        except ValueError as exc:
            assert len(str(exc)) > 30   # a reason, not a crash
            continue
        made += 1
        spec = spec_from_design(found["design"])
        assert review(spec) == [], (w, h, long, short, folded, drawers)
        assert not model_from_spec(spec)["too_big"] or h > 2440
        assert spec.drawers == drawers
        assert found["short_of"]["long"] == max(0, long - found["holds"]["long"])
    assert made > 600


def test_each_kind_of_clothes_gets_the_height_it_needs():
    found = plan(read_brief(FAMILY))
    clears = []
    for s in found["design"]["sections"]:
        for rail in s["rails"]:
            floor = 180 * s["drawers"]
            clears.append(rail - floor)
            assert not [h for h in s["heights"] or [] if h < rail]   # nothing for the clothes to land on
    assert max(clears) >= RULES["long_hang"].value and min(clears) >= RULES["short_hang"].value
    assert found["short_of"] == {"long": 0, "short": 0}


def test_sarees_hang_as_short_as_shirts():
    assert plan(read_brief({**FAMILY, "short": 20, "sarees": 0})) == plan(read_brief({**FAMILY, "short": 0, "sarees": 20}))


def test_it_says_when_the_clothes_do_not_fit():
    found = plan(Brief(1200, 2100, 600, 18, 0, 60, 0, "none", 0))
    assert found["holds"]["short"] < 60 and found["short_of"]["short"] == 60 - found["holds"]["short"]


def test_folded_clothes_go_above_the_shirts_when_rail_is_short():
    found = plan(Brief(1800, 2100, 600, 18, 0, 40, 0, "some", 0))
    assert all(s["rails"] and s["shelves"] for s in found["design"]["sections"])


@pytest.mark.parametrize("change, words", [
    ({"height": 1700}, "Long clothes need a wardrobe at least 1866 mm high"), ({"depth": 450}, "at least 560 mm"),
    ({"width": 700}, "too narrow for both"), ({"long": 0, "short": 0, "sarees": 0, "folded": "none", "drawers": 0}, "what will go in"),
    ({"long": -1}, "long clothes"), ({"short": 2.5}, "whole number"),
    ({"width": None}, "width in mm"), ({"folded": "heaps"}, "none, some or lots"), ({"sarees": True}, "sarees"), ({"long": 501}, "up to 500"),
])
def test_a_brief_that_cannot_be_planned_says_why(change, words):
    with pytest.raises(ValueError, match=words):
        plan(read_brief({**FAMILY, **change}))


def test_drawers_beside_long_clothes_only_get_their_own_section():
    found = plan(read_brief({**FAMILY, "short": 0, "sarees": 0, "folded": "none", "drawers": 3}))
    sections = found["design"]["sections"]
    assert sum(s["drawers"] for s in sections) == 3
    assert all(not s["rails"] for s in sections if s["drawers"])
    assert any(s["rails"] and not s["drawers"] for s in sections)


@pytest.mark.parametrize("width", [1250, 1800, 1999, 2400, 3333])
def test_planned_sizes_are_whole_millimetres(width):
    sections = plan(read_brief({**FAMILY, "width": width}))["design"]["sections"]
    sizes = [v for s in sections for v in (s["width"] or 0, *(s["heights"] or ()), *s["rails"])]
    assert all(v == int(v) for v in sizes)


def test_a_rail_with_no_shelf_above_stays_within_reach():
    design = plan(Brief(900, 2180, 600, 18, 10, 0, 0, "none", 0))["design"]
    assert design["sections"][0]["rails"] == [2030 - 75 - 18] and not review(spec_from_design(design))


# ---- the designer's check ------------------------------------------------------

@pytest.mark.parametrize("section, rule, level", [
    ({"rails": [900]}, "short_hang", "fix"), ({"rails": [1950]}, "rail_gap", "fix"),
    ({"rails": [1100], "shelves": 1, "heights": [1130]}, "rail_gap", "fix"),
    ({"rails": [1200], "drawers": 2}, "short_hang", "fix"),
    ({"rails": [1900], "unit": {"depth": 500}}, "hang_depth", "fix"),
    ({"rails": [1900]}, "rail_support", "consider"), ({"rails": [1900], "unit": {"width": 1200}}, "rail_support", "fix"),
    ({"rails": [2200], "unit": {"height": 2400}}, "rail_reach", "consider"),
    ({"shelves": 8}, "shelf_gap", "consider"), ({"shelves": 2, "unit": {"width": 1200}}, "shelf_span", "consider"),
    ({"shelves": 2, "unit": {"shutters": 1}}, "shutter_width", "consider"),
])
def test_the_check_finds_each_kind_of_mistake(section, rule, level):
    found = _reviewed(**section)
    assert rule in found and found[rule].level == level
    assert found[rule].text.format(**found[rule].values)   # every blank in the sentence is filled


def test_a_rail_that_cannot_be_fitted_is_refused():
    for bad, words in (({"rails": [5]}, "outside"), ({"rails": [1000], "shelves": 1, "heights": [990]}, "runs into a shelf"), ({"rails": [500, 900, 1300]}, "at most 2")):
        with pytest.raises(ValueError, match=words):
            _reviewed(**bad)


# ---- rules -------------------------------------------------------------------

def test_every_rule_has_a_reason_and_a_source():
    for rule in RULES.values():
        assert rule.why and rule.source and rule.url.startswith("https://") and rule.value > 0
    assert rule_sheet.PATH.read_text(encoding="utf-8") == rule_sheet.render(), "run: python -m cutlist_engine.skills.rule_sheet"


def test_everything_the_skill_says_is_translated():
    app = Path(__file__).parent.parent / "frontend" / "src"
    hindi = (app / "i18n.ts").read_text(encoding="utf-8")
    code = Path(wardrobe.__file__).read_text(encoding="utf-8")
    said = re.findall(r'say\("\w+", "\w+", "([^"]+)"', code)
    assert len(said) == 9
    for text in [*said, *(r.says for r in RULES.values()), *(r.why for r in RULES.values())]:
        assert f"'{text}':" in hindi, text


# ---- the AI only takes notes ------------------------------------------------------

def test_what_a_model_read_is_checked_and_gaps_are_asked_about():
    brief, ask = brief_from_words({
        "width": 2134, "height": 99999, "long": 6, "short": "thirty", "sarees": -4, "folded": "heaps", "drawers": 3.5,
        "mentioned": ["long", "short", "sarees", "shoes"], "design": {"sections": []},
    })
    assert brief == {"width": 2134, "long": 6}
    assert ask == ["height", "short", "sarees"]
    assert brief_from_words({}) == ({}, ["width", "height"])
    assert brief_from_words({"width": 1800, "height": 2100}) == ({"width": 1800, "height": 2100}, ["long", "short", "sarees"])
    assert brief_from_words({"width": True, "height": 2100, "mentioned": "sarees", "folded": "some"})[1] == ["width"]


def test_a_clients_words_become_a_brief(designer, provider):  # noqa: F811
    c, head = designer
    fake = provider(json.dumps({"width": 2134, "height": 2438, "long": 6, "mentioned": ["long", "sarees"]}))
    words = "7 ft by 8 ft, 6 gowns, lots of sarees"
    answer = c.post("/api/tools/skills/wardrobe/brief", json={"words": words}, headers=head)
    assert answer.json() == {"brief": {"width": 2134, "height": 2438, "long": 6}, "ask": ["sarees"]}
    assert fake.requests[0]["messages"][1]["content"] == words and "Never guess" in fake.requests[0]["messages"][0]["content"]


def test_planning_works_with_no_ai(designer, monkeypatch):  # noqa: F811
    c, head = designer
    monkeypatch.setattr(ai, "llm_available", lambda: False)
    assert c.post("/api/tools/skills/wardrobe/brief", json={"words": "a wardrobe"}, headers=head).status_code == 503
    assert c.post("/api/tools/skills/wardrobe/brief", json={"words": " "}, headers=head).status_code == 400
    assert c.post("/api/tools/skills/wardrobe/plan", json=FAMILY).status_code == 401
    assert c.post("/api/tools/skills/wardrobe/plan", json={**FAMILY, "depth": 400}, headers=head).status_code == 422
    assert len(c.get("/api/tools/skills/wardrobe", headers=head).json()["rules"]) == len(RULES)

    found = c.post("/api/tools/skills/wardrobe/plan", json=FAMILY, headers=head).json()
    shown = c.post("/api/tools/design", json={"design": found["design"]}, headers=head).json()
    rails = [r["length"] for r in shown["rails"]]
    assert shown["advice"] == [] and len(rails) >= 2
    assert sum(h["quantity"] for h in shown["hardware"] if h["item"].startswith("Hanging rail")) == len(rails)
    kitchen = {"kind": "base_cabinet", "width": 600, "height": 720, "depth": 560, "thickness": 18}
    assert c.post("/api/tools/design", json={"design": kitchen}, headers=head).json()["advice"] is None

    # The rails reach the order list, and are counted again for every copy in a whole home.
    made = c.post("/api/projects/design", json={"design": found["design"]}, headers=head).json()["project"]["id"]
    done = _finished(c, head, made)
    assert sorted(done["result"]["rails"]) == sorted(rails)
    assert not any("rail" in b["label"].lower() for b in done["result"]["boards"])

    def bought(project):
        rows = c.get(f"/api/projects/{project}/order", headers=head).json()
        return sum(h["quantity"] for h in rows["hardware"] if h["item"] == "Hanging rail")
    assert bought(made) == len(rails)
    home = c.post("/api/projects/home", json={"name": "Flat", "units": [{"project_id": made, "quantity": 2}]}, headers=head).json()["project"]["id"]
    _finished(c, head, home)
    assert bought(home) == 2 * len(rails)
