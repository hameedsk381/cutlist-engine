"""Fixed versions of a client job's quote, and the client's decision on them.

A version is a copy of everything the client is asked to agree to: the lines, the tax, the
terms and how long the price holds. It is never edited. Changing the job afterwards changes
nothing for the client until the designer sends another version, which then shows what is
different from the one last approved.

States: sent (waiting), changes (the client asked for something), approved, replaced (a newer
version was sent before a decision), withdrawn (the designer took it back).
"""
from __future__ import annotations

import html
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .job_money import stage_amounts
from .models import ClientJob, QuoteVersion, utcnow
from .quote_pdf import price_lines
from .share_page import rupees

OPEN = ("sent", "changes")
"""States in which the client can still decide."""
_IST = timezone(timedelta(hours=5, minutes=30))


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)  # SQLite drops the zone


def when(moment: datetime, with_time: bool = True) -> str:
    return _aware(moment).astimezone(_IST).strftime("%d %b %Y, %I:%M %p" if with_time else "%d %b %Y")


# ---------------------------------------------------------------------------
# Making and comparing versions
# ---------------------------------------------------------------------------

def snapshot(job: ClientJob, totals: dict[str, Any], brand: dict[str, Any], found: list[QuoteVersion]) -> dict[str, Any]:
    """Everything the client agrees to, as plain data. `found` is the job's versions so far."""
    first = next((v for v in reversed(found) if v.status == "approved"), None)
    priced = price_lines(totals, breakdown=False, tax_percent=float(brand.get("tax_percent") or 0))
    return {
        "name": job.name, "customer": totals["customer"], "note": totals["note"],
        "lines": [list(line) for line in totals["lines"]], "keys": totals["keys"],
        "total": priced["total"], "tax": priced["tax"], "grand": priced["grand"],
        "tax_name": brand.get("tax_name") or "Tax", "tax_percent": float(brand.get("tax_percent") or 0),
        "terms": brand.get("terms") or "", "validity_days": int(brand.get("validity_days") or 15),
        "payments": stage_amounts(
            totals["stages"], priced["grand"], json.loads(first.snapshot_json)["grand"] if first else None,
            first.number if first else None),
    }


def as_totals(copy: dict[str, Any]) -> dict[str, Any]:
    """A saved copy in the shape the PDF and the client's page print."""
    return {"pricing": "job", "currency": "INR", "lines": [tuple(line) for line in copy["lines"]],
            "total": copy["total"], "customer": copy["customer"], "note": copy["note"], "payments": copy.get("payments") or []}


def frozen_brand(brand: dict[str, Any], copy: dict[str, Any]) -> dict[str, Any]:
    """Today's logo, contact and colour with the tax, terms and validity that were agreed to."""
    return {**brand, **{k: copy[k] for k in ("tax_name", "tax_percent", "terms", "validity_days")}}


