"""Description -> furniture model, with every size computed in code.

A sentence such as "Wardrobe 2100 high, 1200 wide, 600 deep, 2 shutters,
4 shelves" is parsed into a `FurnitureSpec` (rule-based, no network needed).
`build_parts` applies fixed, documented carcass rules to get every panel, and
`to_obj` writes them as a real assembled 3D model with one named solid per
panel. That file goes through the normal extraction pipeline, so a described
job gets the same review, DXF, G-code and labels as an uploaded one.

No language model does arithmetic here. An LLM may optionally be used only to
pull the parameters out of free text when the rules cannot (see `parse_spec`).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable

from . import cutouts

KINDS = ("wardrobe", "tall_unit", "base_cabinet", "wall_cabinet", "loft", "bookshelf", "cabinet")

SHELF_SETBACK = 20.0     # shelves stop this far behind the front edge
DOOR_GAP = 3.0           # gap around and between shutters
MAX_SHELF_SPAN = 900.0   # wider than this and a vertical partition is added
DEFAULT_PLINTH = {"wardrobe": 75.0}

SLIDE_CLEARANCE = 13.0     # per side, for side-mounted telescopic drawer channels
CHANNEL_STEP = 50.0        # channels are sold in 50 mm length steps
CHANNEL_MAX = 600.0
STANDARD_SHEET = (2440.0, 1220.0)
MIN_SECTION = 100.0
MIN_SHELF_GAP = 50.0
RAIL_ROOM = 25.0           # a rail closer than this to a board cannot be fitted
RAIL_FROM_BACK = 305.0     # so hangers clear the back (Hunker: at least 12 in)
MIN_SKIRTING = 30.0        # a lower strip is not worth cutting
INTERNAL_DRAWER_HEIGHT = 150.0
DRAWER_SPACING = 30.0
TOP_RAIL = 100.0           # width of each rail that replaces the top under a sink or hob
CORNER_PANEL = 150.0       # front strip beside the hidden part of a corner unit


@dataclass(frozen=True)
class Section:
    """One section as the designer set it. Shelf heights run from the top of the bottom
    board to the underside of the shelf; None spaces the shelves evenly."""
    width: float | None = None
    drawers: int = 0
    shelves: int = 0
    heights: tuple[float, ...] | None = None
    rails: tuple[float, ...] = ()        # height of each hanging rail, measured the same way


@dataclass(frozen=True)
class FurnitureSpec:
    kind: str
    width: float
    height: float
    depth: float
    shelves: int = 0
    shutters: int = 0
    drawers: int = 0
    partitions: int | None = None   # None = decide from MAX_SHELF_SPAN
    thickness: float = 18.0
    back_thickness: float = 6.0
    plinth: float = 0.0
    notes: tuple[str, ...] = ()
    sections: tuple[Section, ...] = ()          # empty = `shelves`, `drawers` and `partitions` decide
    cutouts: tuple[cutouts.Cutout, ...] = ()
    open_top: bool = False      # two rails instead of a top, so a sink or hob can drop in
    blind_left: float = 0.0     # front hidden by the units round the corner; no shutter there
    blind_right: float = 0.0


@dataclass(frozen=True)
class Part:
    name: str
    length: float
    width: float
    thickness: float
    box: tuple[float, float, float, float, float, float] = field(repr=False, default=(0, 0, 0, 0, 0, 0))
    cutouts: tuple[cutouts.Cutout, ...] = ()


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_KIND_WORDS: tuple[tuple[str, str], ...] = (
    (r"wardrobe|almirah|almari|cupboard|closet", "wardrobe"),
    (r"loft", "loft"),
    (r"tall\s*(unit|cabinet)|tallboy|pantry", "tall_unit"),
    (r"wall\s*(unit|cabinet)|overhead|upper\s*(unit|cabinet)", "wall_cabinet"),
    (r"base\s*(unit|cabinet)|kitchen\s*(base|unit|cabinet)|under\s*counter", "base_cabinet"),
    (r"book\s*shel(f|ves)|bookcase|shelf\s*unit|shelving|rack", "bookshelf"),
)
_UNIT_MM = {
    "mm": 1.0, "cm": 10.0, "m": 1000.0,
    "ft": 304.8, "feet": 304.8, "foot": 304.8, "'": 304.8,
    "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4,
}
_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = r"(mm|cm|m|ft|feet|foot|inches|inch|in|'|\")?"
_WORD_NUMBERS = {
    "no": 0, "zero": 0, "a": 1, "an": 1, "one": 1, "single": 1, "two": 2, "double": 2, "three": 3,
    "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_DIMENSIONS = {
    "height": r"high|height|tall|ht|h",
    "width": r"wide|width|w",
    "depth": r"deep|depth|d",
}


def _to_mm(value: str, unit: str | None) -> float:
    return float(value) * _UNIT_MM.get((unit or "mm").lower(), 1.0)


def _find_dimension(text: str, words: str) -> float | None:
    after = re.search(rf"{_NUM}\s*{_UNIT}\s*(?:{words})\b", text)
    if after:
        return _to_mm(after.group(1), after.group(2))
    before = re.search(rf"\b(?:{words})\s*(?:of|is|=|:)?\s*{_NUM}\s*{_UNIT}", text)
    if before:
        return _to_mm(before.group(1), before.group(2))
    return None


def _find_count(text: str, words: str) -> int | None:
    match = re.search(rf"\b(\d+|{'|'.join(_WORD_NUMBERS)})\s+(?:\w+\s+)?(?:{words})\b", text)
    if not match:
        return None
    raw = match.group(1)
    return int(raw) if raw.isdigit() else _WORD_NUMBERS[raw]


_KIND_PHRASES = {
    "wardrobe": "Wardrobe", "tall_unit": "Tall unit", "base_cabinet": "Kitchen base unit",
    "wall_cabinet": "Wall cabinet", "loft": "Loft", "bookshelf": "Bookshelf", "cabinet": "Cabinet",
}
_COUNT_LIMITS = {"shelves": 40, "shutters": 12, "drawers": 12, "partitions": 10}


def clean_params(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep only well-formed furniture parameters from model output.

    Sizes must be positive numbers, counts whole numbers within the layout
    limits, and the kind one we know. Everything else is dropped, so a model
    can never push a malformed value into the carcass rules.
    """
    cleaned: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return cleaned
    if raw.get("kind") in KINDS:
        cleaned["kind"] = raw["kind"]
    for key in ("height", "width", "depth", "thickness", "plinth"):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 10000:
            cleaned[key] = float(value)
    if raw.get("plinth") == 0:
        cleaned["plinth"] = 0.0
    for key, limit in _COUNT_LIMITS.items():
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == int(value) and 0 <= value <= limit:
            cleaned[key] = int(value)
    return cleaned


