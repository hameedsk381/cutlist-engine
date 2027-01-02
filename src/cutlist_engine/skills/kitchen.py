"""The kitchen skill: plan one from the room and how it is used, and check any kitchen.

Distances along a wall run from its left end as you face it (see `cutlist_engine.kitchen`).

The planner tries many places for the sink, the hob and the tall things, measures each
arrangement the way `review` does, and keeps the one that breaks the rules least. So a
small kitchen still gets a plan, and the review says what had to give.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import asdict, dataclass
from typing import Any, Iterable

from .. import kitchen as room
from ..kitchen import COUNTER_DEPTH, SLAB, Kitchen
from . import Finding, Rule
from .wardrobe import RULES as WARDROBE_RULES

_HOUZZ = "https://www.houzz.in/ideabooks/108723545/thumbs/10-key-kitchen-dimensions-you-need-to-know"
_ASIAN = "https://www.beautifulhomes.asianpaints.com/blogs/standard-modular-kitchen-design-dimensions-and-measurements"
_CAFE = "https://www.designcafe.com/blog/modular-kitchen-interiors/standard-kitchen-dimensions/"
_KAFF = "https://kaff.in/articles/chimney-size-guide-how-to-measure-your-kitchen-for-the-perfect-airflow"
_US = "https://inspectapedia.com/BestPractices/Kitchen_Design_Principles.php"
_FILLER = "https://academy.decorcabinets.com/?p=8318"

RULES: dict[str, Rule] = {r.id: r for r in (
    Rule("counter", 860, "mm", "Counter height when the elbow is not measured",
         "Too low and the back aches; too high and the shoulders do.", "Houzz India: around 34 in", _HOUZZ),
    Rule("elbow", 100, "mm", "Counter below the bent elbow of the cook",
         "Chopping and stirring need the hands a little below the elbow.",
         "Houzz India and Interior Company: 4 in. Asian Paints says 2 in", _HOUZZ),
    Rule("wall_gap", 600, "mm", "Space between the counter and the wall units",
         "Less than this and the wall units block the view and the mixer.",
         "Houzz India: 24 to 27 in, Design Cafe: 21 to 24 in. Asian Paints says 18 to 21 in", _HOUZZ),
    Rule("base_depth", 560, "mm", "Depth of base and tall units",
         "It leaves a little overhang under a 600 mm counter.", "Design Cafe: about 22 to 24 in", _CAFE),
    Rule("wall_depth", 320, "mm", "Depth of wall units",
         "Deep enough for plates, and clear of your head.", "Design Cafe and Asian Paints: 12 to 15 in", _CAFE),
    Rule("skirting", 100, "mm", "Skirting under the base units",
         "Feet need room under the front of the cabinet.", "Asian Paints: 4 to 6 in", _ASIAN),
    Rule("prep", 915, "mm", "Unbroken counter beside the sink, for washing and chopping",
         "Most of the work in a kitchen happens here.", "US kitchen planning guidelines, as given by InspectAPedia: 36 in", _US),
    Rule("sink_main", 610, "mm", "Counter on one side of the sink",
         "Dirty or washed vessels need somewhere to stand.", "US kitchen planning guidelines, as given by InspectAPedia: 24 in", _US),
    Rule("sink_other", 455, "mm", "Counter on the other side of the sink",
         "Dirty and clean vessels should not share one side.", "US kitchen planning guidelines, as given by InspectAPedia: 18 in", _US),
    Rule("hob_main", 380, "mm", "Counter on one side of the hob",
         "A hot pan must have somewhere to go at once.", "US kitchen planning guidelines, as given by InspectAPedia: 15 in", _US, confirmed=False),
    Rule("hob_other", 230, "mm", "Counter on the other side of the hob",
         "Handles should not stick out past the counter, or touch a wall or tall unit.", "US kitchen planning guidelines, as given by InspectAPedia: 9 in", _US, confirmed=False),
    Rule("fridge_side", 380, "mm", "Counter beside the fridge",
         "You need to put things down when you take them out.", "US kitchen planning guidelines, as given by InspectAPedia: 15 in", _US),
    Rule("leg_min", 1220, "mm", "Shortest distance between sink, hob and fridge",
         "Closer than this and two jobs get in the way of each other.", "US kitchen planning guidelines, as given by InspectAPedia: 4 ft", _US),
    Rule("leg_max", 2740, "mm", "Longest distance between sink, hob and fridge",
         "Further than this and cooking means a lot of walking.", "US kitchen planning guidelines, as given by InspectAPedia: 9 ft", _US),
    Rule("triangle", 7925, "mm", "Sink to hob to fridge and back",
         "A longer round makes the kitchen tiring.", "US kitchen planning guidelines, as given by InspectAPedia: 26 ft", _US),
    Rule("aisle_one", 1070, "mm", "Space between two facing counters, for one cook",
         "Shutters and drawers need to open while someone stands there.", "US kitchen planning guidelines and Asian Paints: 42 in", _ASIAN),
    Rule("aisle_two", 1220, "mm", "Space between two facing counters, for two cooks",
         "Two people need to pass each other.", "US kitchen planning guidelines, Houzz India and Asian Paints: 48 in", _HOUZZ),
    Rule("corner", 75, "mm", "Filler strip on each side of an inside corner",
         "Without it, handles and drawers hit the units round the corner.", "Zonavita designer guide: 3 in", _FILLER),
    Rule("chimney_low", 650, "mm", "Lowest chimney above a gas burner",
         "Lower than this is a fire risk.", "Kaff: 650 to 750 mm, Houzz India: 26 to 30 in", _KAFF),
    Rule("chimney_high", 750, "mm", "Highest chimney above a gas burner",
         "Higher than this and the smoke escapes round it.", "Kaff: 650 to 750 mm, Houzz India: 26 to 30 in", _KAFF),
)}

# Our own choices, not from a source.
MIN_UNIT, MAX_UNIT = 300.0, 900.0     # widths the planner makes
CORNER_OPEN = (450.0, 375.0, 300.0)   # shutter side of a corner unit, widest first
CORNER_SPACE = 5.0                    # so units round a corner never touch
WALL_HEIGHT = 720.0
TALL_WIDTH = 600.0
DISHWASHER = 600.0
FRIDGE_AIR = 50.0                     # Asian Paints: 1 in on each side
SINK_ROOM = 100.0                     # sink unit wider than the sink by this much
STRETCH = {"sink": 1000.0, "hob": 936.0}    # widest these go, to take up a leftover too narrow for a unit
MIN_AISLE = 700.0                     # less than this between two counters and nobody can work there
MOVE = 150.0                          # how far the sink or hob may move from the pipe to make the units fit
COOKTOP_LOW, COOKTOP_HIGH = 810.0, 915.0   # Design Cafe: 32 to 36 in


def _rule(rule_id: str) -> float:
    return RULES[rule_id].value


@dataclass(frozen=True)
class Brief:
    walls: dict[str, float]          # length to use along each wall, stopping at doors
    room_width: float
    thickness: float = 18.0
    ceiling: float = 2700.0
    elbow: float | None = None       # the cook's, from the floor
    sink: float = 600.0
    hob: float = 600.0
    chimney: float = 600.0
    fridge: float = 700.0            # 0 when it stands elsewhere
    dishwasher: bool = False
    tall: int = 0
    drawer_units: int = 1
    wall_units: bool = True
    cooks: int = 1
    sink_at: dict[str, Any] | None = None     # {"wall", "at"}: where the water is
    hob_at: dict[str, Any] | None = None      # where the gas is
    window: dict[str, Any] | None = None      # {"wall", "at", "width"}


def read_brief(raw: Any) -> Brief:
    """Check a brief from the screen. Raises ValueError in plain language."""
    if not isinstance(raw, dict):
        raise ValueError("The brief is not valid.")
    walls, width = room.read_walls(raw)
    number = room._number

    def count(key: str, what: str, high: int, default: int, low: int = 0) -> int:
        value = number(raw, key, what, low, high, default)
        if value != int(value):
            raise ValueError(f"The {what} must be a whole number.")
        return int(value)

    def point(key: str, what: str) -> dict[str, Any] | None:
        value = raw.get(key)
        if value is None:
            return None
        if not isinstance(value, dict) or value.get("wall") not in walls:
            raise ValueError(f"Say which wall the {what} is on.")
        return {"wall": value["wall"], "at": number(value, "at", f"distance to the {what}", 0, walls[value["wall"]])}

    fridge = number(raw, "fridge", "width of the fridge", 0, 1200, 700)
    if 0 < fridge < 400:
        raise ValueError("The width of the fridge must be at least 400 mm, or 0 for none.")
    window = room.read_window(raw.get("window"), walls)
    return Brief(
        walls, width, number(raw, "thickness", "board thickness", 12, 25, 18.0), number(raw, "ceiling", "ceiling height", 2000, 4500, 2700.0),
        None if raw.get("elbow") is None else number(raw, "elbow", "height of the cook's elbow", 800, 1300),
        number(raw, "sink", "sink width", 350, 800, 600.0), number(raw, "hob", "hob width", 300, 900, 600.0), number(raw, "chimney", "chimney width", 300, 1000, 600.0),
        fridge, raw.get("dishwasher") is True, count("tall", "number of tall units", 2, 0), count("drawer_units", "number of drawer units", 6, 1),
        raw.get("wall_units") is not False, count("cooks", "number of people cooking", 2, 1, 1), point("sink_at", "water point"), point("hob_at", "gas point"),
        {"wall": window.wall, "at": window.at, "width": window.width} if window else None,
    )


def brief_from_words(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Keep the well-formed parts of what a model read, and say what still has to be asked."""
    brief: dict[str, Any] = {}

    def good(value: Any, low: float, high: float) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high

    given = raw.get("walls") if isinstance(raw.get("walls"), dict) else {}
    walls = {w: round(float(given[w])) for w in room.WALLS if good(given.get(w), room.MIN_WALL, room.MAX_WALL)}
    if walls:
        brief["walls"] = walls
    for key, low, high in (("room_width", 1500, room.MAX_WALL), ("ceiling", 2000, 4500), ("elbow", 800, 1300), ("sink", 350, 800),
                           ("hob", 300, 900), ("chimney", 300, 1000), ("fridge", 400, 1200)):
        if good(raw.get(key), low, high):
            brief[key] = round(float(raw[key]))
    for key, high in (("tall", 2), ("drawer_units", 6), ("cooks", 2)):
        value = raw.get(key)
        if good(value, 1 if key == "cooks" else 0, high) and value == int(value):
            brief[key] = int(value)
    for key in ("dishwasher", "wall_units"):
        if isinstance(raw.get(key), bool):
            brief[key] = raw[key]
    if raw.get("no_fridge") is True and "fridge" not in brief:
        brief["fridge"] = 0
    ask = []
    if set(walls) not in room.LAYOUTS:
        ask.append("walls")
    elif "back" not in walls and "room_width" not in brief:
        ask.append("room_width")
    # These decide most of the plan, and a client's message rarely has them.
    return brief, [*ask, *(key for key in ("water", "gas", "window") if raw.get(f"{key}_known") is not True)]


