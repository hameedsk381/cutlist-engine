"""The page a workshop opens from the designer's link: what to cut, never what it costs.

Server-rendered with no scripts, so it opens on any phone and prints cleanly.
It is built only from the fields named here. A whole plan is never dumped into
the page, so a price added to a plan later cannot leak out through it.
"""
from __future__ import annotations

import hashlib
import html
import json
from typing import Any

from .order import order_rows

_HINDI = {
    "Cutting plan": "कटिंग प्लान", "Version {n}": "वर्शन {n}", "Print": "प्रिंट",
    "Check your printout. If it does not say version {n}, it is old: throw it away.":
        "अपना प्रिंट जाँचें। अगर उस पर वर्शन {n} नहीं लिखा है तो वह पुराना है, उसे फेंक दें।",
    "Note from the designer": "डिज़ाइनर का नोट", "What this job needs": "इस काम में क्या लगेगा",
    "Board": "बोर्ड", "Laminate": "लैमिनेट", "Edge tape": "किनारे की टेप", "Hardware": "हार्डवेयर", "Hanging rail": "हैंगिंग रॉड",
    "not confirmed by the designer": "डिज़ाइनर ने पक्का नहीं किया है",
    "Files": "फ़ाइलें", "Part labels": "पार्ट के लेबल", "Parts list (CSV)": "पार्ट की लिस्ट (CSV)",
    "Machine drawings (DXF)": "मशीन ड्रॉइंग (DXF)", "G-code (test with an air cut first)": "G-code (पहले हवा में चलाकर जाँचें)",
    "Sheet {n}": "शीट {n}", "from the offcut shelf": "बचे टुकड़ों में से", "Part": "पार्ट", "Cut size (mm)": "कटाई का साइज़ (mm)",
    "Finished size": "तैयार साइज़", "Tape": "टेप", "Grain": "ग्रेन", "along the length": "लंबाई के साथ", "Qty": "संख्या",
    "Label": "लेबल", "Thickness": "मोटाई", "Cutting order": "कटाई का क्रम", "Stage {n}": "चरण {n}", "All parts": "सभी पार्ट",
    "top edge": "ऊपरी किनारे", "left edge": "बाएँ किनारे",
    "Cut the {piece} piece: {d} mm from the {edge}": "{piece} का टुकड़ा काटें: {edge} से {d} मिमी पर",
    "Trim the waste off the {piece} piece: {d} mm from the {edge}": "{piece} के टुकड़े से बेकार हिस्सा काटें: {edge} से {d} मिमी पर",
    "part {list} done": "पार्ट {list} तैयार",
    "Distances are to the near side of the blade. The blade is {kerf} mm.": "दूरी ब्लेड के पास वाले किनारे तक है। ब्लेड {kerf} मिमी का है।",
    "This sheet cannot be cut with straight edge-to-edge cuts. Use the machine drawing.":
        "यह शीट सीधे आर-पार कट से नहीं कट सकती। मशीन ड्रॉइंग इस्तेमाल करें।",
    "all 4 edges": "चारों किनारे", "both long edges": "दोनों लंबे किनारे", "one long edge": "एक लंबा किनारा", "see the label": "लेबल देखें",
    "Not a plain rectangle: cut this size first, then shape it from the machine drawing.":
        "सीधा आयत नहीं है: पहले इस साइज़ में काटें, फिर मशीन ड्रॉइंग से आकार दें।",
    "Not a plain rectangle: cut this size first, then mark and make these cutouts.":
        "सीधा आयत नहीं है: पहले इस साइज़ में काटें, फिर ये कटआउट निशान लगाकर काटें।",
    "Cut out {w} × {h} mm": "{w} × {h} मिमी काटकर निकालें", "Round hole, {w} mm across": "गोल छेद, {w} मिमी चौड़ा",
    "{d} mm from the left": "बाएँ से {d} मिमी", "{d} mm from the front": "सामने से {d} मिमी", "{d} mm from the bottom": "नीचे से {d} मिमी",
    "Measure on the finished board, as it stands in the unit seen from the front.": "तैयार बोर्ड पर नापें, जैसे वह यूनिट में सामने से दिखता है।",
    "STOP: do not cut yet": "रुकें: अभी न काटें",
    "The designer is changing this plan. Open this link again later.": "डिज़ाइनर यह प्लान बदल रहे हैं। यह लिंक थोड़ी देर बाद फिर खोलें।",
    "This plan is not ready to cut. Ask the designer.": "यह प्लान कटाई के लिए तैयार नहीं है। डिज़ाइनर से पूछें।",
    "A unit in this home has changed since this plan was made. Ask the designer before you cut.":
        "इस प्लान के बाद घर की एक यूनिट बदल गई है। काटने से पहले डिज़ाइनर से पूछें।",
    "{n} part(s) are bigger than the sheet and are NOT in this plan. Ask the designer.":
        "{n} पार्ट शीट से बड़े हैं और इस प्लान में नहीं हैं। डिज़ाइनर से पूछें।",
    "This link is not available": "यह लिंक उपलब्ध नहीं है", "Ask the designer for a new one.": "डिज़ाइनर से नया लिंक माँगें।",
    "sheets": "शीट", "nos": "नग", "m": "मी", "Main laminate": "मुख्य लैमिनेट", "Inner laminate": "अंदर का लैमिनेट",
}

