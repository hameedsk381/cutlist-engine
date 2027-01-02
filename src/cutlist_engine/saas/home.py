"""A whole-home project: several finished units planned, bought and quoted as one job.

A home is an ordinary project whose parts come from other projects instead of a
model file, so the order list, vendor check, quote, labels and exports all work on
it. Its sheets are packed again with every unit's parts together. That is where
the saving comes from, and it is real only if the workshop cuts from the home's
own plan, never from the units' separate ones.

`config_json["home"]["units"]` holds [{project_id, name, quantity}]. The plan
remembers which run of each unit it was made from, so a unit changed later is
reported instead of silently differing.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from typing import Any

from sqlalchemy.orm import Session

from ..models import Board, ExtractionReport, Vec2
from ..pipeline import ProcessConfig, ProcessResult, _apply_overrides, plan_boards
from .models import Job, Project
from .order import LAMINATE_KINDS, normalise_order, suggested_hardware
from .quote import quote_totals

MAX_UNITS = 30
MAX_COPIES = 20
MAX_BOARDS = 2000
NAME_LIMIT = 40


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------

def normalise_units(raw: Any) -> list[dict[str, Any]]:
    """Validate the list of units. Raises ValueError with a user-facing message."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("Choose at least one unit for this home.")
    if len(raw) > MAX_UNITS:
        raise ValueError(f"A home can have at most {MAX_UNITS} different units.")
    units, seen = [], set()
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("A unit is not valid.")
        project_id, quantity = row.get("project_id"), row.get("quantity", 1)
        if isinstance(project_id, bool) or not isinstance(project_id, int):
            raise ValueError("A unit is not valid.")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= MAX_COPIES:
            raise ValueError(f"The number of each unit must be from 1 to {MAX_COPIES}.")
        if project_id in seen:
            raise ValueError("A unit is listed twice. Use its quantity instead.")
        seen.add(project_id)
        units.append({"project_id": project_id, "quantity": quantity, "name": _clean_name(row.get("name"))})
    return units


def _clean_name(value: Any) -> str:
    # ": " separates the unit from the part in every label, so a name cannot hold a colon.
    return " ".join(str(value or "").replace(":", " ").split())[:NAME_LIMIT].strip()


def _latest_job(project_id: int, db: Session) -> Job | None:
    return db.query(Job).filter(Job.project_id == project_id).order_by(Job.created_at.desc(), Job.id.desc()).first()


def load_units(units: list[dict[str, Any]], user_id: int, db: Session) -> list[dict[str, Any]]:
    """Each unit with its project settings and finished plan. Raises ValueError when one cannot be used."""
    loaded: list[dict[str, Any]] = []
    names: Counter = Counter()
    for unit in units:
        project = db.get(Project, unit["project_id"])
        if project is None or project.user_id != user_id:
            raise ValueError(f"\"{unit['name'] or 'A unit'}\" no longer exists. Remove it from this home.")
        config = json.loads(project.config_json or "{}")
        name = unit["name"] or _clean_name(project.name) or f"Unit {project.id}"
        if "home" in config:
            raise ValueError(f"\"{name}\" is a whole home itself. Add its units one by one.")
        job = _latest_job(project.id, db)
        if job is None or job.status != "done" or not job.result_json:
            raise ValueError(f"\"{name}\" has no finished plan yet. Finish it first, then try again.")
        if json.loads(job.artifacts_json or "{}").get("gated"):
            raise ValueError(f"\"{name}\" needs its 3D model fixed before it can be part of a home.")
        names[name.lower()] += 1
        if names[name.lower()] > 1:  # two units called "Wardrobe" must not share labels
            name = f"{name} ({names[name.lower()]})"
        loaded.append({
            "project_id": project.id, "name": name, "quantity": unit["quantity"], "job_id": job.id,
            "config": config, "summary": json.loads(job.result_json),
        })
    if sum(u["quantity"] * len(u["summary"].get("boards") or []) for u in loaded) > MAX_BOARDS:
        raise ValueError(f"This home has more than {MAX_BOARDS} parts. Split it into two homes.")
    return loaded


def _copies(unit: dict[str, Any]) -> list[tuple[str, str]]:
    """(id prefix, label prefix) for each copy. Ids follow the project, so choices survive a change of units."""
    many = unit["quantity"] > 1
    return [
        (f"p{unit['project_id']}c{n}_", f"{unit['name']}{f' {n}' if many else ''}: ")
        for n in range(1, unit["quantity"] + 1)
    ]


# ---------------------------------------------------------------------------
# Settings a new home starts with
# ---------------------------------------------------------------------------

def _thickness(config: dict[str, Any]) -> float:
    return float(config.get("material_thickness") or 18.0)


