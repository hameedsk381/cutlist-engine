"""The money of a client job: what was agreed, received, spent, and what is due now.

What the client owes comes only from the version they approved. Its stages carry fixed
rupee amounts, so approving an extra later never makes an advance that was paid in full
look short: the extra is a line of its own.

Entries are what the designer typed in. Nothing here moves money or talks to a bank, and
this is not an accounting ledger. Amounts are kept in paise, as whole numbers.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .models import ClientJob, JobPayment, QuoteVersion

METHODS = ("upi", "bank", "cash", "cheque", "other")
MAX_STAGES = 12
MAX_ENTRIES = 2000
_LIMIT = 1_000_000_000
_IST = timezone(timedelta(hours=5, minutes=30))
WHOLE = "Full payment"


# ---------------------------------------------------------------------------
# Stages, as part of the quote
# ---------------------------------------------------------------------------

def normalise_stages(raw: Any) -> list[dict[str, Any]]:
    """The stages typed on a job: labels with percents that make 100. Raises ValueError."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_STAGES:
        raise ValueError(f"A job can have at most {MAX_STAGES} payment stages.")
    stages: list[dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("A payment stage is not valid.")
        label = " ".join(str(row.get("label") or "").split())[:80]
        try:
            percent = round(float(row.get("percent") or 0), 2)
        except (TypeError, ValueError) as exc:
            raise ValueError("The percent of a payment stage must be a number.") from exc
        if not label and not percent:
            continue  # an empty row on the form
        if not label or not 0 < percent <= 100:
            raise ValueError("Give every payment stage a name and a percent above 0.")
        if label.lower() in {s["label"].lower() for s in stages}:
            raise ValueError(f"Two payment stages are called \"{label}\". Give each its own name.")
        stages.append({"label": label, "percent": percent})
    total = round(sum(s["percent"] for s in stages), 2)
    if stages and abs(total - 100) > 0.01:
        raise ValueError(f"The payment stages add up to {total:g}%. They must make 100%.")
    return stages


def stage_amounts(stages: list[dict[str, Any]], grand: int, first_grand: int | None, first_number: int | None) -> list[dict[str, Any]]:
    """Fixed rupees for each stage of a version. They always add up to `grand`.

    Once a version has been approved, stages stay shares of that first agreed price. Later
    extras are added as their own line, and a reduction comes off the last stages.
    """
    if not stages:
        return []
    base = grand if first_grand is None else first_grand
    rows = [{"label": s["label"], "amount": int(base * s["percent"] / 100 + 0.5)} for s in stages]
    rows[-1]["amount"] += base - sum(r["amount"] for r in rows)
    change = grand - base
    if change > 0:
        rows.append({"label": f"Changes since version {first_number}", "amount": change})
    for row in reversed(rows):
        if change < 0:
            off = min(row["amount"], -change)
            row["amount"] -= off
            change += off
    return [r for r in rows if r["amount"] > 0]


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------

def normalise_entry(raw: Any) -> dict[str, Any]:
    """One payment in or out. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict) or raw.get("direction") not in ("in", "out"):
        raise ValueError("Say whether the money came in or went out.")
    try:
        paise = round(float(raw.get("amount") or 0) * 100)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("The amount must be a number.") from exc
    if not 0 < paise <= _LIMIT * 100:
        raise ValueError("The amount must be more than zero.")
    try:
        day = date.fromisoformat(str(raw.get("date") or ""))
    except ValueError as exc:
        raise ValueError("Choose the date of the payment.") from exc
    if not date(2000, 1, 1) <= day <= datetime.now(_IST).date() + timedelta(days=1):
        raise ValueError("The date of a payment cannot be in the future.")
    method = raw.get("method") or "other"
    if method not in METHODS:
        raise ValueError("That way of paying is not valid.")
    party = " ".join(str(raw.get("party") or "").split())[:120]
    if raw["direction"] == "out" and not party:
        raise ValueError("Say who or what the money was for.")
    return {"direction": raw["direction"], "paise": paise, "day": day.isoformat(), "method": method,
            "party": party, "note": " ".join(str(raw.get("note") or "").split())[:200]}


def rupees_of(paise: int) -> float:
    return paise / 100


# ---------------------------------------------------------------------------
# Where the job stands
# ---------------------------------------------------------------------------

def stage_rows(approved: QuoteVersion) -> list[dict[str, Any]]:
    copy = json.loads(approved.snapshot_json)
    return copy.get("payments") or [{"label": WHOLE, "amount": copy["grand"]}]


def standing(job: ClientJob, approved: QuoteVersion | None, entries: list[JobPayment]) -> dict[str, Any]:
    """What the client agreed to pay, has paid and owes now. Safe to show to the client.

    A stage is owed once the designer has marked it as reached. Money received settles the
    reached stages first, in order, then the ones still to come.
    """
    received = sum(e.paise for e in entries if e.direction == "in")
    if approved is None:
        return {"agreed": None, "received": rupees_of(received), "due": 0.0, "balance": None, "extra": 0.0, "stages": []}
    reached = set(json.loads(job.reached_json or "[]"))
    rows = [{**r, "reached": r["label"] in reached} for r in stage_rows(approved)]
    left = received
    for row in sorted(rows, key=lambda r: not r["reached"]):  # stable, so each group keeps its order
        amount = row["amount"] * 100
        paid = min(left, amount)
        left -= paid
        row["paid"] = rupees_of(paid)
        row["state"] = "paid" if paid == amount else "due" if row["reached"] else "part" if paid else "later"
    agreed = sum(r["amount"] for r in rows) * 100
    owed = sum(r["amount"] for r in rows if r["reached"]) * 100
    return {
        "agreed": rupees_of(agreed), "received": rupees_of(received), "due": rupees_of(max(0, owed - received)),
        "balance": rupees_of(max(0, agreed - received)), "extra": rupees_of(max(0, received - agreed)), "stages": rows,
    }


def profit(
    approved: QuoteVersion | None, entries: list[JobPayment], planned_cost: int, owed: int = 0,
) -> dict[str, Any]:
    """The designer's side only. Tax is left out, because it is not theirs to keep.

    `owed` is the paise promised to vendors and not paid yet: spent in all but name."""
    spent = sum(e.paise for e in entries if e.direction == "out")
    received = sum(e.paise for e in entries if e.direction == "in")
    gone = spent + owed
    out = {"spent": rupees_of(spent), "owed": rupees_of(owed), "planned_cost": planned_cost, "in_hand": rupees_of(received - spent),
           "before_tax": None, "tax": None, "expected": None, "over_plan": rupees_of(max(0, gone - planned_cost * 100))}
    if approved is not None:
        copy = json.loads(approved.snapshot_json)
        # Until money gone passes the plan the plan is the better guess; after that, the real figure is.
        out |= {"before_tax": copy["total"], "tax": copy["tax"],
                "expected": rupees_of(copy["total"] * 100 - max(gone, planned_cost * 100))}
    return out


def entry_payload(entry: JobPayment) -> dict[str, Any]:
    return {"id": entry.id, "direction": entry.direction, "amount": rupees_of(entry.paise), "date": entry.day,
            "method": entry.method, "party": entry.party, "note": entry.note, "purchase_id": entry.purchase_id}