_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin:0; font-family:'Segoe UI',system-ui,sans-serif; background:#fafafa; color:#171717; font-size:15px; line-height:1.45; }
.page { max-width:900px; margin:0 auto; padding:20px 16px 56px; }
h1 { font-size:26px; margin:4px 0; overflow-wrap:anywhere; } h2 { font-size:18px; margin:0 0 10px; } h3 { font-size:15px; margin:16px 0 6px; }
.meta { color:#525252; margin:0; }
.top { display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap; align-items:flex-start; }
.version { background:#171717; color:#fff; border-radius:12px; padding:8px 16px; font-weight:600; font-size:20px; text-align:center; }
.version small { display:block; font-weight:500; font-size:12px; }
section, .box { background:#fff; border:1px solid #e5e5e5; border-radius:12px; padding:16px; margin-top:14px; }
.box { font-weight:600; } .warn { background:#fffbeb; border-color:#b45309; } .stop { background:#fef2f2; border-color:#b91c1c; }
.stop h1 { color:#b91c1c; }
.scroll { overflow-x:auto; }
table { width:100%; border-collapse:collapse; font-size:14px; }
th { text-align:left; color:#525252; border-bottom:1px solid #d4d4d4; padding:6px; } td { border-bottom:1px solid #e5e5e5; padding:7px 6px; vertical-align:top; }
.no { font-weight:600; } .do { font-size:13px; color:#171717; } .n { font-variant-numeric:tabular-nums; white-space:nowrap; }
svg { width:100%; height:auto; display:block; margin:6px 0 12px; }
ul.plain { list-style:none; padding:0; margin:0; } ul.plain li { padding:4px 0; }
.files a { display:inline-block; border:1px solid #171717; border-radius:8px; padding:10px 14px; margin:0 8px 8px 0; font-weight:600; text-decoration:none; }
a { color:#171717; }
ol.cuts { padding-left:28px; margin:4px 0; } ol.cuts li { padding:4px 0; }
.stage { color:#525252; font-weight:600; margin:10px 0 2px; } .muted { color:#525252; }
@media print { body { background:#fff; font-size:12px; } .page { max-width:none; padding:0; } .noprint { display:none; }
  section { border:0; padding:0; } .sheet { break-before:page; } tr, svg { break-inside:avoid; } }
"""


def _tr(lang: str):
    def t(text: str, **values: Any) -> str:
        if lang == "hi":
            text = _HINDI.get(text, text)
        return text.format(**values) if values else text
    return t


def _mm(value: Any) -> str:
    return f"{round(float(value or 0), 1):g}"


def _tidy(name: Any) -> str:
    text = str(name or "").replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def fingerprint(summary: dict[str, Any], order: dict[str, Any], note: str) -> str:
    """Changes only when the workshop would cut, tape, press or fit something differently."""
    boards = sorted(
        [b["id"], b.get("label"), b["length"], b["width"], b["thickness"], b["material"], b.get("edge_band"),
         bool(b.get("grain_locked")), b.get("contour"), b.get("holes"),
         order["settings"]["laminate"].get(b["id"], "")]
        for b in summary.get("boards") or []
    )
    sheets = [
        [s["width"], s["height"], s["material"], bool(s.get("is_offcut_stock")),
         sorted([p["board_id"], round(p["x"], 1), round(p["y"], 1), p["rotation"]] for p in s.get("parts") or [])]
        for s in summary.get("sheets") or []
    ]
    left_out = sorted(b["id"] for b in summary.get("oversize_parts") or [])
    content = [boards, sheets, left_out, order_rows(order), note]
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()[:24]


def _document(title: str, body: str, lang: str) -> str:
    return (
        f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow">'
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head><body><div class=\"page\">{body}</div></body></html>"
    )


def render_stop(name: str, message: str, lang: str) -> str:
    """Shown while there is no plan that is safe to cut from."""
    t = _tr(lang)
    heading = t("STOP: do not cut yet")
    return _document(name, f'<div class="box stop"><h1>{heading}</h1><p>{html.escape(name)}</p><p>{t(message)}</p></div>', lang)


def render_missing(lang: str) -> str:
    t = _tr(lang)
    return _document("CutList", f'<div class="box"><h1>{t("This link is not available")}</h1><p>{t("Ask the designer for a new one.")}</p></div>', lang)


def _tape(band: list[float] | None, t) -> str:
    if not band or not any(band):
        return ""
    top, right, bottom, left = band
    if all(band):
        where = "all 4 edges"
    elif left and right and not (top or bottom):
        where = "both long edges"
    elif (left or right) and not (top or bottom):
        where = "one long edge"
    else:
        where = "see the label"
    return f"{max(band):g} mm, {t(where)}"


def _is_shaped(board: dict[str, Any]) -> bool:
    contour = board.get("contour") or []
    if board.get("holes"):
        return True
    if not contour:
        return False
    xs, ys = {round(p[0], 1) for p in contour}, {round(p[1], 1) for p in contour}
    return len(contour) != 4 or len(xs) != 2 or len(ys) != 2


def _cutouts(board: dict[str, Any], t) -> str:
    lines = []
    for c in board["cutouts"]:
        size = t("Round hole, {w} mm across", w=_mm(c["width"])) if c["shape"] == "round" else t("Cut out {w} × {h} mm", w=_mm(c["width"]), h=_mm(c["height"]))
        where = ", ".join(t(f"{{d}} mm from the {edge}", d=_mm(d)) for edge, d in c["from"] if edge in ("left", "front", "bottom"))
        lines.append(f'<div class="do"><strong>{size}</strong>: {where}</div>')
    return (
        f'<div class="do">{t("Not a plain rectangle: cut this size first, then mark and make these cutouts.")}</div>{"".join(lines)}'
        f'<div class="do muted">{t("Measure on the finished board, as it stands in the unit seen from the front.")}</div>'
    )


def _drawing(sheet: dict[str, Any], boards: dict[str, Any], numbers: dict[str, int]) -> str:
    width, height = sheet["width"], sheet["height"]
    pad = max(width, height) * 0.03
    shapes = [f'<rect x="0" y="0" width="{width:g}" height="{height:g}" fill="#efe6d2" stroke="#171717" stroke-width="5"/>']
    for part in sheet.get("parts") or []:
        x, y, w, h = part["x"], part["y"], part["length"], part["width"]
        shapes.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="#fff" stroke="#171717" stroke-width="4"/>')
        upright = h > w * 1.2
        long_side, short_side = (h, w) if upright else (w, h)
        size = max(24.0, min(170.0, short_side * 0.5, long_side * 0.22))
        board = boards.get(part["board_id"], {})
        text = f"#{numbers.get(part['board_id'], '?')}"
        detail = f"{_mm(board.get('length'))} × {_mm(board.get('width'))}"
        cx, cy = x + w / 2, y + h / 2
        turn = f' transform="rotate(-90 {cx:g} {cy:g})"' if upright else ""
        small = size * 0.5
        two_lines = short_side > size + small * 1.6 and long_side > len(detail) * small * 0.6
        shapes.append(
            f'<g{turn} text-anchor="middle" font-family="Segoe UI, sans-serif" fill="#171717">'
            f'<text x="{cx:g}" y="{cy + (0 if two_lines else size * 0.35):.0f}" font-size="{size:.0f}" font-weight="800">{text}</text>'
            + (f'<text x="{cx:g}" y="{cy + small * 1.3:.0f}" font-size="{small:.0f}">{detail}</text>' if two_lines else "")
            + "</g>"
        )
    return (f'<svg viewBox="{-pad:.0f} {-pad:.0f} {width + 2 * pad:.0f} {height + 2 * pad:.0f}" role="img" '
            f'aria-label="Sheet {html.escape(str(sheet.get("sheet_id", "")))}">{"".join(shapes)}</svg>')


def _cuts(sheet: dict[str, Any], numbers: dict[str, int], t) -> str:
    cuts = sheet.get("cuts")
    if not cuts:
        return ""
    if not cuts.get("ok"):
        return f'<p class="muted">{t("This sheet cannot be cut with straight edge-to-edge cuts. Use the machine drawing.")}</p>'
    if not cuts["steps"]:
        return ""
    rows, stage = [f"<h3>{t('Cutting order')}</h3>"], None
    for step in cuts["steps"]:
        if step["stage"] != stage:
            rows.append(("</ol>" if stage is not None else "") + f'<p class="stage">{t("Stage {n}", n=step["stage"] + 1)}</p><ol class="cuts">')
            stage = step["stage"]
        words = ("Trim the waste off the {piece} piece: {d} mm from the {edge}" if step["kind"] == "trim"
                 else "Cut the {piece} piece: {d} mm from the {edge}")
        text = t(words, piece=f"{_mm(step['piece'][0])} × {_mm(step['piece'][1])}", d=_mm(step["from_edge"]),
                 edge=t("top edge" if step["direction"] == "horizontal" else "left edge"))
        done = ", ".join(f"#{numbers[i]}" for i in step["frees"] if i in numbers)
        finished = f" → <strong>{t('part {list} done', list=done)}</strong>" if done else ""
        rows.append(f'<li value="{step["step"]}">{text}{finished}</li>')
    kerf = _mm(cuts["steps"][0]["kerf"])
    rows.append(f'</ol><p class="muted">{t("Distances are to the near side of the blade. The blade is {kerf} mm.", kerf=kerf)}</p>')
    return "".join(rows)


def render_workshop_page(
    *, name: str, studio: str, contact: str, version: int, date: str, note: str, summary: dict[str, Any],
    order: dict[str, Any], files: dict[str, str], stale_home: bool, lang: str, other_lang_url: str,
) -> str:
    """`files` maps a caption to its address. Only what is cut, taped, pressed and fitted is shown."""
    t, e = _tr(lang), html.escape
    boards = {b["id"]: b for b in summary.get("boards") or []}
    cutlist = summary.get("cutlist") or []
    numbers = {i: n for n, item in enumerate(cutlist, start=1) for i in item.get("board_ids") or []}
    chosen = order["settings"]["laminate"]
    kinds = {r["key"].split(":", 1)[1]: r["name"] for r in order["laminates"]}

    def laminate(board_id: str) -> str:
        choice = chosen.get(board_id, "")
        names = [t(kinds.get(k, "")) or k for k in choice]
        return f"{names[0]} × 2" if len(names) == 2 and names[0] == names[1] else " + ".join(names)

    out = [
        '<div class="top"><div>',
        f'<p class="meta">{e(studio) + " · " if studio else ""}{t("Cutting plan")}</p><h1>{e(name)}</h1>',
        f'<p class="meta">{e(contact)}</p>' if contact else "",
        f'<p class="noprint"><a href="{e(other_lang_url)}">{"English" if lang == "hi" else "हिन्दी"}</a></p></div>',
        f'<div class="version">{t("Version {n}", n=version)}<small>{e(date)}</small></div></div>',
        f'<div class="box warn">{t("Check your printout. If it does not say version {n}, it is old: throw it away.", n=version)}</div>',
    ]
    if stale_home:
        out.append(f'<div class="box stop">{t("A unit in this home has changed since this plan was made. Ask the designer before you cut.")}</div>')
    left_out = len(summary.get("oversize_parts") or [])
    if left_out:
        out.append(f'<div class="box stop">{t("{n} part(s) are bigger than the sheet and are NOT in this plan. Ask the designer.", n=left_out)}</div>')
    if note:
        out.append(f'<section><h2>{t("Note from the designer")}</h2><p>{e(note).replace(chr(10), "<br>")}</p></section>')

    needs, group = [], None
    for row_group, item, detail, quantity, unit in order_rows(order):
        if row_group != group:
            unsure = f' <span class="muted">({t("not confirmed by the designer")})</span>' if row_group == "Hardware" and order["hardware_is_suggested"] else ""
            needs.append(("</ul>" if group else "") + f'<h3>{t(row_group)}{unsure}</h3><ul class="plain">')
            group = row_group
        needs.append(f'<li><strong>{e(t(item))}</strong>{", " + e(detail) if detail else ""}: <span class="n">{quantity} {t(unit)}</span></li>')
    if needs:
        out.append(f'<section><h2>{t("What this job needs")}</h2>{"".join(needs)}</ul></section>')
    if files:
        links = "".join(f'<a href="{e(url)}">{t(caption)}</a>' for caption, url in files.items())
        out.append(f'<section class="files noprint"><h2>{t("Files")}</h2>{links}</section>')

    for sheet in summary.get("sheets") or []:
        parts = sorted(sheet.get("parts") or [], key=lambda p: numbers.get(p["board_id"], 0))
        thickness = boards.get(parts[0]["board_id"], {}).get("thickness") if parts else None
        rows = []
        for part in parts:
            board = boards.get(part["board_id"], {})
            finished = (board.get("finished_length") or board.get("length"), board.get("finished_width") or board.get("width"))
            # Under the name and not in columns: on a phone, columns run off the screen and get missed.
            details = [
                (t("Finished size"), f"{_mm(finished[0])} × {_mm(finished[1])}"
                 if finished != (board.get("length"), board.get("width")) else ""),
                (t("Tape"), _tape(board.get("edge_band"), t)),
                (t("Laminate"), e(laminate(part["board_id"]))),
                (t("Grain"), t("along the length") if board.get("grain_locked") else ""),
            ]
            extra = "".join(f'<div class="do">{label}: <strong>{value}</strong></div>' for label, value in details if value)
            if board.get("cutouts"):
                extra += _cutouts(board, t)
            elif _is_shaped(board):
                extra += f'<div class="do">{t("Not a plain rectangle: cut this size first, then shape it from the machine drawing.")}</div>'
            rows.append(
                f'<tr><td class="no">#{numbers.get(part["board_id"], "?")}</td>'
                f'<td>{e(_tidy(board.get("label") or part["board_id"]))}{extra}</td>'
                f'<td class="n">{_mm(board.get("length"))} × {_mm(board.get("width"))}</td></tr>'
            )
        shelf = f' · {t("from the offcut shelf")}' if sheet.get("is_offcut_stock") else ""
        out.append(
            f'<section class="sheet"><h2>{t("Sheet {n}", n=sheet.get("sheet_id"))}{f" · {_mm(thickness)} mm" if thickness else ""} · '
            f'{_mm(sheet["width"])} × {_mm(sheet["height"])} mm{shelf} <span class="muted">({t("Version {n}", n=version)})</span></h2>'
            f'{_drawing(sheet, boards, numbers)}<div class="scroll"><table><thead><tr><th>#</th>'
            + "".join(f"<th>{t(h)}</th>" for h in ("Part", "Cut size (mm)"))
            + f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{_cuts(sheet, numbers, t)}</section>'
        )

    listed = "".join(
        f'<tr><td class="no">#{n}</td><td>{e(", ".join(dict.fromkeys(_tidy(x) for x in item.get("labels") or [])) or str(item["id"]))}</td>'
        f'<td class="n">{_mm(item["length"])} × {_mm(item["width"])}</td><td class="n">{_mm(item["thickness"])} mm</td>'
        f'<td class="n">{item["quantity"]}</td><td>{e(str(item["id"]))}</td></tr>'
        for n, item in enumerate(cutlist, start=1)
    )
    out.append(
        f'<section class="sheet"><h2>{t("All parts")}</h2><div class="scroll"><table><thead><tr><th>#</th>'
        + "".join(f"<th>{t(h)}</th>" for h in ("Part", "Cut size (mm)", "Thickness", "Qty", "Label"))
        + f"</tr></thead><tbody>{listed}</tbody></table></div></section>"
    )
    return _document(f"{name} - v{version}", "".join(out), lang)
