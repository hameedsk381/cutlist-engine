"""Client jobs: the whole interior for one client, its quote as a PDF, and the client's link."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from . import approval, emailer, job_money, site, team
from .brand import load_brand, logo_path
from .client_job import client_totals, load_projects, normalise_job, price_job
from .models import ClientJob, JobPayment, Purchase, QuoteVersion, User
from .purchases import owed_paise
from .quote_pdf import build_quote_pdf
from .ratelimit import limit
from .security import get_db, get_member_firm, get_partner_firm, is_staff
from .share_page import render_missing, render_share_page

router = APIRouter()

MAX_JOBS = 500


def _owned(job_id: int, user: User, db: Session) -> ClientJob:
    job = db.get(ClientJob, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(404, "Job not found")
    return job


def _priced(job: ClientJob, db: Session) -> tuple[dict, dict]:
    data = json.loads(job.data_json)
    return data, price_job(data, load_projects(data, job.user_id, db))


def _payload(job: ClientJob, db: Session) -> dict:
    data, priced = _priced(job, db)
    totals = client_totals(data, priced)
    found = approval.versions(job, db)
    current = approval.snapshot(job, totals, load_brand(job.user), found) if totals else None
    entries, approved = _entries(job, db), approval.last_approved(found)
    return {
        "id": job.id, "name": job.name, "data": data, "priced": priced, "approval": approval.payload(job, current, db),
        "money": {
            **job_money.standing(job, approved, entries), "profit": job_money.profit(
                approved, entries, priced["cost"], owed_paise(db.query(Purchase).filter(Purchase.job_id == job.id).all(), entries)),
            "entries": [job_money.entry_payload(entry) for entry in entries],
        },
        "share_url": f"/quote/{job.share_token}" if job.share_token else None,
    }


def _staff_payload(job: ClientJob, db: Session) -> dict:
    data = json.loads(job.data_json)
    shown = approval.shown_to_client(approval.versions(job, db))
    names = {p: info["name"] for p, info in load_projects(data, job.user_id, db).items()}
    return team.staff_job(job.id, job.name, data, names, shown.status if shown else None)


def _entries(job: ClientJob, db: Session) -> list[JobPayment]:
    """Newest first."""
    return db.query(JobPayment).filter(JobPayment.job_id == job.id).order_by(JobPayment.day.desc(), JobPayment.id.desc()).all()


def _name(payload: dict) -> str:
    return " ".join(str(payload.get("name") or "").split())[:120]


def _clean(payload: dict) -> dict:
    try:
        return normalise_job(payload.get("data") if payload.get("data") is not None else {})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/client-jobs")
def list_jobs(user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    rows = db.query(ClientJob).filter(ClientJob.user_id == user.id).order_by(ClientJob.updated_at.desc(), ClientJob.id.desc())
    if staff:
        return [_staff_payload(job, db) for job in rows]
    out = []
    for job in rows:
        data, priced = _priced(job, db)
        found = approval.versions(job, db)
        shown = approval.shown_to_client(found)
        stands = job_money.standing(job, approval.last_approved(found), _entries(job, db))
        out.append({
            "due": stands["due"], "balance": stands["balance"],
            "status": None if shown is None else "expired" if approval.is_expired(shown) else shown.status,
            "id": job.id, "name": job.name, "client": data["client"], "rooms": len(data["rooms"]),
            "total": None if priced["empty"] else priced["total"], "missing": len(priced["missing"]),
            "updated_at": job.updated_at.isoformat(),
        })
    return out


@router.post("/api/client-jobs", status_code=201)
def create_job(payload: dict, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    if db.query(ClientJob).filter(ClientJob.user_id == user.id).count() >= MAX_JOBS:
        raise HTTPException(422, f"You can have at most {MAX_JOBS} jobs. Delete an old one first.")
    data = _clean(payload)
    job = ClientJob(user_id=user.id, name=_name(payload) or data["client"] or "New job", data_json=json.dumps(data))
    db.add(job)
    db.commit()
    db.refresh(job)
    return _payload(job, db)


@router.get("/api/client-jobs/{job_id}")
def get_job(job_id: int, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    return _staff_payload(job, db) if staff else _payload(job, db)


@router.put("/api/client-jobs/{job_id}")
def save_job(job_id: int, payload: dict, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    job.data_json = json.dumps(_clean(payload))
    job.name = _name(payload) or job.name
    db.commit()
    return _payload(job, db)


@router.delete("/api/client-jobs/{job_id}")
def delete_job(job_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Delete the job and its client link. The cutting projects in it are kept."""
    db.delete(_owned(job_id, user, db))
    db.commit()
    site.delete_job_files(job_id)
    return {"deleted": True}


