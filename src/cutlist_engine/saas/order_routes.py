"""The material order list of a project: read it, save its choices, download it."""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .models import Project, User
from .order import build_order, normalise_order, order_csv
from .routes import _latest_done_job, _owned_project
from .security import get_current_user, get_db

router = APIRouter()


def _order_for(project: Project, db: Session) -> dict:
    job = _latest_done_job(project, db)
    if job is None or not job.result_json:
        raise HTTPException(409, "The cutting plan is not ready yet.")
    if json.loads(job.artifacts_json or "{}").get("gated"):
        raise HTTPException(409, "This plan needs a check first, so there is nothing safe to order yet.")
    config = json.loads(project.config_json or "{}")
    return build_order(json.loads(job.result_json), config.get("order"), project.name)


@router.get("/api/projects/{project_id}/order")
def get_order(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _order_for(_owned_project(project_id, user, db), db)


@router.put("/api/projects/{project_id}/order")
def put_order(project_id: int, payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Save the choices behind the list. The cutting plan itself does not change."""
    project = _owned_project(project_id, user, db)
    try:
        settings = normalise_order(payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    config = json.loads(project.config_json or "{}")
    config["order"] = settings
    project.config_json = json.dumps(config)
    db.commit()
    return _order_for(project, db)


@router.get("/api/projects/{project_id}/order.csv")
def download_order(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = _owned_project(project_id, user, db)
    body = order_csv(_order_for(project, db))
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{project.name}-order").strip("-") or "order"
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