def starting_config(units: list[dict[str, Any]]) -> dict[str, Any]:
    """Sheet, thickness and prices for the home, from its units: the most used wins."""
    def weight(unit: dict[str, Any]) -> int:
        return unit["quantity"] * len(unit["summary"].get("boards") or [])

    def shape(unit: dict[str, Any]) -> tuple:
        c = unit["config"]
        return (c.get("sheet_width"), c.get("sheet_height"), c.get("currency"))

    shapes: Counter = Counter()
    for unit in units:
        shapes[shape(unit)] += weight(unit)
    alike = [u for u in units if shape(u) == shapes.most_common(1)[0][0]]
    thicknesses: Counter = Counter()
    for unit in alike:
        thicknesses[_thickness(unit["config"])] += weight(unit)
    main = thicknesses.most_common(1)[0][0]
    base = next(u["config"] for u in alike if _thickness(u["config"]) == main)

    keep = ("sheet_width", "sheet_height", "material_thickness", "min_part_length", "min_part_width",
            "min_confidence", "sheet_cost", "currency")
    config = {key: base[key] for key in keep if key in base}
    config["kerf"] = max(float(u["config"].get("kerf") or 3.0) for u in units)  # the wider blade is the safe one
    prices: dict[str, float] = {}
    for unit in alike:  # a price for another sheet size would be wrong
        for key, price in (unit["config"].get("sheet_prices") or {}).items():
            if key != f"{main:g}mm":
                prices.setdefault(key, price)
        own = _thickness(unit["config"])
        if own != main and "sheet_cost" in unit["config"]:
            prices.setdefault(f"{own:g}mm", unit["config"]["sheet_cost"])
    config["sheet_prices"] = prices
    return config


def carry_order(units: list[dict[str, Any]], current: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[str]]:
    """The units' laminate, names and hardware as the home's own. Returns (settings, notes).

    Units may call for different laminates, so each different name gets a kind of its own.
    With `current` (an existing home), only parts without a choice are filled in.
    """
    settings = normalise_order(current or {})
    names, laminate, notes = settings["names"], settings["laminate"], []
    by_name = {names.get(f"laminate:{k}", "").lower(): k for k in LAMINATE_KINDS if names.get(f"laminate:{k}")}
    used = set("AB") | set("".join(laminate.values())) | set(by_name.values())
    for unit in units:
        order = normalise_order(unit["config"].get("order") or {})
        kinds: dict[str, str | None] = {}
        for kind in sorted(set("".join(order["laminate"].values()))):
            name = order["names"].get(f"laminate:{kind}", "")
            if not name:
                kinds[kind] = kind if kind in "AB" else None
                continue
            letter = by_name.get(name.lower())
            if letter is None:
                # The usual letter if nothing has claimed it, otherwise the next free one.
                free = [k for k in LAMINATE_KINDS[2:] if k not in used]
                letter = free[0] if free else None
                if letter:
                    used.add(letter)
                    by_name[name.lower()] = letter
                    names[f"laminate:{letter}"] = name
            kinds[kind] = letter
        if None in kinds.values():
            notes.append(f"Some laminate choices of {unit['name']} were not copied. Set them in the order list.")
        for prefix, _ in _copies(unit):
            for board_id, choice in order["laminate"].items():
                mapped = [kinds[k] for k in choice]
                if None not in mapped:
                    laminate.setdefault(prefix + board_id, "".join(mapped))
        for key, name in order["names"].items():
            if key.startswith("board:"):
                own_main = key == "board:default"
                names.setdefault(f"board:{_thickness(unit['config']):g}" if own_main else key, name)

    if current is None and any((u["config"].get("order") or {}).get("hardware") is not None for u in units):
        total: dict[tuple[str, str], int] = {}
        for unit in units:
            own = normalise_order(unit["config"].get("order") or {})["hardware"]
            for line in suggested_hardware(unit["summary"]) if own is None else own:
                key = (line["item"], line["detail"])
                total[key] = total.get(key, 0) + line["quantity"] * unit["quantity"]
        settings["hardware"] = [{"item": i, "detail": d, "quantity": q} for (i, d), q in total.items()]
    return settings, notes


def _rename_main_boards(settings: dict[str, Any], main: float) -> None:
    """Board names are first gathered by thickness, because each unit calls its own main board "default"."""
    for key in [k for k in settings["names"] if k.startswith("board:") and not k.endswith("mm") and k != "board:default"]:
        name, mm = settings["names"].pop(key), float(key.split(":", 1)[1])
        settings["names"].setdefault("board:default" if mm == main else f"board:{mm:g}mm", name)