@router.post("/api/client-jobs/{job_id}/share")
def share_job(job_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    if not job.share_token:
        job.share_token = uuid.uuid4().hex
        db.commit()
    return {"share_url": f"/quote/{job.share_token}"}


@router.delete("/api/client-jobs/{job_id}/share")
def unshare_job(job_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    _owned(job_id, user, db).share_token = None
    db.commit()
    return {"share_url": None}


def _complete_totals(job: ClientJob, db: Session) -> dict:
    data, priced = _priced(job, db)
    totals = client_totals(data, priced)
    if totals is None:
        reason = f"These have no price yet: {', '.join(priced['missing'][:5])}." if priced["missing"] else "Add some work first."
        raise HTTPException(409, f"This quote is not complete. {reason}")
    return totals


def _version(job: ClientJob, number: int, db: Session) -> QuoteVersion:
    version = db.query(QuoteVersion).filter(QuoteVersion.job_id == job.id, QuoteVersion.number == number).first()
    if version is None:
        raise HTTPException(404, "Version not found")
    return version


@router.post("/api/client-jobs/{job_id}/versions", status_code=201)
def send_version(job_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Fix today's quote as a new version for the client to approve, and make sure they have a link."""
    job = _owned(job_id, user, db)
    found = approval.versions(job, db)
    copy = approval.snapshot(job, _complete_totals(job, db), load_brand(user), found)
    shown = approval.shown_to_client(found)
    if shown is not None and not approval.is_expired(shown) and json.loads(shown.snapshot_json) == copy:
        raise HTTPException(409, f"Nothing has changed since version {shown.number}.")
    if not job.share_token:
        job.share_token = uuid.uuid4().hex
    approval.send_version(job, copy, db)
    return _payload(job, db)


@router.post("/api/client-jobs/{job_id}/versions/{number}/withdraw")
def withdraw_version(job_id: int, number: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Take back a version the client has not approved."""
    job = _owned(job_id, user, db)
    version = _version(job, number, db)
    changed = db.query(QuoteVersion).filter(QuoteVersion.id == version.id, QuoteVersion.status.in_(approval.OPEN)).update(
        {QuoteVersion.status: "withdrawn"}, synchronize_session=False)
    db.commit()
    if not changed:
        raise HTTPException(409, "This version is already decided, so it cannot be taken back. Send a new version instead.")
    db.refresh(version)
    return _payload(job, db)


@router.post("/api/client-jobs/{job_id}/payments", status_code=201)
def add_payment(job_id: int, payload: dict, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Record money received from the client or spent on the job. No money is moved."""
    job = _owned(job_id, user, db)
    try:
        entry = job_money.normalise_entry(payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if db.query(JobPayment).filter(JobPayment.job_id == job.id).count() >= job_money.MAX_ENTRIES:
        raise HTTPException(422, f"A job can have at most {job_money.MAX_ENTRIES} payments.")
    purchase_id = payload.get("purchase_id")
    if purchase_id is not None:
        order = db.get(Purchase, purchase_id) if isinstance(purchase_id, int) else None
        if order is None or order.job_id != job.id or entry["direction"] != "out":
            raise HTTPException(422, "That order does not belong to this job.")
        if order.status == "draft":
            raise HTTPException(409, "Mark the order as placed before you pay for it.")
    db.add(JobPayment(job_id=job.id, purchase_id=purchase_id, **entry))
    db.commit()
    return _payload(job, db)


@router.delete("/api/client-jobs/{job_id}/payments/{payment_id}")
def delete_payment(job_id: int, payment_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Remove an entry that was typed by mistake."""
    job = _owned(job_id, user, db)
    if not db.query(JobPayment).filter(JobPayment.id == payment_id, JobPayment.job_id == job.id).delete(synchronize_session=False):
        raise HTTPException(404, "Payment not found")
    db.commit()
    return _payload(job, db)


@router.put("/api/client-jobs/{job_id}/reached")
def set_reached(job_id: int, payload: dict, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Mark which payment stages the work has reached, so their money is due."""
    job = _owned(job_id, user, db)
    approved = approval.last_approved(approval.versions(job, db))
    if approved is None:
        raise HTTPException(409, "Nothing is due until the client has approved a version.")
    labels = {row["label"] for row in job_money.stage_rows(approved)}
    wanted = payload.get("stages")
    if not isinstance(wanted, list) or not all(isinstance(label, str) for label in wanted) or not labels.issuperset(wanted):
        raise HTTPException(422, "That payment stage is not in the approved version.")
    job.reached_json = json.dumps(sorted(set(wanted)))
    db.commit()
    return _payload(job, db)


@router.get("/api/client-jobs/{job_id}/quote.pdf")
def job_pdf(
    job_id: int, version: int | None = None, user: User = Depends(get_partner_firm), db: Session = Depends(get_db),
):
    """The quote as it stands now, or a fixed version of it exactly as it was sent."""
    job = _owned(job_id, user, db)
    brand, name, number, made, note = load_brand(user), job.name, f"J-{job.id:04d}", datetime.now(), ""
    if version is None:
        totals = _complete_totals(job, db)
        totals["payments"] = approval.snapshot(job, totals, brand, approval.versions(job, db))["payments"]
    else:
        fixed = _version(job, version, db)
        copy = json.loads(fixed.snapshot_json)
        totals, brand, name = approval.as_totals(copy), approval.frozen_brand(brand, copy), copy["name"]
        number, made = f"{number} v{version}", fixed.created_at
        if fixed.status == "approved":
            note = f"Approved by {fixed.decided_by} on {approval.when(fixed.decided_at)}"
        elif fixed.status in ("replaced", "withdrawn"):
            note = "This version is no longer valid."
    logo = logo_path(user.id)
    try:
        pdf = build_quote_pdf(
            project_name=name, quote_number=number, created_at=job.created_at, summary={}, totals=totals, quote=totals,
            brand=brand, logo_png=logo.read_bytes() if logo.exists() else None, now=made, approval=note,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{name}-quote{f'-v{version}' if version else ''}").strip("-") or "quote"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{stem}.pdf"'})


# ---------------------------------------------------------------------------
# The client's side (no sign-in)
# ---------------------------------------------------------------------------

_PRIVATE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}


def _client_page(job: ClientJob, db: Session, problem: str = "", status_code: int = 200) -> HTMLResponse:
    """Once a version has been sent the client sees only fixed versions, never the job as it is being edited."""
    logo, brand = logo_path(job.user_id), load_brand(job.user)
    page = {"brand": brand, "logo_png": logo.read_bytes() if logo.exists() else None, "summary": {}, "project_name": job.name}
    found = approval.versions(job, db)
    shown = approval.shown_to_client(found)
    if shown is not None:
        copy = json.loads(shown.snapshot_json)
        above, below = approval.page_parts(shown, found, f"/quote/{job.share_token}", problem)
        approved = approval.last_approved(found)
        entries = _entries(job, db)
        if approved is not None:
            stands, settled = job_money.standing(job, approved, entries), shown.number == approved.number
            # Beside a version still to be decided, the agreed one's payments only matter once money is involved.
            if settled or stands["due"] or stands["received"]:
                below = approval.money_part(stands, entries, approved.number) + below
            page["hide_stages"] = settled
        page |= {"brand": approval.frozen_brand(brand, copy), "project_name": copy["name"], "totals": approval.as_totals(copy),
                 "above": above, "below": below}
    elif not found:
        page["totals"] = totals = client_totals(*_priced(job, db))
        if totals:
            totals["payments"] = approval.snapshot(job, totals, brand, found)["payments"]
    tasks, photos = site.shared_counts(job, db)
    if tasks or photos:
        words = [f"{n} {word}{'s' if n != 1 else ''}" for n, word in ((tasks, "update"), (photos, "photo")) if n]
        page["above"] = (f'<p class="noprint"><a class="button" href="/quote/{job.share_token}/progress">'
                         f'See the work on site ({", ".join(words)})</a></p>') + page.get("above", "")
    return HTMLResponse(render_share_page(**page), status_code=status_code, headers=_PRIVATE)


@router.get("/quote/{token}", response_class=HTMLResponse)
def client_page(token: str, db: Session = Depends(get_db)):
    """What the client opens. It has no costs, no profit, and no total while the quote is incomplete."""
    job = db.query(ClientJob).filter(ClientJob.share_token == token).first()
    if job is None:
        return HTMLResponse(render_missing(), status_code=404, headers=_PRIVATE)
    return _client_page(job, db)


@router.post("/quote/{token}", response_class=HTMLResponse)
def client_decision(
    token: str, background: BackgroundTasks, version: int = Form(...), decision: str = Form(...), name: str = Form(""),
    message: str = Form(""), db: Session = Depends(get_db), _limit: None = Depends(limit("quote-decision", 20, 3600)),
):
    """The client approves the version they were looking at, or asks for a change."""
    job = db.query(ClientJob).filter(ClientJob.share_token == token).first()
    if job is None:
        return HTMLResponse(render_missing(), status_code=404, headers=_PRIVATE)
    shown = approval.shown_to_client(approval.versions(job, db))
    name, message = " ".join(name.split())[:120], message.strip()[:2000]
    if decision not in ("approve", "changes"):
        return _client_page(job, db, "Please choose what to do.", 422)
    if shown is None or shown.number != version:
        return _client_page(job, db, "Your designer has sent a newer version. Please read this one before you decide.", 409)
    if shown.status == "approved":  # pressed twice, or two people with the same link
        return RedirectResponse(f"/quote/{token}", status_code=303, headers=_PRIVATE)
    if approval.is_expired(shown):
        return _client_page(job, db, "This price is no longer valid.", 409)
    if not name:
        return _client_page(job, db, "Please type your full name.", 422)
    if decision == "changes" and not message:
        return _client_page(job, db, "Please say what you would like changed.", 422)
    approve = decision == "approve"
    if not approval.decide(shown, approve, name, "" if approve else message, db):
        return _client_page(job, db, "This quote has just changed. Please read it again before you decide.", 409)
    background.add_task(emailer.send_quote_decision_email, job.user.email, job.name, version, approve, name, "" if approve else message)
    return RedirectResponse(f"/quote/{token}", status_code=303, headers=_PRIVATE)
