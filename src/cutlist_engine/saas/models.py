"""SQLAlchemy models: User, Project, Job."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    plan: Mapped[str] = mapped_column(String(32), default="free")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_token: Mapped[str | None] = mapped_column(String(128), nullable=True)
    brand_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    """Studio details printed on client quotes (see brand.py)."""
    owner_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    """Set for a member of somebody's team: the account whose work they share (see team.py)."""
    team_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    """partner | staff, for a member."""

    projects: Mapped[list["Project"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    api_keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    client_jobs: Mapped[list["ClientJob"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    original_filename: Mapped[str] = mapped_column(String(255), default="model")
    model_path: Mapped[str] = mapped_column(String(1024), default="")
    """Absolute path of the uploaded model file. Set after the row is flushed
    (the storage path needs the row id); committed together with the row."""
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    """ProcessConfig kwargs as JSON (sheet size, kerf, confidence...)."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    share_token: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    """Public token for the shareable quote page (read-only)."""
    workshop_token: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    """Public token for the workshop's page, which has no prices. Separate from the client's."""
    workshop_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    """The workshop link's note and plan version (see workshop_routes.py)."""

    user: Mapped[User] = relationship(back_populates="projects")
    jobs: Mapped[list["Job"]] = relationship(
        back_populates="project", cascade="all, delete-orphan",
        order_by="Job.created_at.desc()",
    )


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    """queued | processing | done | failed"""
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifacts_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    """[{"name": ..., "path": ...}] relative to the project dir."""
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    """Serialized ProcessResult summary (same shape as /api/process summary)."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship(back_populates="jobs")


class ClientJob(Base):
    """A client's whole interior: rooms, carpentry and other work, with one quote.

    Not to be confused with `Job`, a run of the cutting engine."""
    __tablename__ = "client_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    """What the designer typed (see client_job.py). Amounts are never stored."""
    reached_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    """Labels of the payment stages the work has reached, so their money is due."""
    share_token: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    """Public token for the client's page."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="client_jobs")
    versions: Mapped[list["QuoteVersion"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    payments: Mapped[list["JobPayment"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    purchases: Mapped[list["Purchase"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    site_items: Mapped[list["SiteItem"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    site_photos: Mapped[list["SitePhoto"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class QuoteVersion(Base):
    """A fixed copy of a client job's quote and the client's decision on it (see approval.py)."""
    __tablename__ = "quote_versions"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("client_jobs.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    snapshot_json: Mapped[str] = mapped_column(Text)
    """What the client agrees to. Never changed after it is sent."""
    status: Mapped[str] = mapped_column(String(16), default="sent")
    """sent | changes | approved | replaced | withdrawn"""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    """The name the client typed. The link is the only proof of who they are."""
    message: Mapped[str | None] = mapped_column(Text, nullable=True)

    job: Mapped[ClientJob] = relationship(back_populates="versions")


class JobPayment(Base):
    """Money received from the client or spent on a job, as the designer recorded it."""
    __tablename__ = "job_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("client_jobs.id"), index=True)
    direction: Mapped[str] = mapped_column(String(3))
    """in | out"""
    paise: Mapped[int] = mapped_column(BigInteger)
    day: Mapped[str] = mapped_column(String(10))
    """The date of the payment, YYYY-MM-DD."""
    method: Mapped[str] = mapped_column(String(16), default="other")
    party: Mapped[str] = mapped_column(String(120), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    purchase_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    """The vendor order this money was paid for, if any."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[ClientJob] = relationship(back_populates="payments")


class Purchase(Base):
    """An order to a vendor for a client job (see purchases.py)."""
    __tablename__ = "purchases"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("client_jobs.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    vendor: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(String(300), default="")
    expected: Mapped[str] = mapped_column(String(10), default="")
    """The date it is needed by, YYYY-MM-DD, or empty."""
    extra_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    """Tax and transport on top of the lines."""
    lines_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    """draft | ordered | cancelled"""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped[ClientJob] = relationship(back_populates="purchases")


class SiteItem(Base):
    """A task or a snag on site."""
    __tablename__ = "site_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("client_jobs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8), default="task")
    """task | snag"""
    title: Mapped[str] = mapped_column(String(200))
    room: Mapped[str] = mapped_column(String(80), default="")
    who: Mapped[str] = mapped_column(String(80), default="")
    due: Mapped[str] = mapped_column(String(10), default="")
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    """Whether the client can see it."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[ClientJob] = relationship(back_populates="site_items")


class SitePhoto(Base):
    """A site photo. The files are named after its id (see site.py)."""
    __tablename__ = "site_photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("client_jobs.id"), index=True)
    caption: Mapped[str] = mapped_column(String(200), default="")
    room: Mapped[str] = mapped_column(String(80), default="")
    day: Mapped[str] = mapped_column(String(10))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    """Whether the client can see it."""
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[ClientJob] = relationship(back_populates="site_photos")


class TeamInvite(Base):
    """An invitation to join an account's team. The link works once, for the email it was made for."""
    __tablename__ = "team_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    email: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120), default="API key")
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    """sha256 hex of the full key — the raw key is never stored."""
    key_prefix: Mapped[str] = mapped_column(String(16))
    """First characters (e.g. 'ckl_a1b2') shown in the dashboard."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="api_keys")


class OffcutStock(Base):
    """A leftover piece saved from a finished project (the shop's offcut shelf).

    Lifecycle: 'available' → 'reserved' (attached to a new project, its dims
    injected into that job's config) → 'used' (job succeeded) — or back to
    'available' if the job failed.
    """
    __tablename__ = "offcut_stock"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    length: Mapped[float] = mapped_column(default=0.0)
    width: Mapped[float] = mapped_column(default=0.0)
    thickness: Mapped[float] = mapped_column(default=18.0)
    material: Mapped[str] = mapped_column(String(64), default="default")
    source_project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    """Project whose leftovers produced this piece."""
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    """Project currently reserving/using this piece (None when available)."""
    status: Mapped[str] = mapped_column(String(16), default="available")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @property
    def area_m2(self) -> float:
        return round(self.length * self.width / 1_000_000.0, 4)
