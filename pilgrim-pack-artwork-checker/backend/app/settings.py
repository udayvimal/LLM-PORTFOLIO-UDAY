"""Runtime settings from environment variables (see .env.example)."""
from __future__ import annotations

import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE / 'artwork.db'}")
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", BASE / "storage"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", BASE.parent / "frontend" / "dist"))

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "artwork-checker@example.com")
APP_URL = os.getenv("APP_URL", "http://localhost:8000")
