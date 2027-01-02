"""Material order list: what to buy for a plan, in whole sheets, metres and pieces.

The choices (laminate per part, names, spare sheets, hardware) are stored per
project in `config_json["order"]`. Quantities are always recomputed from the
latest plan, so a re-run keeps the order in step.

Board sheets come straight from the cutting plan, which already contains the
waste, so no percentage is added to them. Laminate is packed onto its own
sheets with the same packer. There are no prices here: a dealer gets the list.
"""
from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter
from typing import Any

from ..furniture import hinges_for_height
from ..models import Board
from ..nesting import optimize_cutting_layout

LAMINATE_KINDS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
"""One letter per laminated face: A is the main laminate, B the inner one. A whole home, where
each room can have its own, goes on from C."""
LAMINATE_SHEET = (2440.0, 1220.0)
LAMINATE_TRIM = 5.0
"""mm of laminate left over on every edge of a panel, trimmed flush after gluing."""
LAMINATE_KERF = 3.0
TAPE_EXTRA = 0.10
_LAMINATE_NAMES = {"A": "Main laminate", "B": "Inner laminate"}
_MAX_SPARE = 100
_MAX_HARDWARE = 100
_FT = 304.8


# ---------------------------------------------------------------------------
# Saved choices
# ---------------------------------------------------------------------------

def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _whole(value: Any, what: str, limit: int) -> int:
    try:
        number = float(value or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} must be a number.") from exc
    if not 0 <= number <= limit or number != int(number):
        raise ValueError(f"{what} must be a whole number from 0 to {limit}.")
    return int(number)


def _mapping(raw: dict, key: str) -> dict:
    value = raw.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > 5000:
        raise ValueError(f"'{key}' is not valid.")
    return value


def normalise_order(raw: Any) -> dict[str, Any]:
    """Validate the saved choices. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict):
        raise ValueError("The order list settings are not valid.")

    laminate = {}
    for board_id, choice in _mapping(raw, "laminate").items():
        if choice in ("", None):
            continue
        if not isinstance(choice, str) or not re.fullmatch("[A-Z]{1,2}", choice):
            raise ValueError("That laminate choice is not valid.")
        laminate[str(board_id)[:200]] = choice

    names = {str(k)[:100]: _text(v, 80) for k, v in _mapping(raw, "names").items()}
    spare = {str(k)[:100]: _whole(v, "Spare sheets", _MAX_SPARE) for k, v in _mapping(raw, "spare").items()}

    hardware = raw.get("hardware")
    if hardware is not None:
        if not isinstance(hardware, list) or len(hardware) > _MAX_HARDWARE:
            raise ValueError(f"The hardware list can have at most {_MAX_HARDWARE} lines.")
        lines = []
        for line in hardware:
            if not isinstance(line, dict):
                raise ValueError("A hardware line is not valid.")
            item = _text(line.get("item"), 80)
            quantity = _whole(line.get("quantity"), "The hardware quantity", 100_000)
            if item and quantity:
                lines.append({"item": item, "detail": _text(line.get("detail"), 80), "quantity": quantity})
        hardware = lines

    return {
        "laminate": laminate,
        "names": {k: v for k, v in names.items() if v},
        "spare": {k: v for k, v in spare.items() if v},
        "hardware": hardware,
    }


# ---------------------------------------------------------------------------
# Quantities
# ---------------------------------------------------------------------------

def _size_label(width: float, height: float) -> str:
    feet = [side / _FT for side in (width, height)]
    label = f"{width:g} x {height:g} mm"
    if all(abs(f - round(f)) < 0.02 for f in feet):
        label += f" ({round(feet[0])} x {round(feet[1])} ft)"
    return label


def _net_sheets(used_area: float, size: tuple[float, float] | None) -> float:
    """The parts' own area in sheets: nobody can cut them from less."""
    return round(used_area / (size[0] * size[1]), 4) if size else 0.0