# ---------------------------------------------------------------------------
# Measuring an arrangement
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Item:
    what: str            # sink, hob, fridge or tall
    wall: str
    start: float
    end: float

    @property
    def middle(self) -> float:
        return (self.start + self.end) / 2


class Room:
    """The fixed part of every arrangement: how the counters of each wall join up."""

    def __init__(self, walls: dict[str, float], width: float):
        self.walls, self.width = walls, width
        self.back = max(walls.get("left", 0.0), walls.get("right", 0.0), COUNTER_DEPTH)
        pairs = room.corners(walls)
        self.low = {w: COUNTER_DEPTH if any(w == after for _, after in pairs) else 0.0 for w in walls}
        self.high = {w: length - (COUNTER_DEPTH if any(w == before for before, _ in pairs) else 0.0) for w, length in walls.items()}
        # Each counter front as one line: round a corner the line goes on, across a room it does not.
        self.offset: dict[str, float] = {}
        self.ends: dict[str, tuple[float, float]] = {}
        groups = [[w] for w in walls] if not pairs else [[w for w in room.WALLS if w in walls]]
        line = 0.0
        for group in groups:
            first = line
            for w in group:
                self.offset[w] = line - self.low[w]
                line += max(0.0, self.high[w] - self.low[w])
            self.ends.update(dict.fromkeys(group, (first, line)))
            line += 1e6      # so nothing on one line is ever beside something on another

    def along(self, wall: str, at: float) -> float:
        return self.offset[wall] + min(max(at, self.low[wall]), self.high[wall])

    def front(self, item: Item) -> tuple[float, float]:
        """Where you stand to use it: the middle of its front edge, in the room."""
        if item.wall == "left":
            return COUNTER_DEPTH, self.back - self.walls["left"] + item.middle
        if item.wall == "right":
            return self.width - COUNTER_DEPTH, self.back - item.middle
        return item.middle, self.back - COUNTER_DEPTH

    def beside(self, item: Item, items: Iterable[Item]) -> tuple[float, float]:
        """Clear counter to the left and right, up to the next thing that is not counter."""
        a, b = self.along(item.wall, item.start), self.along(item.wall, item.end)
        low, high = self.ends[item.wall]
        for other in items:
            if other is not item:
                c, d = self.along(other.wall, other.start), self.along(other.wall, other.end)
                if d <= a + 1:
                    low = max(low, d)
                elif c >= b - 1:
                    high = min(high, c)
        return max(0.0, a - low), max(0.0, high - b)

    def aisle(self) -> float | None:
        if "left" in self.walls and "right" in self.walls:
            return self.width - 2 * COUNTER_DEPTH
        return None