def sentence_from_params(params: dict[str, Any]) -> tuple[str, list[str]]:
    """Write cleaned parameters as a description the rule parser reads.

    Returns the sentence and the overall sizes that are still missing. Used to
    show a person what was read from a sketch, in words they can correct.
    """
    params = clean_params(params)
    pieces = [_KIND_PHRASES[params.get("kind", "cabinet")]]
    for key, word in (("height", "high"), ("width", "wide"), ("depth", "deep")):
        if key in params:
            pieces.append(f"{params[key]:g} {word}")
    sentence = " ".join(pieces[:2]) + ("" if len(pieces) <= 2 else ", " + ", ".join(pieces[2:]))
    extras = []
    for key, one, many in (
        ("shelves", "shelf", "shelves"), ("shutters", "shutter", "shutters"),
        ("drawers", "drawer", "drawers"), ("partitions", "partition", "partitions"),
    ):
        if key in params and (params[key] or key == "shutters"):
            extras.append(f"{params[key]} {one if params[key] == 1 else many}")
    if "thickness" in params:
        extras.append(f"{params['thickness']:g} mm ply")
    if "plinth" in params:
        extras.append("no skirting" if params["plinth"] == 0 else f"skirting {params['plinth']:g}")
    if extras:
        sentence += ", " + ", ".join(extras)
    missing = [key for key in ("height", "width", "depth") if key not in params]
    return sentence, missing


