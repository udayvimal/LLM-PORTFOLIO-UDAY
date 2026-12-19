"""Tells the next reviewer it is their turn: SMTP if configured, otherwise the outbox."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from . import settings
from .models import Outbox, User

log = logging.getLogger(__name__)


def send(db: Session, user: User, subject: str, body: str) -> Outbox:
    channel = "email" if settings.SMTP_HOST else "log"
    row = Outbox(to_user_id=user.id, subject=subject, body=body, channel=channel)
    db.add(row)
    if settings.SMTP_HOST:
        try:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM, user.email, subject
            msg.set_content(body)
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as s:
                s.starttls()
                if settings.SMTP_USER:
                    s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                s.send_message(msg)
            row.delivered = True
        except Exception as exc:  # delivery problems must not block the review
            log.warning("email to %s failed: %s", user.email, exc)
    log.info("notify %s: %s", user.email, subject)
    return row
