"""Holes and notches in designed boards: sinks, hobs, pipes, sockets.

A cutout is placed the way a carpenter measures it: from two edges of one board.
Which edges depends on how the board stands (see `face_of`). A cutout that
reaches an edge is a notch. `mesh` turns a board and its cutouts into a closed
solid, so the plan, DXF and G-code follow the real shape.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

MAX_CUTOUTS = 20
MIN_SIZE = 10.0
MIN_STRIP = 10.0      # board left between a cutout and an edge, or between two cutouts
MAX_REMOVED = 0.6     # more than this and it is a frame, not a board
ROUND_STEPS = 48

Box = tuple[float, float, float, float, float, float]
Point = tuple[float, float]


@dataclass(frozen=True)
class Cutout:
    board: str
    shape: str            # "rect" or "round"
    width: float          # the diameter when round
    height: float
    left: float           # from the first edge named by `face_of`
    bottom: float         # from the second


@dataclass(frozen=True)
class Face:
    u: int                # axis the first distance runs along (0 across, 1 front to back, 2 up)
    v: int
    n: int                # through the thickness
    edges: tuple[str, str]
    size: tuple[float, float]


def face_of(box: Box) -> Face:
    extent = [box[i + 3] - box[i] for i in range(3)]
    n = extent.index(min(extent))
    u, v, edges = {
        2: (0, 1, ("left", "front")),     # lying flat: top, bottom, shelf
        0: (1, 2, ("front", "bottom")),   # side or partition
        1: (0, 2, ("left", "bottom")),    # back, shutter, drawer front
    }[n]
    return Face(u, v, n, edges, (extent[u], extent[v]))


def parse(raw: Any) -> tuple[Cutout, ...]:
    """Read cutouts sent by the design screen. Raises ValueError in plain language."""
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)) or len(raw) > MAX_CUTOUTS:
        raise ValueError(f"A unit can have at most {MAX_CUTOUTS} cutouts.")
    found = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("board"), str) or item.get("shape") not in ("rect", "round"):
            raise ValueError("A cutout is not valid.")
        name = item["board"][:80]
        values = {}
        for key in ("width", "height", "left", "bottom"):
            value = item.get("width") if key == "height" and item["shape"] == "round" else item.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"Give every size of the cutout in {name} in mm.")
            values[key] = float(value)
        found.append(Cutout(name, item["shape"], **values))
    return tuple(found)


def check(board: str, box: Box, cutouts: list[Cutout]) -> None:
    """Refuse a cutout that misses the board, leaves a sliver or cuts the board in two."""
    face = face_of(box)
    across, up = face.size
    first, second = face.edges
    removed = 0.0
    for c in cutouts:
        if c.width < MIN_SIZE or c.height < MIN_SIZE:
            raise ValueError(f"A cutout in {board} is too small. Make it at least {MIN_SIZE:g} mm.")
        margins = [c.left, across - c.left - c.width, c.bottom, up - c.bottom - c.height]
        if min(margins) < -0.01:
            raise ValueError(
                f"The cutout in {board} goes past the edge. The board is {across:g} × {up:g} mm, measured from the {first} and the {second}."
            )
        at_edge = [m <= 0.01 for m in margins]
        if (at_edge[0] and at_edge[1]) or (at_edge[2] and at_edge[3]):
            raise ValueError(f"The cutout in {board} goes right across it. Make the board smaller instead.")
        if c.shape == "round" and any(at_edge):
            raise ValueError(f"Keep the round hole in {board} at least {MIN_STRIP:g} mm from every edge.")
        if any(not edge and m < MIN_STRIP for edge, m in zip(at_edge, margins)):
            raise ValueError(
                f"The cutout in {board} leaves a strip thinner than {MIN_STRIP:g} mm at the edge, which will break. Move it, or take it right to the edge."
            )
        removed += c.width * c.height * (math.pi / 4 if c.shape == "round" else 1.0)
    for i, a in enumerate(cutouts):
        for b in cutouts[i + 1:]:
            gap = max(b.left - a.left - a.width, a.left - b.left - b.width, b.bottom - a.bottom - a.height, a.bottom - b.bottom - b.height)
            if gap < MIN_STRIP - 0.01:
                raise ValueError(f"Two cutouts in {board} are too close. Leave at least {MIN_STRIP:g} mm between them.")
    if removed > MAX_REMOVED * across * up:
        raise ValueError(f"The cutouts take away too much of {board}.")


def describe(box: Box, cutouts: tuple[Cutout, ...]) -> list[dict[str, Any]]:
    """What a carpenter needs to mark each cutout by hand, on the finished board."""
    first, second = face_of(box).edges
    return [
        {"shape": c.shape, "width": c.width, "height": c.height, "from": [[first, c.left], [second, c.bottom]]} for c in cutouts
    ]


def cutter_box(box: Box, c: Cutout) -> list[float]:
    """The space a cutout takes out of its board, in the unit's coordinates."""
    face = face_of(box)
    out = list(box)
    out[face.u], out[face.u + 3] = box[face.u] + c.left, box[face.u] + c.left + c.width
    out[face.v], out[face.v + 3] = box[face.v] + c.bottom, box[face.v] + c.bottom + c.height
    return out


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------


