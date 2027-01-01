"""Site progress: the designer's tasks, snags and photos, and the client's view of what is shared."""
from __future__ import annotations

import html
from datetime import date
from itertools import groupby

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from . import site
from .brand import load_brand, logo_path
from .client_job_routes import _PRIVATE, _owned
from .models import ClientJob, SiteItem, SitePhoto, User
from .security import get_db, get_member_firm, get_partner_firm, is_staff
from .share_page import render_missing, render_progress_page

router = APIRouter()


def _item(job: ClientJob, item_id: int, db: Session) -> SiteItem:
    item = db.get(SiteItem, item_id)
    if item is None or item.job_id != job.id:
        raise HTTPException(404, "Not found")
    return item


def _photo(job: ClientJob, photo_id: int, db: Session) -> SitePhoto:
    photo = db.get(SitePhoto, photo_id)
    if photo is None or photo.job_id != job.id:
        raise HTTPException(404, "Photo not found")
    return photo


def _file(photo: SitePhoto, size: str, cache: str) -> FileResponse:
    path = site.photo_path(photo, thumb=size == "small")
    if not path.is_file():
        raise HTTPException(404, "Photo not found")
    return FileResponse(path, media_type="image/jpeg", headers={**_PRIVATE, "Cache-Control": cache})


@router.get("/api/client-jobs/{job_id}/site")
def get_site(job_id: int, user: User = Depends(get_member_firm), db: Session = Depends(get_db)):
    return site.payload(_owned(job_id, user, db), db)


@router.post("/api/client-jobs/{job_id}/site/items", status_code=201)
def add_item(job_id: int, body: dict, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    try:
        fields = site.normalise_item({**body, "shared": False} if staff else body)  # the owner decides what the client sees
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if db.query(SiteItem).filter(SiteItem.job_id == job.id).count() >= site.MAX_ITEMS:
        raise HTTPException(422, f"A job can have at most {site.MAX_ITEMS} tasks and snags.")
    db.add(SiteItem(job_id=job.id, done_on=site.today().isoformat() if fields["done"] else None, **fields))
    db.commit()
    return site.payload(job, db)


@router.put("/api/client-jobs/{job_id}/site/items/{item_id}")
def save_item(job_id: int, item_id: int, body: dict, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    item = _item(job, item_id, db)
    try:
        fields = site.normalise_item({**body, "shared": item.shared} if staff else body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if fields["done"] != item.done:
        item.done_on = site.today().isoformat() if fields["done"] else None
    for field, value in fields.items():
        setattr(item, field, value)
    db.commit()
    return site.payload(job, db)


@router.delete("/api/client-jobs/{job_id}/site/items/{item_id}")
def delete_item(job_id: int, item_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    db.delete(_item(job, item_id, db))
    db.commit()
    return site.payload(job, db)


@router.post("/api/client-jobs/{job_id}/site/photos", status_code=201)
def upload_photo(
    job_id: int, file: UploadFile = File(...), caption: str = Form(""), room: str = Form(""), day: str = Form(""),
    shared: bool = Form(False), user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db),
):
    job = _owned(job_id, user, db)
    try:
        fields = site.photo_fields({"caption": caption, "room": room, "day": day, "shared": shared and not staff})
        site.add_photo(job, file.file.read(site.UPLOAD_MAX_BYTES + 1), fields, db)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return site.payload(job, db)


@router.put("/api/client-jobs/{job_id}/site/photos/{photo_id}")
def save_photo(job_id: int, photo_id: int, body: dict, user: User = Depends(get_member_firm), staff: bool = Depends(is_staff), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    photo = _photo(job, photo_id, db)
    try:
        fields = site.photo_fields({**site.photo_payload(photo), **body, **({"shared": photo.shared} if staff else {})})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    for field, value in fields.items():
        setattr(photo, field, value)
    db.commit()
    return site.payload(job, db)


@router.delete("/api/client-jobs/{job_id}/site/photos/{photo_id}")
def remove_photo(job_id: int, photo_id: int, user: User = Depends(get_partner_firm), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    site.delete_photo(_photo(job, photo_id, db), db)
    return site.payload(job, db)


@router.get("/api/client-jobs/{job_id}/site/photos/{photo_id}")
def get_photo(
    job_id: int, photo_id: int, size: str = "full", user: User = Depends(get_member_firm), db: Session = Depends(get_db),
):
    return _file(_photo(_owned(job_id, user, db), photo_id, db), size, "private, max-age=86400")


# ---------------------------------------------------------------------------
# The client's side (no sign-in): only what is marked as shared
# ---------------------------------------------------------------------------

def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %b %Y")


@router.get("/quote/{token}/progress", response_class=HTMLResponse)
def progress_page(token: str, db: Session = Depends(get_db)):
    job = db.query(ClientJob).filter(ClientJob.share_token == token).first()
    if job is None:
        return HTMLResponse(render_missing(), status_code=404, headers=_PRIVATE)
    e = html.escape
    items = db.query(SiteItem).filter(SiteItem.job_id == job.id, SiteItem.shared.is_(True)).all()
    photos = db.query(SitePhoto).filter(SitePhoto.job_id == job.id, SitePhoto.shared.is_(True)).order_by(
        SitePhoto.day.desc(), SitePhoto.id.desc()).all()
    base, out = f"/quote/{token}", []
    for title, rows in (
        ("Being done", sorted((i for i in items if not i.done), key=lambda i: (i.due or "9999", i.id))),
        ("Done", sorted((i for i in items if i.done), key=lambda i: (i.done_on or "", i.id), reverse=True)),
    ):
        if rows:
            # Who does the work is between the designer and their team, so it is not shown.
            lines = "".join(
                f'<tr><td>{e(i.title)}{f"<br><span class=small>{e(i.room)}</span>" if i.room else ""}</td>'
                f'<td class="amount small">{_day(i.done_on) if i.done and i.done_on else f"by {_day(i.due)}" if i.due and not i.done else ""}</td></tr>'
                for i in rows)
            out.append(f"<h2>{title}</h2><table><tbody>{lines}</tbody></table>")
    for day, group in groupby(photos, key=lambda p: p.day):
        cells = "".join(
            f'<a href="{base}/photos/{p.id}"><img loading="lazy" src="{base}/photos/{p.id}?size=small" '
            f'alt="{e(p.caption or p.room or "Site photo")}"><span class="small">{e(" · ".join(x for x in (p.room, p.caption) if x))}</span></a>'
            for p in group)
        out.append(f'<h2>{_day(day)}</h2><div class="photos">{cells}</div>')
    logo = logo_path(job.user_id)
    return HTMLResponse(render_progress_page(
        job.name, load_brand(job.user), logo.read_bytes() if logo.exists() else None,
        "".join(out) or "<p>There is nothing to show yet. Please look again later.</p>", base), headers=_PRIVATE)


@router.get("/quote/{token}/photos/{photo_id}")
def shared_photo(token: str, photo_id: int, size: str = "full", db: Session = Depends(get_db)):
    job = db.query(ClientJob).filter(ClientJob.share_token == token).first()
    photo = db.get(SitePhoto, photo_id) if job else None
    if photo is None or photo.job_id != job.id or not photo.shared:
        raise HTTPException(404, "Photo not found")
    return _file(photo, size, "private, max-age=300")  # short, so a photo taken back is soon gone