def _boards_to_buy(summary: dict, settings: dict) -> list[dict[str, Any]]:
    thickness: dict[str, Counter] = {}
    for board in summary.get("boards") or []:
        thickness.setdefault(board["material"], Counter())[round(board["thickness"], 1)] += 1

    groups: dict[str, dict[str, Any]] = {}
    for sheet in summary.get("sheets") or []:
        key = sheet["material"]
        group = groups.setdefault(key, {"planned": 0, "from_offcuts": 0, "size": None, "used": 0.0})
        if sheet.get("is_offcut_stock"):
            group["from_offcuts"] += 1
        else:
            group["planned"] += 1
            group["size"] = (sheet["width"], sheet["height"])
            group["used"] += sheet.get("used_area") or 0.0

    rows = []
    for key, group in groups.items():
        common = thickness.get(key)
        mm = common.most_common(1)[0][0] if common else 0
        spare_key = f"board:{key}"
        spare = settings["spare"].get(spare_key, 0)
        # A named material keeps its name; the automatic ones ("default", "6mm") say nothing useful.
        fallback = f"{mm:g} mm board" + ("" if key in ("default", f"{mm:g}mm") else f" ({key})")
        name = settings["names"].get(spare_key) or fallback
        if mm and not re.search(rf"(?<![\d.]){re.escape(f'{mm:g}')}(?![\d.])", name):
            name = f"{mm:g} mm {name}"  # a brand alone would leave the dealer guessing the thickness
        rows.append({
            "key": spare_key,
            "name": name,
            "default_name": fallback,
            "thickness": mm,
            "size": _size_label(*group["size"]) if group["size"] else "",
            "planned": group["planned"],
            "spare": spare,
            "quantity": group["planned"] + spare,
            "from_offcuts": group["from_offcuts"],
            "sheet_mm": group["size"] or LAMINATE_SHEET,
            "net_sheets": _net_sheets(group["used"], group["size"]),
        })
    return sorted(rows, key=lambda r: -r["thickness"])


def _laminate_to_buy(summary: dict, settings: dict) -> tuple[list[dict[str, Any]], list[str]]:
    sheet_w, sheet_h = LAMINATE_SHEET
    faces: dict[str, list[Board]] = {}
    too_big: list[str] = []
    for board in summary.get("boards") or []:
        choice = settings["laminate"].get(board["id"])
        if not choice:
            continue
        length, width = board["length"], board["width"]
        locked = bool(board.get("grain_locked"))
        fits = (length <= sheet_w and width <= sheet_h) or (
            not locked and width <= sheet_w and length <= sheet_h
        )
        if not fits:
            too_big.append(board.get("label") or board["id"])
            continue
        # The trim allowance gives way when a panel is as long or wide as the laminate itself.
        turned = not (length <= sheet_w and width <= sheet_h)
        limit_l, limit_w = (sheet_h, sheet_w) if turned else (sheet_w, sheet_h)
        length = min(length + 2 * LAMINATE_TRIM, limit_l)
        width = min(width + 2 * LAMINATE_TRIM, limit_w)
        for number, kind in enumerate(choice):
            faces.setdefault(kind, []).append(Board(
                id=f"{board['id']}/{number}", length=length, width=width, thickness=1.0,
                area=length * width, contour=(), source_planes=("", ""), grain_locked=locked,
            ))

    rows = []
    for kind in sorted(faces):
        panels = faces[kind]
        layout = optimize_cutting_layout(panels, sheet_width=sheet_w, sheet_height=sheet_h, kerf=LAMINATE_KERF)
        key = f"laminate:{kind}"
        spare = settings["spare"].get(key, 0)
        rows.append({
            "key": key,
            "name": settings["names"].get(key) or _LAMINATE_NAMES.get(kind, f"Laminate {kind}"),
            "default_name": _LAMINATE_NAMES.get(kind, f"Laminate {kind}"),
            "size": _size_label(sheet_w, sheet_h),
            "planned": len(layout.sheets),
            "spare": spare,
            "quantity": len(layout.sheets) + spare,
            "faces": len(panels),
            "sheet_mm": LAMINATE_SHEET,
            "net_sheets": _net_sheets(sum(s.used_area for s in layout.sheets), LAMINATE_SHEET),
        })
    return rows, too_big


def _tape_to_buy(summary: dict) -> list[dict[str, Any]]:
    """Metres of tape, split by the board it goes on, because that decides the tape's width."""
    lengths: dict[tuple[float, float], float] = {}
    for board in summary.get("boards") or []:
        band = board.get("edge_band") or [0, 0, 0, 0]
        long_edge = board.get("finished_length") or board["length"]
        short_edge = board.get("finished_width") or board["width"]
        # top and bottom are the short edges, right and left the long ones
        for tape, edge in zip(band, (short_edge, long_edge, short_edge, long_edge)):
            if tape > 0:
                key = (round(board["thickness"], 1), tape)
                lengths[key] = lengths.get(key, 0.0) + edge
    return [
        {
            "board_thickness": board_mm, "thickness": tape, "planned_m": round(mm / 1000.0, 2),
            "quantity": math.ceil(round(mm / 1000.0 * (1 + TAPE_EXTRA), 6)),
        }
        for (board_mm, tape), mm in sorted(lengths.items(), reverse=True)
    ]