def parse_spec(
    description: str,
    thickness: float = 18.0,
    llm_extract: Callable[[str], dict[str, Any]] | None = None,
) -> FurnitureSpec:
    """Read a furniture description into a spec.

    Rules are tried first. `llm_extract`, when given, is asked only for the
    parameters the rules could not find; it never supplies panel sizes.
    Raises ValueError, in plain language, when the overall size is missing.
    """
    text = " ".join(description.lower().replace("×", "x").split())
    notes: list[str] = []

    kind = "cabinet"
    for pattern, name in _KIND_WORDS:
        if re.search(pattern, text):
            kind = name
            break

    found: dict[str, float | None] = {key: _find_dimension(text, words) for key, words in _DIMENSIONS.items()}
    if any(value is None for value in found.values()):
        triple = re.search(rf"{_NUM}\s*{_UNIT}\s*(?:x|by)\s*{_NUM}\s*{_UNIT}\s*(?:x|by)\s*{_NUM}\s*{_UNIT}", text)
        if triple:
            unit = triple.group(6) or triple.group(4) or triple.group(2)
            values = [_to_mm(triple.group(i), triple.group(i + 1) or unit) for i in (1, 3, 5)]
            found = dict(zip(("height", "width", "depth"), values))
            notes.append(
                f"Read {values[0]:g} x {values[1]:g} x {values[2]:g} mm as height x width x depth."
            )

    counts: dict[str, int | None] = {
        "shelves": _find_count(text, r"shelf|shelves|racks?"),
        "shutters": _find_count(text, r"shutters?|doors?"),
        "partitions": _find_count(text, r"partitions?|dividers?|verticals?"),
        "drawers": _find_count(text, r"drawers?"),
    }
    if re.search(r"\bopen\b|without (shutters?|doors?)", text):
        counts["shutters"] = 0

    # The rules only read English. Anything they cannot read fully (another
    # language, a voice note, unusual wording) goes to the model for the
    # missing parameters only. Rule-read values always win.
    other_script = any(ord(ch) > 127 and ch.isalpha() for ch in description)
    ai_thickness: float | None = None
    ai_plinth: float | None = None
    if llm_extract is not None and (
        any(v is None for v in found.values()) or kind == "cabinet" or other_script
    ):
        try:
            extra = clean_params(llm_extract(description) or {})
        except Exception:  # noqa: BLE001 - the rules' own error below is clearer
            extra = {}
        ai_sizes = []
        for key in ("height", "width", "depth"):
            if found.get(key) is None and key in extra:
                found[key] = extra[key]
                ai_sizes.append(f"{key} {extra[key]:g} mm")
        for key in counts:
            if counts[key] is None and key in extra:
                counts[key] = extra[key]
        if kind == "cabinet" and "kind" in extra:
            kind = extra["kind"]
        ai_thickness = extra.get("thickness")
        ai_plinth = extra.get("plinth")
        if ai_sizes:
            notes.append(f"AI read these sizes from your words: {', '.join(ai_sizes)}. Check them.")

    missing = [key for key in ("height", "width", "depth") if not found.get(key)]
    if missing:
        raise ValueError(
            f"Please give the {', '.join(missing)} in mm, for example "
            '"Wardrobe 2100 high, 1200 wide, 600 deep, 2 shutters, 4 shelves".'
        )

    board = re.search(rf"{_NUM}\s*mm\s*(?:ply|plywood|board|mdf|carcass|thick)", text)
    if board:
        thickness = float(board.group(1))
    elif ai_thickness:
        thickness = ai_thickness

    plinth = DEFAULT_PLINTH.get(kind, 0.0) if ai_plinth is None else ai_plinth
    skirting = re.search(rf"(?:skirting|plinth|kicker)\s*(?:of|is|=|:)?\s*{_NUM}|{_NUM}\s*(?:mm)?\s*(?:skirting|plinth|kicker)", text)
    if re.search(r"no (skirting|plinth|kicker)", text):
        plinth = 0.0
    elif skirting:
        plinth = float(skirting.group(1) or skirting.group(2))

    drawers = counts["drawers"] or 0
    shutters = counts["shutters"]
    if shutters is None:
        if kind == "bookshelf" or (kind == "base_cabinet" and drawers):
            shutters = 0  # a drawer base unit has drawer fronts instead of shutters
        else:
            shutters = 2 if found["width"] > 600 else 1  # type: ignore[operator]
            notes.append(f"No shutter count given, so {shutters} {'was' if shutters == 1 else 'were'} assumed.")

    spec = FurnitureSpec(
        kind=kind,
        width=float(found["width"]),    # type: ignore[arg-type]
        height=float(found["height"]),  # type: ignore[arg-type]
        depth=float(found["depth"]),    # type: ignore[arg-type]
        shelves=counts["shelves"] or 0,
        shutters=shutters,
        drawers=drawers,
        partitions=counts["partitions"],
        thickness=thickness,
        plinth=plinth,
        notes=tuple(notes),
    )
    validate_spec(spec)
    return spec


def validate_spec(spec: FurnitureSpec) -> None:
    t = spec.thickness
    problems = []
    if not 200 <= spec.width <= 6000:
        problems.append(f"width {spec.width:g} mm (expected 200 to 6000)")
    if not 200 <= spec.height <= 3000:
        problems.append(f"height {spec.height:g} mm (expected 200 to 3000)")
    if not 100 <= spec.depth <= 1200:
        problems.append(f"depth {spec.depth:g} mm (expected 100 to 1200)")
    if problems:
        raise ValueError("These sizes do not look right: " + "; ".join(problems) + ". Sizes are read as mm unless you give a unit.")
    if not 3 <= t <= 40:
        raise ValueError(f"Board thickness {t:g} mm does not look right.")
    if spec.height - spec.plinth - 2 * t < 100:
        raise ValueError("The skirting is too tall for this height.")
    if spec.shelves > 40 or spec.shutters > 12 or spec.drawers > 12 or (spec.partitions or 0) > 10:
        raise ValueError("That is more shelves, shutters, drawers or partitions than we can lay out.")


# ---------------------------------------------------------------------------
# Carcass rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Bay:
    """One section between two uprights, as it will be built."""
    x: float
    width: float
    drawers: int
    heights: tuple[float, ...]   # underside of each shelf above the bottom board
    rails: tuple[float, ...] = ()


def _external_drawers(spec: FurnitureSpec) -> bool:
    """A kitchen base unit with no shutters gets drawer fronts. Anywhere else the
    drawers are internal, stacked from the bottom behind the shutters."""
    return spec.drawers > 0 and spec.kind == "base_cabinet" and spec.shutters == 0


