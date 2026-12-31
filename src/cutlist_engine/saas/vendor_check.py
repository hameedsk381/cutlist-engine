"""Compare a carpenter's or vendor's quantities with what the plan needs.

The vendor's numbers are stored per project in `config_json["vendor_check"]`
and compared with the current order list every time, so a re-run or a change of
laminate keeps the comparison honest.

It judges quantities only. There is no market price data here, so a rate is
used to put a value on the extra quantity and is never called high or low. A
gap is a question to ask, not proof of padding: the vendor may cut by hand,
quote more work, or press laminate onto full sheets.
"""
from __future__ import annotations

import math
from typing import Any

SHEET_ALLOWANCE = 0.10
"""Extra over the plan that passes without a question; never less than one whole sheet."""
TAPE_ALLOWANCE = 0.20
_FT = 304.8
_CLOSE = 0.005


# ---------------------------------------------------------------------------
# Saved numbers
# ---------------------------------------------------------------------------

def _amount(value: Any, what: str, limit: float) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} must be a number.") from exc
    if not 0 <= number <= limit:
        raise ValueError(f"{what} must be from 0 to {limit:,.0f}.")
    return round(number, 2)


def normalise_check(raw: Any) -> dict[str, Any]:
    """Validate the vendor's numbers. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict):
        raise ValueError("The vendor's numbers are not valid.")
    unit = raw.get("sheet_unit") or "sheets"
    if unit not in ("sheets", "sqft"):
        raise ValueError("Sheets can be quoted in sheets or in square feet.")
    lines = raw.get("lines")
    lines = {} if lines is None else lines
    if not isinstance(lines, dict) or len(lines) > 500:
        raise ValueError("The vendor's lines are not valid.")
    cleaned = {}
    for key, line in lines.items():
        if not isinstance(line, dict):
            raise ValueError("A vendor line is not valid.")
        quantity = _amount(line.get("quantity"), "The vendor's quantity", 1_000_000)
        rate = _amount(line.get("rate"), "The vendor's rate", 100_000_000)
        if quantity is not None:  # a rate alone has nothing to compare
            cleaned[str(key)[:200]] = {"quantity": quantity, "rate": rate}
    return {
        "vendor": " ".join(str(raw.get("vendor") or "").split())[:80],
        "sheet_unit": unit,
        "lines": cleaned,
    }


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

def sheet_sqft(width: float, height: float) -> float:
    """Square feet the trade counts for a sheet: a 2440 x 1220 mm sheet is sold as 8 x 4 ft, 32 sq ft."""
    feet = [side / _FT for side in (width, height)]
    if all(abs(f - round(f)) < 0.02 for f in feet):
        return float(round(feet[0]) * round(feet[1]))
    return round(feet[0] * feet[1], 2)


def _sheet_line(row: dict, line: dict | None, unit: str) -> dict[str, Any]:
    planned, net = row["planned"], row["net_sheets"]
    per_sheet = sheet_sqft(*row["sheet_mm"]) if unit == "sqft" else 1.0
    out = {"plan": round(planned * per_sheet, 2), "unit": unit, "status": None}
    if line is None:
        return out
    quoted = line["quantity"] / per_sheet  # in sheets, whatever they quoted in
    limit = planned + max(1, math.ceil(planned * SHEET_ALLOWANCE - 1e-9))
    if quoted < net - _CLOSE:
        status = "short"  # less than the parts' own area: it cannot be enough
    elif quoted < planned - _CLOSE:
        # Whole sheets fewer than the plan would need a tighter layout. Square feet are often
        # billed by area used and not by whole sheets, so there it is an ordinary quote.
        status = "tight" if unit == "sheets" else "match"
    elif quoted <= planned + _CLOSE:
        status = "match"
    else:
        status = "fair" if quoted <= limit + _CLOSE else "ask"
    return {**out, "status": status}


def _tape_line(row: dict, line: dict | None) -> dict[str, Any]:
    planned = row["planned_m"]
    out = {"plan": planned, "unit": "m", "status": None}
    if line is None:
        return out
    quoted = line["quantity"]
    limit = max(row["quantity"], planned * (1 + TAPE_ALLOWANCE))
    status = "short" if quoted < planned - _CLOSE else "fair" if quoted <= limit + _CLOSE else "ask"
    return {**out, "status": "match" if abs(quoted - planned) <= _CLOSE else status}


def _hardware_line(row: dict, line: dict | None, suggested: bool) -> dict[str, Any]:
    out = {"plan": row["quantity"], "unit": "nos", "status": None}
    if line is None:
        return out
    gap = line["quantity"] - row["quantity"]
    if abs(gap) <= _CLOSE:
        return {**out, "status": "match"}
    if suggested:
        return {**out, "status": "unsure"}  # our own number is only a guess from part names
    return {**out, "status": "ask" if gap > 0 else "short"}


def check_vendor(order: dict[str, Any], settings: dict[str, Any] | None, currency: str = "INR",
                 project_name: str = "") -> dict[str, Any]:
    """Every line of the order beside the vendor's number, with a status for each one entered.

    Statuses: match, fair (more, within the allowance), ask (more than that), tight (fewer
    sheets than the plan), short (not enough), unsure (our number is only a suggestion).
    """
    settings = normalise_check(settings or {})
    entered = settings["lines"]
    rows: list[dict[str, Any]] = []

    def add(key: str, group: str, name: str, compared: dict[str, Any]) -> None:
        line = entered.get(key)
        row = {"key": key, "group": group, "name": name, "quoted": None, "rate": None,
               "extra": 0.0, "extra_cost": None, **compared}
        if line:
            row.update(quoted=line["quantity"], rate=line["rate"], extra=round(line["quantity"] - row["plan"], 2))
            if row["status"] == "ask" and line["rate"]:
                row["extra_cost"] = round(row["extra"] * line["rate"], 2)
        rows.append(row)

    for group, source in (("Board", order["boards"]), ("Laminate", order["laminates"])):
        for r in source:
            add(r["key"], group, r["name"], _sheet_line(r, entered.get(r["key"]), settings["sheet_unit"]))
    for r in order["tape"]:
        key = f"tape:{r['board_thickness']:g}:{r['thickness']:g}"
        name = f"{r['thickness']:g} mm tape for {r['board_thickness']:g} mm board"
        add(key, "Edge tape", name, _tape_line(r, entered.get(key)))
    seen: dict[str, int] = {}
    for r in order["hardware"]:
        name = ", ".join(x for x in (r["item"], r["detail"]) if x)
        seen[name] = seen.get(name, 0) + 1
        key = f"hardware:{name}" + (f"#{seen[name]}" if seen[name] > 1 else "")
        add(key, "Hardware", name, _hardware_line(r, entered.get(key), order["hardware_is_suggested"]))

    asked = [r for r in rows if r["status"] == "ask"]
    known = {r["key"] for r in rows}
    result = {
        "rows": rows,
        "currency": currency,
        "checked": sum(r["status"] is not None for r in rows),
        "questions": sum(r["status"] in ("ask", "short", "tight") for r in rows),
        "extra_cost": round(sum(r["extra_cost"] or 0 for r in rows), 2),
        "extra_cost_complete": all(r["rate"] for r in asked),
        "warnings": order["warnings"],
        # Numbers typed for a line the plan no longer has would otherwise vanish without a word.
        "dropped": sum(key not in known for key in entered),
        "settings": settings,
    }
    result["message"] = _message(result, project_name)
    return result


def _count(value: float, unit: str) -> str:
    label = {"sheets": "sheet" if value == 1 else "sheets", "sqft": "sq ft"}.get(unit, unit)
    return f"{value:g} {label}"


def _message(result: dict[str, Any], project_name: str) -> str:
    """Polite questions for the vendor. Empty when there is nothing to ask."""
    questions = []
    for r in result["rows"]:
        name = r["name"]
        if r["group"] == "Laminate" and "laminate" not in name.lower():
            name += " laminate"
        ours, theirs = _count(r["plan"], r["unit"]), _count(r["quoted"] or 0, r["unit"])
        if r["status"] == "ask":
            questions.append(f"- {name}: your quote has {theirs}, our plan needs {ours}. Could you explain the "
                             f"extra {_count(r['extra'], r['unit'])}?")
        elif r["status"] in ("short", "tight"):
            questions.append(f"- {name}: your quote has {theirs}, our plan needs {ours}. Will that be enough?")
    if not questions:
        return ""
    vendor = result["settings"]["vendor"]
    about = f" for {project_name}" if project_name else ""
    lines = [f"Hello{' ' + vendor if vendor else ''},", f"Thank you for your quote{about}. A few questions on quantities:",
             "", *questions]
    if any(r["status"] in ("ask", "tight") and r["group"] in ("Board", "Laminate") for r in result["rows"]):
        lines += ["", "Could you share your cutting plan for the sheets? We can send ours too."]
    return "\n".join(lines)