def outline(width: float, height: float, cutouts: list[Cutout]) -> tuple[list[Point], list[list[Point]]]:
    """(outer edge anticlockwise, holes clockwise). Cutouts must have passed `check`."""
    notches: dict[str, list[Cutout]] = {k: [] for k in ("bl", "br", "tr", "tl", "b", "r", "t", "l")}
    holes: list[list[Point]] = []
    for c in cutouts:
        left, right = c.left <= 0.01, width - c.left - c.width <= 0.01
        low, high = c.bottom <= 0.01, height - c.bottom - c.height <= 0.01
        side = ("b" if low else "t" if high else "") + ("l" if left else "r" if right else "")
        if side:
            notches[side].append(c)
        elif c.shape == "round":
            r, cx, cy = c.width / 2, c.left + c.width / 2, c.bottom + c.height / 2
            holes.append([
                (cx + r * math.cos(-2 * math.pi * i / ROUND_STEPS), cy + r * math.sin(-2 * math.pi * i / ROUND_STEPS))
                for i in range(ROUND_STEPS)
            ])
        else:
            x0, y0, x1, y1 = c.left, c.bottom, c.left + c.width, c.bottom + c.height
            holes.append([(x0, y0), (x0, y1), (x1, y1), (x1, y0)])

    points: list[Point] = []
    corner = notches["bl"]
    points += [(corner[0].width, corner[0].height), (corner[0].width, 0.0)] if corner else [(0.0, 0.0)]
    for c in sorted(notches["b"], key=lambda c: c.left):
        points += [(c.left, 0.0), (c.left, c.height), (c.left + c.width, c.height), (c.left + c.width, 0.0)]
    corner = notches["br"]
    points += [(width - corner[0].width, 0.0), (width - corner[0].width, corner[0].height), (width, corner[0].height)] if corner else [(width, 0.0)]
    for c in sorted(notches["r"], key=lambda c: c.bottom):
        points += [(width, c.bottom), (width - c.width, c.bottom), (width - c.width, c.bottom + c.height), (width, c.bottom + c.height)]
    corner = notches["tr"]
    points += [(width, height - corner[0].height), (width - corner[0].width, height - corner[0].height), (width - corner[0].width, height)] if corner else [(width, height)]
    for c in sorted(notches["t"], key=lambda c: -c.left):
        points += [(c.left + c.width, height), (c.left + c.width, height - c.height), (c.left, height - c.height), (c.left, height)]
    corner = notches["tl"]
    points += [(corner[0].width, height), (corner[0].width, height - corner[0].height), (0.0, height - corner[0].height)] if corner else [(0.0, height)]
    for c in sorted(notches["l"], key=lambda c: -c.bottom):
        points += [(0.0, c.bottom + c.height), (c.width, c.bottom + c.height), (c.width, c.bottom), (0.0, c.bottom)]
    if notches["bl"]:
        points.append((0.0, notches["bl"][0].height))
    return points, holes


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(a: Point, b: Point, p: Point) -> bool:
    return (abs(_cross(a, b, p)) < 1e-6 and min(a[0], b[0]) - 1e-9 <= p[0] <= max(a[0], b[0]) + 1e-9
            and min(a[1], b[1]) - 1e-9 <= p[1] <= max(a[1], b[1]) + 1e-9)


