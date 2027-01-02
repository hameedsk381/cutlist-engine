"""A whole kitchen as one design: cabinets along one to three walls, built as one model.

Every cabinet is an ordinary `FurnitureSpec`, so its boards follow the same carcass
rules as a cabinet designed alone. This module only stands them in the room, names
their boards ("B3: Left side") and refuses two cabinets in the same place.

The room is seen from inside, facing the back wall. Distances along a wall run from
its left end as you face that wall, so the left wall ends, and the right wall starts,
at the back. Room axes: x to the right, y towards the back wall, z up.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Callable

from .furniture import (
    DOOR_GAP, STANDARD_SHEET, FurnitureSpec, Part, build_parts, hardware_for, part_payload, solid, solids_obj, spec_from_design, too_big_for,
)

WALLS = ("left", "back", "right")
LAYOUTS = ({"back"}, {"left", "back"}, {"back", "right"}, {"left", "right"}, {"left", "back", "right"})
ROLES = {
    "base": "base_cabinet", "corner": "base_cabinet", "sink": "base_cabinet", "hob": "base_cabinet",
    "wall": "wall_cabinet", "wall_corner": "wall_cabinet", "tall": "tall_unit",
}
SPACES = ("fridge", "dishwasher")
COUNTER_DEPTH = 600.0
SLAB = 20.0                # stone counter top (Design Cafe: 18 to 20 mm is common)
MAX_UNITS = 60
MIN_WALL, MAX_WALL = 900.0, 8000.0

Point3 = tuple[float, float, float]


@dataclass(frozen=True)
class Unit:
    name: str
    role: str
    wall: str
    at: float
    z: float
    spec: FurnitureSpec
    strip_left: float = 0.0      # filler strip standing beside the unit, in a corner
    strip_right: float = 0.0


@dataclass(frozen=True)
class Space:
    """Room left for an appliance."""
    what: str
    wall: str
    at: float
    width: float


@dataclass(frozen=True)
class Kitchen:
    thickness: float
    walls: dict[str, float]
    room_width: float
    counter: float               # top of the counter from the floor
    units: tuple[Unit, ...]
    spaces: tuple[Space, ...]
    sink: float                  # widths of the appliances, for the picture
    hob: float
    chimney: float
    window: Space | None
    brief: dict[str, Any] | None

    @property
    def back_y(self) -> float:
        return max([self.walls.get("left", 0.0), self.walls.get("right", 0.0), COUNTER_DEPTH])


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _number(raw: dict[str, Any], key: str, what: str, low: float, high: float, default: float | None = None) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Give the {what} in mm.")
    if not low <= value <= high:
        raise ValueError(f"The {what} must be from {low:g} to {high:g} mm.")
    return float(value)


def read_walls(raw: dict[str, Any]) -> tuple[dict[str, float], float]:
    """(length of each wall with cabinets, width of the room)."""
    given = raw.get("walls")
    if not isinstance(given, dict):
        raise ValueError("Give the length of each wall with cabinets.")
    walls = {name: _number(given, name, f"length of the {name} wall", MIN_WALL, MAX_WALL) for name in WALLS if given.get(name) is not None}
    if set(walls) not in LAYOUTS:
        raise ValueError("Choose the walls: the back wall, a corner, two facing walls, or all three.")
    if "back" in walls:
        return walls, walls["back"]
    return walls, _number(raw, "room_width", "distance between the two walls", 1500, MAX_WALL)


def is_kitchen(raw: Any) -> bool:
    return isinstance(raw, dict) and raw.get("kind") == "kitchen"


def read(raw: dict[str, Any]) -> Kitchen:
    """Check a kitchen sent by the design screen. Raises ValueError in plain language."""
    walls, width = read_walls(raw)
    thickness = _number(raw, "thickness", "board thickness", 3, 40, 18.0)
    if thickness != _number(raw, "planned_thickness", "board thickness", 3, 40, thickness):
        raise ValueError("The board thickness has changed, and the corners depend on it. Plan the kitchen again.")
    rows = raw.get("units")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Plan the kitchen first.")
    if len(rows) > MAX_UNITS:
        raise ValueError(f"A kitchen can have at most {MAX_UNITS} cabinets.")
    units: list[Unit] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("role") not in ROLES or row.get("wall") not in walls:
            raise ValueError("One of the cabinets is not valid. Plan the kitchen again.")
        name = str(row.get("name") or "")
        if not re.fullmatch(r"[A-Z]\d{1,2}", name) or name in {u.name for u in units}:
            raise ValueError("Each cabinet needs its own short name, like B1.")
        try:
            at = _number(row, "at", "place along the wall", 0, MAX_WALL)
            spec = spec_from_design({**row, "kind": ROLES[row["role"]], "thickness": thickness, "sections": None})
            units.append(Unit(
                name, row["role"], row["wall"], at, _number(row, "z", "height from the floor", 0, 3000, 0.0), spec,
                _number(row, "strip_left", "corner strip", 0, 300, 0.0), _number(row, "strip_right", "corner strip", 0, 300, 0.0),
            ))
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
    spaces = []
    for row in raw.get("spaces") or []:
        if not isinstance(row, dict) or row.get("what") not in SPACES or row.get("wall") not in walls or len(spaces) >= 4:
            raise ValueError("The space for an appliance is not valid. Plan the kitchen again.")
        spaces.append(Space(row["what"], row["wall"], _number(row, "at", "place along the wall", 0, MAX_WALL), _number(row, "width", "width of the space", 300, 1500)))
    kitchen = Kitchen(
        thickness, walls, width, _number(raw, "counter", "counter height", 700, 1100, 860.0), tuple(units), tuple(spaces),
        _number(raw, "sink", "sink width", 300, 1000, 600.0), _number(raw, "hob", "hob width", 300, 1000, 600.0),
        _number(raw, "chimney", "chimney width", 300, 1200, 600.0), read_window(raw.get("window"), walls),
        raw.get("brief") if isinstance(raw.get("brief"), dict) else None,
    )
    _check_places(kitchen)
    return kitchen


def read_window(raw: Any, walls: dict[str, float]) -> Space | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("wall") not in walls:
        raise ValueError("Say which wall the window is on.")
    at, width = _number(raw, "at", "distance to the window", 0, MAX_WALL), _number(raw, "width", "window width", 200, MAX_WALL)
    if at + width > walls[raw["wall"]] + 0.5:
        raise ValueError("The window goes past the end of its wall.")
    return Space("window", raw["wall"], at, width)


def _check_places(k: Kitchen) -> None:
    front = k.thickness + 2
    taken: list[tuple[str, list[float]]] = []
    for name, wall, at, width, box in [
        *((u.name, u.wall, u.at, u.spec.width, (0, -front, u.z, u.spec.width, u.spec.depth, u.z + u.spec.height)) for u in k.units),
        *((f"the {s.what}", s.wall, s.at, s.width, (0, 0, 0, s.width, 560.0, 800.0)) for s in k.spaces),
    ]:
        if at + width > k.walls[wall] + 0.5:
            raise ValueError(f"{name[0].upper()}{name[1:]} goes past the end of the {wall} wall.")
        here = _turn_box(box, _stand(k, wall, at, 560.0 if name.startswith("the ") else box[4]))
        for other, there in taken:
            if all(here[i] < there[i + 3] - 0.5 and there[i] < here[i + 3] - 0.5 for i in range(3)):
                raise ValueError(f"{name[0].upper()}{name[1:]} and {other} are in the same place. Plan the kitchen again.")
        taken.append((name, here))


def to_dict(k: Kitchen) -> dict[str, Any]:
    """What is saved with the project, and opened again on the design screen."""
    def unit(u: Unit) -> dict[str, Any]:
        s = u.spec
        return {
            "name": u.name, "role": u.role, "wall": u.wall, "at": u.at, "z": u.z, "width": s.width, "height": s.height, "depth": s.depth,
            "plinth": s.plinth, "shutters": s.shutters, "drawers": s.drawers, "shelves": s.shelves, "partitions": s.partitions,
            "open_top": s.open_top, "blind_left": s.blind_left, "blind_right": s.blind_right, "strip_left": u.strip_left, "strip_right": u.strip_right,
        }
    return {
        "kind": "kitchen", "thickness": k.thickness, "planned_thickness": k.thickness, "walls": k.walls, "room_width": k.room_width, "counter": k.counter,
        "sink": k.sink, "hob": k.hob, "chimney": k.chimney, "window": asdict(k.window) if k.window else None,
        "units": [unit(u) for u in k.units], "spaces": [asdict(s) for s in k.spaces], "brief": _clean_brief(k.brief),
    }


def _clean_brief(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Kept so the answers are still there when the kitchen is opened again."""
    from .skills.kitchen import read_brief

    try:
        return asdict(read_brief(raw)) if raw else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------

