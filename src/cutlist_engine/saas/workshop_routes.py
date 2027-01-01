"""The workshop link: a public page and downloads for cutting, with no prices.

It has its own token, apart from the client's share link, so sending one never
gives away the other. The address stays the same for the life of the link and
always shows the current plan. A version number, printed on every sheet, tells
the workshop whether the paper in their hands is still good.

The version lives in its own column and not in the project's settings, because
it is updated when the page is opened, and that must never overwrite a setting
the designer is saving at the same moment.
"""
from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy.orm import Session

from .brand import load_brand
from .home import home_status
from .models import Job, Project, User
from .order import build_order
from .routes import _latest_done_job, _owned_project
from .security import get_db, get_member_firm, get_partner_firm
from .storage import artifacts_dir
from .workshop_page import fingerprint, render_missing, render_stop, render_workshop_page

router = APIRouter()

NOTE_LIMIT = 1000
_IST = timezone(timedelta(hours=5, minutes=30))
_PRIVATE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}
# The only files a workshop can fetch. report.json holds every cost, and sheet_layout.html did in
# older plans, so files are listed one by one here and the folder itself is never opened up.
_FILES = {
    "labels": ("Part labels", "labels.html"),
    "parts": ("Parts list (CSV)", "cutlist.csv"),
    "dxf": ("Machine drawings (DXF)", "dxf"),
    "gcode": ("G-code (test with an air cut first)", "gcode"),
}


def _ready_job(project: Project, db: Session) -> tuple[Job | None, str]:
    """The plan that is safe to cut from, or the reason there is none."""
    job = _latest_done_job(project, db)
    if job is not None and job.status in {"queued", "processing"}:
        return None, "The designer is changing this plan. Open this link again later."
    if job is None or job.status != "done" or not job.result_json or json.loads(job.artifacts_json or "{}").get("gated"):
        return None, "This plan is not ready to cut. Ask the designer."
    return job, ""


def _state(project: Project) -> dict:
    return json.loads(project.workshop_json or "{}")


def _current(project: Project, job: Job, db: Session) -> tuple[dict, dict, dict]:
    """(plan, order, link state), giving the plan a new version if what is cut has changed."""
    summary = json.loads(job.result_json)
    config = json.loads(project.config_json or "{}")
    order = build_order(summary, config.get("order"), project.name)
    state = _state(project)
    print_ = fingerprint(summary, order, state.get("note", ""))
    if state.get("fingerprint") != print_:
        state = {**state, "fingerprint": print_, "version": int(state.get("version") or 0) + 1,
                 "date": datetime.now(_IST).strftime("%d %b %Y")}
        project.workshop_json = json.dumps(state)
        db.commit()
    return summary, order, state


# ---------------------------------------------------------------------------
# The designer's side
# ---------------------------------------------------------------------------

def _payload(project: Project, user: User, db: Session) -> dict:
    state = _state(project)
    version = date = None
    if project.workshop_token:
        job, _ = _ready_job(project, db)
        if job is not None:
            state = _current(project, job, db)[2]
        version, date = state.get("version"), state.get("date")
    homes = []
    for other in db.query(Project).filter(Project.user_id == user.id, Project.id != project.id):
        home = json.loads(other.config_json or "{}").get("home") or {}
        if any(unit["project_id"] == project.id for unit in home.get("units") or []):
            homes.append(other.name)
    return {
        "url": f"/workshop/{project.workshop_token}" if project.workshop_token else None,
        "note": state.get("note", ""), "version": version, "date": date,
        # A unit's own plan uses other sheets than the home it belongs to.
        "part_of_homes": homes,
    }


@router.get("/api/projects/{project_id}/workshop")
def get_link(project_id: int, user: User = Depends(get_member_firm), db: Session = Depends(get_db)):
    return _payload(_owned_project(project_id, user, db), user, db)