def _blocked(a: Point, b: Point, loops: list[list[Point]]) -> bool:
    """Whether the line a-b touches any edge other than at a or b."""
    for loop in loops:
        for c, d in zip(loop, [*loop[1:], loop[0]]):
            if any(p not in (a, b) and _on_segment(a, b, p) for p in (c, d)):
                return True
            if a in (c, d) or b in (c, d):
                continue
            if _cross(a, b, c) * _cross(a, b, d) < 0 and _cross(c, d, a) * _cross(c, d, b) < 0:
                return True
    return False


def triangulate(outer: list[Point], holes: list[list[Point]]) -> list[tuple[Point, Point, Point]]:
    """Ear clipping, with each hole first joined to the edge by a cut line. Adds no new points."""
    ring = list(outer)
    waiting = sorted(holes, key=lambda h: -max(p[0] for p in h))
    while waiting:
        hole = waiting.pop(0)
        start = max(range(len(hole)), key=lambda i: hole[i])
        loops = [ring, hole, *waiting]
        for i in sorted(range(len(ring)), key=lambda i: math.dist(ring[i], hole[start])):
            if not _blocked(ring[i], hole[start], loops) and _opens_into(ring, i, hole[start]):
                ring = ring[:i + 1] + hole[start:] + hole[:start + 1] + ring[i:]
                break
        else:
            raise ValueError("These cutouts are too close together to work out.")

    triangles = []
    while len(ring) > 3:
        for i in range(len(ring)):
            a, b, c = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
            if _cross(a, b, c) <= 1e-9:
                continue
            if any(p not in (a, b, c) and _cross(a, b, p) >= -1e-9 and _cross(b, c, p) >= -1e-9 and _cross(c, a, p) >= -1e-9 for p in ring):
                continue
            triangles.append((a, b, c))
            del ring[i]
            break
        else:
            raise ValueError("These cutouts are too close together to work out.")
    triangles.append((ring[0], ring[1], ring[2]))
    return triangles


def _opens_into(ring: list[Point], i: int, target: Point) -> bool:
    """Whether `target` lies on the inner side of the ring at corner i. A corner used by an
    earlier cut line appears twice, and only one of the two faces the target."""
    before, here, after = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
    if _cross(before, here, after) >= 0:
        return _cross(before, here, target) > 0 and _cross(here, after, target) > 0
    return _cross(before, here, target) > 0 or _cross(here, after, target) > 0


def mesh(box: Box, cutouts: list[Cutout]) -> tuple[list[tuple[float, float, float]], list[tuple[int, ...]]]:
    """(points, faces counted from 0) of the board with its cutouts, as one closed solid."""
    face = face_of(box)
    outer, holes = outline(*face.size, cutouts)
    flat: list[Point] = [p for loop in (outer, *holes) for p in loop]
    index = {p: i for i, p in enumerate(flat)}
    count = len(flat)

    def place(p: Point, depth: float) -> tuple[float, float, float]:
        out = [0.0, 0.0, 0.0]
        out[face.u], out[face.v], out[face.n] = box[face.u] + p[0], box[face.v] + p[1], depth
        return (out[0], out[1], out[2])

    points = [place(p, box[face.n]) for p in flat] + [place(p, box[face.n + 3]) for p in flat]
    faces: list[tuple[int, ...]] = []
    for a, b, c in triangulate(outer, holes):
        i, j, k = index[a], index[b], index[c]
        faces += [(k, j, i), (i + count, j + count, k + count)]
    for loop in (outer, *holes):
        for a, b in zip(loop, [*loop[1:], loop[0]]):
            i, j = index[a], index[b]
            faces.append((i, j, j + count, i + count))
    if face.n == 1:  # across, up and back is a left-handed set
        faces = [tuple(reversed(f)) for f in faces]
    return points, faces