def _drawer_depth(spec: FurnitureSpec) -> float:
    usable = spec.depth - spec.back_thickness - (10.0 if _external_drawers(spec) else SHELF_SETBACK)
    return min(CHANNEL_MAX, math.floor(usable / CHANNEL_STEP) * CHANNEL_STEP)


def _drawer_slot(spec: FurnitureSpec, drawers: int) -> tuple[float, float]:
    """(height taken by one drawer, height of its box)."""
    if _external_drawers(spec):
        slot = (spec.height - spec.plinth - 2 * spec.thickness - 10) / drawers
        return slot, float(math.floor(min(200.0, slot - DRAWER_SPACING)))
    return INTERNAL_DRAWER_HEIGHT + DRAWER_SPACING, INTERNAL_DRAWER_HEIGHT


def drawer_space(spec: FurnitureSpec, drawers: int, width: float) -> float:
    """Height the drawers of one section take up, from the bottom board."""
    return _drawer_stack(spec, drawers, width)


def _drawer_stack(spec: FurnitureSpec, drawers: int, width: float) -> float:
    """Height the drawers of one section take up. Raises ValueError when they do not fit."""
    if not drawers:
        return 0.0
    if _drawer_depth(spec) < 250 or width - 2 * SLIDE_CLEARANCE - 2 * spec.thickness < 100:
        raise ValueError("This unit is too small for drawers.")
    inner_h = spec.height - spec.plinth - 2 * spec.thickness
    slot, box_h = _drawer_slot(spec, drawers)
    if _external_drawers(spec):
        front_h = math.floor((spec.height - spec.plinth - DOOR_GAP * (drawers + 1)) / drawers)
        if box_h < 60 or front_h < 100:
            raise ValueError("Too many drawers for this height.")
        return inner_h  # the drawers fill this section
    if drawers * slot > inner_h - 100:
        raise ValueError("Too many drawers for this height.")
    return drawers * slot


def _even_heights(floor: float, inner_h: float, count: int, t: float) -> tuple[float, ...]:
    clear = inner_h - floor - count * t
    if count and clear / (count + 1) < MIN_SHELF_GAP:
        raise ValueError("Too many shelves for this height.")
    return tuple(floor + (k + 1) * clear / (count + 1) + k * t for k in range(count))


def plan_bays(spec: FurnitureSpec) -> tuple[list[Bay], list[str]]:
    """Where the uprights, drawers and shelves go, and the assumptions made."""
    t = spec.thickness
    inner_w = spec.width - 2 * t
    inner_h = spec.height - spec.plinth - 2 * t
    if spec.sections:
        return _arranged_bays(spec, inner_w, inner_h), []
    notes: list[str] = []
    partitions = spec.partitions
    if partitions is None:
        partitions = _auto_partitions(inner_w)
        if partitions:
            notes.append(
                f"Added {partitions} vertical partition{'s' if partitions > 1 else ''} so no shelf spans more than {MAX_SHELF_SPAN:g} mm."
            )
    count = partitions + 1
    width = (inner_w - partitions * t) / count
    if width < MIN_SECTION:
        raise ValueError("Too many partitions for this width.")
    # Drawers go in the first bay. Shelves are shared out across the bays that have
    # room, left to right, evenly spaced in the height above any drawers.
    floors = [_drawer_stack(spec, spec.drawers, width), *[0.0] * partitions]
    open_bays = [i for i in range(count) if inner_h - floors[i] >= 150]
    shelves = [0] * count
    if spec.shelves and not open_bays:
        notes.append("Shelves were left out because the drawers fill the unit.")
    else:
        for n in range(spec.shelves):
            shelves[open_bays[n % len(open_bays)]] += 1
    return [
        Bay(t + i * (width + t), width, spec.drawers if i == 0 else 0, _even_heights(floors[i], inner_h, shelves[i], t))
        for i in range(count)
    ], notes


def _arranged_bays(spec: FurnitureSpec, inner_w: float, inner_h: float) -> list[Bay]:
    """Sections as the designer set them. A section without a width shares what is left."""
    t, sections = spec.thickness, spec.sections
    room = inner_w - (len(sections) - 1) * t
    given = sum(s.width for s in sections if s.width is not None)
    sharing = sum(s.width is None for s in sections)
    if not sharing and abs(given - room) > 0.5:
        raise ValueError(f"The sections add up to {given:g} mm, but there is {room:g} mm inside. Leave one width empty to take the rest.")
    share = (room - given) / sharing if sharing else 0.0
    bays, x = [], t
    for number, section in enumerate(sections, start=1):
        width = share if section.width is None else section.width
        if width < MIN_SECTION:
            raise ValueError(f"Section {number} is too narrow: {max(width, 0):.0f} mm. Make it at least {MIN_SECTION:g} mm.")
        try:
            floor = _drawer_stack(spec, section.drawers, width)
            if section.shelves and inner_h - floor < 150:
                raise ValueError("The drawers leave no room for shelves.")
            if section.heights is None:
                heights = _even_heights(floor, inner_h, section.shelves, t)
            else:
                heights = section.heights
                _check_heights(heights, floor, inner_h, t)
            _check_rails(section.rails, heights, floor, inner_h, t)
        except ValueError as exc:
            raise ValueError(f"Section {number}: {exc}") from exc
        bays.append(Bay(x, width, section.drawers, heights, section.rails))
        x += width + t
    return bays


