"""The design screen: sizes worked out on the server, a plan that matches them, and changing it later."""
from __future__ import annotations

import pytest

from cutlist_engine.furniture import hardware_for, build_parts, model_from_spec, spec_from_design
from test_saas import _auth, _signup, client, process_claimed_job  # noqa: F401 - pytest fixture

WARDROBE = {"kind": "wardrobe", "width": 1800, "height": 2100, "depth": 600, "thickness": 18,
            "shutters": 3, "drawers": 2, "shelves": 5, "partitions": None, "plinth": 75}


def _with(**change):
    return {**WARDROBE, **change}


def _sizes(items):
    return sorted((p["length"], p["width"], p["thickness"]) for p in items)


def _finished(c, head, project_id):
    body = c.get(f"/api/projects/{project_id}", headers=head).json()
    process_claimed_job(body["job"]["id"])
    return c.get(f"/api/projects/{project_id}", headers=head).json()


@pytest.fixture()
def designer(client):  # noqa: F811
    return client, _auth(_signup(client, "design-screen@example.com")["token"])


def test_every_start_size_on_the_screen_can_be_built():
    """The same numbers as frontend/src/design.ts."""
    import json
    import re
    from pathlib import Path

    source = (Path(__file__).parent.parent / "frontend/src/design.ts").read_text(encoding="utf-8")
    starts = re.findall(r"kind: '(\w+)', label: '[^']+', start: (\{[^}]+\})", source)
    assert len(starts) == 6
    for kind, fields in starts:
        design = json.loads(re.sub(r"(\w+):", r'"\1":', fields))
        parts = model_from_spec(spec_from_design({"kind": kind, "thickness": 18, **design}))["parts"]
        assert len(parts) >= 6, kind
        assert not model_from_spec(spec_from_design({"kind": kind, "thickness": 18, **design}))["too_big"], kind


@pytest.mark.parametrize("change", [
    {}, {"partitions": 0}, {"partitions": 3, "shutters": 0}, {"kind": "loft", "height": 600, "drawers": 0, "shelves": 0},
    {"kind": "base_cabinet", "width": 800, "height": 720, "shutters": 0, "drawers": 3, "shelves": 0, "plinth": 0},
])
def test_no_two_boards_share_the_same_space(change):
    parts = model_from_spec(spec_from_design(_with(**change)))["parts"]
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            overlap = [min(a["box"][k + 3], b["box"][k + 3]) - max(a["box"][k], b["box"][k]) for k in range(3)]
            assert min(overlap) <= 0.01, (a["name"], b["name"])


@pytest.mark.parametrize("bad, words", [
    ({"kind": "spaceship"}, "what you are designing"),
    ({"width": None}, "width"), ({"width": "1800"}, "width"), ({"width": True}, "width"),
    ({"width": float("nan")}, "width"), ({"height": float("inf")}, "height"), ({"depth": -5}, "depth"),
    ({"width": 50}, "width"), ({"shelves": 2.5}, "shelves"), ({"shutters": -1}, "shutters"),
    ({"drawers": float("nan")}, "drawers"), ({"shelves": 41}, "shelves"), ({"plinth": 20}, "skirting"),
    ({"kind": "base_cabinet", "shutters": 0, "drawers": 3}, "one section"),
])
def test_a_design_that_cannot_be_built_says_why(bad, words):
    with pytest.raises(ValueError, match=words):
        spec_from_design(_with(**bad))


def test_a_big_back_is_joined_behind_the_uprights():
    parts, notes = build_parts(spec_from_design(WARDROBE))
    backs = [p for p in parts if p.name.startswith("Back")]
    upright = next(p for p in parts if p.name == "Partition").box
    assert len(backs) == 2 and backs[0].box[3] == backs[1].box[0] == (upright[0] + upright[3]) / 2
    assert backs[0].box[0] == 18 and backs[1].box[3] == 1800 - 18   # no gap at the sides
    assert any("2 pieces" in n for n in notes)
    # A back that fits stays whole, standing up or lying down.
    for size in ({"width": 1200}, {"width": 2400, "height": 600, "drawers": 0, "shelves": 0}):
        assert [p.name for p in build_parts(spec_from_design(_with(**size)))[0] if p.name.startswith("Back")] == ["Back"]
    # No more pieces than needed: four narrow sections, two to a piece.
    four = build_parts(spec_from_design(_with(partitions=3, drawers=0)))[0]
    assert sum(p.name.startswith("Back") for p in four) == 2


