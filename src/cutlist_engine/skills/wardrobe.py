"""The wardrobe skill: plan one from the client's clothes, and check any wardrobe.

Heights inside a section run from the top of the bottom board, as in `Section`.
"""
from __future__ import annotations

import math
from itertools import accumulate
from dataclasses import dataclass
from typing import Any

from ..furniture import DEFAULT_PLINTH, MAX_SHELF_SPAN, FurnitureSpec, Section, drawer_space, plan_bays, spec_from_design
from . import Finding, Rule

_HOUZZ = "https://www.houzz.in/magazine/how-to-design-a-his-and-hers-wardrobe-stsetivw-vs~120301250"
_ASIAN = "https://www.beautifulhomes.asianpaints.com/blogs/wardrobe-dimensions-and-measurements"
_COMPANY = "https://www.interiorcompany.com/in/trends/standard-wardrobe-measurements"
_HUNKER = "https://www.hunker.com/13413647/what-is-the-proper-height-for-closet-rods-shelves/"

RULES: dict[str, Rule] = {r.id: r for r in (
    Rule("long_hang", 1680, "mm", "Clear height under a rail for long clothes",
         "Gowns, long kurtas and dresses drag on the board below if it is less.",
         "Houzz India and Asian Paints: 66 to 72 in", _HOUZZ),
    Rule("short_hang", 1020, "mm", "Clear height under a rail for shirts, folded trousers and sarees on hangers",
         "Shorter than this and the hems crease on the board below.",
         "Houzz India, Asian Paints and Interior Company: 40 in", _HOUZZ),
    Rule("rail_gap", 75, "mm", "Space between a rail and the board above it",
         "Hangers need room to lift off the rail.", "Asian Paints: at least 3 in", _ASIAN),
    Rule("shelf_gap", 305, "mm", "Space between shelves for folded clothes",
         "Less than this and a folded pile will not go in or come out easily.",
         "Houzz India, Asian Paints and Interior Company: 12 to 15 in", _HOUZZ),
    Rule("hang_depth", 560, "mm", "Least wardrobe depth where clothes hang",
         "Hangers are about as wide as shoulders, and the shutters will not close on them.",
         "Interior Company: at least 22 in for hanging, 24 in is usual", _COMPANY),
    Rule("garment", 63, "mm", "Rail length for one hanging piece",
         "Packed tighter, clothes crease and are hard to pull out.", "Hunker: about 2 1/2 in each", _HUNKER),
    Rule("rail_reach", 2030, "mm", "Highest rail from the floor",
         "Most people cannot reach a hanger above this without a stool.", "Hunker: upper rail at 80 in", _HUNKER),
    Rule("rail_support", 800, "mm", "Rail length that needs a support in the middle",
         "A full rail is heavy and a longer one bends.",
         "Hettich 25 mm tube: support from 800 mm, never over 1000 mm", "https://shop-diy.hettich.com/", confirmed=False),
    Rule("shutter_width", 610, "mm", "Widest hinged shutter",
         "A wider shutter is heavy on its hinges and needs more floor to open.", "Interior Company: a door is usually 2 ft", _COMPANY),
)}
RAIL_LIMIT = 1000.0
MIN_SECTION = 400.0          # our own choice: narrower than this is awkward to hang or stack in
FOLDED_WIDTH = {"none": 0.0, "some": 450.0, "lots": 900.0}   # our own choice, not from a source
MAX_PIECES = 500


def _rule(rule_id: str) -> float:
    return RULES[rule_id].value


@dataclass(frozen=True)
class Brief:
    width: float
    height: float
    depth: float
    thickness: float = 18.0
    long: int = 0            # pieces that hang at full length
    short: int = 0           # shirts, folded trousers, jackets
    sarees: int = 0          # on hangers; they hang folded, as short as a shirt
    folded: str = "some"
    drawers: int = 0


