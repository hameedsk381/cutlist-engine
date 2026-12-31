"""Buying for a client job: what its plans need, what was ordered, what came and what is owed.

The need comes from the material order lists of the job's cutting plans. When those units
were also planned together as a whole home, the home's list is used instead: it shares
sheets, so adding up the units would buy too many.

A line is matched to the need by what it is (kind, name, size, unit). An order is a draft
until it is marked as ordered. From then its lines are fixed and only deliveries change.
Cancelling keeps what already came and drops the rest.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from .home import home_status
from .models import Job, JobPayment, Project, Purchase
from .order import build_order, order_rows
from .prices import board_prices
from .quote_pdf import money

MAX_LINES = 200
MAX_ORDERS = 300
_LIMIT = 100_000_000.0


# ---------------------------------------------------------------------------
# What the job needs
# ---------------------------------------------------------------------------

def line_key(group: str, item: str, detail: str, unit: str) -> str:
    return "|".join(" ".join(str(part).lower().split()) for part in (group, item, detail, unit))


def _ready_plan(project_id: int, user_id: int, db: Session) -> tuple[Project | None, dict | None]:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user_id:
        return None, None
    job = db.query(Job).filter(Job.project_id == project_id).order_by(Job.created_at.desc(), Job.id.desc()).first()
    if job is None or job.status != "done" or not job.result_json or json.loads(job.artifacts_json or "{}").get("gated"):
        return project, None
    return project, json.loads(job.result_json)


def _home_for(units: Counter, user_id: int, db: Session) -> Project | None:
    """A whole home made of exactly these units, in these numbers. The newest wins."""
    if not units:
        return None
    for project in db.query(Project).filter(Project.user_id == user_id).order_by(Project.id.desc()):
        home = json.loads(project.config_json or "{}").get("home")
        if home and project.id not in units and Counter({u["project_id"]: u["quantity"] for u in home["units"]}) == units:
            return project
    return None


def job_need(data: dict[str, Any], user_id: int, db: Session) -> dict[str, Any]:
    """Everything the job's carpentry needs, one row per thing to buy, and notes on what to watch."""
    units: Counter = Counter()
    for room in data["rooms"]:
        for unit in room["units"]:
            units[unit["project_id"]] += unit["quantity"]
    notes: list[str] = []
    sources = list(units.items())
    home = _home_for(units, user_id, db)
    if home is not None:
        _, summary = _ready_plan(home.id, user_id, db)
        if summary is None:
            notes.append(f"{home.name} plans these units together, but its plan is not ready, so each unit is counted on its own.")
        elif not home_status(json.loads(home.config_json), summary, user_id, db)["up_to_date"]:
            notes.append(f"{home.name} plans these units together, but a unit has changed since. Plan that home again, "
                         "or you will buy too much. Until then each unit is counted on its own.")
        else:
            sources = [(home.id, 1)]
            notes.append(f"Counted from {home.name}, which plans these units together and shares sheets.")
    elif sum(units.values()) > 1:
        notes.append("Each unit is counted on its own sheets. Plan them together as a whole home first, and you may buy fewer.")

    rows: dict[str, dict[str, Any]] = {}
    for project_id, copies in sources:
        project, summary = _ready_plan(project_id, user_id, db)
        if project is None:
            notes.append("One cutting project in this job was deleted, so its material is not in this list.")
            continue
        if summary is None:
            notes.append(f"The plan of {project.name} is not ready, so its material is not in this list.")
            continue
        config = json.loads(project.config_json or "{}")
        order = build_order(summary, config.get("order"), project.name)
        notes += [f"{project.name}: {warning}" for warning in order["warnings"]]
        prices = {f"board:{p['key']}": p["price"] for p in board_prices(summary, config) if p["priced"]}
        hints = {(b["name"], b["size"]): prices.get(b["key"]) for b in order["boards"]}
        for group, item, detail, quantity, unit in order_rows(order):
            row = rows.setdefault(line_key(group, item, detail, unit), {
                "group": group, "item": item, "detail": detail, "unit": unit, "quantity": 0, "rate": None, "unsure": False})
            row["quantity"] += quantity * copies
            if group == "Board" and row["rate"] is None:
                row["rate"] = hints.get((item, detail))
            row["unsure"] |= group == "Hardware" and order["hardware_is_suggested"]
    # Units come one after another, so without this the boards of each would be scattered.
    order_of = {"Board": 0, "Laminate": 1, "Edge tape": 2, "Hardware": 3}
    tidy = dict(sorted(rows.items(), key=lambda kv: order_of.get(kv[1]["group"], 4)))
    return {"rows": tidy, "notes": list(dict.fromkeys(notes))}


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