def _measure(space: Room, items: list[Item]) -> dict[str, float]:
    """Every distance the rules talk about that this arrangement has."""
    found: dict[str, float] = {}
    by = {i.what: i for i in items}
    sink, hob, fridge = by.get("sink"), by.get("hob"), by.get("fridge")
    if sink:
        left, right = space.beside(sink, items)
        found |= {"sink_main": max(left, right), "sink_other": min(left, right), "prep": max(left, right)}
    if hob:
        left, right = space.beside(hob, items)
        found |= {"hob_main": max(left, right), "hob_other": min(left, right)}
    if fridge:
        found["fridge_side"] = max(space.beside(fridge, items))
    if len(space.walls) > 1 or not fridge:      # along one wall there is no triangle, only a line
        points = [(name, space.front(i)) for name, i in (("sink", sink), ("hob", hob), ("fridge", fridge)) if i]
        legs = {f"{a}_{b}": math.dist(p, q) for (a, p), (b, q) in itertools.combinations(points, 2)}
        found |= legs
        if len(legs) == 3:
            found["triangle"] = sum(legs.values())
    elif sink and hob:
        found["sink_hob"] = math.dist(space.front(sink), space.front(hob))
    return found


_LEGS = ("sink_hob", "sink_fridge", "hob_fridge")
_LEG_NAMES = {"sink_hob": "the sink to the hob", "sink_fridge": "the sink to the fridge", "hob_fridge": "the hob to the fridge"}
# How much it matters to the planner when a rule is broken. Our own judgement.
_WEIGHTS = {"hob_main": 14.0, "hob_other": 12.0, "sink_main": 9.0, "sink_other": 7.0, "prep": 6.0, "fridge_side": 5.0}