def _stand(k: Kitchen, wall: str, at: float, depth: float) -> Callable[[float, float, float], Point3]:
    """Turns a cabinet's own (across, front to back, up) into the room's axes."""
    back = k.back_y
    if wall == "left":
        start = back - k.walls["left"] + at
        return lambda u, v, z: (depth - v, start + u, z)
    if wall == "right":
        return lambda u, v, z: (k.room_width - depth + v, back - at - u, z)
    return lambda u, v, z: (at + u, back - depth + v, z)


def _turn_box(box: Any, place: Callable[[float, float, float], Point3]) -> list[float]:
    a, b = place(*box[:3]), place(*box[3:])
    return [min(p) for p in zip(a, b)] + [max(p) for p in zip(a, b)]


def _strips(u: Unit, t: float) -> list[Part]:
    """Filler strips in a corner, so a drawer or handle clears the units round it."""
    s, found = u.spec, []
    for width, x in ((u.strip_left, -u.strip_left), (u.strip_right, s.width)):
        if width:
            z0, z1 = s.plinth + DOOR_GAP, s.height - DOOR_GAP
            size = sorted((width, z1 - z0, t), reverse=True)
            found.append(Part("Corner strip 2" if found else "Corner strip", round(size[0], 1), round(size[1], 1), size[2], (x, -t - 2, z0, x + width, -2, z1)))
    return found