def _check_heights(heights: tuple[float, ...], floor: float, inner_h: float, t: float) -> None:
    below = floor
    for number, height in enumerate(heights, start=1):
        if height < below + MIN_SHELF_GAP - 0.05:
            what = "the bottom board" if below == 0 else "the drawers" if number == 1 else "the shelf under it"
            raise ValueError(f"Shelf {number} is too close to {what}. Put it at {math.ceil(below + MIN_SHELF_GAP):g} mm or higher.")
        below = height + t
    if heights and below > inner_h - MIN_SHELF_GAP + 0.05:
        raise ValueError(f"Shelf {len(heights)} is too high. Put it at {math.floor(inner_h - MIN_SHELF_GAP - t):g} mm or lower.")


def _check_rails(rails: tuple[float, ...], heights: tuple[float, ...], floor: float, inner_h: float, t: float) -> None:
    for rail in rails:
        if rail < floor + RAIL_ROOM or rail > inner_h - RAIL_ROOM:
            raise ValueError(f"The hanging rail at {rail:g} mm is outside the open space. Put it between {floor + RAIL_ROOM:g} and {inner_h - RAIL_ROOM:g} mm.")
        if any(h - RAIL_ROOM < rail < h + t + RAIL_ROOM for h in heights):
            raise ValueError(f"The hanging rail at {rail:g} mm runs into a shelf. Move one of them.")


def _auto_partitions(inner_width: float) -> int:
    return max(0, math.ceil(inner_width / MAX_SHELF_SPAN) - 1)


def _fits(part_length: float, part_width: float, sheet: tuple[float, float]) -> bool:
    return max(part_length, part_width) <= max(sheet) and min(part_length, part_width) <= min(sheet)


def too_big_for(parts: list[Part], sheet: tuple[float, float]) -> list[Part]:
    """Boards that cannot be cut from one sheet, whichever way they are turned."""
    return [p for p in parts if not _fits(p.length, p.width, sheet)]


def _back_joints(left: float, right: float, height: float, uprights: list[float], sheet: tuple[float, float]) -> list[float]:
    """Edges of the back pieces. A back too big for a sheet is joined behind the uprights,
    where both pieces can be fixed, using as few pieces as possible."""
    edges, start = [left], left
    stops = [*uprights, right]
    for here, following in zip(stops, [*stops[1:], None]):
        if following is not None and not _fits(following - start, height, sheet):
            edges.append(here)
            start = here
    return [*edges, right]


