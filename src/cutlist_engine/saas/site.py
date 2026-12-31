"""Site progress of a client job: tasks, snags and photos.

Everything is private to the designer until they choose to show it to the client.

Photos are never kept as they were uploaded. Each is re-drawn as a new JPEG, which drops
everything hidden in the file: a phone photo carries the GPS position of the client's home.
It also shrinks them, and a limit per account keeps them from filling the server's disk.
"""
from __future__ import annotations

import io
import os
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import ClientJob, SiteItem, SitePhoto
from .storage import STORAGE_ROOT

UPLOAD_MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 100_000_000
FULL_SIDE, THUMB_SIDE = 1600, 400
MAX_ITEMS = 1000
MAX_PHOTOS = 1000
KINDS = ("task", "snag")
_IST = timezone(timedelta(hours=5, minutes=30))


def account_limit_bytes() -> int:
    """Photo space for one account. CUTLIST_PHOTO_LIMIT_MB changes it; 500 MB unless set."""
    try:
        return max(0, int(float(os.environ.get("CUTLIST_PHOTO_LIMIT_MB", "500")) * 1024 * 1024))
    except ValueError:
        return 500 * 1024 * 1024


def today() -> date:
    return datetime.now(_IST).date()


def job_dir(job_id: int) -> Path:
    return STORAGE_ROOT / "jobs" / str(int(job_id))


def photo_path(photo: SitePhoto, thumb: bool = False) -> Path:
    return job_dir(photo.job_id) / f"{photo.id}{'-small' if thumb else ''}.jpg"


def delete_job_files(job_id: int) -> None:
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


# ---------------------------------------------------------------------------
# Tasks and snags
# ---------------------------------------------------------------------------