def unit_parts(k: Kitchen, sheet: tuple[float, float] = STANDARD_SHEET) -> list[tuple[Unit, list[Part], tuple[str, ...]]]:
    """Each cabinet's boards as if it stood alone, with the boards named after it."""
    done = []
    for u in k.units:
        try:
            parts, notes = build_parts(u.spec, sheet)
        except ValueError as exc:
            raise ValueError(f"{u.name}: {exc}") from exc
        done.append((u, [Part(f"{u.name}: {q.name}", q.length, q.width, q.thickness, q.box, q.cutouts) for q in (*parts, *_strips(u, k.thickness))], notes))
    return done


def model(k: Kitchen, sheet: tuple[float, float] = STANDARD_SHEET) -> dict[str, Any]:
    """Same shape as `furniture.model_from_spec`, for the whole kitchen."""
    solids, payload, every, counts = [], [], [], Counter()
    for u, parts, _ in unit_parts(k, sheet):
        stand = _stand(k, u.wall, u.at, u.spec.depth)

        def place(x: float, y: float, z: float, stand=stand, up=u.z) -> Point3:
            return stand(x, y, z + up)

        for q in parts:
            points, faces = solid(q)
            solids.append((q.name, [place(*p) for p in points], faces))
            shown = part_payload(q)
            payload.append({**shown, "box": _turn_box(q.box, place), "holes": [{**h, "box": _turn_box(h["box"], place)} for h in shown["holes"]]})
        every += parts
        for h in hardware_for([Part(q.name.split(": ", 1)[1], q.length, q.width, q.thickness) for q in parts]):
            counts[h["item"]] += h["quantity"]
    hardware = [{"item": item, "quantity": n} for item, n in counts.items()]
    length = counter_length(k)
    notes = [
        f"{len(k.units)} cabinets in {k.thickness:g} mm board. B is a base unit, W a wall unit and T a tall unit, numbered from the left.",
        f"Counter top: about {length / 1000:.1f} m, {COUNTER_DEPTH:g} mm deep, measured along the walls. Its top is {k.counter:g} mm from the floor with a {SLAB:g} mm slab. It is not in the cutting plan.",
        "Sink and hob units have two rails instead of a top. Cut the holes for pipes, gas and wiring on site.",
        "Drawers use side-mounted telescopic channels. Shelves are fixed.",
    ]
    if any(u.strip_left or u.strip_right for u in k.units):
        notes.append("Fix each corner strip to the side of its cabinet with a batten, after the cabinets are in place.")
    if hardware:
        notes.append("Suggested hardware: " + ", ".join(f"{h['quantity']} x {h['item']}" for h in hardware) + ".")
    title = "Kitchen " + " x ".join(f"{k.walls[w]:g}" for w in WALLS if w in k.walls)
    return {
        "filename": re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") + ".obj", "title": title, "obj": solids_obj(solids, title),
        "parts": payload, "notes": notes, "hardware": hardware, "rails": [], "sections": [], "props": props(k),
        "too_big": [q.name for q in too_big_for(every, sheet)], "spec": to_dict(k), "counter_length": round(length),
    }