def _number(value: Any, what: str) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} must be a number.") from exc
    if not (math.isfinite(number) and 0 <= number <= _LIMIT):
        raise ValueError(f"{what} is out of range.")
    return round(number, 2)


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def normalise_order(raw: Any) -> dict[str, Any]:
    """Validate a draft from the web app. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict):
        raise ValueError("The order is not valid.")
    vendor = _text(raw.get("vendor"), 120)
    if not vendor:
        raise ValueError("Say who you are buying from.")
    expected = str(raw.get("expected") or "")
    if expected:
        try:
            expected = date.fromisoformat(expected).isoformat()
        except ValueError as exc:
            raise ValueError("The delivery date is not valid.") from exc
    raw_lines = raw.get("lines")
    if not isinstance(raw_lines, list) or len(raw_lines) > MAX_LINES:
        raise ValueError(f"An order can have at most {MAX_LINES} lines.")
    lines = []
    for row in raw_lines:
        if not isinstance(row, dict):
            raise ValueError("A line of the order is not valid.")
        item = _text(row.get("item"), 120)
        quantity = _number(row.get("quantity"), "A quantity")
        if not item and not quantity:
            continue  # an empty row on the form
        if not item or not quantity:
            raise ValueError("Give every line a name and a quantity.")
        lines.append({"group": _text(row.get("group"), 20) or "Other", "item": item, "detail": _text(row.get("detail"), 120),
                      "unit": _text(row.get("unit"), 12) or "nos", "quantity": quantity,
                      "rate": _number(row.get("rate"), "A rate"), "received": 0.0})
    if not lines:
        raise ValueError("Add something to the order.")
    return {"vendor": vendor, "phone": _text(raw.get("phone"), 40), "note": _text(raw.get("note"), 300), "expected": expected,
            "extra_paise": round(_number(raw.get("extra"), "Tax and transport") * 100), "lines_json": json.dumps(lines)}


def normalise_received(raw: Any, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) != len(lines):
        raise ValueError("The delivery does not match this order. Reload the page and try again.")
    return [{**line, "received": _number(value, "What came")} for line, value in zip(lines, raw)]


def value_paise(order: Purchase) -> int:
    """What the order costs: all of it, or for a cancelled order only what came."""
    lines = json.loads(order.lines_json)
    if order.status == "cancelled":
        came = sum(round(line["received"] * line["rate"] * 100) for line in lines)
        return came + (order.extra_paise if any(line["received"] for line in lines) else 0)
    return sum(round(line["quantity"] * line["rate"] * 100) for line in lines) + order.extra_paise


def counted(order: Purchase) -> list[tuple[str, float]]:
    """(key, quantity) for each line that covers part of the need."""
    return [
        (line_key(line["group"], line["item"], line["detail"], line["unit"]),
         line["received"] if order.status == "cancelled" else line["quantity"])
        for line in json.loads(order.lines_json)
    ]


def owed_paise(orders: list[Purchase], payments: list[JobPayment]) -> int:
    """Promised to vendors and not paid yet. Drafts promise nothing."""
    paid: Counter = Counter()
    for payment in payments:
        if payment.purchase_id is not None:
            paid[payment.purchase_id] += payment.paise
    return sum(max(0, value_paise(o) - paid[o.id]) for o in orders if o.status != "draft")


def message(order: Purchase, address: str, brand: dict[str, Any]) -> str:
    """Text for the vendor. The client's name and the job's name are left out on purpose."""
    def amount(paise: int) -> str:
        whole = money(paise // 100).replace("INR ", "₹")  # with Indian grouping
        return f"{whole}.{paise % 100:02d}" if paise % 100 else whole

    lines = [f"Order PO-{order.job_id}-{order.number}", f"To: {order.vendor}", ""]
    for line in json.loads(order.lines_json):
        detail = f", {line['detail']}" if line["detail"] else ""
        rate = f" at {amount(round(line['rate'] * 100))}" if line["rate"] else ""
        lines.append(f"- {line['item']}{detail}: {line['quantity']:g} {line['unit']}{rate}")
    if order.extra_paise:
        lines.append(f"Tax and transport: {amount(order.extra_paise)}")
    if any(line["rate"] for line in json.loads(order.lines_json)):
        lines.append(f"Total: {amount(value_paise(order))}")
    lines.append("")
    if address:
        lines.append(f"Deliver to: {address}")
    if order.expected:
        lines.append(f"Needed by: {date.fromisoformat(order.expected).strftime('%d %b %Y')}")
    if order.note:
        lines.append(f"Note: {order.note}")
    sender = ", ".join(str(brand[k]) for k in ("studio_name", "phone") if brand.get(k))
    if sender:
        lines += ["", sender]
    return "\n".join(lines).strip()


def _order_payload(order: Purchase, paid: int, address: str, brand: dict[str, Any]) -> dict[str, Any]:
    lines = json.loads(order.lines_json)
    value = value_paise(order)
    if order.status == "ordered" and all(line["received"] >= line["quantity"] for line in lines):
        state = "received"
    elif order.status == "ordered" and any(line["received"] for line in lines):
        state = "part"
    else:
        state = order.status
    return {
        "id": order.id, "name": f"PO-{order.job_id}-{order.number}", "vendor": order.vendor, "phone": order.phone, "note": order.note,
        "expected": order.expected, "extra": order.extra_paise / 100, "status": order.status, "state": state, "lines": lines,
        "value": value / 100, "paid": paid / 100, "owed": max(0, value - paid) / 100 if order.status != "draft" else 0,
        "overpaid": max(0, paid - value) / 100, "message": message(order, address, brand),
    }


def payload(
    data: dict[str, Any], orders: list[Purchase], payments: list[JobPayment], user_id: int, brand: dict[str, Any], db: Session,
) -> dict[str, Any]:
    need = job_need(data, user_id, db)
    ordered: Counter = Counter()
    for order in orders:
        for key, quantity in counted(order):
            ordered[key] += quantity
    rows = [
        {**row, "key": key, "ordered": round(ordered[key], 2), "left": round(max(0, row["quantity"] - ordered[key]), 2),
         "over": round(max(0, ordered[key] - row["quantity"]), 2)}
        for key, row in need["rows"].items()
    ]
    # Bought for the plan, but the plan no longer asks for it: a name, size or design has changed.
    kinds = {"board", "laminate", "edge tape", "hardware"}
    unmatched = []
    for order in orders:
        for line, (key, quantity) in zip(json.loads(order.lines_json), counted(order)):
            if quantity and line["group"].lower() in kinds and key not in need["rows"]:
                unmatched.append(f"{line['item']}{', ' + line['detail'] if line['detail'] else ''}: {quantity:g} {line['unit']}")
    paid: Counter = Counter()
    for payment in payments:
        if payment.purchase_id is not None:
            paid[payment.purchase_id] += payment.paise
    return {
        "need": rows, "notes": need["notes"], "unmatched": list(dict.fromkeys(unmatched)),
        "orders": [_order_payload(o, paid[o.id], data["address"], brand) for o in orders],
        "vendors": _vendors(user_id, db),
    }


def _vendors(user_id: int, db: Session) -> list[dict[str, str]]:
    """Everyone this designer has bought from, with the latest phone number."""
    from .models import ClientJob

    found: dict[str, dict[str, str]] = {}
    rows = db.query(Purchase.vendor, Purchase.phone).join(ClientJob).filter(ClientJob.user_id == user_id).order_by(Purchase.id.desc())
    for vendor, phone in rows.limit(500):
        entry = found.setdefault(vendor.lower(), {"name": vendor, "phone": phone})
        entry["phone"] = entry["phone"] or phone
    return sorted(found.values(), key=lambda v: v["name"].lower())