def _score(got: dict[str, float]) -> float:
    total = sum(weight * max(0.0, 1 - got[key] / _rule(key)) for key, weight in _WEIGHTS.items() if key in got)
    for leg in _LEGS:
        if leg in got:
            total += 4 * max(0.0, 1 - got[leg] / _rule("leg_min")) + 4 * max(0.0, got[leg] / _rule("leg_max") - 1)
    return total + 4 * max(0.0, got.get("triangle", 0.0) / _rule("triangle") - 1)


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Corner:
    """How one corner is filled. `owner` is the wall whose unit reaches into it, or None for a dead corner."""
    before: str
    after: str
    owner: str | None
    open: float = 0.0


@dataclass(frozen=True)
class _Spot:
    """A place tried for the sink or hob. `start` and `end` take in the dishwasher."""
    item: Item
    start: float
    end: float
    score: float
    washer: tuple[float, float] | None = None


@dataclass(frozen=True)
class _Found:
    score: float
    corners: tuple[_Corner, ...]
    free: dict[str, tuple[float, float]]       # what is left of each wall for units
    sink: _Spot
    hob: _Spot
    talls: tuple[tuple[str, str, float, float], ...]


def _reach(depth: float, t: float) -> tuple[float, float]:
    """(front hidden in the unit that owns a corner, where the other wall's first unit starts)."""
    front = depth + t + 2
    return front + _rule("corner"), front + CORNER_SPACE - 2 + _rule("corner")


def _fits(length: float) -> bool:
    return abs(length) < 0.5 or length >= MIN_UNIT - 0.01


def _spots(what: str, width: float, washer: bool, free: dict[str, tuple[float, float]], tight: tuple[set[str], set[str]],
           given: dict[str, Any] | None, window: dict[str, Any] | None) -> list[_Spot]:
    found: list[_Spot] = []
    for wall, (low, high) in free.items():
        if given and given["wall"] != wall:
            continue
        here: list[_Spot] = []
        for side in (("left", "right") if washer else ("",)):
            whole = width + (DISHWASHER if washer else 0.0)
            before = DISHWASHER if side == "left" else 0.0
            if given:
                middles = [given["at"] + move for move in range(-int(MOVE), int(MOVE) + 1, 25)]
                starts = {m - width / 2 - before for m in middles} | {s for s in (low, high - whole) if abs(s + before + width / 2 - given["at"]) <= MOVE}
            else:
                # Every 50 mm, and exactly where a rule is first met, from either end.
                steps = {*range(int(MIN_UNIT), int(max(0.0, high - low)) + 1, 50), *(_rule(k) for k in ("hob_main", "sink_other", "sink_main", "prep"))}
                starts = {low, high - whole, *(low + n for n in steps), *(high - whole - n for n in steps)}
            spare = high - low - whole
            stretch = spare if 0.5 < spare < MIN_UNIT and width + spare <= STRETCH[what] else 0.0
            if stretch:
                starts = {low}
            for start in sorted(round(s, 1) for s in starts):
                end = start + whole + stretch
                if not (_fits(start - low) and _fits(high - end) and start >= low - 0.5 and end <= high + 0.5):
                    continue
                item = Item(what, wall, start + before, start + before + width + stretch)
                score = abs(item.middle - given["at"]) / MOVE if given else 0.0
                if score > 1:
                    continue
                if window:
                    over = _overlap(item.start, item.end, window["at"], window["at"] + window["width"]) if window["wall"] == wall else 0.0
                    score += (10 + 20 * over / width if over else 0.0) if what == "hob" else 0.0 if given else 1.5 * (1 - over / width)
                if (start - low < 1 and wall in tight[0]) or (high - end < 1 and wall in tight[1]):
                    score += 0.5     # right in an inside corner: possible, but cramped to stand at
                taken = (start, start + DISHWASHER) if side == "left" else (end - DISHWASHER, end) if side else None
                here.append(_Spot(item, start, end, score, taken))
        here.sort(key=lambda s: s.score)
        found += here
    return found


