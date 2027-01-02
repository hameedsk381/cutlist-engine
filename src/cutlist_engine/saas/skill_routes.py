"""Designer skills for signed-in users: plan a wardrobe or a kitchen from a client's brief. Saves nothing."""
from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException

from .. import ai
from ..skills import kitchen, wardrobe
from .ai_routes import _call, _spend
from .models import User
from .security import get_member_firm

router = APIRouter()


def rule_payload(rule_id: str) -> dict:
    return asdict(wardrobe.RULES[rule_id])


@router.get("/api/tools/skills/wardrobe")
def wardrobe_rules(user: User = Depends(get_member_firm)):
    """The rules the planner and the checks hold to, with who says so."""
    return {"rules": [asdict(rule) for rule in wardrobe.RULES.values()]}


@router.post("/api/tools/skills/wardrobe/plan")
def plan_wardrobe(payload: dict, user: User = Depends(get_member_firm)):
    """A client's clothes -> a wardrobe to open on the design screen. No model is involved."""
    try:
        found = wardrobe.plan(wardrobe.read_brief(payload))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {**found, "used_rules": [rule_payload(r) for r in found["used_rules"]]}


@router.post("/api/tools/skills/wardrobe/brief")
def read_wardrobe_brief(payload: dict, user: User = Depends(get_member_firm)):
    """A client's words -> the fields of a brief, and what still has to be asked."""
    words = str(payload.get("words") or "").strip()
    if not words:
        raise HTTPException(400, "Write what the client said first.")
    _spend(user)
    brief, ask = wardrobe.brief_from_words(_call(ai.read_wardrobe_brief, words))
    return {"brief": brief, "ask": ask}

@router.get("/api/tools/skills/kitchen")
def kitchen_rules(user: User = Depends(get_member_firm)):
    return {"rules": [asdict(rule) for rule in kitchen.RULES.values()]}


@router.post("/api/tools/skills/kitchen/plan")
def plan_kitchen(payload: dict, user: User = Depends(get_member_firm)):
    """A room and how it is used -> a kitchen to open on the design screen. No model is involved."""
    try:
        found = kitchen.plan(kitchen.read_brief(payload))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {**found, "used_rules": [asdict(kitchen.RULES[r]) for r in found["used_rules"]]}


@router.post("/api/tools/skills/kitchen/brief")
def read_kitchen_brief(payload: dict, user: User = Depends(get_member_firm)):
    """A client's words -> the fields of a brief, and what still has to be asked."""
    words = str(payload.get("words") or "").strip()
    if not words:
        raise HTTPException(400, "Write what the client said first.")
    _spend(user)
    brief, ask = kitchen.brief_from_words(_call(ai.read_kitchen_brief, words))
    return {"brief": brief, "ask": ask}