@router.post("/api/projects/{project_id}/workshop")
def create_link(project_id: int, user: User = Depends(get_member_firm), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    if _ready_job(project, db)[0] is None:
        raise HTTPException(409, "The cutting plan is not ready yet.")
    if not project.workshop_token:
        project.workshop_token = uuid.uuid4().hex
        db.commit()
    return _payload(project, user, db)


@router.put("/api/projects/{project_id}/workshop")
def save_note(project_id: int, payload: dict, user: User = Depends(get_member_firm), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    note = str(payload.get("note") or "").strip()
    if len(note) > NOTE_LIMIT:
        raise HTTPException(422, f"The note can have at most {NOTE_LIMIT} characters.")
    project.workshop_json = json.dumps({**_state(project), "note": note})
    db.commit()
    return _payload(project, user, db)


@router.delete("/api/projects/{project_id}/workshop")
def delete_link(project_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    """Turn the link off for good. A new one gets a new address; versions go on counting."""
    project = _owned_project(project_id, user, db)
    project.workshop_token = None
    db.commit()
    return _payload(project, user, db)


# ---------------------------------------------------------------------------
# The workshop's side (no sign-in)
# ---------------------------------------------------------------------------

def _by_token(token: str, db: Session) -> Project | None:
    return db.query(Project).filter(Project.workshop_token == token).first() if token else None


def _available(project: Project) -> list[str]:
    folder = artifacts_dir(project.id)
    return [
        kind for kind, (_, name) in _FILES.items()
        if ((folder / name).is_file() or ((folder / name).is_dir() and any((folder / name).iterdir())))
    ]


@router.get("/workshop/{token}", response_class=HTMLResponse)
def workshop_page(token: str, lang: str = "en", db: Session = Depends(get_db)):
    lang = "hi" if lang == "hi" else "en"
    project = _by_token(token, db)
    if project is None:
        return HTMLResponse(render_missing(lang), status_code=404, headers=_PRIVATE)
    job, reason = _ready_job(project, db)
    if job is None:
        return HTMLResponse(render_stop(project.name, reason, lang), headers=_PRIVATE)
    summary, order, state = _current(project, job, db)
    config = json.loads(project.config_json or "{}")
    stale = "home" in config and not home_status(config, summary, project.user_id, db)["up_to_date"]
    brand = load_brand(project.user)
    base = f"/workshop/{token}"
    return HTMLResponse(render_workshop_page(
        name=project.name, studio=brand.get("studio_name") or "", contact=brand.get("phone") or "",
        version=state["version"], date=state["date"], note=state.get("note", ""), summary=summary, order=order,
        files={_FILES[kind][0]: f"{base}/files/{kind}" for kind in _available(project)},
        stale_home=stale, lang=lang, other_lang_url=base if lang == "hi" else f"{base}?lang=hi",
    ), headers=_PRIVATE)


@router.get("/workshop/{token}/files/{kind}")
def workshop_file(token: str, kind: str, db: Session = Depends(get_db)):
    project = _by_token(token, db)
    if project is None or kind not in _FILES:
        raise HTTPException(404, "File not found")
    job, reason = _ready_job(project, db)
    if job is None:  # files on disk may belong to a plan that is being replaced
        raise HTTPException(409, reason)
    if kind not in _available(project):
        raise HTTPException(404, "File not found")
    version = _current(project, job, db)[2]["version"]
    path = artifacts_dir(project.id) / _FILES[kind][1]
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", project.name).strip("-") or "plan"
    if kind == "labels":  # opened in the browser to print
        return FileResponse(path, media_type="text/html; charset=utf-8", headers=_PRIVATE)
    if kind == "parts":
        return FileResponse(path, media_type="text/csv; charset=utf-8", filename=f"{stem}-v{version}-parts.csv", headers=_PRIVATE)
    return Response(_zip(path), media_type="application/zip", headers={
        **_PRIVATE, "Content-Disposition": f'attachment; filename="{stem}-v{version}-{kind}.zip"'})


def _zip(folder: Path) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(folder.iterdir()):
            if file.is_file():
                archive.write(file, file.name)
    return out.getvalue()
