"""Approval workflow from rules.md section 4, enforced on the server.

Order: design lead, brand manager, regulatory, quality, print vendor.
A rejection needs a comment and sends the artwork back to design.
A new version restarts at step 1. The uploader of a version cannot approve it.
Only one version of an artwork can be ready to print.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, notify, settings
from .checker.config import load_rules
from .checker.engine import Checker
from .models import UPLOAD_ROLES, Artwork, ReviewAction, User, Version, now

STEPS: list[str] = load_rules()["workflow"]["steps"]
STEP_LABELS = {
    "design_lead": "Design lead",
    "brand_manager": "Brand manager",
    "regulatory": "Regulatory",
    "quality": "Quality",
    "print_vendor": "Print vendor",
}

_checker: Checker | None = None


def checker() -> Checker:
    global _checker
    if _checker is None:
        _checker = Checker()
    return _checker


class WorkflowError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=now().tzinfo)


def waiting_on(version: Version) -> str | None:
    return STEPS[version.step] if version.status == "in_review" else None


def _reviewers(db: Session, role: str) -> list[User]:
    return list(db.scalars(select(User).where(User.role == role)))


def _store(data: bytes, artwork_code: str, number: int, filename: str) -> tuple[str, str]:
    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix.lower() or ".png"
    path = settings.STORAGE_DIR / f"{artwork_code}_v{number}{suffix}"
    path.write_bytes(data)
    return str(path), hashlib.sha256(data).hexdigest()


def upload_version(db: Session, artwork: Artwork, user: User, data: bytes, filename: str,
                   at: datetime | None = None) -> Version:
    if user.role not in UPLOAD_ROLES:
        raise WorkflowError("Only the design team can upload artwork versions.", 403)
    at = at or now()
    number = len(artwork.versions) + 1
    for old in artwork.versions:
        if old.status == "in_review":
            old.status = "superseded"
    path, digest = _store(data, artwork.code, number, filename)
    result = checker().check_bytes(data, artwork.product_code)
    if artwork.product_code is None and result.product_code:
        artwork.product_code = result.product_code
    version = Version(artwork=artwork, number=number, file_path=path, file_sha256=digest, uploaded_by=user.id,
                      uploaded_at=at, step=0, step_started_at=at, status="in_review",
                      check=result.to_dict(), check_passed=result.passed)
    db.add(version)
    db.flush()
    audit.record(db, "version_uploaded", user.id, artwork.id, version.id,
                 {"artwork": artwork.code, "version": number, "file_sha256": digest}, at=at)
    audit.record(db, "automated_check", None, artwork.id, version.id,
                 {"passed": result.passed, "errors": [f.error_type for f in result.errors]}, at=at)
    _notify_next(db, version)
    return version


def decide(db: Session, version: Version, user: User, decision: str, comment: str = "",
           at: datetime | None = None) -> Version:
    at = at or now()
    comment = (comment or "").strip()
    if decision not in ("approve", "reject"):
        raise WorkflowError("Decision must be approve or reject.")
    if version.status != "in_review":
        raise WorkflowError(f"Version {version.number} is {version.status.replace('_', ' ')} and cannot be reviewed.", 409)
    step = STEPS[version.step]
    if user.role != step:
        raise WorkflowError(f"This version is waiting on {STEP_LABELS[step]}, not {user.role.replace('_', ' ')}.", 403)
    if user.id == version.uploaded_by:
        raise WorkflowError("You uploaded this version, so you cannot approve or reject it.", 403)
    if decision == "reject" and not comment:
        raise WorkflowError("A rejection needs a comment explaining what to fix.")
    if decision == "approve" and not version.check_passed and not comment:
        raise WorkflowError("The automated check found problems. Add a comment to approve anyway.")

    waited = int((_aware(at) - _aware(version.step_started_at)).total_seconds())
    db.add(ReviewAction(version_id=version.id, step=step, user_id=user.id, decision=decision,
                        comment=comment, created_at=at, waited_seconds=max(0, waited)))
    audit.record(db, f"{decision}d" if decision == "approve" else "rejected", user.id, version.artwork_id, version.id,
                 {"step": step, "comment": comment, "waited_seconds": max(0, waited)}, at=at)

    if decision == "reject":
        version.status = "rejected"
        uploader = db.get(User, version.uploaded_by)
        notify.send(db, uploader, f"{version.artwork.code} v{version.number} rejected by {STEP_LABELS[step]}",
                    f"{user.name} rejected version {version.number}: {comment}\n\nUpload a new version: {settings.APP_URL}")
        return version

    version.step += 1
    version.step_started_at = at
    if version.step >= len(STEPS):
        version.status = "ready_to_print"
        for other in version.artwork.versions:
            if other.id != version.id and other.status == "ready_to_print":
                other.status = "superseded"
        audit.record(db, "ready_to_print", None, version.artwork_id, version.id, {"version": version.number}, at=at)
    else:
        _notify_next(db, version)
    return version


def _notify_next(db: Session, version: Version) -> None:
    role = waiting_on(version)
    if not role:
        return
    for reviewer in _reviewers(db, role):
        if reviewer.id == version.uploaded_by:
            continue
        notify.send(db, reviewer, f"Your turn: {version.artwork.code} v{version.number} needs {STEP_LABELS[role]} review",
                    f"Automated check: {'passed' if version.check_passed else 'found problems'}.\n"
                    f"Review it here: {settings.APP_URL}/artworks/{version.artwork_id}")