def test_a_board_that_fits_no_sheet_is_named_and_refused(designer):
    c, head = designer
    wide = _with(width=3000)
    shown = c.post("/api/tools/design", json={"design": wide}, headers=head).json()
    assert shown["too_big"] == ["Bottom", "Top", "Skirting"]
    refused = c.post("/api/projects/design", json={"design": wide}, headers=head)
    assert refused.status_code == 422 and "Bottom is too big for a 2440 x 1220 mm sheet" in refused.json()["detail"]
    assert c.get("/api/projects", headers=head).json() == []
    small = c.post("/api/tools/design", json={"design": WARDROBE, "sheet_width": 1830, "sheet_height": 1220}, headers=head).json()
    assert "Left side" in small["too_big"]


def test_trying_sizes_saves_nothing(designer):
    c, head = designer
    answer = c.post("/api/tools/design", json={"design": WARDROBE}, headers=head)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["title"] == "Wardrobe 2100 x 1800 x 600" and len(body["parts"]) == 26
    assert all(len(p["box"]) == 6 for p in body["parts"])
    assert body["hardware"] == hardware_for(build_parts(spec_from_design(WARDROBE))[0])
    assert c.get("/api/projects", headers=head).json() == []
    bad = c.post("/api/tools/design", json={"design": _with(width=50)}, headers=head)
    assert bad.status_code == 422 and "width" in bad.json()["detail"]
    assert c.post("/api/tools/design", json={"design": WARDROBE}).status_code == 401


def test_the_plan_cuts_exactly_what_was_designed(designer):
    c, head = designer
    low = _with(plinth=40)   # a narrow skirting is a board too
    shown = c.post("/api/tools/design", json={"design": low}, headers=head).json()["parts"]
    made = c.post("/api/projects/design", json={"design": low, "sheet_cost": 3000}, headers=head)
    assert made.status_code == 201, made.text
    done = _finished(c, head, made.json()["project"]["id"])
    assert done["job"]["status"] == "done" and not done["job"]["gated"], done["job"]
    assert _sizes(done["result"]["boards"]) == _sizes(shown)
    assert done["design"]["plinth"] == 40 and done["design"]["partitions"] is None


def test_changing_a_design_makes_the_plan_again(designer):
    c, head = designer
    made = c.post("/api/projects/design", json={"design": WARDROBE, "name": "Master bedroom"}, headers=head).json()["project"]
    url = f"/api/projects/{made['id']}/design"
    wider = _with(width=2100, shelves=6)
    early = c.put(url, json={"design": wider}, headers=head)
    assert early.status_code == 409 and "still being made" in early.json()["detail"]
    _finished(c, head, made["id"])

    assert c.put(url, json={"design": _with(thickness=16)}, headers=head).status_code == 422
    assert c.put(url, json={"design": _with(width=1)}, headers=head).status_code == 422
    assert c.get(f"/api/projects/{made['id']}", headers=head).json()["design"]["width"] == 1800   # refused: nothing changed

    assert c.put(url, json={"design": wider}, headers=head).status_code == 200
    done = _finished(c, head, made["id"])
    assert done["name"] == "Master bedroom" and done["design"]["width"] == 2100
    assert _sizes(done["result"]["boards"]) == _sizes(c.post("/api/tools/design", json={"design": wider}, headers=head).json()["parts"])


def test_a_name_made_from_the_size_follows_the_size(designer):
    c, head = designer
    made = c.post("/api/projects/design", json={"design": WARDROBE}, headers=head).json()["project"]
    assert made["name"] == "Wardrobe 2100 x 1800 x 600"
    _finished(c, head, made["id"])
    changed = c.put(f"/api/projects/{made['id']}/design", json={"design": _with(width=1500)}, headers=head).json()
    assert changed["project"]["name"] == "Wardrobe 2100 x 1500 x 600"


def test_only_your_own_designs_can_be_changed(designer):
    c, head = designer
    made = c.post("/api/projects/design", json={"design": WARDROBE}, headers=head).json()["project"]
    other = _auth(_signup(c, "someone-else@example.com")["token"])
    assert c.put(f"/api/projects/{made['id']}/design", json={"design": WARDROBE}, headers=other).status_code == 404
    typed = c.post("/api/projects/describe", data={"description": "bookshelf 1800 high 800 wide 300 deep"}, headers=head).json()["project"]
    answer = c.put(f"/api/projects/{typed['id']}/design", json={"design": WARDROBE}, headers=head)
    assert answer.status_code == 409 and "design screen" in answer.json()["detail"]


@pytest.mark.parametrize("extra", [{"sheet_cost": "free"}, {"kerf": True}, {"sheet_width": None}, {"sheet_width": -1}])
def test_bad_sheet_settings_are_refused(designer, extra):
    c, head = designer
    assert c.post("/api/projects/design", json={"design": WARDROBE, **extra}, headers=head).status_code == 422