def _search(brief: Brief, ways: list[tuple[_Corner, ...]], best: _Found | None = None, any_will_do: bool = False) -> _Found | None:
    """The best arrangement, or `best` when none of these beats it."""
    space, t = Room(brief.walls, brief.room_width), brief.thickness
    hidden, start = _reach(_rule("base_depth"), t)
    sink_w = min(MAX_UNIT, max(600.0, brief.sink + SINK_ROOM))
    hob_w = max(600.0, brief.hob)
    block = [("tall", TALL_WIDTH)] * brief.tall + ([("fridge", brief.fridge + FRIDGE_AIR)] if brief.fridge else [])
    size = sum(width for _, width in block)
    pairs = room.corners(brief.walls)
    ends = [(w, side) for w in brief.walls for side in ("left", "right")
            if not any((side == "right" and w == a) or (side == "left" and w == b) for a, b in pairs)]
    for first in ways:
        if best and any_will_do:
            break
        for wall, side in ends if block else [("", "")]:
            free = {w: [0.0, length] for w, length in brief.walls.items()}
            for c in first:
                for w, edge in ((c.before, 1), (c.after, 0)):
                    taken = hidden + c.open if c.owner == w else start
                    free[w][edge] += -taken if edge else taken
            talls = []
            if block:
                # From the end of the wall: tall units first, then the fridge, so the counter starts beside the fridge.
                at = 0.0 if side == "left" else brief.walls[wall]
                for what, width in block:
                    talls.append((what, wall, at, at + width) if side == "left" else (what, wall, at - width, at))
                    at += width if side == "left" else -width
                free[wall][0 if side == "left" else 1] += size if side == "left" else -size
            way = []
            for c in first:      # a corner unit takes up a leftover too narrow for a unit of its own
                spare = free[c.owner][1] - free[c.owner][0] if c.owner else 0.0
                if c.owner and 0.5 < spare < MIN_UNIT and c.open + spare <= CORNER_OPEN[0]:
                    free[c.owner][1 if c.owner == c.before else 0] = free[c.owner][0 if c.owner == c.before else 1]
                    c = _Corner(c.before, c.after, c.owner, c.open + spare)
                way.append(c)
            if any(not _fits(b - a) or b - a < -0.5 for a, b in free.values()):
                continue
            spaces = {w: (a, b) for w, (a, b) in free.items()}
            others = [Item(*row) for row in talls]
            extra = sum(4.0 if c.owner is None else (CORNER_OPEN[0] - c.open) / 300 for c in way)
            tight = {c.after for c in way if c.owner != c.after}, {c.before for c in way if c.owner != c.before}
            sinks = _spots("sink", sink_w, brief.dishwasher, spaces, tight, brief.sink_at, brief.window)
            hobs = _spots("hob", hob_w, False, spaces, tight, brief.hob_at, brief.window)
            ranked_sinks, ranked_hobs = _ranked(space, sinks, others), _ranked(space, hobs, others)
            for s_least, s in ranked_sinks:
                if not ranked_hobs or (best and s_least + ranked_hobs[0][0] + extra >= best.score - 1e-9):
                    break
                for h_least, h in ranked_hobs:
                    if best and s_least + h_least + extra >= best.score - 1e-9:
                        break
                    if s.item.wall == h.item.wall:
                        gap = h.start - s.end if h.start >= s.start else s.start - h.end
                        if gap < -0.5 or not _fits(gap):
                            continue
                    total = s.score + h.score + extra + _score(_measure(space, [s.item, h.item, *others]))
                    if best is None or total < best.score - 1e-9:
                        best = _Found(total, tuple(way), spaces, s, h, tuple(talls))
    return best


def _ranked(space: Room, spots: list[_Spot], others: list[Item]) -> list[tuple[float, _Spot]]:
    """Places with the least each can add to the score, best first. Another thing on the
    counter only ever takes room away, so the search can stop once this is no longer better."""
    rows = []
    for spot in spots:
        got = _measure(space, [spot.item, *others])
        got.pop("fridge_side", None)      # the sink and the hob would both count it
        rows.append((spot.score + _score(got), spot))
    return sorted(rows, key=lambda row: row[0])


def _ways(walls: dict[str, float], opens: Iterable[float], dead: bool) -> list[tuple[_Corner, ...]]:
    each = [
        [_Corner(a, b, owner, o) for o in opens for owner in (a, b)] + ([_Corner(a, b, None)] if dead else [])
        for a, b in room.corners(walls)
    ]
    return list(itertools.product(*each))


def plan(brief: Brief) -> dict[str, Any]:
    """A kitchen for this room: {design, used_rules}. Raises ValueError, saying what to change, when it cannot be done."""
    aisle = Room(brief.walls, brief.room_width).aisle()
    if aisle is not None and aisle < MIN_AISLE:
        raise ValueError(f"Only {max(0.0, aisle):.0f} mm would be left between the two facing counters. Put cabinets on one of those walls only.")
    found = _search(brief, _ways(brief.walls, CORNER_OPEN[:1], False))
    if found is None or found.score > 8:
        # Narrower or unused corners leave more wall for the sink and hob in a small kitchen.
        found = _search(brief, _ways(brief.walls, CORNER_OPEN, True), found)
    if found is None:
        raise ValueError(_why_not(brief))
    design = _design(brief, found)
    kitchen = room.read(design)
    used = ["elbow" if brief.elbow else "counter", "base_depth", "skirting", "prep", "sink_main", "sink_other", "hob_main", "hob_other"]
    used += ["fridge_side"] * bool(brief.fridge) + ["wall_gap", "wall_depth"] * any(u.role.startswith("wall") for u in kitchen.units)
    used += ["leg_min", "leg_max"] + ["triangle"] * bool(brief.fridge and len(brief.walls) > 1) + ["corner"] * bool(found.corners)
    used += ["chimney_low", "chimney_high"]
    return {"design": room.to_dict(kitchen), "used_rules": used}


