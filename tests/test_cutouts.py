"""Holes, notches and hand-set sections, from the screen to the saw and the machine files."""
from __future__ import annotations

import math
import random
import re
from collections import Counter

import pytest

from cutlist_engine.cutouts import ROUND_STEPS, Cutout, check, face_of, mesh
from cutlist_engine.dxf_export import _board_holes_in_sheet, _board_polygon_in_sheet
from cutlist_engine.furniture import build_parts, model_from_spec, spec_from_design
from cutlist_engine.parsers import load_model
from cutlist_engine.pipeline import ProcessConfig, process_triangles
from test_design import WARDROBE, _finished, _sizes, _with, designer  # noqa: F401 - pytest fixture
from test_saas import client  # noqa: F401 - pytest fixture

KITCHEN = {"kind": "base_cabinet", "width": 900, "height": 720, "depth": 560, "thickness": 18, "plinth": 0,
           "shutters": 2, "drawers": 0, "shelves": 1, "partitions": None}
SINK = {"board": "Top", "shape": "rect", "width": 560, "height": 400, "left": 100, "bottom": 60}
PIPE = {"board": "Back", "shape": "round", "width": 110, "height": 110, "left": 50, "bottom": 80}
NOTCH = {"board": "Left side", "shape": "rect", "width": 60, "height": 100, "left": 500, "bottom": 0}


def _plan(design, tmp_path, **config):
    path = tmp_path / "unit.obj"
    path.write_text(model_from_spec(spec_from_design(design))["obj"])
    return process_triangles(load_model(path), ProcessConfig(**config))