def build_parts(
    spec: FurnitureSpec, sheet: tuple[float, float] = STANDARD_SHEET,
) -> tuple[list[Part], tuple[str, ...]]:
    """Apply the carcass rules. Returns the parts and the assumptions made.

    Coordinates: x across the width, y from the front (0) to the back, z up.
    """
    validate_spec(spec)
    w, h, d, t, bt, p = spec.width, spec.height, spec.depth, spec.thickness, spec.back_thickness, spec.plinth
    inner_w = w - 2 * t
    inner_h = h - p - 2 * t
    notes = list(spec.notes)
    parts: list[Part] = []

    def add(name: str, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> None:
        dims = sorted((round(x1 - x0, 1), round(y1 - y0, 1), round(z1 - z0, 1)), reverse=True)
        parts.append(Part(name, dims[0], dims[1], dims[2], (x0, y0, z0, x1, y1, z1)))

    add("Left side", 0, 0, 0, t, d, h)
    add("Right side", w - t, 0, 0, w, d, h)
    add("Bottom", t, 0, p, w - t, d, p + t)
    if spec.open_top:
        add("Top rail front", t, 0, h - t, w - t, TOP_RAIL, h)
        add("Top rail back", t, d - TOP_RAIL, h - t, w - t, d, h)
    else:
        add("Top", t, 0, h - t, w - t, d, h)
    if p > 0:
        add("Skirting", t, SHELF_SETBACK, 0, w - t, SHELF_SETBACK + t, p)
    bays, bay_notes = plan_bays(spec)
    notes += bay_notes
    for i, bay in enumerate(bays[:-1]):
        x = bay.x + bay.width
        add("Partition" if len(bays) == 2 else f"Partition {i + 1}", x, 0, p + t, x + t, d - bt, h - t)

    edges = _back_joints(t, w - t, inner_h, [bay.x + bay.width + t / 2 for bay in bays[:-1]], sheet)
    for i, (x0, x1) in enumerate(zip(edges, edges[1:])):
        add("Back" if len(edges) == 2 else f"Back {i + 1}", x0, d - bt, p + t, x1, d, h - t)
    if len(edges) > 2:
        notes.append(f"The back is in {len(edges) - 1} pieces, joined behind the partitions, because one piece would not fit on a sheet.")

    external = _external_drawers(spec)
    drawer_total, number = sum(bay.drawers for bay in bays), 0
    for index, bay in enumerate(bays):
        if not bay.drawers:
            continue
        box_w = bay.width - 2 * SLIDE_CLEARANCE
        front_y = 0.0 if external else SHELF_SETBACK
        box_d = _drawer_depth(spec)
        slot, box_h = _drawer_slot(spec, bay.drawers)
        front_h = math.floor((h - p - DOOR_GAP * (bay.drawers + 1)) / bay.drawers)
        x0 = bay.x + SLIDE_CLEARANCE
        # A front covers its own section, meeting its neighbour over the middle of the upright.
        front_x0 = DOOR_GAP if index == 0 else bay.x - t / 2 + DOOR_GAP / 2
        front_x1 = w - DOOR_GAP if index == len(bays) - 1 else bay.x + bay.width + t / 2 - DOOR_GAP / 2
        for i in range(bay.drawers):
            number += 1
            tag = "Drawer" if drawer_total == 1 else f"Drawer {number}"
            z0 = p + t + 10 + i * slot
            add(f"{tag} bottom", x0, front_y, z0, x0 + box_w, front_y + box_d, z0 + bt)
            add(f"{tag} side L", x0, front_y, z0 + bt, x0 + t, front_y + box_d, z0 + bt + box_h)
            add(f"{tag} side R", x0 + box_w - t, front_y, z0 + bt, x0 + box_w, front_y + box_d, z0 + bt + box_h)
            add(f"{tag} box front", x0 + t, front_y, z0 + bt, x0 + box_w - t, front_y + t, z0 + bt + box_h)
            add(f"{tag} box back", x0 + t, front_y + box_d - t, z0 + bt, x0 + box_w - t, front_y + box_d, z0 + bt + box_h)
            if external:
                fz = p + DOOR_GAP + i * (front_h + DOOR_GAP)
                add(f"{tag} front", front_x0, -t - 2, fz, front_x1, -2, fz + front_h)
        where = f"Section {index + 1}: " if spec.sections else ""
        notes.append(
            f"{where}{bay.drawers} drawer box{'es' if bay.drawers > 1 else ''} {box_w:g} wide x {box_d:g} deep for "
            f"side-mounted telescopic channels ({SLIDE_CLEARANCE:g} mm clearance each side), with a {bt:g} mm bottom fixed underneath."
            + ((" Drawer fronts cover the whole front." if len(bays) == 1 else " Drawer fronts cover that section.") if external
               else "" if spec.sections else " The drawers are internal, at the bottom of the first bay.")
        )

    shelf_total, number = sum(len(bay.heights) for bay in bays), 0
    for bay in bays:
        for height in bay.heights:
            number += 1
            z = p + t + height
            add(
                "Shelf" if shelf_total == 1 else f"Shelf {number}",
                bay.x, SHELF_SETBACK, z, bay.x + bay.width, d - bt, z + t,
            )

    left, right = spec.blind_left, w - spec.blind_right
    if left or right < w:
        if external:
            raise ValueError("A corner unit cannot have outside drawers. Use shutters.")
        # Only the strip next to the shutters shows, so the whole hidden front is not boarded up.
        if left:
            add("Corner panel", max(DOOR_GAP, left - CORNER_PANEL), -t - 2, p + DOOR_GAP, left, -2, h - DOOR_GAP)
        if right < w:
            add("Corner panel 2" if left else "Corner panel", right, -t - 2, p + DOOR_GAP, min(w - DOOR_GAP, right + CORNER_PANEL), -2, h - DOOR_GAP)
    if spec.shutters:
        door_w = math.floor((right - left - DOOR_GAP * (spec.shutters + 1)) / spec.shutters)
        if door_w < 100:
            raise ValueError("Too many shutters for this width.")
        for i in range(spec.shutters):
            x = left + DOOR_GAP + i * (door_w + DOOR_GAP)
            add(
                "Shutter" if spec.shutters == 1 else f"Shutter {i + 1}",
                x, -t - 2, p + DOOR_GAP, x + door_w, -2, h - DOOR_GAP,
            )

    notes.append(
        f"Carcass in {t:g} mm board with a {bt:g} mm back fitted between the sides. "
        f"{'Two rails replace the top, and the bottom sits' if spec.open_top else 'Top and bottom sit'} between the sides. Shelves are fixed, {SHELF_SETBACK:g} mm back from the front."
    )
    if spec.shutters:
        notes.append(f"Shutters overlay the front with {DOOR_GAP:g} mm gaps.")
    if p > 0:
        notes.append(f"{p:g} mm skirting under the bottom panel.")
    return _with_cutouts(parts, spec.cutouts), tuple(notes)


def _with_cutouts(parts: list[Part], cuts: tuple[cutouts.Cutout, ...]) -> list[Part]:
    names = {part.name for part in parts}
    for cut in cuts:
        if cut.board not in names:
            raise ValueError(f"There is a cutout in {cut.board}, which this unit no longer has. Remove the cutout or choose another board.")
    done = []
    for part in parts:
        own = [cut for cut in cuts if cut.board == part.name]
        if own:
            cutouts.check(part.name, part.box, own)
        done.append(replace(part, cutouts=tuple(own)) if own else part)
    return done


def rails_of(spec: FurnitureSpec) -> list[dict[str, Any]]:
    """Each hanging rail: its length and the middle of its left end. It is hardware, not a board."""
    inside = spec.depth - spec.back_thickness
    y = inside - RAIL_FROM_BACK if inside >= 2 * RAIL_FROM_BACK - 60 else inside / 2
    return [
        {"length": round(bay.width, 1), "start": [round(bay.x, 1), round(y, 1), round(spec.plinth + spec.thickness + rail, 1)]}
        for bay in plan_bays(spec)[0] for rail in bay.rails
    ]


def hinges_for_height(height: float) -> int:
    """Hinges on one shutter of this height in mm."""
    return 2 if height <= 900 else 3 if height <= 1600 else 4 if height <= 2100 else 5


def hardware_for(parts: list[Part]) -> list[dict[str, Any]]:
    """Suggested hardware counts, read off the generated parts."""
    hinges = 0
    for part in parts:
        if part.name.startswith("Shutter"):
            height = part.length
            hinges += hinges_for_height(height)
    channels: dict[float, int] = {}
    for part in parts:
        if part.name.endswith(" side L"):
            depth = max(part.length, part.width)
            channels[depth] = channels.get(depth, 0) + 1
    items: list[dict[str, Any]] = []
    if hinges:
        items.append({"item": "Hinges", "quantity": hinges})
    for depth, pairs in sorted(channels.items()):
        items.append({"item": f"Drawer channels {depth:g} mm (pairs)", "quantity": pairs})
    return items


def to_obj(parts: list[Part], title: str = "furniture") -> str:
    """Write the parts as an assembled OBJ model in mm, one named solid each."""
    return solids_obj([(part.name, *solid(part)) for part in parts], title)


Solid = tuple[list[tuple[float, float, float]], list[tuple[int, ...]]]


def solid(part: Part) -> Solid:
    """(points, faces counted from 0) of one board."""
    if part.cutouts:
        return cutouts.mesh(part.box, list(part.cutouts))
    x0, y0, z0, x1, y1, z1 = part.box
    return [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def solids_obj(solids: list[tuple[str, list, list]], title: str) -> str:
    lines = [f"# {title}", "# Generated from a description. Units: millimetres."]
    base = 1
    for name, points, faces in solids:
        lines.append(f"o {name}")
        lines += [f"v {x:.3f} {y:.3f} {z:.3f}" for x, y, z in points]
        lines += ["f " + " ".join(str(base + i) for i in face) for face in faces]
        base += len(points)
    return "\n".join(lines) + "\n"


def describe_to_model(
    description: str,
    thickness: float = 18.0,
    llm_extract: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Description -> {filename, obj, parts, notes, spec}. Raises ValueError on bad input."""
    spec = parse_spec(description, thickness=thickness, llm_extract=llm_extract)
    return model_from_spec(spec)


_DESIGN_SIZES = {"width": "width", "height": "height", "depth": "depth", "thickness": "board thickness", "plinth": "skirting"}
_DESIGN_COUNTS = {"shelves": "shelves", "shutters": "shutters", "drawers": "drawers", "partitions": "partitions"}


def spec_from_design(raw: Any) -> FurnitureSpec:
    """Read the design screen's fields into a spec. Raises ValueError, in plain language.

    Unlike `clean_params`, nothing is dropped quietly: a person chose every value,
    so a wrong one is reported.
    """
    if not isinstance(raw, dict):
        raise ValueError("The design is not valid.")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise ValueError("Choose what you are designing.")
    values: dict[str, Any] = {"kind": kind, "plinth": DEFAULT_PLINTH.get(kind, 0.0)}
    for key, label in _DESIGN_SIZES.items():
        value = raw.get(key)
        if value is None:
            if key in ("width", "height", "depth"):
                raise ValueError(f"Give the {label} in mm.")
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError(f"The {label} must be a number in mm.")
        values[key] = float(value)
    for key, label in _DESIGN_COUNTS.items():
        value = raw.get(key)
        if value is None:
            continue   # no partitions given means the layout rules decide
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value < 0 or value != int(value):
            raise ValueError(f"The number of {label} must be a whole number.")
        values[key] = int(value)
    sections = _read_sections(raw.get("sections"))
    if sections:
        values |= {
            "sections": sections, "partitions": len(sections) - 1,
            "drawers": sum(s.drawers for s in sections), "shelves": sum(s.shelves for s in sections),
        }
    values["cutouts"] = cutouts.parse(raw.get("cutouts"))
    values["open_top"] = raw.get("open_top") is True
    for key in ("blind_left", "blind_right"):
        value = raw.get(key) or 0
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError("The hidden part of a corner unit must be a number in mm.")
        values[key] = float(value)
    spec = FurnitureSpec(**values)
    validate_spec(spec)
    if spec.blind_left + spec.blind_right > spec.width - 200:
        raise ValueError("This corner unit leaves too little room for a shutter. Make it wider.")
    if 0 < spec.plinth < MIN_SKIRTING:
        raise ValueError(f"Make the skirting at least {MIN_SKIRTING:g} mm, or 0 for none.")
    count = (spec.partitions if spec.partitions is not None else _auto_partitions(spec.width - 2 * spec.thickness)) + 1
    if not spec.sections and _external_drawers(spec) and count > 1:
        # All the drawers would land in the first section, which is rarely what is meant.
        raise ValueError("Drawers without shutters need one section. Set sections to 1, make the unit narrower, or arrange each section yourself.")
    return spec


def _read_sections(raw: Any) -> tuple[Section, ...]:
    if raw is None or raw == [] or raw == ():
        return ()
    if not isinstance(raw, (list, tuple)) or len(raw) > 11:
        raise ValueError("A unit can have at most 11 sections.")

    def number(value: Any, what: str, whole: bool = False) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or (whole and value != int(value)):
            raise ValueError(f"{what} must be a {'whole number' if whole else 'number in mm'}.")
        return float(value)

    found = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Section {i} is not valid.")
        drawers = int(number(item.get("drawers", 0), f"The drawers in section {i}", whole=True))
        shelves = int(number(item.get("shelves", 0), f"The shelves in section {i}", whole=True))
        if drawers > 12 or shelves > 40:
            raise ValueError(f"Section {i} has more shelves or drawers than we can lay out.")
        heights = item.get("heights")
        if heights is not None:
            if not isinstance(heights, (list, tuple)) or len(heights) != shelves:
                raise ValueError(f"Give a height for every shelf in section {i}.")
            heights = tuple(number(h, f"The shelf height in section {i}") for h in heights)
        rails = item.get("rails") or ()
        if not isinstance(rails, (list, tuple)) or len(rails) > 2:
            raise ValueError(f"Section {i} can have at most 2 hanging rails.")
        rails = tuple(sorted(number(r, f"The rail height in section {i}") for r in rails))
        width = item.get("width")
        found.append(Section(None if width is None else number(width, f"The width of section {i}"), drawers, shelves, heights, rails))
    return tuple(found)


def part_payload(part: Part) -> dict[str, Any]:
    """One board for the design screen."""
    face = cutouts.face_of(part.box)
    return {
        "name": part.name, "length": part.length, "width": part.width, "thickness": part.thickness, "box": list(part.box),
        "face": [round(v, 1) for v in face.size], "edges": list(face.edges),
        "holes": [{"shape": c.shape, "box": cutouts.cutter_box(part.box, c)} for c in part.cutouts],
    }


def model_from_spec(spec: FurnitureSpec, sheet: tuple[float, float] = STANDARD_SHEET) -> dict[str, Any]:
    """Spec -> {filename, obj, parts, notes, hardware, spec, too_big}. Raises ValueError when it cannot be built."""
    parts, notes = build_parts(spec, sheet)
    rails = rails_of(spec)
    hardware = hardware_for(parts) + [
        {"item": f"Hanging rail {length:g} mm", "quantity": count} for length, count in sorted(Counter(round(r["length"]) for r in rails).items())
    ]
    title = f"{spec.kind.replace('_', ' ').capitalize()} {spec.height:g} x {spec.width:g} x {spec.depth:g}"
    return {
        "filename": re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") + ".obj",
        "title": title,
        "obj": to_obj(parts, title),
        "parts": [part_payload(q) for q in parts],
        # What each section came out as, so the screen can start arranging from it.
        "sections": [
            {"width": round(b.width, 1), "drawers": b.drawers, "shelves": len(b.heights), "heights": [round(v, 1) for v in b.heights], "rails": list(b.rails)}
            for b in plan_bays(spec)[0]
        ],
        "notes": list(notes) + (
            ["Suggested hardware: " + ", ".join(f"{h['quantity']} x {h['item']}" for h in hardware) + "."]
            if hardware else []
        ),
        "hardware": hardware,
        "rails": rails,
        "too_big": [p.name for p in too_big_for(parts, sheet)],
        "spec": {key: value for key, value in asdict(spec).items() if key != "notes"},
    }