def _why_not(brief: Brief) -> str:
    for point, what in ((brief.sink_at, "sink"), (brief.hob_at, "hob")):
        if point:
            other = Brief(**{**_fields(brief), f"{what}_at": None})
            if _search(other, _ways(brief.walls, CORNER_OPEN, True), any_will_do=True):
                return f"The {what} does not fit at {point['at']:g} mm on the {point['wall']} wall, with units on both sides. Move it, or leave its place to us."
    for change, words in (({"tall": 0}, "the tall units"), ({"dishwasher": False}, "the dishwasher"), ({"fridge": 0.0}, "the fridge")):
        if any(getattr(brief, key) != value for key, value in change.items()):
            if _search(Brief(**{**_fields(brief), **change}), _ways(brief.walls, CORNER_OPEN, True), any_will_do=True):
                return f"There is not enough wall for everything. It fits without {words}."
    return "There is not enough wall for a sink, a hob and everything else you chose. Use a longer wall, or another wall as well."


def _fields(brief: Brief) -> dict[str, Any]:
    return {key: getattr(brief, key) for key in Brief.__dataclass_fields__}


def _split(low: float, high: float) -> list[tuple[float, float]]:
    """Equal units along a free stretch, in whole mm."""
    if high - low < MIN_UNIT - 0.01:
        return []
    count = max(1, math.ceil((high - low) / MAX_UNIT - 1e-6))
    edges = [round(low + (high - low) * n / count) for n in range(count + 1)]
    edges[0], edges[-1] = low, high
    return list(zip(edges, edges[1:]))


