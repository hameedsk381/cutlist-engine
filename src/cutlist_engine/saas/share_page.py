"""The page a client opens from the designer's link: who it is from, what it covers and the price.

It uses the same price lines as the PDF quote, so the two always agree. Everything about
how the job is made (sheets, waste, sizes, costs, margin) stays with the designer and the
workshop's own link. Without a saved quote there is no price here at all.
"""
from __future__ import annotations

import base64
import html
from typing import Any

from .quote_pdf import money, price_lines

_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin:0; font-family:'Segoe UI',system-ui,sans-serif; background:#f4f3ef; color:#1c2430; line-height:1.5; }
.page { max-width:680px; margin:0 auto; padding:24px 16px 56px; }
.paper { background:#fff; border:1px solid #e0ddd4; border-top:5px solid var(--accent); border-radius:14px; padding:28px 24px; }
.logo { max-height:72px; max-width:220px; display:block; margin-bottom:10px; }
.studio { font-size:19px; font-weight:800; margin:0; } .small { font-size:14px; color:#4d5868; margin:2px 0; }
h1 { font-size:26px; letter-spacing:-.01em; margin:4px 0 0; overflow-wrap:anywhere; }
h2 { font-size:15px; margin:26px 0 8px; }
.for { margin-top:26px; }
table { width:100%; border-collapse:collapse; } td { padding:10px 0; border-bottom:1px solid #eae7df; vertical-align:top; overflow-wrap:anywhere; }
td.amount { text-align:right; white-space:nowrap; padding-left:16px; font-variant-numeric:tabular-nums; }
tr.room td { font-weight:800; padding-top:20px; }
tr.total td { font-weight:800; font-size:20px; border-bottom:0; border-top:2px solid var(--accent); }
.text { white-space:pre-line; margin:0; overflow-wrap:anywhere; } ul { margin:0; padding-left:20px; }
.foot { text-align:center; color:#4d5868; font-size:12px; margin-top:18px; }
.box { border:1.5px solid #cfcabd; border-radius:10px; padding:12px 14px; margin-top:14px; }
.box.ok { border-color:#15803d; background:#eefaf1; } .box.warn { border-color:#b45309; background:#fff6e6; }
form label { display:block; font-weight:600; font-size:14px; margin:12px 0 4px; }
form input, form textarea { width:100%; font:inherit; padding:12px; border:1.5px solid #b9b5a8; border-radius:10px; }
button { font:inherit; font-weight:700; padding:13px 18px; border-radius:10px; border:1.5px solid #1c2430; background:#fff; color:#1c2430; margin-top:12px; cursor:pointer; }
button.go { width:100%; background:#14532d; border-color:#14532d; color:#fff; font-size:17px; }
summary { cursor:pointer; font-weight:600; margin-top:18px; padding:6px 0; }
a { color:#14532d; } a.button { display:inline-block; border:1.5px solid #14532d; border-radius:10px; padding:11px 16px; font-weight:700; text-decoration:none; margin-top:10px; }
.photos { display:grid; grid-template-columns:repeat(auto-fill,minmax(140px,1fr)); gap:10px; }
.photos a { text-decoration:none; } .photos img { width:100%; aspect-ratio:4/3; object-fit:cover; border-radius:10px; display:block; background:#eae7df; }
@media print { .noprint { display:none; } body { background:#fff; } .page { padding:0; max-width:none; } .paper { border:0; } }
"""


def _document(title: str, body: str, accent: str = "#0f766e") -> str:
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow">'
        f"<title>{html.escape(title)}</title><style>{_STYLE}:root {{ --accent:{accent}; }}</style></head>"
        f'<body><div class="page"><div class="paper">{body}</div></div></body></html>'
    )


def render_missing() -> str:
    return _document("Link not available", "<h1>This link is not available</h1><p>Please ask your designer for a new one.</p>")


def render_progress_page(name: str, brand: dict[str, Any], logo_png: bytes | None, body: str, back: str) -> str:
    """The client's view of the site. `body` is ready-made html of what the designer shared (see site_routes.py)."""
    e = html.escape
    return _document(name, f'{_studio(brand, logo_png)}<p class="small for">Work on site</p><h1>{e(name)}</h1>'
                           f'<p class="noprint"><a href="{e(back)}">Back to the quote</a></p>{body}', brand.get("accent") or "#0f766e")


def rupees(value: float, currency: str) -> str:
    text = money(value, currency)
    return text.replace("INR ", "₹", 1) if currency == "INR" else text


def _studio(brand: dict[str, Any], logo_png: bytes | None) -> str:
    e = html.escape
    out = []
    if logo_png:
        out.append(f'<img class="logo" alt="{e(brand.get("studio_name") or "Logo")}" src="data:image/png;base64,{base64.b64encode(logo_png).decode()}">')
    if brand.get("studio_name"):
        out.append(f'<p class="studio">{e(brand["studio_name"])}</p>')
    contact = " · ".join(e(brand[k]) for k in ("phone", "email") if brand.get(k))
    tax_id = f'{e(brand.get("tax_name") or "Tax ID")}: {e(brand["tax_id"])}' if brand.get("tax_id") else ""
    out += [f'<p class="small">{line}</p>' for line in (contact, e(brand.get("address") or ""), tax_id) if line]
    return "".join(out)


def render_share_page(
    *, project_name: str, brand: dict[str, Any], logo_png: bytes | None = None,
    summary: dict[str, Any] | None = None, totals: dict[str, Any] | None = None, above: str = "", below: str = "",
    hide_stages: bool = False,
) -> str:
    """`summary` is None while there is no finished plan; `totals` is None when no quote is saved.

    `above` and `below` are ready-made html around the price (see approval.py). `hide_stages` leaves out
    the payment stages when `above` or `below` already shows them with what was paid."""
    e = html.escape
    out = [_studio(brand, logo_png)]
    if totals and totals.get("customer"):
        out.append(f'<p class="small for">Prepared for <strong>{e(totals["customer"])}</strong></p><h1>{e(project_name)}</h1>')
    else:
        out.append(f'<h1 class="for">{e(project_name)}</h1>')

    out.append(above)
    units = ((summary or {}).get("home") or {}).get("units") or []
    if units:
        listed = "".join(f"<li>{e(u['name'])}{f' × {u_n}' if (u_n := u['quantity']) > 1 else ''}</li>" for u in units)
        out.append(f"<h2>What this covers</h2><ul>{listed}</ul>")

    if summary is None:
        out.append("<h2>Price</h2><p>This quote is still being prepared. Please open this link again later.</p>")
    elif not totals:
        out.append("<h2>Price</h2><p>The price is not ready yet. Your designer will share it with you.</p>")
    else:
        currency = totals.get("currency") or "INR"
        priced = price_lines(totals, bool(brand.get("show_breakdown")), float(brand.get("tax_percent") or 0))
        lines = priced["lines"]
        if currency == "INR":  # the web can show the rupee sign, which the PDF's font does not have
            lines = [(label.replace(" at INR ", " at ₹"), amount) for label, amount in lines]
        rows = [(label, amount, "") for label, amount in lines]
        if priced["tax"]:
            rows.append(("Total before tax" if lines else "Price", priced["total"], ""))
            rows.append((f"{brand.get('tax_name') or 'Tax'} {float(brand['tax_percent']):g}%", priced["tax"], ""))
        rows.append(("Total (including tax)" if priced["tax"] else "Total", priced["grand"], ' class="total"'))
        cells = "".join(f'<tr class="room"><td colspan="2">{e(label)}</td></tr>' if amount is None else
                        f'<tr{style}><td>{e(label)}</td><td class="amount">{e(rupees(amount, currency))}</td></tr>'
                        for label, amount, style in rows)
        out.append(f"<h2>Price</h2><table><tbody>{cells}</tbody></table>")
        if totals.get("payments") and not hide_stages:
            stages = "".join(f'<tr><td>{e(p["label"])}</td><td class="amount">{rupees(p["amount"], currency)}</td></tr>' for p in totals["payments"])
            out.append(f'<h2>How you pay{" (with tax)" if priced["tax"] else ""}</h2><table><tbody>{stages}</tbody></table>')
        if totals.get("note"):
            out.append(f'<h2>Notes</h2><p class="text">{e(totals["note"])}</p>')
        if brand.get("terms"):
            out.append(f'<h2>Terms</h2><p class="text">{e(brand["terms"])}</p>')
    out.append(below)
    return _document(project_name, "".join(out), brand.get("accent") or "#0f766e").replace(
        "</div></div></body>", '</div><p class="foot">Prepared with CutList</p></div></body>')
