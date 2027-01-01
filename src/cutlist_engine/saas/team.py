"""People who share one firm's work, and what staff may see of it.

Everything belongs to the owner's account. A member is a person with `owner_id` set, and
works on the owner's data. Roles:

  owner    the account itself: sees and manages everything, and the team
  partner  sees everything the owner sees, but cannot manage the team
  staff    works on cutting plans, deliveries, tasks and photos, and sees no money at all

Routes are closed to staff unless they ask for `get_member_firm` (see security.py). The views
here are built from named fields, or by dropping every field that could be about money, so a
field added later stays hidden until somebody decides otherwise.
"""
from __future__ import annotations

import re
import secrets
from datetime import timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from . import emailer
from .brand import load_brand
from .models import ApiKey, ClientJob, Project, TeamInvite, User, utcnow

ROLES = ("partner", "staff")
MAX_TEAM = 10
"""Members and open invitations together, without the owner."""
INVITE_DAYS = 7

_MONEY = re.compile(r"cost|price|margin|profit|quote|currency", re.IGNORECASE)
_STAFF_FILES = re.compile(r"artifacts/(labels\.html|cutlist\.csv|(dxf|gcode)/[^/\\]+)")


# ---------------------------------------------------------------------------
# What staff see
# ---------------------------------------------------------------------------

def without_money(value: Any) -> Any:
    """A copy with every field whose name is about money left out, at any depth."""
    if isinstance(value, dict):
        return {k: without_money(v) for k, v in value.items() if not _MONEY.search(str(k))}
    if isinstance(value, list):
        return [without_money(v) for v in value]
    return value


def staff_may_download(path: str) -> bool:
    """report.json holds every cost and older layout pages did too, so the safe files are named."""
    return _STAFF_FILES.fullmatch(path) is not None


def staff_project(payload: dict[str, Any]) -> dict[str, Any]:
    clean = without_money(payload)
    clean.pop("share_url", None)  # the client's page shows the price
    if isinstance(clean.get("result"), dict):
        clean["result"]["ai_advice"] = None  # written from facts that include the costs
    job = clean.get("job")
    if job and job.get("artifacts"):
        job["artifacts"] = [a for a in job["artifacts"] if staff_may_download(a["path"])]
    return clean


def staff_job(job_id: int, name: str, data: dict[str, Any], names: dict[int, str], status: str | None) -> dict[str, Any]:
    """The work in a client job, without a single amount. The quote's note is left out: it may name one."""
    return {
        "id": job_id, "name": name, "client": data["client"], "phone": data["phone"], "address": data["address"], "status": status,
        "rooms": [
            {
                "name": room["name"],
                "units": [{"project_id": u["project_id"], "quantity": u["quantity"],
                           "label": u["label"] or names.get(u["project_id"]) or "Deleted project"} for u in room["units"]],
                "items": [{"description": i["description"], "unit": i["unit"], "quantity": i["quantity"]} for i in room["items"]],
            }
            for room in data["rooms"]
        ],
    }


def staff_purchases(view: dict[str, Any]) -> dict[str, Any]:
    """What is needed, ordered and delivered. No rates, and nothing about paying."""
    return {
        "need": [{k: r[k] for k in ("key", "group", "item", "detail", "unit", "quantity", "unsure", "ordered", "left", "over")}
                 for r in view["need"]],
        "notes": view["notes"], "unmatched": view["unmatched"], "vendors": view["vendors"],
        "orders": [
            {**{k: o[k] for k in ("id", "name", "vendor", "phone", "note", "expected", "status", "state")},
             "lines": [{k: line[k] for k in ("group", "item", "detail", "unit", "quantity", "received")} for line in o["lines"]]}
            for o in view["orders"]
        ],
    }


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

def role_of(person: User) -> str:
    """Anything unexpected counts as staff, the role that sees least."""
    if person.owner_id is None:
        return "owner"
    return "partner" if person.team_role == "partner" else "staff"