def carry_quote(units: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """One quote from the units' quotes. Only when every unit has one: a partial sum would be too low."""
    quotes = [u["config"].get("quote") for u in units]
    if not any(quotes):
        return None, []
    missing = [u["name"] for u, q in zip(units, quotes) if not q]
    if missing:
        return None, [f"No quote was copied. These units have none yet: {', '.join(missing[:5])}."]

    def total(field: str) -> float:
        return round(sum(float(q.get(field) or 0) * u["quantity"] for u, q in zip(units, quotes)), 2)

    quote: dict[str, Any] = {
        "labour": total("labour"), "hardware": total("hardware"), "other": total("other"),
        "edge_band_rate": max(float(q.get("edge_band_rate") or 0) for q in quotes),
        "customer": next((q["customer"] for q in quotes if q.get("customer")), ""),
        "note": "", "margin_percent": 0.0, "pricing": "cost", "areas": [],
    }
    areas = []
    for unit, own in zip(units, quotes):
        for _, label in _copies(unit):
            for area in own.get("areas") or []:
                part = f" - {area['name']}" if area.get("name") and area["name"].lower() != unit["name"].lower() else ""
                areas.append({**area, "name": f"{label[:-2]}{part}"[:80]})
    if all(q.get("pricing") == "area" for q in quotes) and 0 < len(areas) <= 50:
        return {**quote, "pricing": "area", "areas": areas}, []

    # The margin that keeps the units' combined price, whichever way each was priced.
    totals = [(quote_totals(u["summary"], q), u["quantity"]) for u, q in zip(units, quotes)]
    cost = sum(t["subtotal"] * n for t, n in totals)
    price = sum(t["total"] * n for t, n in totals)
    quote["margin_percent"] = round(min(500.0, max(0.0, (price / cost - 1) * 100)), 2) if cost else 0.0
    notes = []
    if any(q.get("pricing") == "area" for q in quotes):
        notes.append("Some units were priced per sq ft and some from costs, so the home is priced from costs. "
                     "Check the margin.")
    return quote, notes


def new_home_config(units: list[dict[str, Any]]) -> dict[str, Any]:
    config = starting_config(units)
    order, order_notes = carry_order(units)
    _rename_main_boards(order, float(config.get("material_thickness") or 18.0))
    quote, quote_notes = carry_quote(units)
    config["order"] = order
    if quote:
        config["quote"] = quote
    config["home"] = {"units": _references(units), "notes": order_notes + quote_notes}
    return config


def change_units(config: dict[str, Any], units: list[dict[str, Any]]) -> None:
    """Swap the units of an existing home. What the user typed on the home is kept."""
    order, notes = carry_order(units, config.get("order") or {})
    _rename_main_boards(order, float(config.get("material_thickness") or 18.0))
    config["order"] = order
    if config.get("quote") or order["hardware"] is not None:
        notes.append("The units changed. Check the labour, hardware and front areas, which were not changed.")
    config["home"] = {"units": _references(units), "notes": notes}


def _references(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"project_id": u["project_id"], "name": u["name"], "quantity": u["quantity"]} for u in units]


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------

def _board(payload: dict[str, Any], prefix: str, label: str) -> Board:
    """A unit's part at its finished size; tape is taken off again when the home is planned."""
    length = payload.get("finished_length") or payload["length"]
    width = payload.get("finished_width") or payload["width"]
    return Board(
        id=prefix + payload["id"], length=length, width=width, thickness=payload["thickness"],
        area=length * width / 1_000_000.0,
        contour=tuple(Vec2(x, y) for x, y in payload.get("contour") or ()), source_planes=("", ""),
        holes=tuple(tuple(Vec2(x, y) for x, y in hole) for hole in payload.get("holes") or ()),
        confidence=payload.get("confidence", 1.0), warnings=tuple(payload.get("warnings") or ()),
        grain_locked=bool(payload.get("grain_locked")), priority=payload.get("priority") or "normal",
        edge_band=tuple(payload.get("edge_band") or (0.0, 0.0, 0.0, 0.0)),
        label=label + (payload.get("label") or payload["id"]).replace("_", " "),
    )


