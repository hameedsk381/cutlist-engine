"""Client jobs: the whole interior for one client, its quote as a PDF, and the client's link."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from .brand import load_brand, logo_path
from .client_job import client_totals, load_projects, normalise_job, price_job
from .models import ClientJob, User
from .quote_pdf import build_quote_pdf
from .security import get_current_user, get_db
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
    return {
        "id": job.id, "name": job.name, "data": data, "priced": priced,
        "share_url": f"/quote/{job.share_token}" if job.share_token else None,
    }


def _name(payload: dict) -> str:
    return " ".join(str(payload.get("name") or "").split())[:120]


def _clean(payload: dict) -> dict:
    try:
        return normalise_job(payload.get("data") if payload.get("data") is not None else {})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/client-jobs")
def list_jobs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(ClientJob).filter(ClientJob.user_id == user.id).order_by(ClientJob.updated_at.desc(), ClientJob.id.desc())
    out = []
    for job in rows:
        data, priced = _priced(job, db)
        out.append({
            "id": job.id, "name": job.name, "client": data["client"], "rooms": len(data["rooms"]),
            "total": None if priced["empty"] else priced["total"], "missing": len(priced["missing"]),
            "updated_at": job.updated_at.isoformat(),
        })
    return out


@router.post("/api/client-jobs", status_code=201)
def create_job(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if db.query(ClientJob).filter(ClientJob.user_id == user.id).count() >= MAX_JOBS:
        raise HTTPException(422, f"You can have at most {MAX_JOBS} jobs. Delete an old one first.")
    data = _clean(payload)
    job = ClientJob(user_id=user.id, name=_name(payload) or data["client"] or "New job", data_json=json.dumps(data))
    db.add(job)
    db.commit()
    db.refresh(job)
    return _payload(job, db)


@router.get("/api/client-jobs/{job_id}")
def get_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _payload(_owned(job_id, user, db), db)


@router.put("/api/client-jobs/{job_id}")
def save_job(job_id: int, payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    job.data_json = json.dumps(_clean(payload))
    job.name = _name(payload) or job.name
    db.commit()
    return _payload(job, db)


@router.delete("/api/client-jobs/{job_id}")
def delete_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete the job and its client link. The cutting projects in it are kept."""
    db.delete(_owned(job_id, user, db))
    db.commit()
    return {"deleted": True}


@router.post("/api/client-jobs/{job_id}/share")
def share_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    if not job.share_token:
        job.share_token = uuid.uuid4().hex
        db.commit()
    return {"share_url": f"/quote/{job.share_token}"}


@router.delete("/api/client-jobs/{job_id}/share")
def unshare_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _owned(job_id, user, db).share_token = None
    db.commit()
    return {"share_url": None}


@router.get("/api/client-jobs/{job_id}/quote.pdf")
def job_pdf(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    data, priced = _priced(job, db)
    totals = client_totals(data, priced)
    if totals is None:
        reason = f"These have no price yet: {', '.join(priced['missing'][:5])}." if priced["missing"] else "Add some work first."
        raise HTTPException(409, f"This quote is not complete. {reason}")
    logo = logo_path(user.id)
    try:
        pdf = build_quote_pdf(
            project_name=job.name, quote_number=f"J-{job.id:04d}", created_at=job.created_at, summary={}, totals=totals,
            quote=totals, brand=load_brand(user), logo_png=logo.read_bytes() if logo.exists() else None, now=datetime.now(),
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{job.name}-quote").strip("-") or "quote"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})


@router.get("/quote/{token}", response_class=HTMLResponse)
def client_page(token: str, db: Session = Depends(get_db)):
    """What the client opens. It has no costs, no profit, and no total while the quote is incomplete."""
    headers = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}
    job = db.query(ClientJob).filter(ClientJob.share_token == token).first()
    if job is None:
        return HTMLResponse(render_missing(), status_code=404, headers=headers)
    data, priced = _priced(job, db)
    logo = logo_path(job.user_id)
    return HTMLResponse(render_share_page(
        project_name=job.name, brand=load_brand(job.user), logo_png=logo.read_bytes() if logo.exists() else None,
        summary={}, totals=client_totals(data, priced),
    ), headers=headers)
