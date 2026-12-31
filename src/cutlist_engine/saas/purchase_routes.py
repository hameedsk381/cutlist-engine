"""Vendor orders of a client job. Every change answers with the whole purchases view."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .brand import load_brand
from .client_job_routes import _entries, _owned
from .models import ClientJob, JobPayment, Purchase, User, utcnow
from .purchases import MAX_ORDERS, normalise_order, normalise_received, payload
from .security import get_current_user, get_db

router = APIRouter()


def orders_of(job: ClientJob, db: Session) -> list[Purchase]:
    """Newest first."""
    return db.query(Purchase).filter(Purchase.job_id == job.id).order_by(Purchase.number.desc()).all()


def _order(job: ClientJob, order_id: int, db: Session) -> Purchase:
    order = db.get(Purchase, order_id)
    if order is None or order.job_id != job.id:
        raise HTTPException(404, "Order not found")
    return order


def _view(job: ClientJob, user: User, db: Session) -> dict:
    return payload(json.loads(job.data_json), orders_of(job, db), _entries(job, db), user.id, load_brand(user), db)


def _clean(body: dict) -> dict:
    try:
        return normalise_order(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _has_payments(order: Purchase, db: Session) -> bool:
    return db.query(JobPayment.id).filter(JobPayment.purchase_id == order.id).first() is not None


@router.get("/api/client-jobs/{job_id}/purchases")
def get_purchases(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _view(_owned(job_id, user, db), user, db)


@router.post("/api/client-jobs/{job_id}/purchases", status_code=201)
def add_order(job_id: int, body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    fields = _clean(body)
    last = db.query(func.max(Purchase.number)).filter(Purchase.job_id == job.id).scalar() or 0
    if last >= MAX_ORDERS:
        raise HTTPException(422, f"A job can have at most {MAX_ORDERS} orders.")
    db.add(Purchase(job_id=job.id, number=last + 1, **fields))
    db.commit()
    return _view(job, user, db)


@router.put("/api/client-jobs/{job_id}/purchases/{order_id}")
def edit_order(job_id: int, order_id: int, body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _owned(job_id, user, db)
    order = _order(job, order_id, db)
    if order.status != "draft":
        raise HTTPException(409, "This order was already placed, so it cannot be edited. Cancel it or add another.")
    for field, value in _clean(body).items():
        setattr(order, field, value)
    db.commit()
    return _view(job, user, db)


@router.post("/api/client-jobs/{job_id}/purchases/{order_id}/place")
def place_order(job_id: int, order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Mark a draft as ordered. The designer sends it; nothing is sent from here."""
    job = _owned(job_id, user, db)
    order = _order(job, order_id, db)
    if order.status != "draft":
        raise HTTPException(409, "This order was already placed.")
    order.status, order.ordered_at = "ordered", utcnow()
    db.commit()
    return _view(job, user, db)


@router.put("/api/client-jobs/{job_id}/purchases/{order_id}/received")
def set_received(job_id: int, order_id: int, body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """How much of each line has come so far."""
    job = _owned(job_id, user, db)
    order = _order(job, order_id, db)
    if order.status != "ordered":
        raise HTTPException(409, "Only an order that was placed can be delivered.")
    try:
        order.lines_json = json.dumps(normalise_received(body.get("received"), json.loads(order.lines_json)))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return _view(job, user, db)


@router.post("/api/client-jobs/{job_id}/purchases/{order_id}/cancel")
def cancel_order(job_id: int, order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Drop what has not come. What came still counts, and so does its price."""
    job = _owned(job_id, user, db)
    order = _order(job, order_id, db)
    if order.status != "ordered":
        raise HTTPException(409, "Only an order that was placed can be cancelled.")
    order.status = "cancelled"
    db.commit()
    return _view(job, user, db)


@router.delete("/api/client-jobs/{job_id}/purchases/{order_id}")
def delete_order(job_id: int, order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Only a draft can be deleted: a placed order is a record of what was agreed with a vendor."""
    job = _owned(job_id, user, db)
    order = _order(job, order_id, db)
    if order.status != "draft" or _has_payments(order, db):
        raise HTTPException(409, "This order was placed or paid for, so it is kept. Cancel it instead.")
    db.delete(order)
    db.commit()
    return _view(job, user, db)