def plan_home(units: list[dict[str, Any]], config: ProcessConfig) -> ProcessResult:
    main = config.material_thickness or 18.0
    boards, stock = [], []
    for unit in units:
        summary = unit["summary"]
        parts = [*(summary.get("boards") or []), *(summary.get("oversize_parts") or [])]
        for prefix, label in _copies(unit):
            for payload in parts:
                board = _board(payload, prefix, label)
                # Naming is not left to the engine, which shortens long labels to one word.
                name = (config.overrides.get(board.id) or {}).get("label") or board.label
                boards.append(replace(_apply_overrides(board, config), label=name))
        own = _thickness(unit["config"])  # shelf pieces already set aside for this unit serve the home
        key = "default" if abs(own - main) <= config.thickness_tolerance else f"{own:g}mm"
        stock += [(w, h, key if m == "default" else m) for w, h, m in unit["config"].get("offcut_stock") or []]

    reports = [u["summary"].get("extraction_report") or {} for u in units]
    confidence = min((float(r.get("confidence", 1.0)) for r in reports), default=1.0)
    report = ExtractionReport(
        triangle_count=0, usable_triangle_count=0, plane_count=0, surface_count=0,
        board_count=len(boards), unmatched_surface_count=0, confidence=confidence,
    )
    # Every unit already passed its own check, some with a lower bar than others.
    config = replace(config, offcut_stock=tuple(stock), min_confidence=min(config.min_confidence, confidence))
    return plan_boards(boards, report, config)


def carry_cutouts(units: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    """Keep where the cutouts go on the home's copies of each unit's boards, and the rails to buy."""
    found = {
        prefix + board["id"]: board["cutouts"]
        for unit in units for prefix, _ in _copies(unit)
        for board in unit["summary"].get("boards") or [] if board.get("cutouts")
    }
    for board in summary.get("boards") or []:
        if board["id"] in found:
            board["cutouts"] = found[board["id"]]
    rails = [length for unit in units for _ in range(unit["quantity"]) for length in unit["summary"].get("rails") or []]
    if rails:
        summary["rails"] = rails


def home_summary(units: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, Any]:
    """What the home's plan was made from, and how many sheets the units would need apart."""
    def bought(plan: dict[str, Any]) -> list[dict[str, Any]]:
        return [s for s in plan.get("sheets") or [] if not s.get("is_offcut_stock")]

    sizes = {(s["width"], s["height"]) for plan in [summary, *(u["summary"] for u in units)] for s in bought(plan)}
    apart = sum(len(bought(u["summary"])) * u["quantity"] for u in units)
    return {
        "units": [
            {"project_id": u["project_id"], "name": u["name"], "quantity": u["quantity"], "job_id": u["job_id"],
             "parts": len(u["summary"].get("boards") or []), "model_size": u["summary"].get("model_size"),
             **({"fronts": u["summary"]["fronts"]} if u["summary"].get("fronts") else {})}
            for u in units
        ],
        # Sheets of different sizes cannot be compared by counting them.
        "sheets_apart": apart if len(sizes) <= 1 else None,
        "sheets_together": len(bought(summary)),
    }


def home_problems(units: list[dict[str, Any]], problems: dict[str, Any]) -> dict[str, Any]:
    """The home's own oversize parts plus each unit's real problems, named by unit.

    Checks on a single model (many thicknesses, few names, empty sheets) say nothing about a
    home, and a part too big for its unit's sheet is judged again on the home's sheet.
    """
    items = [i for i in problems.get("items") or [] if i["code"] == "oversize"]
    for unit in units:
        for item in (unit["summary"].get("model_problems") or {}).get("items") or []:
            if item["severity"] in ("medium", "high") and item["code"] != "oversize":
                items.append({**item, "title": f"{unit['name']}: {item['title']}"})
    order = {"high": 0, "medium": 1}
    items.sort(key=lambda i: order.get(i["severity"], 2))
    return {"severity": items[0]["severity"] if items else "none", "items": items}


def home_status(config: dict[str, Any], summary: dict[str, Any] | None, user_id: int, db: Session) -> dict[str, Any]:
    """The home's units for the web app, each compared with the run the plan was made from."""
    home = config["home"]
    planned = (summary or {}).get("home") or {}
    made_from = {u["project_id"]: u for u in planned.get("units") or []}
    units = []
    for unit in home["units"]:
        project = db.get(Project, unit["project_id"])
        before = made_from.get(unit["project_id"])
        if project is None or project.user_id != user_id:
            state = "deleted"
        else:
            job = _latest_job(project.id, db)
            if job is None or job.status != "done":
                state = "not_ready"
            elif before and (before["job_id"], before["quantity"], before["name"]) == (
                job.id, unit["quantity"], unit["name"]
            ):
                state = "ok"
            else:
                state = "changed"
        units.append({**unit, "state": state, "parts": before["parts"] if before else None})
    current = {u["project_id"] for u in home["units"]}
    return {
        "units": units,
        "up_to_date": all(u["state"] in ("ok", "deleted") for u in units) and current == set(made_from),
        "sheets_apart": planned.get("sheets_apart"),
        "sheets_together": planned.get("sheets_together"),
        "notes": home.get("notes") or [],
    }
