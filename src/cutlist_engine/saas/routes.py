"""SaaS API routes: auth, projects, jobs, downloads."""
from __future__ import annotations

import json
import os
import re
import secrets
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..parsers import load_model
from ..pipeline import ProcessConfig
from . import emailer
from .models import ApiKey, Job, OffcutStock, Project, TeamInvite, User
from .home import change_units, home_status, load_units, new_home_config, normalise_units
from .prices import board_prices, normalise_prices, reprice, reprice_report, update_config
from .queue import enqueue
from .quote import normalise_quote, quote_totals
from .brand import brand_dir, load_brand, logo_path
from .ratelimit import limit
from .security import (
    create_access_token,
    create_reset_token,
    generate_api_key,
    get_current_user,
    get_member_firm,
    get_partner_firm,
    is_staff,
    get_db,
    hash_password,
    user_for_reset_token,
    verify_password,
)
from . import team
from .share_page import render_missing, render_share_page
from .site import delete_job_files
from .storage import ALLOWED_SUFFIXES, artifacts_dir, project_dir, safe_resolve, save_model

router = APIRouter()

MAX_UPLOAD_MB = float(os.environ.get("CUTLIST_MAX_UPLOAD_MB", "100"))
MAX_TRIANGLES = int(os.environ.get("CUTLIST_MAX_TRIANGLES", "500000"))
MONTHLY_JOB_LIMIT = int(os.environ.get("CUTLIST_MONTHLY_JOB_LIMIT", "50"))

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def _user_payload(user: User, db: Session) -> dict:
    firm = db.get(User, user.owner_id) if user.owner_id else None
    return {
        "role": team.role_of(user),
        "firm": team.firm_name(firm) if firm else None,
        "id": user.id,
        "email": user.email,
        "plan": user.plan,
        "email_verified": bool(user.email_verified),
    }


def _issue_verification(user: User, db: Session) -> None:
    """Create (or replace) a verification token and email the link."""
    token = secrets.token_urlsafe(32)
    user.verification_token = token
    db.commit()
    emailer.send_verification_email(user.email, token)


@router.post("/auth/signup", status_code=201)
def signup(
    email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db),
    _limit: None = Depends(limit("signup", 10, 3600)),
):
    email = email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address")
    if len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    if db.query(User).filter(User.email == email).first() is not None:
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    db.refresh(user)
    try:
        _issue_verification(user, db)
    except Exception:  # never block signup on email problems
        pass
    return {"token": create_access_token(user.id), "user": _user_payload(user, db)}


@router.post("/auth/login")
def login(
    email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db),
    _limit: None = Depends(limit("login", 10, 300)),
):
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": create_access_token(user.id), "user": _user_payload(user, db)}


@router.post("/auth/forgot")
def forgot_password(
    email: str = Form(...), db: Session = Depends(get_db),
    _limit: None = Depends(limit("forgot", 5, 3600)),
):
    """Email a reset link. The answer is the same whether or not the account exists."""
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if user is not None:
        try:
            emailer.send_password_reset_email(user.email, create_reset_token(user))
        except Exception:  # never reveal, or fail on, email problems
            pass
    return {"sent": True}


@router.post("/auth/reset")
def reset_password(
    token: str = Form(...), password: str = Form(...), db: Session = Depends(get_db),
    _limit: None = Depends(limit("reset", 10, 3600)),
):
    if len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    user = user_for_reset_token(token, db)
    if user is None:
        raise HTTPException(400, "This reset link has expired or was already used. Ask for a new one.")
    user.password_hash = hash_password(password)
    db.commit()
    return {"token": create_access_token(user.id), "user": _user_payload(user, db)}


@router.delete("/auth/me")
def delete_account(
    password: str = Form(...), user: User = Depends(get_current_user), db: Session = Depends(get_db),
    _limit: None = Depends(limit("delete-account", 5, 3600)),
):
    """Permanently delete the account, every project and file, and saved offcuts."""
    if not verify_password(password, user.password_hash):
        raise HTTPException(403, "That password is not right")
    for project in list(user.projects):
        _delete_project_files(project.id)
    for job in list(user.client_jobs):
        delete_job_files(job.id)
    for member in team.members(user, db):  # they keep their sign-in, with an empty account
        team.release(member, db)
    db.query(TeamInvite).filter(TeamInvite.owner_id == user.id).delete(synchronize_session=False)
    db.query(OffcutStock).filter(OffcutStock.user_id == user.id).delete(synchronize_session=False)
    db.delete(user)
    db.commit()
    import shutil

    shutil.rmtree(brand_dir(user.id), ignore_errors=True)
    return {"deleted": True}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_payload(user, db)