def corners(walls: dict[str, float]) -> list[tuple[str, str]]:
    return [pair for pair in (("left", "back"), ("back", "right")) if pair[0] in walls and pair[1] in walls]


def counter_spans(k: Kitchen) -> dict[str, tuple[float, float]]:
    """Where the counter top runs along each wall. The corner belongs to the wall before it."""
    spans = {}
    for wall, length in k.walls.items():
        ends = [(u.at, u.at + u.spec.width) for u in k.units if u.wall == wall and u.role in ("base", "corner", "sink", "hob")]
        ends += [(s.at, s.at + s.width) for s in k.spaces if s.wall == wall and s.what == "dishwasher"]
        pairs = corners(k.walls)
        if not ends:
            continue
        low, high = min(a for a, _ in ends), max(b for _, b in ends)
        spans[wall] = (
            COUNTER_DEPTH if any(wall == after for _, after in pairs) else low,
            length if any(wall == before for before, _ in pairs) else high,
        )
    return spans


def counter_length(k: Kitchen) -> float:
    return sum(high - low for low, high in counter_spans(k).values())


def fronts(k: Kitchen) -> list[dict[str, Any]]:
    """Front area that shows, by kind of cabinet, for quotes per sq ft. Hidden corner fronts are left out."""
    rows: dict[tuple[str, float], float] = {}
    for u in k.units:
        name = "Wall units" if u.role.startswith("wall") else "Tall units" if u.role == "tall" else "Base units"
        seen = u.spec.width - u.spec.blind_left - u.spec.blind_right + u.strip_left + u.strip_right
        rows[name, u.spec.height] = rows.get((name, u.spec.height), 0.0) + seen
    return [{"name": name, "width": round(width), "height": round(height)} for (name, height), width in rows.items()]


def props(k: Kitchen) -> list[dict[str, Any]]:
    """The counter top and appliances, so the picture reads as a kitchen. None of it is cut."""
    found: list[dict[str, Any]] = []

    def add(what: str, wall: str, at: float, width: float, depth: float, low: float, high: float, off: float = 0.0) -> None:
        found.append({"what": what, "box": [round(v, 1) for v in _turn_box((0, 0, low, width, depth, high), _stand(k, wall, at, depth + off))]})

    for wall, (low, high) in counter_spans(k).items():
        add("counter", wall, low, high - low, COUNTER_DEPTH, k.counter - SLAB, k.counter)
    for s in k.spaces:
        if s.what == "fridge":
            add("fridge", s.wall, s.at + 25, s.width - 50, 650, 10, 1750, 25)
        else:
            add("dishwasher", s.wall, s.at + 2, s.width - 4, 560, 10, k.counter - SLAB - 5)
    for u in k.units:
        middle = u.at + u.spec.width / 2
        if u.role == "sink":
            add("sink", u.wall, middle - k.sink / 2, k.sink, 420, k.counter, k.counter + 3, 90)
        if u.role == "hob":
            add("hob", u.wall, middle - k.hob / 2, k.hob, 480, k.counter, k.counter + 12, 60)
            add("chimney", u.wall, middle - k.chimney / 2, k.chimney, 480, k.counter + 700, k.counter + 760)
    if k.window:
        add("window", k.window.wall, k.window.at, k.window.width, 15, 1100, 2100, -16)
    return found


def floor_plan(k: Kitchen) -> dict[str, Any]:
    """The kitchen from above, for the drawing beside the 3D view."""
    def flat(wall: str, at: float, width: float, depth: float) -> list[float]:
        x0, y0, _, x1, y1, _ = _turn_box((0, 0, 0, width, depth, 0), _stand(k, wall, at, depth))
        return [round(v, 1) for v in (x0, k.back_y - y1, x1 - x0, y1 - y0)]     # top left corner, with the back wall at the top

    return {
        "width": k.room_width, "depth": k.back_y,
        "walls": [{"wall": w, "length": length, "box": flat(w, 0, length, 0)} for w, length in k.walls.items()],
        "items": [
            *({"name": u.name, "role": u.role, "width": u.spec.width, "box": flat(u.wall, u.at, u.spec.width, u.spec.depth)} for u in k.units),
            *({"name": "", "role": s.what, "width": s.width, "box": flat(s.wall, s.at, s.width, 560.0)} for s in k.spaces),
        ],
        "window": flat(k.window.wall, k.window.at, k.window.width, 0) if k.window else None,
    }
