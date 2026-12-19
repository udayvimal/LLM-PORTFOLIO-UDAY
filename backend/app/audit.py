"""Hash-chained audit log."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuditEvent, now

GENESIS = "0" * 64


def _digest(prev_hash: str, created_at: datetime, actor_id: int | None, action: str,
            artwork_id: int | None, version_id: int | None, payload: dict) -> str:
    body = json.dumps(
        {
            "at": created_at.replace(tzinfo=None).isoformat(timespec="seconds"),
            "actor": actor_id,
            "action": action,
            "artwork": artwork_id,
            "version": version_id,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256((prev_hash + body).encode()).hexdigest()


def record(db: Session, action: str, actor_id: int | None = None, artwork_id: int | None = None,
           version_id: int | None = None, payload: dict | None = None, at: datetime | None = None) -> AuditEvent:
    last = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1)).first()
    prev = last.hash if last else GENESIS
    at = (at or now()).replace(microsecond=0)
    payload = payload or {}
    ev = AuditEvent(created_at=at, actor_id=actor_id, action=action, artwork_id=artwork_id,
                    version_id=version_id, payload=payload, prev_hash=prev,
                    hash=_digest(prev, at, actor_id, action, artwork_id, version_id, payload))
    db.add(ev)
    db.flush()
    return ev


def verify(db: Session) -> dict:
    prev = GENESIS
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
    for ev in events:
        expected = _digest(prev, ev.created_at, ev.actor_id, ev.action, ev.artwork_id, ev.version_id, ev.payload)
        if ev.prev_hash != prev or ev.hash != expected:
            return {"valid": False, "events": len(events), "broken_at": ev.id}
        prev = ev.hash
    return {"valid": True, "events": len(events), "broken_at": None, "head": prev}