@router.get("/auth/verify/{token}")
def verify_email(token: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.verification_token == token).first()
    if user is None:
        return HTMLResponse(
            "<body style='font-family:sans-serif;text-align:center;padding:60px'>"
            "<h2>Link invalid or already used</h2>"
            "<p><a href='/'>Back to CutList</a></p></body>", status_code=400,
        )
    user.email_verified = True
    user.verification_token = None
    db.commit()
    return HTMLResponse(
        "<body style='font-family:sans-serif;text-align:center;padding:60px'>"
        "<h2 style='color:#0e5c4a'>✔ Email verified</h2>"
        "<p>Your account is confirmed. <a href='/'>Open CutList</a></p></body>",
    )


@router.post("/auth/resend-verification")
def resend_verification(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.email_verified:
        return {"verified": True}
    try:
        _issue_verification(user, db)
    except Exception as exc:
        raise HTTPException(503, "Could not send the email right now — try again later") from exc
    return {"verified": False, "sent": True}


# ---------------------------------------------------------------------------
# API keys (programmatic access for CNC shops)
# ---------------------------------------------------------------------------

@router.post("/auth/api-keys", status_code=201)
def create_api_key(name: str = Form("API key"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if is_staff(user):
        raise HTTPException(403, "Only the owner or a partner can make API keys.")
    raw, key_hash, key_prefix = generate_api_key()
    key = ApiKey(user_id=user.id, name=name.strip() or "API key", key_hash=key_hash, key_prefix=key_prefix)
    db.add(key)
    db.commit()
    db.refresh(key)
    return {
        "id": key.id,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "key": raw,  # shown exactly once
        "created_at": key.created_at.isoformat() if key.created_at else None,
    }


@router.get("/auth/api-keys")
def list_api_keys(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    keys = (
        db.query(ApiKey)
        .filter(ApiKey.user_id == user.id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return [
        {
            "id": k.id,
            "name": k.name,
            "key_prefix": k.key_prefix,
            "created_at": k.created_at.isoformat() if k.created_at else None,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
        }
        for k in keys
    ]


@router.delete("/auth/api-keys/{key_id}")
def revoke_api_key(key_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    key = db.get(ApiKey, key_id)
    if key is None or key.user_id != user.id:
        raise HTTPException(404, "API key not found")
    db.delete(key)
    db.commit()
    return {"revoked": True}


# ---------------------------------------------------------------------------
# Shareable quote links (public, read-only)
# ---------------------------------------------------------------------------

@router.post("/api/projects/{project_id}/share")
def share_project(project_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    if not project.share_token:
        project.share_token = uuid.uuid4().hex
        db.commit()
    job = _latest_done_job(project, db)
    return {
        "share_url": f"/share/{project.share_token}",
        "has_result": job is not None and job.status == "done",
        "has_quote": bool(json.loads(project.config_json or "{}").get("quote")),
    }


@router.delete("/api/projects/{project_id}/share")
def unshare_project(project_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    project.share_token = None
    db.commit()
    return {"share_url": None}


@router.get("/share/{token}", response_class=HTMLResponse)
def public_share(token: str, db: Session = Depends(get_db)):
    """The client's page. It never carries costs, sheet counts, sizes or margin."""
    headers = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}
    project = db.query(Project).filter(Project.share_token == token).first()
    if project is None:
        return HTMLResponse(render_missing(), status_code=404, headers=headers)
    job = _latest_done_job(project, db)
    gated = job is not None and bool(json.loads(job.artifacts_json or "{}").get("gated"))
    # A plan whose sizes could not be trusted has no price a client should see.
    summary = json.loads(job.result_json) if job is not None and job.result_json and not gated else None
    logo = logo_path(project.user_id)
    return HTMLResponse(render_share_page(
        project_name=project.name, brand=load_brand(project.user), logo_png=logo.read_bytes() if logo.exists() else None,
        summary=summary, totals=quote_totals(summary, json.loads(project.config_json or "{}").get("quote")),
    ), headers=headers)


def _latest_done_job(project: Project, db: Session) -> Job | None:
    return (
        db.query(Job)
        .filter(Job.project_id == project.id)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .first()
    )


# ---------------------------------------------------------------------------
# Offcut shelf (M4: carry leftovers from one project into the next)
# ---------------------------------------------------------------------------

@router.post("/api/projects/{project_id}/offcuts", status_code=201)
def save_project_offcuts(
    project_id: int,
    user: User = Depends(get_member_firm),
    db: Session = Depends(get_db),
):
    """Save the reusable offcuts of a finished plan to the user's shelf."""
    project = _owned_project(project_id, user, db)
    job = _latest_done_job(project, db)
    if job is None or not job.result_json:
        raise HTTPException(409, "Finish a plan first — there are no offcuts to save yet")

    summary = json.loads(job.result_json)
    config = json.loads(project.config_json or "{}")
    thickness = config.get("material_thickness") or 18.0

    created = 0
    for sheet in summary.get("sheets", []):
        material = sheet.get("material", "default") or "default"
        for oc in sheet.get("offcuts", []):
            if not oc.get("reusable"):
                continue
            db.add(OffcutStock(
                user_id=user.id,
                length=oc["width"],
                width=oc["height"],
                thickness=thickness,
                material=material,
                source_project_id=project.id,
            ))
            created += 1
    db.commit()
    return {"saved": created}


def _offcut_payload(piece: OffcutStock) -> dict:
    return {
        "id": piece.id,
        "length": piece.length,
        "width": piece.width,
        "thickness": piece.thickness,
        "material": piece.material,
        "area_m2": piece.area_m2,
        "status": piece.status,
        "created_at": piece.created_at.isoformat() if piece.created_at else None,
    }


@router.get("/api/offcuts")
def list_offcuts(user: User = Depends(get_member_firm), db: Session = Depends(get_db)):
    pieces = (
        db.query(OffcutStock)
        .filter(OffcutStock.user_id == user.id, OffcutStock.status == "available")
        .order_by((OffcutStock.length * OffcutStock.width).desc())
        .all()
    )
    return {
        "offcuts": [_offcut_payload(p) for p in pieces],
        "count": len(pieces),
        "total_area_m2": round(sum(p.area_m2 for p in pieces), 4),
    }


@router.delete("/api/offcuts/{offcut_id}")
def delete_offcut(offcut_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    piece = db.get(OffcutStock, offcut_id)
    if piece is None or piece.user_id != user.id:
        raise HTTPException(404, "Offcut not found")
    if piece.status != "available":
        raise HTTPException(409, "This offcut is reserved for a project — it can no longer be deleted")
    db.delete(piece)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def _validate_config(
    sheet_width: float, sheet_height: float, thickness: float, kerf: float,
    min_part_length: float, min_part_width: float, min_confidence: float, sheet_cost: float,
) -> None:
    values = dict(
        sheet_width=sheet_width, sheet_height=sheet_height, thickness=thickness,
        kerf=kerf, min_part_length=min_part_length, min_part_width=min_part_width,
        min_confidence=min_confidence, sheet_cost=sheet_cost,
    )
    bad = [k for k, v in values.items() if v <= 0]
    if bad:
        raise HTTPException(422, f"These values must be positive: {', '.join(bad)}")


def _project_payload(project: Project, db: Session, include_result: bool = False, staff: bool = False) -> dict:
    job = (
        db.query(Job)
        .filter(Job.project_id == project.id)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .first()
    )
    payload: dict = {
        "id": project.id,
        "name": project.name,
        "original_filename": project.original_filename,
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "job": _job_payload(job) if job else None,
    }
    config = json.loads(project.config_json or "{}")
    payload["is_home"] = "home" in config
    if include_result:
        payload["design"] = config.get("design")
        payload["sheet"] = {"w": config.get("sheet_width"), "h": config.get("sheet_height")}
        payload["share_url"] = f"/share/{project.share_token}" if project.share_token else None
        payload["settings"] = {"overrides": config.get("overrides") or {}, "quote": config.get("quote")}
        if job is not None and job.status == "done" and job.result_json:
            payload["result"] = json.loads(job.result_json)
            payload["quote_totals"] = quote_totals(payload["result"], config.get("quote"))
            payload["board_prices"] = board_prices(payload["result"], config)
        if payload["is_home"]:
            payload["home"] = home_status(config, payload.get("result"), project.user_id, db)
    return team.staff_project(payload) if staff else payload


def _job_payload(job: Job) -> dict:
    artifacts = None
    gated = False
    if job.artifacts_json:
        parsed = json.loads(job.artifacts_json)
        gated = bool(parsed.get("gated"))
        artifacts = parsed.get("artifacts")
    return {
        "id": job.id,
        "status": job.status,
        "error": job.error,
        "gated": gated,
        "artifacts": artifacts,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def _owned_project(project_id: int, user: User, db: Session) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise HTTPException(404, "Project not found")
    return project


def _last_sheet_prices(user: User, sheet_width: float, sheet_height: float, currency: str, db: Session) -> dict:
    """Thin-board prices from the user's latest project that has any, so they are typed once.

    Only for the same sheet size and currency: a price for another size would be wrong.
    """
    recent = (
        db.query(Project).filter(Project.user_id == user.id)
        .order_by(Project.created_at.desc(), Project.id.desc()).limit(20)
    )
    for project in recent:
        config = json.loads(project.config_json or "{}")
        same = (config.get("sheet_width"), config.get("sheet_height"), config.get("currency"))
        if config.get("sheet_prices") and same == (sheet_width, sheet_height, currency):
            return config["sheet_prices"]
    return {}


def _check_quota(user: User, db: Session) -> None:
    """Free-plan monthly quota (Razorpay plans lift this in M2)."""
    # Calendar month start computed in Python — portable across dialects.
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = (
        db.query(func.count(Job.id))
        .join(Project)
        .filter(Project.user_id == user.id, Job.created_at >= month_start)
        .scalar()
        or 0
    )
    if used >= MONTHLY_JOB_LIMIT:
        raise HTTPException(402, f"Monthly limit of {MONTHLY_JOB_LIMIT} jobs reached — upgrade to continue")


def _firm_sheet_cost(user: User, sheet_width: float, sheet_height: float, currency: str, db: Session, default: float = 3500.0) -> float:
    """The main board's price from the firm's latest project of this size.

    Staff never see or set prices, so a plan they make takes the firm's own."""
    for project in db.query(Project).filter(Project.user_id == user.id).order_by(Project.created_at.desc(), Project.id.desc()).limit(20):
        config = json.loads(project.config_json or "{}")
        if config.get("sheet_cost") and (config.get("sheet_width"), config.get("sheet_height"), config.get("currency")) == (
            sheet_width, sheet_height, currency
        ):
            return float(config["sheet_cost"])
    return default


def _create_project_from_content(
    filename: str, content: bytes, name: str,
    sheet_width: float, sheet_height: float, thickness: float, kerf: float,
    min_part_length: float, min_part_width: float, min_confidence: float,
    sheet_cost: float, currency: str, use_offcuts: bool,
    user: User, db: Session, staff: bool = False, design: dict | None = None,
) -> dict:
    """Validate a model file, store it as a new project and queue its job.

    `design` is what the design screen was filled in with, kept so it can be opened again."""
    if staff:
        sheet_cost = _firm_sheet_cost(user, sheet_width, sheet_height, currency, db)
    _validate_config(sheet_width, sheet_height, thickness, kerf,
                     min_part_length, min_part_width, min_confidence, sheet_cost)

    _check_quota(user, db)

    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {MAX_UPLOAD_MB:.0f} MB")

    # Validate before persisting anything — a rejected upload must not leave
    # a project row behind.
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(422, f"Unsupported file type '{suffix}'. Allowed: {sorted(ALLOWED_SUFFIXES)}")

    import tempfile

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    try:
        try:
            triangles = load_model(tmp_path)
        except Exception as exc:
            raise HTTPException(422, f"Could not parse this model: {exc}") from exc
        if len(triangles) > MAX_TRIANGLES:
            raise HTTPException(
                413, f"Model has {len(triangles):,} triangles — limit is {MAX_TRIANGLES:,}"
            )
    finally:
        tmp_path.unlink(missing_ok=True)

    project = Project(
        user_id=user.id,
        name=name.strip() or "Untitled project",
        original_filename=filename,
        config_json=json.dumps({
            "sheet_width": sheet_width,
            "sheet_height": sheet_height,
            "material_thickness": thickness,
            "kerf": kerf,
            "min_part_length": min_part_length,
            "min_part_width": min_part_width,
            "min_confidence": min_confidence,
            "sheet_cost": sheet_cost,
            "sheet_prices": _last_sheet_prices(user, sheet_width, sheet_height, currency, db),
            "currency": currency,
            **({"design": design} if design else {}),
        }),
    )
    db.add(project)
    db.flush()  # assigns project.id so storage paths can be built

    # M4: reserve saved offcuts (matched by thickness, biggest first). Their
    # dimensions go into the job's config so the worker nests parts onto them
    # before cutting fresh sheets.
    if use_offcuts:
        candidates = (
            db.query(OffcutStock)
            .filter(
                OffcutStock.user_id == user.id,
                OffcutStock.status == "available",
                OffcutStock.thickness == thickness,
            )
            .order_by((OffcutStock.length * OffcutStock.width).desc())
            .all()
        )
        if candidates:
            for piece in candidates:
                piece.status = "reserved"
                piece.project_id = project.id
            config = json.loads(project.config_json)
            config["offcut_stock"] = [
                [piece.length, piece.width, piece.material] for piece in candidates
            ]
            project.config_json = json.dumps(config)
        db.flush()

    model_path = save_model(project.id, filename, content)
    project.model_path = str(model_path)
    db.commit()
    db.refresh(project)

    job = enqueue(project.id)
    return {"project": _project_payload(project, db, staff=staff), "job_id": job.id}


@router.post("/api/projects", status_code=201)
async def create_project(
    file: UploadFile = File(...),
    name: str = Form("Untitled project"),
    sheet_width: float = Form(2440.0),
    sheet_height: float = Form(1220.0),
    thickness: float = Form(18.0),
    kerf: float = Form(3.0),
    min_part_length: float = Form(50.0),
    min_part_width: float = Form(50.0),
    min_confidence: float = Form(0.6),
    sheet_cost: float = Form(3500.0),
    currency: str = Form("INR"),
    use_offcuts: bool = Form(False),
    user: User = Depends(get_member_firm), staff: bool = Depends(is_staff),
    db: Session = Depends(get_db),
):
    return _create_project_from_content(
        file.filename or "model", await file.read(), name,
        sheet_width, sheet_height, thickness, kerf,
        min_part_length, min_part_width, min_confidence,
        sheet_cost, currency, use_offcuts, user, db, staff,
    )


@router.post("/api/projects/describe", status_code=201)
def create_project_from_description(
    description: str = Form(...),
    name: str = Form(""),
    sheet_width: float = Form(2440.0),
    sheet_height: float = Form(1220.0),
    thickness: float = Form(18.0),
    kerf: float = Form(3.0),
    min_part_length: float = Form(50.0),
    min_part_width: float = Form(50.0),
    min_confidence: float = Form(0.6),
    sheet_cost: float = Form(3500.0),
    currency: str = Form("INR"),
    use_offcuts: bool = Form(False),
    user: User = Depends(get_member_firm), staff: bool = Depends(is_staff),
    db: Session = Depends(get_db),
):
    """Create a project from a sentence. Panel sizes are computed in code from
    carcass rules; the generated model then runs through the normal pipeline."""
    from .. import ai as ai_module
    from ..furniture import describe_to_model

    if thickness <= 0:
        raise HTTPException(422, "These values must be positive: thickness")
    try:
        model = describe_to_model(
            description,
            thickness=thickness,
            llm_extract=ai_module.extract_furniture_params if ai_module.llm_available() else None,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    created = _create_project_from_content(
        model["filename"], model["obj"].encode("utf-8"), name.strip() or model["title"],
        sheet_width, sheet_height, thickness, kerf,
        min_part_length, min_part_width, min_confidence,
        sheet_cost, currency, use_offcuts, user, db, staff,
    )
    created["notes"] = model["notes"]
    created["parts"] = model["parts"]
    return created


def _design_number(payload: dict, key: str, default: float) -> float:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1e9:
        raise HTTPException(422, f"These values must be positive: {key}")
    return float(value)


def _designed_model(raw, sheet: tuple[float, float], preview: bool = False) -> dict:
    """The model for what the design screen was filled in with. Every size is worked out here,
    never taken from the 3D view in the browser."""
    from .. import kitchen
    from ..furniture import model_from_spec, spec_from_design

    try:
        model = kitchen.model(kitchen.read(raw), sheet) if kitchen.is_kitchen(raw) else model_from_spec(spec_from_design(raw), sheet)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if model["too_big"] and not preview:
        raise HTTPException(422, f"{model['too_big'][0]} is too big for a {sheet[0]:g} x {sheet[1]:g} mm sheet. Make the unit smaller, or as two units.")
    return model


@router.post("/api/tools/design")
def preview_design(payload: dict, user: User = Depends(get_member_firm)):
    """Work out every board of a unit as it is being designed. Saves nothing."""
    sheet = (_design_number(payload, "sheet_width", 2440.0), _design_number(payload, "sheet_height", 1220.0))
    model = _designed_model(payload.get("design"), sheet, preview=True)
    return {
        **{key: model[key] for key in ("title", "parts", "notes", "hardware", "spec", "too_big", "sections", "rails")},
        "advice": _design_advice(model["spec"]),
        **_kitchen_view(model),
    }


def _kitchen_view(model: dict) -> dict:
    """What only a kitchen has: the appliances in the picture, and the plan from above."""
    from .. import kitchen

    if not kitchen.is_kitchen(model["spec"]):
        return {}
    return {"props": model["props"], "counter_length": model["counter_length"], "floor_plan": kitchen.floor_plan(kitchen.read(model["spec"]))}


def _design_advice(spec: dict) -> list[dict] | None:
    """What the designer skill for this kind of unit would change. None when there is no skill for it yet."""
    from .. import kitchen
    from ..furniture import spec_from_design
    from ..skills import kitchen as kitchen_skill, wardrobe

    if kitchen.is_kitchen(spec):
        found = kitchen_skill.review(kitchen.read(spec))
    elif spec["kind"] == "wardrobe":
        found = wardrobe.review(spec_from_design(spec))
    else:
        return None
    reasons = {rule.id: {"why": rule.why, "source": rule.source} for rule in (*wardrobe.RULES.values(), *kitchen_skill.RULES.values())}
    return [
        {"rule": f.rule, "level": f.level, "text": f.text, "values": f.values, **reasons.get(f.rule, {"why": "", "source": ""})}
        for f in found
    ]


@router.post("/api/projects/design", status_code=201)
def create_project_from_design(
    payload: dict, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db),
):
    """Create a project from the design screen: {"design": {...}, "name"?, sheet settings as for an upload}."""
    sheet = (_design_number(payload, "sheet_width", 2440.0), _design_number(payload, "sheet_height", 1220.0))
    model = _designed_model(payload.get("design"), sheet)
    return _create_project_from_content(
        model["filename"], model["obj"].encode("utf-8"), str(payload.get("name") or "").strip()[:255] or model["title"],
        *sheet, model["spec"]["thickness"], _design_number(payload, "kerf", 3.0),
        10.0, 10.0, 0.6,   # every board was asked for, so a narrow one is not noise
        _design_number(payload, "sheet_cost", 3500.0), str(payload.get("currency") or "INR")[:8], payload.get("use_offcuts") is True, user, db, staff,
        design=model["spec"],
    ) | {"notes": model["notes"]}


@router.put("/api/projects/{project_id}/design")
def change_design(
    project_id: int, payload: dict,
    user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db),
):
    """Change a unit made on the design screen and plan it again."""
    project = _owned_project(project_id, user, db)
    config = json.loads(project.config_json or "{}")
    if "design" not in config:
        raise HTTPException(409, "This plan was not made on the design screen.")
    model = _designed_model(payload.get("design"), (config["sheet_width"], config["sheet_height"]))
    if model["spec"]["thickness"] != config["material_thickness"]:
        # The sheet price belongs to the old thickness.
        raise HTTPException(422, "To use another board thickness, make a new cutting plan.")
    if any(job.status in {"queued", "processing"} for job in project.jobs):
        raise HTTPException(409, "This plan is still being made. Wait for it to finish, then change the design.")
    sheet = (config["sheet_width"], config["sheet_height"])
    if project.name == _designed_model(config["design"], sheet, preview=True)["title"]:
        project.name = model["title"]   # named by its size, not by the designer
    config["design"] = model["spec"]
    old_path = project.model_path
    project.model_path = str(save_model(project.id, model["filename"], model["obj"].encode("utf-8")))
    if old_path and old_path != project.model_path:
        Path(old_path).unlink(missing_ok=True)
    project.original_filename = model["filename"]
    project.config_json = json.dumps(config)
    db.commit()
    job = enqueue(project.id)
    return {"project": _project_payload(project, db, staff=staff), "job_id": job.id, "notes": model["notes"]}


@router.post("/api/projects/home", status_code=201)
def create_home(payload: dict, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    """Plan several finished projects together as one job."""
    _check_quota(user, db)
    try:
        units = load_units(normalise_units(payload.get("units")), user.id, db)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    project = Project(
        user_id=user.id, name=str(payload.get("name") or "").strip()[:255] or "Whole home",
        original_filename=_home_label(units), config_json=json.dumps(new_home_config(units)),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    job = enqueue(project.id)
    return {"project": _project_payload(project, db, staff=staff), "job_id": job.id}


@router.put("/api/projects/{project_id}/home")
def update_home(
    project_id: int, payload: dict, user: User = Depends(get_member_firm), db: Session = Depends(get_db),
):
    """Change which units a home has, and plan it again."""
    project = _owned_project(project_id, user, db)
    config = json.loads(project.config_json or "{}")
    if "home" not in config:
        raise HTTPException(409, "This project is not a whole home.")
    try:
        units = load_units(normalise_units(payload.get("units")), user.id, db)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    change_units(config, units)
    project.config_json = json.dumps(config)
    project.original_filename = _home_label(units)
    db.commit()
    return {"job_id": enqueue(project.id).id}


def _check_home_units(config: dict, project: Project, db: Session) -> None:
    """Refuse a run that is bound to fail: a failed run would hide the home's finished plan."""
    if "home" in config:
        load_units(config["home"]["units"], project.user_id, db)


def _home_label(units: list[dict]) -> str:
    count = sum(unit["quantity"] for unit in units)
    return f"Whole home, {count} unit{'s' if count != 1 else ''}"


@router.get("/api/projects")
def list_projects(user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    projects = (
        db.query(Project)
        .filter(Project.user_id == user.id)
        .order_by(Project.created_at.desc())
        .all()
    )
    return [_project_payload(p, db, staff=staff) for p in projects]


@router.get("/api/projects/{project_id}")
def get_project(project_id: int, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    return _project_payload(project, db, include_result=True, staff=staff)


_OVERRIDE_PRIORITIES = {"visible", "normal", "hidden"}


def _clean_overrides(raw) -> dict:
    """Validate per-part overrides sent by the web app. Raises ValueError."""
    if not isinstance(raw, dict) or len(raw) > 5000:
        raise ValueError("Part settings must be a list of parts (at most 5000).")
    cleaned: dict = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"Settings for '{key}' are not valid.")
        entry: dict = {}
        if "edge_band" in value:
            band = value["edge_band"]
            if not isinstance(band, list) or len(band) != 4:
                raise ValueError("Edge banding needs four values: top, right, bottom, left.")
            try:
                band = [float(v) for v in band]
            except (TypeError, ValueError) as exc:
                raise ValueError("Edge banding thickness must be a number.") from exc
            if any(v < 0 or v > 5 for v in band):
                raise ValueError("Edge banding thickness must be between 0 and 5 mm.")
            if any(band):
                entry["edge_band"] = band
        if "grain_locked" in value:
            entry["grain_locked"] = bool(value["grain_locked"])
        if value.get("priority") in _OVERRIDE_PRIORITIES:
            entry["priority"] = value["priority"]
        if isinstance(value.get("label"), str) and value["label"].strip():
            entry["label"] = value["label"].strip()[:80]
        if entry:
            cleaned[str(key)[:200]] = entry
    return cleaned


@router.put("/api/projects/{project_id}/settings")
def update_project_settings(
    project_id: int, payload: dict,
    user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db),
):
    """Save per-part settings (edge banding, grain), board prices and the client quote.

    Changing part settings re-runs the plan, because banding changes cut
    sizes. Changing only the quote or a price does not.
    """
    if staff and set(payload) - {"overrides"}:
        raise HTTPException(403, "Only the owner or a partner can change prices and quotes.")
    project = _owned_project(project_id, user, db)
    config = json.loads(project.config_json or "{}")
    rerun = False
    try:
        if "overrides" in payload:
            overrides = _clean_overrides(payload["overrides"])
            if overrides != (config.get("overrides") or {}):
                _check_home_units(config, project, db)
                config["overrides"] = overrides
                rerun = True
        if "quote" in payload:
            if payload["quote"] is None:
                config.pop("quote", None)
            else:
                config["quote"] = normalise_quote(payload["quote"])
        repriced = "board_prices" in payload and update_config(config, normalise_prices(payload["board_prices"]))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if repriced:
        job = _latest_done_job(project, db)
        if job is not None and job.status in {"queued", "processing"}:
            # The run has already read the old prices and would write them back.
            raise HTTPException(409, "This plan is still being made. Wait for it to finish, then change the prices.")
        if job is not None and job.result_json:
            summary = json.loads(job.result_json)
            reprice(summary, config)
            job.result_json = json.dumps(summary)
            reprice_report(artifacts_dir(project.id) / "report.json", config)
    project.config_json = json.dumps(config)
    db.commit()
    job_id = enqueue(project.id).id if rerun else None
    return {"project": _project_payload(project, db, include_result=True, staff=staff), "rerun": rerun, "job_id": job_id}


def _delete_project_files(project_id: int) -> None:
    import shutil

    shutil.rmtree(project_dir(project_id), ignore_errors=True)


@router.delete("/api/projects/{project_id}")
def delete_project(project_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Delete a project, its files and its share link. Offcuts it had reserved go back on the shelf."""
    project = _owned_project(project_id, user, db)
    if any(job.status in {"queued", "processing"} for job in project.jobs):
        raise HTTPException(409, "This plan is still being made. Wait for it to finish, then delete it.")
    db.query(OffcutStock).filter(
        OffcutStock.project_id == project.id, OffcutStock.status == "reserved"
    ).update({OffcutStock.status: "available", OffcutStock.project_id: None}, synchronize_session=False)
    db.query(OffcutStock).filter(OffcutStock.project_id == project.id).update(
        {OffcutStock.project_id: None}, synchronize_session=False
    )
    db.query(OffcutStock).filter(OffcutStock.source_project_id == project.id).update(
        {OffcutStock.source_project_id: None}, synchronize_session=False
    )
    db.delete(project)
    db.commit()
    _delete_project_files(project_id)
    return {"deleted": True}


@router.post("/api/projects/{project_id}/jobs", status_code=201)
def rerun_project(project_id: int, user: User = Depends(get_member_firm), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    try:
        _check_home_units(json.loads(project.config_json or "{}"), project, db)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    job = enqueue(project.id)
    return {"job_id": job.id}


@router.get("/api/projects/{project_id}/download/{filename:path}")
def download_artifact(
    project_id: int, filename: str,
    user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db),
):
    _owned_project(project_id, user, db)
    if staff and not team.staff_may_download(filename):
        raise HTTPException(403, "Only the owner or a partner can open this file.")
    try:
        path = safe_resolve(project_id, filename)
    except ValueError:
        raise HTTPException(400, "Invalid path")
    if not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(path, filename=path.name)


# ---------------------------------------------------------------------------
# Tools (stateless, per-user auth)
# ---------------------------------------------------------------------------

@router.post("/api/tools/linear")
def linear_nesting(payload: dict, user: User = Depends(get_member_firm)):
    """1D nesting for timber, beading, pipe and profiles. See linear.py."""
    from ..linear import plan_from_payload

    try:
        return plan_from_payload(payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