def firm_name(owner: User) -> str:
    return load_brand(owner).get("studio_name") or owner.email


def open_invites(owner: User, db: Session) -> list[TeamInvite]:
    since = utcnow() - timedelta(days=INVITE_DAYS)
    return [
        i for i in db.query(TeamInvite).filter(TeamInvite.owner_id == owner.id, TeamInvite.accepted_at.is_(None)).order_by(TeamInvite.id)
        if (i.created_at if i.created_at.tzinfo else i.created_at.replace(tzinfo=timezone.utc)) > since
    ]


def members(owner: User, db: Session) -> list[User]:
    return db.query(User).filter(User.owner_id == owner.id).order_by(User.email).all()


def payload(owner: User, db: Session) -> dict[str, Any]:
    return {
        "members": [{"id": m.id, "email": m.email, "role": role_of(m)} for m in members(owner, db)],
        "invites": [{"id": i.id, "email": i.email, "role": i.role, "link": f"/?join={i.token}"} for i in open_invites(owner, db)],
        "limit": MAX_TEAM,
        "sends_email": emailer.configured(),
    }


def invite(owner: User, email: str, role: str, db: Session) -> TeamInvite:
    """Raises ValueError with a user-facing message."""
    email = email.strip().lower()
    if role not in ROLES:
        raise ValueError("Choose partner or staff.")
    if email == owner.email:
        raise ValueError("That is your own email.")
    team = members(owner, db)
    if any(m.email == email for m in team):
        raise ValueError("This person is already in your team.")
    db.query(TeamInvite).filter(TeamInvite.owner_id == owner.id, TeamInvite.email == email, TeamInvite.accepted_at.is_(None)).delete(
        synchronize_session=False)  # a new invitation replaces an earlier one
    if len(team) + len(open_invites(owner, db)) >= MAX_TEAM:
        db.rollback()
        raise ValueError(f"A team can have at most {MAX_TEAM} people besides you.")
    row = TeamInvite(owner_id=owner.id, email=email, role=role, token=secrets.token_urlsafe(32))
    db.add(row)
    db.commit()
    return row


def find_invite(token: str, db: Session) -> tuple[TeamInvite, User] | None:
    """The open invitation behind a link, with the firm it is for."""
    row = db.query(TeamInvite).filter(TeamInvite.token == token).first() if token else None
    owner = db.get(User, row.owner_id) if row else None
    if row is None or owner is None or row.id not in {i.id for i in open_invites(owner, db)}:
        return None
    return row, owner


def why_not_join(person: User, db: Session) -> str:
    """Why an existing account cannot join a team, or an empty string.

    A member works on the firm's data, so an account's own work would become unreachable."""
    if person.owner_id is not None:
        return "This account is already in a team. Leave it first, or ask to be invited with another email."
    has_work = any(db.query(m.id).filter(m.user_id == person.id).first() for m in (Project, ClientJob))
    if has_work or members(person, db):
        return "This account has work of its own, which would be hidden in a team. Ask to be invited with another email."
    return ""


def accept(row: TeamInvite, person: User, db: Session) -> bool:
    """Put the person in the team. False if the invitation was used in the meantime."""
    used = db.query(TeamInvite).filter(TeamInvite.id == row.id, TeamInvite.accepted_at.is_(None)).update(
        {TeamInvite.accepted_at: utcnow()}, synchronize_session=False)
    if not used:
        db.rollback()
        return False
    person.owner_id, person.team_role = row.owner_id, row.role
    db.query(ApiKey).filter(ApiKey.user_id == person.id).delete(synchronize_session=False)  # made for another purpose
    db.commit()
    return True


def release(person: User, db: Session) -> None:
    """End someone's access. It is checked on every request, so this takes effect at once."""
    person.owner_id, person.team_role = None, None
    db.query(ApiKey).filter(ApiKey.user_id == person.id).delete(synchronize_session=False)
    db.commit()