def _extent(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


# ---- the shape --------------------------------------------------------------

def test_any_mix_of_cutouts_makes_a_closed_board_of_the_right_volume():
    rng = random.Random(7)
    boards = [(0, 0, 0, 900, 560, 18), (0, 0, 0, 18, 600, 2100), (0, 594, 0, 1100, 600, 2000)]
    made = 0
    while made < 150:
        box = rng.choice(boards)
        across, up = face_of(box).size
        cuts: list[Cutout] = []
        for _ in range(rng.randint(1, 6)):
            round_ = rng.random() < 0.4
            w = rng.randint(10, int(across * 0.5))
            h = w if round_ else rng.randint(10, int(up * 0.5))
            if h >= up:
                continue
            left, low = rng.randint(0, int(across - w)), rng.randint(0, int(up - h))
            if not round_:
                left, low = rng.choice([0, across - w, left]), rng.choice([0, up - h, low])
            one = Cutout("b", "round" if round_ else "rect", w, h, left, low)
            try:
                check("b", box, [*cuts, one])
            except ValueError:
                continue
            cuts.append(one)
        if not cuts:
            continue
        made += 1
        points, faces = mesh(box, cuts)
        edges = Counter((f[i], f[(i + 1) % len(f)]) for f in faces for i in range(len(f)))
        assert all(n == 1 and edges[(b, a)] == 1 for (a, b), n in edges.items()), cuts
        volume = 0.0
        for f in faces:
            for i in range(1, len(f) - 1):
                (ax, ay, az), (bx, by, bz), (cx, cy, cz) = points[f[0]], points[f[i]], points[f[i + 1]]
                volume += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6
        ring = ROUND_STEPS / 2 * math.sin(2 * math.pi / ROUND_STEPS)
        gone = sum(c.width * c.height if c.shape == "rect" else (c.width / 2) ** 2 * ring for c in cuts)
        assert volume == pytest.approx((across * up - gone) * min(box[i + 3] - box[i] for i in range(3)), rel=1e-6)


@pytest.mark.parametrize("change, words", [
    ({"left": 400}, "past the edge"), ({"width": 864, "left": 0}, "right across"), ({"left": 5}, "thinner than"),
    ({"width": 5}, "too small"), ({"width": 700, "height": 520, "left": 80, "bottom": 20}, "too much"),
    ({"shape": "round", "width": 100, "left": 0}, "round hole"), ({"board": "Shelf 9"}, "no longer has"),
    ({"width": None}, "every size"), ({"left": float("nan")}, "every size"), ({"shape": "star"}, "not valid"),
])
def test_a_cutout_that_will_not_work_says_why(change, words):
    with pytest.raises(ValueError, match=words):
        build_parts(spec_from_design({**KITCHEN, "cutouts": [{**SINK, **change}]}))


def test_cutouts_too_close_together_are_refused():
    near = {**SINK, "shape": "round", "width": 35, "left": 665, "bottom": 100}
    with pytest.raises(ValueError, match="too close"):
        build_parts(spec_from_design({**KITCHEN, "cutouts": [SINK, near]}))


# ---- the plan and the machine ------------------------------------------------

@pytest.mark.parametrize("design, tape", [
    (WARDROBE, {}), (KITCHEN, {}), ({**KITCHEN, "cutouts": [SINK, PIPE, NOTCH]}, {}),
    ({**KITCHEN, "cutouts": [SINK, PIPE, NOTCH]}, {"Top": {"edge_band": [0, 2, 0, 0]}, "Bottom": {"edge_band": [2, 2, 2, 2]}}),
])
def test_machine_files_draw_every_board_where_the_plan_put_it(design, tape, tmp_path):
    """Boards lying flat in the model used to be drawn turned, and taped ones at their finished size."""
    result = _plan(design, tmp_path, overrides=tape)
    boards = {b.id: b for b in result.boards}
    seen = 0
    for sheet in result.sheets:
        for part in sheet.parts:
            drawn = _extent(_board_polygon_in_sheet(boards[part.board_id], part))
            assert drawn == pytest.approx((part.x, part.y, part.x + part.length, part.y + part.width), abs=0.05), boards[part.board_id].label
            for hole in _board_holes_in_sheet(boards[part.board_id], part):
                x0, y0, x1, y1 = _extent(hole)
                assert x0 > drawn[0] and y0 > drawn[1] and x1 < drawn[2] and y1 < drawn[3]
            seen += 1
    assert seen == len(result.boards)


def test_holes_keep_their_size_and_place(tmp_path):
    result = _plan({**KITCHEN, "cutouts": [SINK, PIPE]}, tmp_path)
    boards = {b.label: b for b in result.boards}
    parts = {p.board_id: p for s in result.sheets for p in s.parts}
    for cut, (across, up) in ((SINK, (864, 560)), (PIPE, (864, 684))):
        board = boards[cut["board"]]
        part = parts[board.id]
        (hole,) = _board_holes_in_sheet(board, part)
        x0, y0, x1, y1 = _extent(hole)
        assert sorted((x1 - x0, y1 - y0)) == pytest.approx(sorted((cut["width"], cut["height"])), abs=0.3)
        # The four strips of board left around the hole, whichever way round it lies.
        strips = sorted((x0 - part.x, y0 - part.y, part.x + part.length - x1, part.y + part.width - y1))
        wanted = (cut["left"], across - cut["left"] - cut["width"], cut["bottom"], up - cut["bottom"] - cut["height"])
        assert strips == pytest.approx(sorted(wanted), abs=0.3)


def test_a_notched_side_is_not_counted_with_the_plain_one(tmp_path):
    rows = {i.labels: i.quantity for i in _plan({**KITCHEN, "cutouts": [NOTCH]}, tmp_path).cutlist}
    assert rows[("Left side",)] == 1 and rows[("Right side",)] == 1
    both = [NOTCH, {**NOTCH, "board": "Right side"}]
    assert {i.labels: i.quantity for i in _plan({**KITCHEN, "cutouts": both}, tmp_path).cutlist}[("Left side", "Right side")] == 2


# ---- sections ----------------------------------------------------------------

def _sections(*items, **change):
    return _with(sections=[{"width": None, "drawers": 0, "shelves": 0, "heights": None, **s} for s in items], **change)


def test_sections_are_built_as_arranged():
    design = _sections({"width": 600, "drawers": 3}, {"shelves": 2, "heights": [400, 1500]}, {"width": 450, "shelves": 4})
    model = model_from_spec(spec_from_design(design))
    inside = 1800 - 2 * 18 - 2 * 18
    assert [s["width"] for s in model["sections"]] == [600, inside - 1050, 450]
    parts = {p["name"]: p for p in model["parts"]}
    bottom = parts["Bottom"]["box"][5]
    assert [parts[f"Shelf {n}"]["box"][2] - bottom for n in (1, 2)] == [400, 1500]
    assert parts["Drawer 3 bottom"]["box"][3] < 18 + 600 and "Drawer 4 bottom" not in parts
    assert sum(name.startswith("Shelf") for name in parts) == 6
    for a in model["parts"]:
        for b in model["parts"]:
            if a["name"] < b["name"]:
                assert min(min(a["box"][k + 3], b["box"][k + 3]) - max(a["box"][k], b["box"][k]) for k in range(3)) <= 0.01, (a["name"], b["name"])


def test_arranging_what_was_there_changes_nothing():
    """The screen starts from the sections the server worked out."""
    plain = model_from_spec(spec_from_design(WARDROBE))
    same = model_from_spec(spec_from_design(_with(sections=[{**s, "width": None} for s in plain["sections"]])))
    assert _sizes(same["parts"]) == _sizes(plain["parts"])
    for a, b in zip(plain["parts"], same["parts"]):
        assert a["box"] == pytest.approx(b["box"], abs=0.06)


def test_kitchen_drawer_fronts_cover_their_own_section():
    kitchen = {**KITCHEN, "width": 1200, "shutters": 0, "sections": [{"width": 500, "drawers": 3}, {"width": None, "drawers": 2}]}
    parts = {p["name"]: p["box"] for p in model_from_spec(spec_from_design(kitchen))["parts"]}
    left, right = parts["Drawer 1 front"], parts["Drawer 4 front"]
    assert left[0] == 3 and right[3] == 1200 - 3
    assert right[0] - left[3] == 3   # the usual gap, over the middle of the upright
    assert (right[0] + left[3]) / 2 == 18 + 500 + 9


@pytest.mark.parametrize("sections, words", [
    ([{"width": 600}, {"width": 600}], "add up to 1200 mm, but there is 1746"), ([{"width": 1700}, {}], "Section 2 is too narrow"),
    ([{"shelves": 2, "heights": [400]}], "height for every shelf"), ([{"shelves": 1, "heights": [20]}], "Shelf 1 is too close to the bottom"),
    ([{"shelves": 2, "heights": [400, 430]}], "Shelf 2 is too close to the shelf under"), ([{"shelves": 1, "heights": [1960]}], "too high"),
    ([{"drawers": 2, "shelves": 1, "heights": [300]}], "too close to the drawers"), ([{"drawers": 12}], "Section 1: Too many drawers"),
    ([{"shelves": 1.5}], "whole number"), ([{"width": "wide"}], "width of section 1"), ([{}] * 12, "at most 11"),
])
def test_sections_that_cannot_be_built_say_why(sections, words):
    with pytest.raises(ValueError, match=words):
        build_parts(spec_from_design(_with(sections=sections)))


# ---- saved, shared and planned together -----------------------------------------

def test_the_carpenter_is_told_where_to_cut(designer):  # noqa: F811
    c, head = designer
    design = {**KITCHEN, "cutouts": [SINK, PIPE, NOTCH]}
    made = c.post("/api/projects/design", json={"design": design}, headers=head)
    assert made.status_code == 201, made.text
    project = made.json()["project"]["id"]
    done = _finished(c, head, project)
    assert done["job"]["status"] == "done" and not done["job"]["gated"], done["job"]
    cut = {b["label"]: b["cutouts"] for b in done["result"]["boards"] if b.get("cutouts")}
    assert set(cut) == {"Top", "Back", "Left side"}
    assert cut["Top"][0]["from"] == [["left", 100], ["front", 60]] and cut["Left side"][0]["from"] == [["front", 500], ["bottom", 0]]
    assert [x["board"] for x in done["design"]["cutouts"]] == ["Top", "Back", "Left side"]

    url = c.post(f"/api/projects/{project}/workshop", headers=head).json()["url"]
    page = re.sub(r"<[^>]+>", " ", c.get(url).text)
    assert "Cut out 560 × 400 mm : 100 mm from the left, 60 mm from the front" in page
    assert "Round hole, 110 mm across : 50 mm from the left, 80 mm from the bottom" in page
    hindi = c.get(url + "?lang=hi").text
    assert "बाएँ से 100 मिमी" in hindi and "from the left" not in hindi

    # Two of the same unit in a whole home keep their cutouts.
    home = c.post("/api/projects/home", json={"name": "Flat", "units": [{"project_id": project, "quantity": 2}]}, headers=head)
    assert home.status_code == 201, home.text
    planned = _finished(c, head, home.json()["project"]["id"])
    assert sum(bool(b.get("cutouts")) for b in planned["result"]["boards"]) == 6


def test_a_saved_arrangement_opens_as_it_was(designer):  # noqa: F811
    c, head = designer
    design = _sections({"width": 600, "drawers": 2}, {"shelves": 2, "heights": [400, 1500]})
    made = c.post("/api/projects/design", json={"design": design}, headers=head).json()["project"]["id"]
    saved = _finished(c, head, made)["design"]
    assert [{k: v for k, v in s.items() if k != "rails"} for s in saved["sections"]] == [
        {"width": 600, "drawers": 2, "shelves": 0, "heights": None}, {"width": None, "drawers": 0, "shelves": 2, "heights": [400, 1500]}]
    again = c.post("/api/tools/design", json={"design": saved}, headers=head)
    assert again.status_code == 200 and again.json()["spec"] == saved
    # What the screen fills in when sections are arranged by hand.
    assert [{k: v for k, v in s.items() if k != "rails"} for s in again.json()["sections"]] == [
        {"width": 600, "drawers": 2, "shelves": 0, "heights": []}, {"width": 1146, "drawers": 0, "shelves": 2, "heights": [400, 1500]}]
