from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ROLES = ["designer", "design_lead", "brand_manager", "regulatory", "quality", "print_vendor"]
UPLOAD_ROLES = {"designer", "design_lead"}


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(30))


class Product(Base):
    __tablename__ = "products"
    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    variant: Mapped[str] = mapped_column(String(120))
    net_quantity: Mapped[str] = mapped_column(String(20))
    mrp: Mapped[float]


class Artwork(Base):
    __tablename__ = "artworks"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    product_code: Mapped[str | None] = mapped_column(ForeignKey("products.code"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    versions: Mapped[list["Version"]] = relationship(back_populates="artwork", order_by="Version.number")


class Version(Base):
    __tablename__ = "versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    artwork_id: Mapped[int] = mapped_column(ForeignKey("artworks.id"))
    number: Mapped[int] = mapped_column(Integer)
    file_path: Mapped[str] = mapped_column(String(300))
    file_sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # in_review -> rejected | ready_to_print ; superseded when a newer version replaces it
    status: Mapped[str] = mapped_column(String(20), default="in_review")
    step: Mapped[int] = mapped_column(Integer, default=0)  # index into the approval steps
    step_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    check: Mapped[dict] = mapped_column(JSON, default=dict)
    check_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    artwork: Mapped[Artwork] = relationship(back_populates="versions")
    uploader: Mapped[User] = relationship()
    actions: Mapped[list["ReviewAction"]] = relationship(order_by="ReviewAction.created_at")


class ReviewAction(Base):
    __tablename__ = "review_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("versions.id"))
    step: Mapped[str] = mapped_column(String(30))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(10))  # approve | reject
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    waited_seconds: Mapped[int] = mapped_column(Integer, default=0)
    user: Mapped[User] = relationship()


class AuditEvent(Base):
    """Append-only. Each row stores the hash of the previous row, so editing or
    deleting any past row breaks the chain and shows up in /api/audit/verify."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    artwork_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
    actor: Mapped[User | None] = relationship()


@event.listens_for(AuditEvent, "before_update")
@event.listens_for(AuditEvent, "before_delete")
def _block_audit_changes(mapper, connection, target):  # noqa: ARG001
    raise PermissionError("Audit events are append-only")


class Outbox(Base):
    __tablename__ = "outbox"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(10))  # email | log
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    to_user: Mapped[User] = relationship()
