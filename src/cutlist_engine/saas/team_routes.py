"""Managing a team, and joining one. Only the owner of an account manages its team."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException
from sqlalchemy.orm import Session

from . import emailer, team
from .models import TeamInvite, User
from .ratelimit import limit
from .routes import _EMAIL_RE, _issue_verification, _user_payload
from .security import create_access_token, get_current_user, get_db, hash_password, verify_password

router = APIRouter()

_GONE = "This invitation has expired or was already used. Ask for a new one."


def get_team_owner(person: User = Depends(get_current_user)) -> User:
    if person.owner_id is not None:
        raise HTTPException(403, "Only the owner of the account can manage the team.")
    return person


def _member(owner: User, member_id: int, db: Session) -> User:
    member = db.get(User, member_id)
    if member is None or member.owner_id != owner.id:
        raise HTTPException(404, "Not in your team")
    return member


@router.get("/auth/team")
def get_team(owner: User = Depends(get_team_owner), db: Session = Depends(get_db)):
    return team.payload(owner, db)


@router.post("/auth/team/invites", status_code=201)
def add_invite(
    body: dict, background: BackgroundTasks, owner: User = Depends(get_team_owner), db: Session = Depends(get_db),
    _limit: None = Depends(limit("team-invite", 30, 3600)),
):
    """Invite someone by email. The link is also returned, for a server that cannot send mail."""
    email = str(body.get("email") or "").strip().lower()
    if not _EMAIL_RE.match(email) or len(email) > 255:
        raise HTTPException(422, "Enter a valid email address")
    try:
        row = team.invite(owner, email, str(body.get("role") or ""), db)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    background.add_task(emailer.send_team_invite_email, email, team.firm_name(owner), row.token)
    return team.payload(owner, db)


@router.delete("/auth/team/invites/{invite_id}")
def delete_invite(invite_id: int, owner: User = Depends(get_team_owner), db: Session = Depends(get_db)):
    db.query(TeamInvite).filter(TeamInvite.id == invite_id, TeamInvite.owner_id == owner.id).delete(synchronize_session=False)
    db.commit()
    return team.payload(owner, db)


@router.put("/auth/team/members/{member_id}")
def change_role(member_id: int, body: dict, owner: User = Depends(get_team_owner), db: Session = Depends(get_db)):
    member = _member(owner, member_id, db)
    if body.get("role") not in team.ROLES:
        raise HTTPException(422, "Choose partner or staff.")
    member.team_role = body["role"]
    db.commit()
    return team.payload(owner, db)


@router.delete("/auth/team/members/{member_id}")
def remove_member(member_id: int, owner: User = Depends(get_team_owner), db: Session = Depends(get_db)):
    """End someone's access at once. The work they did stays with the firm."""
    team.release(_member(owner, member_id, db), db)
    return team.payload(owner, db)


@router.post("/auth/team/leave")
def leave_team(person: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if person.owner_id is None:
        raise HTTPException(409, "You are not in a team.")
    team.release(person, db)
    return _user_payload(person, db)


@router.get("/auth/join/{token}")
def read_invite(token: str, db: Session = Depends(get_db), _limit: None = Depends(limit("join", 20, 3600))):
    """What the person invited sees before they join."""
    found = team.find_invite(token, db)
    if found is None:
        raise HTTPException(404, _GONE)
    row, owner = found
    return {"firm": team.firm_name(owner), "email": row.email, "role": row.role,
            "has_account": db.query(User.id).filter(User.email == row.email).first() is not None}


@router.post("/auth/join")
def join_team(
    token: str = Form(...), password: str = Form(...), db: Session = Depends(get_db),
    _limit: None = Depends(limit("join", 20, 3600)),
):
    """Join with the email that was invited: a new account, or the password of the one it has."""
    found = team.find_invite(token, db)
    if found is None:
        raise HTTPException(404, _GONE)
    row, _ = found
    person = db.query(User).filter(User.email == row.email).first()
    made = person is None
    if made:
        if len(password) < 8:
            raise HTTPException(422, "Password must be at least 8 characters")
        person = User(email=row.email, password_hash=hash_password(password))
        db.add(person)
        db.flush()
    elif not verify_password(password, person.password_hash):
        raise HTTPException(401, "That is not the password of your CutList account.")
    else:
        reason = team.why_not_join(person, db)
        if reason:
            raise HTTPException(409, reason)
    if not team.accept(row, person, db):
        raise HTTPException(404, _GONE)
    if made:
        try:
            _issue_verification(person, db)
        except Exception:  # never block joining on email problems
            pass
    return {"token": create_access_token(person.id), "user": _user_payload(person, db)}