def read_brief(raw: Any) -> Brief:
    """Check a brief from the screen. Raises ValueError in plain language."""
    if not isinstance(raw, dict):
        raise ValueError("The brief is not valid.")

    def number(key: str, what: str, default: float | None = None) -> float:
        value = raw.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Give the {what}.")
        return float(value)

    counts = {}
    for key, what in (("long", "number of long clothes"), ("short", "number of short clothes"), ("sarees", "number of sarees"), ("drawers", "number of drawers")):
        value = number(key, what, 0)
        if value != int(value) or value > MAX_PIECES:
            raise ValueError(f"The {what} must be a whole number up to {MAX_PIECES}.")
        counts[key] = int(value)
    folded = raw.get("folded", "some")
    if folded not in FOLDED_WIDTH:
        raise ValueError("Say how many folded clothes there are: none, some or lots.")
    return Brief(
        number("width", "width in mm"), number("height", "height in mm"), number("depth", "depth in mm"),
        number("thickness", "board thickness in mm", 18.0), folded=folded, **counts,
    )


def brief_from_words(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Keep the well-formed parts of what a model read, and say what still has to be asked.

    Returns (brief fields, names of fields to ask about). A kind of clothes that was talked
    about without a number is asked about, never guessed.
    """
    brief: dict[str, Any] = {}
    for key, low, high in (("width", 200, 6000), ("height", 200, 3000), ("depth", 100, 1200)):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high:
            brief[key] = round(float(value))
    for key, high in (("long", MAX_PIECES), ("short", MAX_PIECES), ("sarees", MAX_PIECES), ("drawers", 12)):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == int(value) and 0 <= value <= high:
            brief[key] = int(value)
    if raw.get("folded") in FOLDED_WIDTH:
        brief["folded"] = raw["folded"]
    talked_about = raw.get("mentioned") if isinstance(raw.get("mentioned"), list) else []
    ask = [key for key in ("width", "height") if key not in brief]
    ask += [key for key in ("long", "short", "sarees") if key in talked_about and key not in brief]
    if not ask and not any(key in brief for key in ("long", "short", "sarees", "folded")):
        ask = ["long", "short", "sarees"]
    return brief, ask


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def plan(brief: Brief) -> dict[str, Any]:
    """A wardrobe for these clothes: {design, holds, short_of, used_rules}.

    Raises ValueError, saying what to change, when it cannot be done.
    """
    first = _plan(brief)
    if brief.folded == "some" and sum(first["short_of"].values()):
        # The shelves above the short clothes can take a few folded ones, which leaves more rail.
        try:
            tighter = _plan(brief, folded_section=False)
        except ValueError:
            return first
        if sum(tighter["short_of"].values()) < sum(first["short_of"].values()):
            return tighter
    return first


def _plan(brief: Brief, folded_section: bool = True) -> dict[str, Any]:
    hanging = brief.short + brief.sarees
    if not (brief.long or hanging or brief.folded != "none" or brief.drawers):
        raise ValueError("Say what will go in the wardrobe: hanging clothes, folded clothes or drawers.")
    t, plinth = brief.thickness, DEFAULT_PLINTH["wardrobe"]
    inner_h = brief.height - plinth - 2 * t
    inner_w = brief.width - 2 * t
    spec = spec_from_design({"kind": "wardrobe", "width": brief.width, "height": brief.height, "depth": brief.depth, "thickness": t, "plinth": plinth})
    if (brief.long or hanging) and brief.depth < _rule("hang_depth"):
        raise ValueError(f"Clothes cannot hang in a wardrobe {brief.depth:g} mm deep. Make it at least {_rule('hang_depth'):g} mm.")
    for pieces, need in ((brief.long, "long_hang"), (hanging, "short_hang")):
        least = _rule(need) + _rule("rail_gap")
        if pieces and inner_h < least:
            what = "Long clothes" if need == "long_hang" else "Hanging clothes"
            raise ValueError(f"{what} need a wardrobe at least {math.ceil(least + plinth + 2 * t):g} mm high.")

    want = {
        "long": brief.long * _rule("garment"), "short": hanging * _rule("garment"),
        "folded": FOLDED_WIDTH[brief.folded] or (FOLDED_WIDTH["some"] if brief.drawers and not hanging else 0.0),
    }
    if not folded_section:
        if not hanging:
            raise ValueError("Folded clothes need their own section here.")
        want["folded"] = 0.0
    kinds = [k for k in want if want[k]]
    while len(kinds) > 1 and len(kinds) * MIN_SECTION + (len(kinds) - 1) * t > inner_w:
        if "folded" in kinds and "short" in kinds:
            kinds.remove("folded")      # shelves above the short clothes take the folded ones
        else:
            raise ValueError(f"{brief.width:g} mm is too narrow for both long clothes and everything else. Make it wider, or as two wardrobes.")
    widest = min(_rule("rail_support"), MAX_SHELF_SPAN)
    counts = dict.fromkeys(kinds, 1)
    for _ in range(20):
        room = inner_w - (sum(counts.values()) - 1) * t
        widths = _share({k: want[k] for k in kinds}, room)
        needed = {k: max(1, math.ceil(widths[k] / widest - 1e-9)) for k in kinds}
        if needed == counts:
            break
        counts = {k: max(counts[k], needed[k]) for k in kinds}

    drawers_in = "folded" if "folded" in kinds else "short"     # drawers always bring one of the two
    sections: list[Section] = []
    for kind in kinds:
        for n in range(counts[kind]):
            drawers = _drawers_here(brief.drawers, counts[kind], n) if kind == drawers_in else 0
            floor = drawer_space(spec, drawers, widths[kind] / counts[kind])
            sections.append(_section(kind, widths[kind] / counts[kind], floor, drawers, inner_h, t))
    # Whole millimetres, rounded at each edge so the error never adds up. The last width is left
    # open and takes what remains.
    edges = [0, *(round(e) for e in accumulate(s.width or 0 for s in sections))]
    sections = [
        Section(None if i == len(sections) - 1 else float(edges[i + 1] - edges[i]), s.drawers, s.shelves, s.heights, s.rails)
        for i, s in enumerate(sections)
    ]
    design = {
        "kind": "wardrobe", "width": brief.width, "height": brief.height, "depth": brief.depth, "thickness": t, "plinth": plinth,
        "shutters": max(1, math.ceil(brief.width / _rule("shutter_width"))),
        "shelves": sum(s.shelves for s in sections), "drawers": sum(s.drawers for s in sections), "partitions": len(sections) - 1,
        "sections": [
            {"width": s.width, "drawers": s.drawers, "shelves": s.shelves, "heights": list(s.heights or ()) or None, "rails": list(s.rails)}
            for s in sections
        ],
        "cutouts": [],
    }
    bays, _ = plan_bays(spec_from_design(design))
    holds = {k: 0 for k in ("long", "short")}
    for bay, kind in zip(bays, [k for k in kinds for _ in range(counts[k])]):
        if kind in holds:
            holds[kind] += math.floor(bay.width / _rule("garment") + 1e-6)
    return {
        "design": design,
        "holds": {"long": holds["long"], "short": holds["short"]},
        "short_of": {"long": max(0, brief.long - holds["long"]), "short": max(0, hanging - holds["short"])},
        "used_rules": [r for r in ("long_hang" if brief.long else "", "short_hang" if hanging else "", "garment" if brief.long or hanging else "",
                                   "rail_gap" if brief.long or hanging else "", "shelf_gap", "shutter_width") if r],
    }


def _share(want: dict[str, float], room: float) -> dict[str, float]:
    """Split the room in proportion to what is wanted, with no kind below the smallest section."""
    fixed: dict[str, float] = {}
    while True:
        rest = {k: v for k, v in want.items() if k not in fixed}
        left = room - sum(fixed.values())
        shares = {k: left * v / sum(rest.values()) for k, v in rest.items()}
        small = [k for k, v in shares.items() if v < MIN_SECTION]
        if not small or len(small) == len(rest):
            return fixed | shares
        fixed |= dict.fromkeys(small, MIN_SECTION)


def _drawers_here(total: int, sections: int, index: int) -> int:
    return total // sections + (1 if index < total % sections else 0)


def _section(kind: str, width: float, floor: float, drawers: int, inner_h: float, t: float) -> Section:
    gap = _rule("rail_gap")
    if kind == "folded":
        heights = _shelves_between(floor, inner_h, t)
        return Section(width, drawers, len(heights), heights, ())
    clear = _rule("long_hang") if kind == "long" else _rule("short_hang")
    if floor + clear + gap > inner_h:
        raise ValueError("The drawers leave too little height for hanging clothes. Use fewer drawers, or add some folded clothes so they get their own section.")
    above = inner_h - (floor + clear + gap + t)    # what is left over a shelf put just above the rail
    if above < _rule("shelf_gap"):
        reach = _rule("rail_reach") - DEFAULT_PLINTH["wardrobe"] - t
        return Section(width, drawers, 0, None, (float(math.floor(min(inner_h - gap, max(floor + clear, reach)))),))
    shelf = floor + clear + gap
    heights = (float(round(shelf)), *_shelves_between(shelf + t, inner_h, t))
    return Section(width, drawers, len(heights), heights, (float(round(floor + clear)),))


def _shelves_between(low: float, high: float, t: float) -> tuple[float, ...]:
    """As many evenly spaced shelves as leave room for folded clothes on each."""
    gap = _rule("shelf_gap")
    count = max(0, math.floor((high - low + t) / (gap + t)) - 1)
    space = (high - low - count * t) / (count + 1)
    return tuple(float(round(low + (k + 1) * space + k * t)) for k in range(count))


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------


def review(spec: FurnitureSpec) -> list[Finding]:
    """What a designer would say about this wardrobe. Empty when there is nothing to change."""
    bays, _ = plan_bays(spec)
    t = spec.thickness
    inner_h = spec.height - spec.plinth - 2 * t
    found: list[Finding] = []

    def say(rule: str, level: str, text: str, **values: float) -> None:
        found.append(Finding(rule, level, text, {k: round(v) for k, v in values.items()}))

    if any(bay.rails for bay in bays) and spec.depth < _rule("hang_depth") - 0.5:
        say("hang_depth", "fix", "The wardrobe is {d} mm deep. Hanging clothes need at least {need} mm.", d=spec.depth, need=_rule("hang_depth"))
    for n, bay in enumerate(bays, start=1):
        floor = drawer_space(spec, bay.drawers, bay.width)
        tops = [floor, *(h + t for h in bay.heights)]
        undersides = [*bay.heights, inner_h]
        for rail in bay.rails:
            below = max([v for v in tops if v <= rail] + [r for r in bay.rails if r < rail], default=0.0)
            above = min(v for v in undersides if v >= rail)
            if rail - below < _rule("short_hang") - 1:
                say("short_hang", "fix", "Section {n}: only {got} mm is clear under the rail. Shirts and sarees need {need} mm.", n=n, got=rail - below, need=_rule("short_hang"))
            if above - rail < _rule("rail_gap") - 1:
                say("rail_gap", "fix", "Section {n}: only {got} mm is left above the rail. Hangers need {need} mm to lift off.", n=n, got=above - rail, need=_rule("rail_gap"))
            high = spec.plinth + t + rail
            if high > _rule("rail_reach") + 1:
                say("rail_reach", "consider", "Section {n}: the rail is {got} mm from the floor. Above {need} mm most people need a stool.", n=n, got=high, need=_rule("rail_reach"))
        if bay.rails and bay.width > RAIL_LIMIT:
            say("rail_support", "fix", "Section {n}: the rail is {got} mm long and will bend. Keep it under {need} mm.", n=n, got=bay.width, need=RAIL_LIMIT)
        elif bay.rails and bay.width > _rule("rail_support") + 0.5:
            say("rail_support", "consider", "Section {n}: the rail is {got} mm long. Over {need} mm, add a support in the middle.", n=n, got=bay.width, need=_rule("rail_support"))
        if bay.heights and bay.width > MAX_SHELF_SPAN:
            say("shelf_span", "consider", "Section {n}: the shelves are {got} mm long and may sag. Keep them under {need} mm.", n=n, got=bay.width, need=MAX_SHELF_SPAN)
        spaces = [
            high - low for low, high in zip(tops, undersides)
            if not any(low <= rail <= high for rail in bay.rails)
        ] if bay.heights else []
        if spaces and min(spaces) < _rule("shelf_gap") - 1:
            say("shelf_gap", "consider", "Section {n}: a shelf space is only {got} mm high. Folded clothes need about {need} mm.", n=n, got=min(spaces), need=_rule("shelf_gap"))
    if spec.shutters and spec.width / spec.shutters > _rule("shutter_width") + 1:
        say("shutter_width", "consider", "Each shutter is about {got} mm wide. Over {need} mm they are heavy on the hinges. Add a shutter.", got=spec.width / spec.shutters, need=_rule("shutter_width"))
    return found