def difference(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """What changed between two versions, line by line, with the change in the final price."""
    def table(copy: dict[str, Any]) -> dict[str, tuple[str, str, int]]:
        found, room = {}, ""
        for (label, amount), key in zip(copy["lines"], copy["keys"]):
            if amount is None:
                room = label
            else:
                found[key] = (room, label, amount)
        return found

    old, new = table(before), table(after)
    rows = []
    for key, (room, label, amount) in new.items():
        if key not in old:
            rows.append({"kind": "added", "room": room, "label": label, "was": 0, "now": amount})
        elif old[key][1:] != (label, amount):
            rows.append({"kind": "changed", "room": room, "label": label, "was": old[key][2], "now": amount})
    rows += [{"kind": "removed", "room": room, "label": label, "was": amount, "now": 0}
             for key, (room, label, amount) in old.items() if key not in new]
    terms = [name for name, keys in (("terms", ("terms",)), ("note", ("note",)), ("tax", ("tax_name", "tax_percent")),
                                      ("payment stages", ("payments",)))
             if any(before.get(k) != after.get(k) for k in keys)]
    return {"rows": rows, "was": before["grand"], "now": after["grand"], "by": after["grand"] - before["grand"], "also": terms}


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

def versions(job: ClientJob, db: Session) -> list[QuoteVersion]:
    """Newest first."""
    return db.query(QuoteVersion).filter(QuoteVersion.job_id == job.id).order_by(QuoteVersion.number.desc()).all()


def shown_to_client(found: list[QuoteVersion]) -> QuoteVersion | None:
    """The newest version that was not taken back or overtaken."""
    return next((v for v in found if v.status in (*OPEN, "approved")), None)


def last_approved(found: list[QuoteVersion], before: int | None = None) -> QuoteVersion | None:
    return next((v for v in found if v.status == "approved" and (before is None or v.number < before)), None)


def expires(version: QuoteVersion) -> datetime:
    return _aware(version.created_at) + timedelta(days=json.loads(version.snapshot_json)["validity_days"])


def is_expired(version: QuoteVersion) -> bool:
    return version.status in OPEN and utcnow() > expires(version)


def send_version(job: ClientJob, copy: dict[str, Any], db: Session) -> QuoteVersion:
    found = versions(job, db)
    db.query(QuoteVersion).filter(QuoteVersion.job_id == job.id, QuoteVersion.status.in_(OPEN)).update(
        {QuoteVersion.status: "replaced"}, synchronize_session=False)
    version = QuoteVersion(job_id=job.id, number=(found[0].number if found else 0) + 1, snapshot_json=json.dumps(copy))
    db.add(version)
    db.commit()
    db.expire_all()  # the update above went round the session, which would go on showing the old states
    return version


def decide(version: QuoteVersion, approve: bool, name: str, message: str, db: Session) -> bool:
    """Record the client's decision. False if the version was overtaken in the meantime.

    One conditional update, so a designer sending a new version at the same moment cannot
    end up with an approval on a price that was already replaced.
    """
    changed = db.query(QuoteVersion).filter(QuoteVersion.id == version.id, QuoteVersion.status.in_(OPEN)).update({
        QuoteVersion.status: "approved" if approve else "changes",
        QuoteVersion.decided_by: name, QuoteVersion.message: message, QuoteVersion.decided_at: utcnow(),
    }, synchronize_session=False)
    db.commit()
    db.refresh(version)
    return changed == 1


def payload(job: ClientJob, current: dict[str, Any] | None, db: Session) -> dict[str, Any]:
    """The designer's view: every version, and whether the job has moved on since the newest."""
    found = versions(job, db)
    shown = shown_to_client(found)
    approved = last_approved(found)
    newest = json.loads(shown.snapshot_json) if shown else None
    return {
        "versions": [{
            "number": v.number, "status": "expired" if is_expired(v) else v.status,
            "grand": json.loads(v.snapshot_json)["grand"], "sent": when(v.created_at),
            "by": v.decided_by, "message": v.message, "decided": when(v.decided_at) if v.decided_at else None,
        } for v in found],
        "client_sees": shown.number if shown else None,
        # None while the job has no complete price, so there is nothing to compare or send.
        "changed": None if current is None else newest != current,
        "since_approved": difference(json.loads(approved.snapshot_json), current) if approved and current else None,
        "approved_number": approved.number if approved else None,
    }


# ---------------------------------------------------------------------------
# The client's page
# ---------------------------------------------------------------------------

def _signed(value: int) -> str:
    return ("+" if value > 0 else "−" if value < 0 else "") + rupees(abs(value), "INR")


def page_parts(version: QuoteVersion, found: list[QuoteVersion], action: str, problem: str = "") -> tuple[str, str]:
    """(html above the price, html below it) for the version the client is looking at."""
    e = html.escape
    copy = json.loads(version.snapshot_json)
    top = [f'<p class="small">Version {version.number} · {when(version.created_at, with_time=False)}</p>']
    if problem:
        top.append(f'<div class="box warn" role="alert">{e(problem)}</div>')
    earlier = last_approved(found, before=version.number)
    if version.status == "approved":
        top.append(f'<div class="box ok"><strong>Approved</strong> by {e(version.decided_by or "")} on {when(version.decided_at)}</div>')
    elif version.status == "changes":
        top.append(f'<div class="box warn"><strong>You asked for changes</strong> on {when(version.decided_at)}'
                   f'<p class="text">{e(version.message or "")}</p>Your designer will send a new version. You can still approve this one below.</div>')
    if earlier:
        change = difference(json.loads(earlier.snapshot_json), copy)
        words = {"added": "New", "changed": "Changed", "removed": "Removed"}
        rows = "".join(
            f'<tr><td><strong>{words[r["kind"]]}</strong> · {e(r["room"])}: {e(r["label"].replace(" at INR ", " at ₹"))}</td>'
            f'<td class="amount">{_signed(r["now"] - r["was"])}</td></tr>' for r in change["rows"])
        also = f'<p class="small">Also changed: {", ".join(change["also"])}.</p>' if change["also"] else ""
        top.append(
            f'<h2>What changed since version {earlier.number}, which was approved</h2><table><tbody>{rows}'
            f'<tr class="total"><td>Change in the total{" with tax" if copy["tax"] else ""}</td><td class="amount">{_signed(change["by"])}</td></tr>'
            f"</tbody></table>{also}")

    if version.status not in OPEN:
        return "".join(top), ""
    if is_expired(version):
        return "".join(top), ('<div class="box warn">This price was valid until '
                              f'{when(expires(version), with_time=False)}. Please ask your designer for a new version.</div>')
    keeps = f" Until then, version {earlier.number} stays agreed." if earlier else ""
    form = f'''<div class="noprint"><h2>Your decision</h2>
<p class="small">Valid until {when(expires(version), with_time=False)}.{keeps}</p>
<form method="post" action="{e(action)}">
<input type="hidden" name="version" value="{version.number}">
<label for="by">Your full name</label><input id="by" name="name" maxlength="120" required autocomplete="name">
<button class="go" name="decision" value="approve">Approve {rupees(copy["grand"], "INR")}</button>
</form>
<details><summary>Ask for a change instead</summary>
<form method="post" action="{e(action)}">
<input type="hidden" name="version" value="{version.number}">
<label for="by2">Your full name</label><input id="by2" name="name" maxlength="120" required autocomplete="name">
<label for="msg">What would you like changed?</label><textarea id="msg" name="message" rows="4" maxlength="2000" required></textarea>
<button name="decision" value="changes">Send to your designer</button>
</form></details>
<p class="small">Your name, your decision and the time are saved with this version.</p></div>'''
    return "".join(top), form


def money_part(stands: dict[str, Any], entries: list, number: int) -> str:
    """What the client has paid and owes on the approved version. Never what the designer spent."""
    e = html.escape

    def exact(amount: float) -> str:
        text = rupees(int(amount), "INR")
        return text if amount == int(amount) else f"{text}.{round(amount % 1 * 100):02d}"

    words = {"paid": "Paid", "due": "Due now", "part": "Part paid", "later": "Later"}
    rows = "".join(
        f'<tr><td>{e(r["label"])}<br><span class="small">{words[r["state"]]}'
        f'{f", {exact(r["paid"])} received" if r["paid"] and r["state"] != "paid" else ""}</span></td>'
        f'<td class="amount">{rupees(r["amount"], "INR")}</td></tr>' for r in stands["stages"])
    got = "".join(
        f'<tr><td>{datetime.fromisoformat(p.day).strftime("%d %b %Y")}</td><td class="amount">{exact(p.paise / 100)}</td></tr>'
        for p in entries if p.direction == "in")
    due = f'<div class="box warn"><strong>Due now: {exact(stands["due"])}</strong></div>' if stands["due"] else ""
    return (
        f'<h2>Your payments (version {number}, approved)</h2>{due}<table><tbody>{rows}'
        f'<tr class="total"><td>Still to pay</td><td class="amount">{exact(stands["balance"])}</td></tr></tbody></table>'
        + (f"<h2>Received from you</h2><table><tbody>{got}</tbody></table>" if got else ""))
