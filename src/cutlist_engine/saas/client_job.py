"""A client's job: the whole interior, room by room, with one quote.

A room holds carpentry units and other work. A unit points at a cutting project (or a
whole home) and is priced from that project's saved quote, so it is never typed twice.
Other work (false ceiling, painting, electrical, countertops) is a quantity and a rate.

What was typed is stored in `client_jobs.data_json`; every amount is worked out here from
the current plans. The screen, the PDF and the client's page all use `price_job`. A job
with a unit that has no price is incomplete and has no total to show a client, because
the sum of the rest would be too low.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from .job_money import normalise_stages
from .models import Job, Project
from .quote import quote_totals

UNITS = {"sqft": "sq ft", "rft": "rft", "nos": "nos", "lump": "lump sum"}
FEES = ("none", "percent", "fixed", "sqft")
MAX_ROOMS = 40
MAX_LINES = 500
_LIMIT = 100_000_000.0


# ---------------------------------------------------------------------------
# What the designer typed
# ---------------------------------------------------------------------------

def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _number(value: Any, what: str, limit: float = _LIMIT) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} must be a number.") from exc
    if not 0 <= number <= limit:
        raise ValueError(f"{what} must be from 0 to {limit:,.0f}.")
    return round(number, 2)


def _rows(value: Any, what: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ValueError(f"{what} is not valid.")
    return value


def normalise_job(raw: Any) -> dict[str, Any]:
    """Validate a job from the web app. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict):
        raise ValueError("The job is not valid.")
    rooms, lines = [], 0
    raw_rooms = _rows(raw.get("rooms"), "The list of rooms")
    if len(raw_rooms) > MAX_ROOMS:
        raise ValueError(f"A job can have at most {MAX_ROOMS} rooms.")
    for number, row in enumerate(raw_rooms, start=1):
        name = _text(row.get("name"), 80) or f"Room {number}"
        units = []
        for unit in _rows(row.get("units"), f"The carpentry in {name}"):
            project_id, quantity = unit.get("project_id"), unit.get("quantity", 1)
            if isinstance(project_id, bool) or not isinstance(project_id, int):
                raise ValueError(f"A unit in {name} is not valid.")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 100:
                raise ValueError(f"The number of each unit in {name} must be from 1 to 100.")
            units.append({"project_id": project_id, "quantity": quantity, "label": _text(unit.get("label"), 80)})
        items = []
        for item in _rows(row.get("items"), f"The work in {name}"):
            description = _text(item.get("description"), 120)
            quantity = _number(item.get("quantity"), "A quantity", 1_000_000)
            rate = _number(item.get("rate"), "A rate")
            cost = None if item.get("cost") in (None, "") else _number(item["cost"], "A cost")
            if not (description or rate):
                continue  # an empty row on the form
            if not description:
                raise ValueError(f"Describe every line of work in {name}.")
            unit_name = item.get("unit") or "lump"
            if unit_name not in UNITS:
                raise ValueError("Work is measured in sq ft, rft, nos or as a lump sum.")
            items.append({"description": description, "unit": unit_name, "rate": rate, "cost": cost,
                          "quantity": 1.0 if unit_name == "lump" else quantity})
        lines += len(units) + len(items)
        rooms.append({"name": name, "units": units, "items": items})
    if lines > MAX_LINES:
        raise ValueError(f"A job can have at most {MAX_LINES} lines.")

    fee = raw.get("fee") or {}
    if not isinstance(fee, dict) or (fee.get("mode") or "none") not in FEES:
        raise ValueError("The design fee is not valid.")
    mode = fee.get("mode") or "none"
    note = str(raw.get("note") or "").strip()
    if len(note) > 1000:
        raise ValueError("The note can have at most 1000 characters.")
    return {
        "client": _text(raw.get("client"), 120), "phone": _text(raw.get("phone"), 40),
        "address": _text(raw.get("address"), 200), "note": note, "rooms": rooms,
        "fee": {"mode": mode, "value": _number(fee.get("value"), "The design fee", 100 if mode == "percent" else _LIMIT),
                "area": _number(fee.get("area"), "The floor area", 1_000_000)},
        "discount": _number(raw.get("discount"), "The discount"),
        "show_rates": bool(raw.get("show_rates", True)),
        "stages": normalise_stages(raw.get("stages")),
    }


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

def _rupees(value: float) -> int:
    return int(value + 0.5)


def load_projects(data: dict[str, Any], user_id: int, db: Session) -> dict[int, dict[str, Any]]:
    """The current state of every cutting project the job uses: {id: {state, name, total, cost, inside}}."""
    found: dict[int, dict[str, Any]] = {}
    for project_id in {u["project_id"] for room in data["rooms"] for u in room["units"]}:
        project = db.get(Project, project_id)
        if project is None or project.user_id != user_id:
            found[project_id] = {"state": "deleted", "name": "", "inside": []}
            continue
        config = json.loads(project.config_json or "{}")
        info = {"state": "ready", "name": project.name, "currency": config.get("currency") or "INR",
                "inside": [u["project_id"] for u in (config.get("home") or {}).get("units") or []]}
        job = db.query(Job).filter(Job.project_id == project_id).order_by(Job.created_at.desc(), Job.id.desc()).first()
        gated = job is not None and bool(json.loads(job.artifacts_json or "{}").get("gated"))
        if job is None or job.status != "done" or not job.result_json or gated:
            info["state"] = "not_ready"
        else:
            totals = quote_totals(json.loads(job.result_json), config.get("quote"))
            if totals is None:
                info["state"] = "no_quote"
            else:
                info |= {"total": totals["total"], "cost": totals["subtotal"]}
        found[project_id] = info
    return found