def normalise_item(raw: Any) -> dict[str, Any]:
    """Validate a task or snag. Raises ValueError with a user-facing message."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        raise ValueError("Choose a task or a snag.")
    title = _text(raw.get("title"), 200)
    if not title:
        raise ValueError("Say what has to be done.")
    due = str(raw.get("due") or "")
    if due:
        try:
            due = date.fromisoformat(due).isoformat()
        except ValueError as exc:
            raise ValueError("The date is not valid.") from exc
    return {"kind": raw["kind"], "title": title, "room": _text(raw.get("room"), 80), "who": _text(raw.get("who"), 80), "due": due,
            "done": bool(raw.get("done")), "shared": bool(raw.get("shared"))}


def is_late(item: SiteItem) -> bool:
    return not item.done and bool(item.due) and item.due < today().isoformat()


def item_payload(item: SiteItem) -> dict[str, Any]:
    return {"id": item.id, "kind": item.kind, "title": item.title, "room": item.room, "who": item.who, "due": item.due,
            "done": item.done, "done_on": item.done_on, "shared": item.shared, "late": is_late(item)}


# ---------------------------------------------------------------------------
# Photos
# ---------------------------------------------------------------------------

def clean_photo(content: bytes) -> tuple[bytes, bytes]:
    """(photo, small copy) as fresh JPEGs with nothing hidden in them. Raises ValueError."""
    if len(content) > UPLOAD_MAX_BYTES:
        raise ValueError("That photo is bigger than 20 MB. Send a smaller one.")
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP"))
        if image.width * image.height > MAX_PIXELS:  # known from the header, before anything is unpacked
            raise ValueError("That photo is too large.")
        image.draft("RGB", (FULL_SIDE * 2, FULL_SIDE * 2))  # lets a big JPEG open quickly
        image = ImageOps.exif_transpose(image)  # turn it the right way up before that note is dropped
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
            flat = Image.new("RGB", image.size, "white")
            flat.paste(image, mask=image.getchannel("A"))
            image = flat
        image = image.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("That is not a photo this can read. Use JPEG, PNG or WebP. "
                         "On an iPhone, set Camera, Formats to Most Compatible.") from exc
    except (OSError, SyntaxError) as exc:
        raise ValueError("That photo is damaged. Try sending it again.") from exc

    def jpeg(side: int, quality: int) -> bytes:
        copy = image.copy()
        copy.thumbnail((side, side))
        plain = Image.new("RGB", copy.size)
        plain.paste(copy)  # a new picture has no profile, comment or location to carry over
        out = io.BytesIO()
        plain.save(out, "JPEG", quality=quality, optimize=True)
        return out.getvalue()

    return jpeg(FULL_SIDE, 80), jpeg(THUMB_SIDE, 70)


def used_bytes(user_id: int, db: Session) -> int:
    return int(db.query(func.coalesce(func.sum(SitePhoto.bytes), 0)).join(ClientJob).filter(ClientJob.user_id == user_id).scalar() or 0)


def add_photo(job: ClientJob, content: bytes, fields: dict[str, Any], db: Session) -> SitePhoto:
    """Clean, store and record one photo. Raises ValueError."""
    if db.query(SitePhoto).filter(SitePhoto.job_id == job.id).count() >= MAX_PHOTOS:
        raise ValueError(f"A job can have at most {MAX_PHOTOS} photos.")
    full, small = clean_photo(content)
    size = len(full) + len(small)
    limit = account_limit_bytes()
    if used_bytes(job.user_id, db) + size > limit:
        raise ValueError(f"Your {limit / 1024 / 1024:g} MB of photo space is full. Delete some photos first.")
    photo = SitePhoto(job_id=job.id, bytes=size, **fields)
    db.add(photo)
    db.flush()  # gives the photo its number, which names its files
    try:
        photo_path(photo).parent.mkdir(parents=True, exist_ok=True)
        photo_path(photo).write_bytes(full)
        photo_path(photo, thumb=True).write_bytes(small)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return photo


def photo_fields(raw: dict[str, Any]) -> dict[str, Any]:
    day = str(raw.get("day") or "") or today().isoformat()
    try:
        taken = date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError("The date is not valid.") from exc
    if not date(2000, 1, 1) <= taken <= today() + timedelta(days=1):
        raise ValueError("The date of a photo cannot be in the future.")
    return {"caption": _text(raw.get("caption"), 200), "room": _text(raw.get("room"), 80), "day": taken.isoformat(),
            "shared": bool(raw.get("shared"))}


def delete_photo(photo: SitePhoto, db: Session) -> None:
    files = [photo_path(photo), photo_path(photo, thumb=True)]
    db.delete(photo)
    db.commit()
    for file in files:
        file.unlink(missing_ok=True)


def photo_payload(photo: SitePhoto) -> dict[str, Any]:
    return {"id": photo.id, "caption": photo.caption, "room": photo.room, "day": photo.day, "shared": photo.shared}


def payload(job: ClientJob, db: Session) -> dict[str, Any]:
    items = db.query(SiteItem).filter(SiteItem.job_id == job.id).all()
    photos = db.query(SitePhoto).filter(SitePhoto.job_id == job.id).order_by(SitePhoto.day.desc(), SitePhoto.id.desc()).all()
    # What is open first, the soonest at the top and undated last; then what is done, newest first.
    open_items = sorted((i for i in items if not i.done), key=lambda i: (i.due or "9999", i.id))
    done_items = sorted((i for i in items if i.done), key=lambda i: (i.done_on or "", i.id), reverse=True)
    return {
        "items": [item_payload(i) for i in open_items + done_items], "photos": [photo_payload(p) for p in photos],
        "used_mb": round(used_bytes(job.user_id, db) / 1024 / 1024, 1), "limit_mb": round(account_limit_bytes() / 1024 / 1024),
    }


def shared_counts(job: ClientJob, db: Session) -> tuple[int, int]:
    return (
        db.query(SiteItem).filter(SiteItem.job_id == job.id, SiteItem.shared.is_(True)).count(),
        db.query(SitePhoto).filter(SitePhoto.job_id == job.id, SitePhoto.shared.is_(True)).count(),
    )
