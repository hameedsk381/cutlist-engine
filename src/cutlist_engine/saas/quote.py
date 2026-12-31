"""Client quote on top of a cutting plan: tape, labour, hardware and margin.

There are two ways to set the price. "cost" adds a margin to the costs. "area"
charges a rate per square foot of front (height x width of the unit's face), the
way built-in furniture is commonly priced in India; the margin is then whatever
the price leaves after the same costs, and can be a loss.

The quote inputs are stored per project (inside `config_json["quote"]`). The
totals are always recomputed from the latest plan, so a re-run with different
edge banding or sheet count keeps the quote in step.
"""
from __future__ import annotations

from typing import Any

_MONEY_FIELDS = ("labour", "hardware", "other", "edge_band_rate")
_LIMIT = 100_000_000.0
_MAX_AREAS = 50
_MAX_SIDE_MM = 50_000.0
_SQFT_MM2 = 304.8 * 304.8


def normalise_quote(raw: Any) -> dict[str, Any]:
    """Validate quote inputs. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict):
        raise ValueError("The quote must be a set of named amounts.")
    quote: dict[str, Any] = {}
    for field in _MONEY_FIELDS:
        try:
            value = float(raw.get(field) or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"'{field}' must be a number.") from exc
        if not 0 <= value <= _LIMIT:
            raise ValueError(f"'{field}' must be zero or more.")
        quote[field] = round(value, 2)
    try:
        margin = float(raw.get("margin_percent") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("'margin_percent' must be a number.") from exc
    if not 0 <= margin <= 500:
        raise ValueError("The margin must be between 0 and 500 percent.")
    quote["margin_percent"] = round(margin, 2)
    quote["customer"] = str(raw.get("customer") or "").strip()[:120]
    quote["note"] = str(raw.get("note") or "").strip()[:500]
    quote["pricing"] = raw.get("pricing") or "cost"
    if quote["pricing"] not in ("cost", "area"):
        raise ValueError("A quote is priced from costs or from the front area.")
    quote["areas"] = _normalise_areas(raw.get("areas"), rate_needed=quote["pricing"] == "area")
    return quote


def _normalise_areas(raw: Any, rate_needed: bool) -> list[dict[str, Any]]:
    if raw is None:
        raw = []
    if not isinstance(raw, list) or len(raw) > _MAX_AREAS:
        raise ValueError(f"A quote can have at most {_MAX_AREAS} front areas.")
    areas = []
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("A front area is not valid.")
        try:
            width, height, rate = (float(row.get(k) or 0) for k in ("width", "height", "rate"))
        except (TypeError, ValueError) as exc:
            raise ValueError("The width, height and rate of a front area must be numbers.") from exc
        if not (0 <= width <= _MAX_SIDE_MM and 0 <= height <= _MAX_SIDE_MM and 0 <= rate <= _LIMIT):
            raise ValueError("The width, height or rate of a front area is out of range. Sizes are in mm.")
        name = " ".join(str(row.get("name") or "").split())[:80]
        if not (width or height or rate or name):
            continue  # an empty row on the form
        if not width or not height or (rate_needed and not rate):
            raise ValueError(f"Fill in the width, height{' and rate' if rate_needed else ''} of every front area.")
        areas.append({"name": name, "width": round(width, 1), "height": round(height, 1), "rate": round(rate, 2)})
    if rate_needed and not areas:
        raise ValueError("Add at least one front area with its rate.")
    return areas


def price_areas(areas: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Square feet and whole-rupee amount per row, worked out so a client can check the sum by hand."""
    priced = []
    for area in areas or []:
        sqft = round(area["width"] * area["height"] / _SQFT_MM2, 2)
        priced.append({**area, "sqft": sqft, "amount": int(sqft * area["rate"] + 0.5)})
    return priced


def quote_totals(summary: dict[str, Any] | None, quote: dict[str, Any] | None) -> dict[str, Any] | None:
    """Price a plan. Returns None when no quote has been saved or no plan exists."""
    if not quote or not summary:
        return None
    material_summary = summary.get("material_summary") or {}
    material = float(material_summary.get("total_material_cost") or 0)
    tape_m = float((summary.get("edge_banding") or {}).get("total_m") or 0)
    tape = round(tape_m * float(quote.get("edge_band_rate") or 0), 2)
    labour = float(quote.get("labour") or 0)
    hardware = float(quote.get("hardware") or 0)
    other = float(quote.get("other") or 0)
    subtotal = round(material + tape + labour + hardware + other, 2)
    areas = price_areas(quote.get("areas"))
    by_area = quote.get("pricing") == "area"
    if by_area:
        total = float(sum(a["amount"] for a in areas))
        margin = round(total - subtotal, 2)
    else:
        margin = round(subtotal * float(quote.get("margin_percent") or 0) / 100.0, 2)
        total = round(subtotal + margin, 2)
    return {
        "pricing": "area" if by_area else "cost",
        "areas": areas,
        "area_sqft": round(sum(a["sqft"] for a in areas), 2),
        "currency": material_summary.get("currency") or "INR",
        "material": round(material, 2),
        "edge_banding": tape,
        "edge_banding_m": round(tape_m, 2),
        "labour": labour,
        "hardware": hardware,
        "other": other,
        "subtotal": subtotal,
        "margin": margin,
        "total": total,
        "customer": quote.get("customer", ""),
        "note": quote.get("note", ""),
    }