def price_job(data: dict[str, Any], projects: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """Every line in whole rupees, room by room, with what the designer keeps.

    `total` is before tax and None while any unit has no price.
    """
    rooms, missing, warnings = [], [], []
    subtotal = cost = uncosted = 0
    linked = [u["project_id"] for room in data["rooms"] for u in room["units"]]
    for room in data["rooms"]:
        lines = []
        for unit in room["units"]:
            info = projects[unit["project_id"]]
            label = unit["label"] or info["name"] or "Deleted project"
            line = {"kind": "unit", "project_id": unit["project_id"], "label": label, "quantity": unit["quantity"],
                    "state": info["state"], "amount": None, "cost": None}
            if info["state"] == "ready" and info["currency"] != "INR":
                line["state"] = "currency"  # adding dollars to rupees would be nonsense
            if line["state"] == "ready":
                line["amount"] = _rupees(info["total"]) * unit["quantity"]
                line["cost"] = _rupees(info["cost"]) * unit["quantity"]
            else:
                missing.append(label)
            lines.append(line)
            inside = [projects[i]["name"] for i in set(info["inside"]) if i in linked and projects[i]["name"]]
            if inside:
                warnings.append(f"{', '.join(sorted(inside))} is already inside {label}, so it is counted twice. Remove one.")
        for item in room["items"]:
            lines.append({
                "kind": "item", "label": item["description"], "quantity": item["quantity"], "unit": item["unit"],
                "rate": item["rate"], "state": "ready", "amount": _rupees(item["quantity"] * item["rate"]),
                "cost": None if item["cost"] is None else _rupees(item["quantity"] * item["cost"]),
            })
        rooms.append({"name": room["name"], "lines": lines, "subtotal": sum(l["amount"] or 0 for l in lines)})
        subtotal += rooms[-1]["subtotal"]
        cost += sum(l["cost"] or 0 for l in lines)
        uncosted += sum(l["cost"] is None and l["state"] == "ready" for l in lines)

    fee = data["fee"]
    fee_amount = _rupees({
        "none": 0.0, "percent": subtotal * fee["value"] / 100.0, "fixed": fee["value"], "sqft": fee["value"] * fee["area"],
    }[fee["mode"]])
    discount = min(_rupees(data["discount"]), subtotal + fee_amount)
    if discount < _rupees(data["discount"]):
        warnings.append("The discount is more than the whole price, so it was cut down to the price.")
    total = None if missing else subtotal + fee_amount - discount
    return {
        "rooms": rooms, "subtotal": subtotal, "fee": fee_amount, "discount": discount, "total": total,
        "cost": cost, "uncosted": uncosted, "profit": None if total is None else total - cost,
        "missing": missing, "warnings": list(dict.fromkeys(warnings)),
        "empty": not any(room["lines"] for room in rooms) and not fee_amount,
    }


def fee_label(fee: dict[str, Any]) -> str:
    if fee["mode"] == "percent":
        return f"Design fee ({fee['value']:g}%)"
    if fee["mode"] == "sqft":
        return f"Design fee ({fee['area']:g} sq ft)"
    return "Design fee"


def client_totals(data: dict[str, Any], priced: dict[str, Any]) -> dict[str, Any] | None:
    """The job as the PDF and the client's page print it, or None while it must not be shown.

    Lines are (label, rupees); a room's heading has None. `keys` names each line by what it is, so
    two versions can be compared when an amount or a rate changes. Costs and profit are not in here.
    """
    if priced["total"] is None or priced["empty"]:
        return None
    lines: list[tuple[str, int | None]] = []
    keys: list[str] = []

    def add(label: str, amount: int | None, key: str) -> None:
        lines.append((label, amount))
        keys.append(f"{key}#{sum(k.startswith(key + '#') for k in keys)}")  # the same work twice stays two lines

    for room in priced["rooms"]:
        if not room["lines"]:
            continue
        add(room["name"], None, f"room:{room['name']}")
        for line in room["lines"]:
            label = line["label"]
            if line["kind"] == "unit":
                label += f" x {line['quantity']}" if line["quantity"] > 1 else ""
            elif data["show_rates"] and line["unit"] != "lump":
                rate = f"{line['rate']:,.2f}".removesuffix(".00")
                per = "each" if line["unit"] == "nos" else f"per {UNITS[line['unit']]}"
                label += f": {line['quantity']:g} {UNITS[line['unit']]} at INR {rate} {per}"
            what = f"unit {line['project_id']}" if line["kind"] == "unit" else f"work {line['label'].lower()}"
            add(label, line["amount"], f"{room['name']}/{what}")
    if priced["fee"] or priced["discount"]:
        add("Fee and discount" if priced["fee"] and priced["discount"] else "Fee" if priced["fee"] else "Discount", None, "room:fee")
    if priced["fee"]:
        add(fee_label(data["fee"]), priced["fee"], "fee")
    if priced["discount"]:
        add("Discount", -priced["discount"], "discount")
    return {"pricing": "job", "currency": "INR", "lines": lines, "keys": keys, "total": priced["total"],
            "customer": data["client"], "note": data["note"], "stages": data.get("stages") or []}