def _stretches(low: float, high: float, taken: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """What is left between low and high once `taken` is cut out."""
    left, at = [], low
    for a, b in sorted(taken):
        if b <= at or a >= high:
            continue
        if a > at:
            left.append((at, a))
        at = max(at, b)
    return [*left, (at, high)] if high > at else left


def _shutters(width: float) -> int:
    return max(1, math.ceil(width / WARDROBE_RULES["shutter_width"].value))


def _design(brief: Brief, found: _Found) -> dict[str, Any]:
    t, depth, plinth = brief.thickness, _rule("base_depth"), _rule("skirting")
    counter = _rule("counter") if brief.elbow is None else min(COOKTOP_HIGH, max(COOKTOP_LOW, round(brief.elbow - _rule("elbow"))))
    height = counter - SLAB
    wall_z = counter + _rule("wall_gap")
    wall_h = min(WALL_HEIGHT, math.floor(brief.ceiling - 50 - wall_z))
    hidden, _ = _reach(depth, t)
    units: list[dict[str, Any]] = []

    def add(role: str, wall: str, at: float, width: float, **more: Any) -> dict[str, Any]:
        unit = {"role": role, "wall": wall, "at": round(at, 1), "z": 0.0, "width": round(width, 1), "height": height, "depth": depth, "plinth": plinth,
                "shutters": _shutters(width), "drawers": 0, "shelves": 1, "partitions": 0, **more}
        units.append(unit)
        return unit

    for c in found.corners:
        if c.owner:
            width = hidden + c.open
            at = brief.walls[c.before] - width if c.owner == c.before else 0.0
            add("corner", c.owner, at, width, shutters=1, **{"blind_right" if c.owner == c.before else "blind_left": hidden})
    s, h = found.sink, found.hob
    add("sink", s.item.wall, s.item.start, s.item.end - s.item.start, shelves=0, open_top=True)
    add("hob", h.item.wall, h.item.start, h.item.end - h.item.start, open_top=True)
    for wall, (low, high) in found.free.items():
        taken = [(x.start, x.end) for x in (s, h) if x.item.wall == wall]
        for a, b in (piece for gap in _stretches(low, high, taken) for piece in _split(*gap)):
            add("base", wall, a, b - a)
    _add_strips(units, found.corners, _rule("corner"))
    _add_drawers(units, brief, h.item)

    spaces = [{"what": what, "wall": wall, "at": a, "width": b - a} for what, wall, a, b in found.talls if what == "fridge"]
    if s.washer:
        spaces.append({"what": "dishwasher", "wall": s.item.wall, "at": s.washer[0], "width": DISHWASHER})
    talls = [row for row in found.talls if row[0] == "tall"]
    top = min(wall_z + WALL_HEIGHT, brief.ceiling - 50)
    for _, wall, a, b in talls:
        add("tall", wall, a, b - a, height=float(math.floor(top)), shelves=5, shutters=1)
    if brief.wall_units:
        units += _wall_units(brief, found, wall_z, float(wall_h))
    order = {w: i for i, w in enumerate(room.WALLS)}
    units.sort(key=lambda u: ("wall" in u["role"], u["role"] == "tall", order[u["wall"]], u["at"]))
    numbers = {"B": 0, "W": 0, "T": 0}
    for u in units:
        letter = "W" if u["role"].startswith("wall") else "T" if u["role"] == "tall" else "B"
        numbers[letter] += 1
        u["name"] = f"{letter}{numbers[letter]}"
    return {
        "kind": "kitchen", "thickness": t, "planned_thickness": t, "walls": brief.walls, "room_width": brief.room_width, "counter": counter,
        "sink": brief.sink, "hob": brief.hob, "chimney": brief.chimney, "window": brief.window, "units": units, "spaces": spaces, "brief": asdict(brief),
    }


def _add_strips(units: list[dict[str, Any]], corners: tuple[_Corner, ...], width: float) -> None:
    """The unit that starts just past a corner gets a strip between it and the corner."""
    for c in corners:
        for wall, last in ((c.before, True), (c.after, False)):
            if c.owner == wall:
                continue
            here = [u for u in units if u["wall"] == wall and u["role"] != "tall"]
            if here:
                near = max(here, key=lambda u: u["at"]) if last else min(here, key=lambda u: u["at"])
                near["strip_right" if last else "strip_left"] = width


def _add_drawers(units: list[dict[str, Any]], brief: Brief, hob: Item) -> None:
    """Turn the plain base units nearest the hob into drawer units."""
    space = Room(brief.walls, brief.room_width)
    where = space.front(hob)
    plain = [u for u in units if u["role"] == "base"]
    plain.sort(key=lambda u: (u["width"] < 400, math.dist(where, space.front(Item("base", u["wall"], u["at"], u["at"] + u["width"]))), u["at"]))
    for u in plain[:brief.drawer_units]:
        u.update(drawers=3, shutters=0, shelves=0)


def _wall_units(brief: Brief, found: _Found, z: float, height: float) -> list[dict[str, Any]]:
    """Wall units over the counter, leaving out the chimney, the window and the tall things."""
    t, depth = brief.thickness, _rule("wall_depth")
    hidden, start = _reach(depth, t)
    hob = found.hob.item
    gap = max(hob.end - hob.start, brief.chimney)
    out: dict[str, list[tuple[float, float]]] = {w: [] for w in brief.walls}
    out[hob.wall].append((hob.middle - gap / 2, hob.middle + gap / 2))
    if brief.window:
        out[brief.window["wall"]].append((brief.window["at"], brief.window["at"] + brief.window["width"]))
    for _, wall, a, b in found.talls:
        out[wall].append((a, b))

    best: tuple[float, list[dict[str, Any]]] = (-1.0, [])
    for way in _ways(brief.walls, CORNER_OPEN, True):
        units: list[dict[str, Any]] = []
        limits = {w: [0.0, length] for w, length in brief.walls.items()}
        fits = True
        for c in way:
            for w, edge in ((c.before, 1), (c.after, 0)):
                if c.owner == w:
                    width = hidden + c.open
                    at = brief.walls[w] - width if edge else 0.0
                    fits &= width <= brief.walls[w] and not any(_overlap(at, at + width, a, b) > 0.5 for a, b in out[w])
                    units.append({"role": "wall_corner", "wall": w, "at": at, "width": width, "shutters": 1, "blind_right" if edge else "blind_left": hidden})
                    limits[w][edge] += -width if edge else width
                else:
                    limits[w][edge] += -start if edge else start
        fits &= all(b >= a for a, b in limits.values())
        if not fits:
            continue
        for w, (low, high) in limits.items():
            units += [{"role": "wall", "wall": w, "at": a, "width": b - a, "shutters": _shutters(b - a)}
                      for gap_ in _stretches(low, high, out[w]) for a, b in _split(*gap_)]
        for c in way:
            for wall, edge in ((c.before, 1), (c.after, 0)):
                near = [u for u in units if u["wall"] == wall and abs((u["at"] + u["width"] if edge else u["at"]) - limits[wall][edge]) < 1 and c.owner != wall]
                other = c.after if edge else c.before
                # A strip is only needed when there is a unit round the corner to clear.
                if near and any(u["wall"] == other for u in units):
                    near[0]["strip_right" if edge else "strip_left"] = _rule("corner")
        width = sum(u["width"] for u in units)
        if width > best[0] + 1:
            best = (width, units)
    return [
        {"z": z, "height": height, "depth": depth, "plinth": 0.0, "drawers": 0, "shelves": 1 if height < 600 else 2, "partitions": 0, **u,
         "at": round(u["at"], 1), "width": round(u["width"], 1)}
        for u in best[1]
    ]


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------

def review(kitchen: Kitchen) -> list[Finding]:
    """What a designer would say about this kitchen. Empty when there is nothing to change."""
    found: list[Finding] = []

    def say(rule: str, level: str, text: str, **values: Any) -> None:
        found.append(Finding(rule, level, text, {k: round(v) if isinstance(v, float) else v for k, v in values.items()}))

    space = Room(kitchen.walls, kitchen.room_width)
    items = [Item(u.role, u.wall, u.at, u.at + u.spec.width) for u in kitchen.units if u.role in ("sink", "hob", "tall")]
    items += [Item("fridge", s.wall, s.at, s.at + s.width) for s in kitchen.spaces if s.what == "fridge"]
    got = _measure(space, items)

    def less(key: str) -> bool:
        return key in got and got[key] < _rule(key) - 1

    brief = kitchen.brief or {}
    aisle, need = space.aisle(), _rule("aisle_two" if brief.get("cooks") == 2 else "aisle_one")
    if aisle is not None and aisle < need - 1:
        say("aisle_two" if brief.get("cooks") == 2 else "aisle_one", "fix",
            "Only {got} mm is left between the two counters. Keep at least {need} mm, or use one wall less.", got=aisle, need=need)
    if less("hob_main"):
        say("hob_main", "fix", "There is only {got} mm of counter beside the hob. Keep {need} mm on one side for a hot pan.", got=got["hob_main"], need=_rule("hob_main"))
    if less("hob_other"):
        say("hob_other", "fix", "One side of the hob has only {got} mm of counter. Keep at least {need} mm.", got=got["hob_other"], need=_rule("hob_other"))
    hob = next((i for i in items if i.what == "hob"), None)
    if hob and kitchen.window and kitchen.window.wall == hob.wall and _overlap(hob.start, hob.end, kitchen.window.at, kitchen.window.at + kitchen.window.width) > 1:
        say("hob_window", "fix", "The hob is in front of the window. Wind can blow the flame out, and the chimney has nowhere to go.")
    if less("sink_main"):
        say("sink_main", "consider", "There is only {got} mm of counter beside the sink. Keep {need} mm on one side.", got=got["sink_main"], need=_rule("sink_main"))
    elif less("prep"):
        say("prep", "consider", "The longest clear counter beside the sink is {got} mm. Aim for {need} mm to wash and chop.", got=got["prep"], need=_rule("prep"))
    if less("sink_other"):
        say("sink_other", "consider", "The other side of the sink has only {got} mm of counter. Aim for {need} mm.", got=got["sink_other"], need=_rule("sink_other"))
    if less("fridge_side"):
        say("fridge_side", "consider", "There is only {got} mm of counter beside the fridge. Aim for {need} mm.", got=got["fridge_side"], need=_rule("fridge_side"))
    near = {
        "sink_hob": "The sink and the hob are only {got} mm apart. Aim for {need} mm.",
        "sink_fridge": "The sink and the fridge are only {got} mm apart. Aim for {need} mm.",
        "hob_fridge": "The hob and the fridge are only {got} mm apart. Aim for {need} mm.",
    }
    far = {
        "sink_hob": "The sink and the hob are {got} mm apart. Over {need} mm is a long walk.",
        "sink_fridge": "The sink and the fridge are {got} mm apart. Over {need} mm is a long walk.",
        "hob_fridge": "The hob and the fridge are {got} mm apart. Over {need} mm is a long walk.",
    }
    for leg in _LEGS:
        if leg in got and got[leg] < _rule("leg_min") - 1:
            say("leg_min", "consider", near[leg], got=got[leg], need=_rule("leg_min"))
        elif leg in got and got[leg] > _rule("leg_max") + 1:
            say("leg_max", "consider", far[leg], got=got[leg], need=_rule("leg_max"))
    if got.get("triangle", 0) > _rule("triangle") + 1:
        say("triangle", "consider", "Sink to hob to fridge and back is {got} mm. Keep it under {need} mm.", got=got["triangle"], need=_rule("triangle"))
    for u in kitchen.units:
        s = u.spec
        room_for = s.width - s.blind_left - s.blind_right
        widest = WARDROBE_RULES["shutter_width"].value
        if s.shutters and room_for / s.shutters > widest + 1:
            say("shutter_width", "consider", "{unit}: each shutter is about {got} mm wide. Over {need} mm they are heavy on the hinges. Add a shutter.", unit=u.name, got=room_for / s.shutters, need=widest)
        if u.role == "sink" and s.drawers:
            say("sink_unit", "fix", "{unit}: drawers under the sink hit the bowl and the pipes. Use shutters.", unit=u.name)
        if u.role == "sink" and s.shelves:
            say("sink_unit", "consider", "{unit}: a shelf under the sink gets in the way of the pipes.", unit=u.name)
        if not s.shutters and not s.drawers and u.role != "tall":
            say("open_unit", "consider", "{unit} has no shutters or drawers, so it is open at the front.", unit=u.name)
    return found
