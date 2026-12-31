"""The price of one sheet for each board in a plan.

The main board's price is `config_json["sheet_cost"]`, entered with the upload.
Boards of another thickness have their own in `config_json["sheet_prices"]`,
keyed like the plan's materials ("6mm"). Until one is entered, the main price is
used and the board is reported as not priced.

A price never changes how parts are cut, so a finished plan is re-priced in
place instead of being run again.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

MAIN = "default"
_LIMIT = 10_000_000.0


def normalise_prices(raw: Any) -> dict[str, float | None]:
    """Validate prices from the web app; None clears one. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict) or len(raw) > 100:
        raise ValueError("The board prices are not valid.")
    prices: dict[str, float | None] = {}
    for key, value in raw.items():
        if value is None or value == "":
            prices[str(key)[:100]] = None
            continue
        try:
            price = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("A board price must be a number.") from exc
        if not 0 <= price <= _LIMIT:
            raise ValueError("A board price must be zero or more.")
        prices[str(key)[:100]] = round(price, 2)
    return prices


def update_config(config: dict[str, Any], prices: dict[str, float | None]) -> bool:
    """Store prices in a project's settings. Returns whether anything changed."""
    before = (config.get("sheet_cost"), dict(config.get("sheet_prices") or {}))
    own = dict(config.get("sheet_prices") or {})
    for key, price in prices.items():
        if key == MAIN:
            if price is not None:  # the main board always has a price
                config["sheet_cost"] = price
        elif price is None:
            own.pop(key, None)
        else:
            own[key] = price
    config["sheet_prices"] = own
    return before != (config.get("sheet_cost"), own)


def board_prices(summary: dict[str, Any], config: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per kind of board in the plan, thickest first."""
    thickness: dict[str, Counter] = {}
    for board in summary.get("boards") or []:
        thickness.setdefault(board["material"], Counter())[round(board["thickness"], 1)] += 1
    counts: dict[str, int] = {}
    for sheet in summary.get("sheets") or []:
        counts[sheet["material"]] = counts.get(sheet["material"], 0) + (not sheet.get("is_offcut_stock"))
    own = config.get("sheet_prices") or {}
    main = float(config.get("sheet_cost") or 0)
    rows = [
        {
            "key": key,
            "thickness": thickness[key].most_common(1)[0][0] if key in thickness else None,
            "sheets": sheets,
            "price": float(main if key == MAIN else own.get(key, main)),
            "priced": key == MAIN or key in own,
        }
        for key, sheets in counts.items()
    ]
    return sorted(rows, key=lambda r: -(r["thickness"] or 0))


def reprice(summary: dict[str, Any], config: dict[str, Any]) -> None:
    """Put the current prices into a finished plan (or its report file), in place."""
    own = config.get("sheet_prices") or {}
    main = float(config.get("sheet_cost") or 0)
    sheets = summary.get("sheets") or []
    for sheet in sheets:  # a piece from the offcut shelf stays free
        sheet["sheet_cost"] = 0.0 if sheet.get("is_offcut_stock") else float(own.get(sheet["material"], main))
    totals = summary.get("material_summary")
    if totals:
        kinds = {sheet["material"] for sheet in sheets}
        single = float(own.get(next(iter(kinds)), main)) if len(kinds) == 1 else 0.0
        totals["total_material_cost"] = round(sum(sheet["sheet_cost"] for sheet in sheets), 2)
        totals["sheet_cost"] = single
        # With several boards it is not recorded which one the saved sheets were of.
        totals["cost_savings_vs_worst_strategy"] = round(
            float(totals.get("sheet_savings_vs_worst_strategy") or 0) * single, 2
        )
    for option in summary.get("sheet_size_options") or []:  # only made when every part is the main board
        option["sheet_cost"] = round(main, 2)
        option["total_cost"] = round(option["sheet_count"] * main, 2)
    if summary.get("manufacturing_insights"):
        summary["manufacturing_insights"] = [
            line for line in summary["manufacturing_insights"] if "worst-performing strategy" not in str(line)
        ]


def reprice_report(path: Path, config: dict[str, Any]) -> None:
    """The same for the downloadable report.json, if the plan has one."""
    if not path.is_file():
        return
    report = json.loads(path.read_text(encoding="utf-8"))
    reprice(report, config)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