def suggested_hardware(summary: dict) -> list[dict[str, Any]]:
    """Hinges and drawer channels read off part names. A starting point, never a final count."""
    hinges = 0
    sides: Counter = Counter()
    in_home = bool(summary.get("home"))
    for board in summary.get("boards") or []:
        label = board.get("label") or ""
        if in_home:  # "Drawer unit: Left side" is a left side, not a drawer side
            label = label.split(": ", 1)[-1]
        words = set(label.lower().replace("_", " ").replace("-", " ").split())
        longest = max(
            board.get("finished_length") or board["length"], board.get("finished_width") or board["width"]
        )
        is_drawer = bool(words & {"drawer", "drawers"})
        if words & {"shutter", "shutters", "door", "doors"} and not is_drawer and "sliding" not in words:
            hinges += hinges_for_height(longest)
        if is_drawer and words & {"side", "sides"}:
            sides[round(longest)] += 1
    items = []
    if hinges:
        items.append({"item": "Hinges", "detail": "", "quantity": hinges})
    for depth, count in sorted(sides.items()):
        if count >= 2:
            items.append({"item": "Drawer channels (pairs)", "detail": f"{depth} mm", "quantity": count // 2})
    for length, count in sorted(Counter(round(r) for r in summary.get("rails") or []).items()):
        items.append({"item": "Hanging rail", "detail": f"{length} mm", "quantity": count})
    return items


def build_order(summary: dict[str, Any], settings: dict[str, Any] | None, project_name: str = "") -> dict[str, Any]:
    """The whole order for a finished plan."""
    settings = normalise_order(settings or {})
    boards = _boards_to_buy(summary, settings)
    laminates, too_big = _laminate_to_buy(summary, settings)
    suggested = suggested_hardware(summary)
    is_suggested = settings["hardware"] is None
    hardware = suggested if is_suggested else settings["hardware"]

    warnings = []
    oversize = summary.get("oversize_parts") or []
    if oversize:
        warnings.append(
            f"{len(oversize)} part{'s are' if len(oversize) != 1 else ' is'} bigger than the sheet, "
            "so the board count does not include them."
        )
    if too_big:
        warnings.append(
            f"{len(too_big)} part{'s are' if len(too_big) != 1 else ' is'} bigger than a laminate sheet, "
            f"so the laminate count does not include them: {', '.join(too_big[:5])}."
        )
    if (summary.get("model_problems") or {}).get("severity") in ("medium", "high"):
        warnings.append("This 3D model has problems that affect the plan. Fix them before you order.")

    order = {
        "boards": boards,
        "laminates": laminates,
        "tape": _tape_to_buy(summary),
        "hardware": hardware,
        "hardware_is_suggested": is_suggested and bool(suggested),
        "suggested_hardware": suggested,
        "warnings": warnings,
        "settings": settings,
    }
    order["text"] = order_text(order, project_name)
    return order


# ---------------------------------------------------------------------------
# Sending it
# ---------------------------------------------------------------------------

def order_rows(order: dict[str, Any]) -> list[tuple[str, str, str, int, str]]:
    """(group, item, detail, quantity, unit) for every line that has to be bought."""
    rows: list[tuple[str, str, str, int, str]] = []
    for group, lines in (("Board", order["boards"]), ("Laminate", order["laminates"])):
        rows += [(group, r["name"], r["size"], r["quantity"], "sheets") for r in lines if r["quantity"]]
    rows += [
        ("Edge tape", f"{r['thickness']:g} mm tape", f"for {r['board_thickness']:g} mm board", r["quantity"], "m")
        for r in order["tape"]
    ]
    rows += [
        ("Hardware", r["item"], r["detail"], r["quantity"], "nos") for r in order["hardware"]
    ]
    return rows


def order_text(order: dict[str, Any], project_name: str) -> str:
    """Plain text for a chat message to the dealer."""
    lines = [f"Material order: {project_name}" if project_name else "Material order"]
    group = None
    for row_group, item, detail, quantity, unit in order_rows(order):
        if row_group != group:
            group = row_group
            note = " (suggested, please check)" if group == "Hardware" and order["hardware_is_suggested"] else ""
            lines += ["", f"{group}{note}"]
        shown = "1 sheet" if unit == "sheets" and quantity == 1 else f"{quantity} {unit}"
        lines.append(f"- {item}{', ' + detail if detail else ''}: {shown}")
    return "\n".join(lines)


def _safe_cell(value: Any) -> Any:
    """A name that starts like a formula must open as text in a spreadsheet."""
    return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@" and value else value


def order_csv(order: dict[str, Any]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Group", "Item", "Detail", "Quantity", "Unit"])
    for row in order_rows(order):
        writer.writerow([_safe_cell(cell) for cell in row])
    return out.getvalue().encode("utf-8-sig")  # the mark makes Excel read Hindi names correctly
