"""REST API for the artwork checker and version tracker."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, settings
from .db import Base, engine, get_db
from .models import AuditEvent, Artwork, Outbox, Product, User, Version, now
from .workflow import STEP_LABELS, STEPS, WorkflowError, checker, decide, upload_version, waiting_on

Base.metadata.create_all(engine)

app = FastAPI(title="Pack Artwork Checker", version="1.0.0",
              description="Checks pack artworks against labelling rules and tracks their approval history.")
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(WorkflowError)
def _workflow_error(_, exc: WorkflowError):
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


def current_user(x_user_id: int = Header(...), db: Session = Depends(get_db)) -> User:
    user = db.get(User, x_user_id)
    if not user:
        raise HTTPException(401, "Unknown user")
    return user


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=now().tzinfo)


# ---------- serializers ----------

def user_out(u: User | None) -> dict | None:
    return {"id": u.id, "name": u.name, "role": u.role, "email": u.email} if u else None


def version_out(v: Version, full: bool = False) -> dict:
    role = waiting_on(v)
    data = {
        "id": v.id,
        "number": v.number,
        "status": v.status,
        "uploaded_by": user_out(v.uploader),
        "uploaded_at": _aware(v.uploaded_at).isoformat(),
        "file_sha256": v.file_sha256,
        "waiting_on": role,
        "waiting_on_label": STEP_LABELS.get(role) if role else None,
        "step_index": v.step,
        "in_step_seconds": int((now() - _aware(v.step_started_at)).total_seconds()) if role else None,
        "check_passed": v.check_passed,
        "error_count": sum(1 for f in v.check.get("findings", []) if f["severity"] == "error"),
        "warning_count": sum(1 for f in v.check.get("findings", []) if f["severity"] == "warning"),
    }
    if full:
        data["check"] = v.check
        data["actions"] = [
            {"step": a.step, "step_label": STEP_LABELS.get(a.step, a.step), "decision": a.decision, "comment": a.comment,
             "user": user_out(a.user), "at": _aware(a.created_at).isoformat(), "waited_seconds": a.waited_seconds}
            for a in v.actions
        ]
    return data


def artwork_out(a: Artwork, full: bool = False) -> dict:
    latest = a.versions[-1] if a.versions else None
    product = a.product_code
    data = {
        "id": a.id,
        "code": a.code,
        "product_code": product,
        "product_name": latest.check.get("product_name") if latest else None,
        "latest": version_out(latest) if latest else None,
        "version_count": len(a.versions),
        "ready_version": next((v.number for v in a.versions if v.status == "ready_to_print"), None),
    }
    if full:
        data["versions"] = [version_out(v, full=True) for v in reversed(a.versions)]
        data["steps"] = [{"key": s, "label": STEP_LABELS[s]} for s in STEPS]
    return data


# ---------- endpoints ----------

@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/users")
def users(db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User).order_by(User.id))]


@app.get("/api/products")
def products(db: Session = Depends(get_db)):
    return [{"code": p.code, "name": p.name, "variant": p.variant, "net_quantity": p.net_quantity, "mrp": p.mrp}
            for p in db.scalars(select(Product).order_by(Product.code))]


@app.get("/api/rules")
def rules():
    from .checker.config import load_rules
    r = load_rules()
    return {"mandatory": [{"id": m["id"], "title": m["title"]} for m in r["mandatory"]], "steps": STEPS}


@app.get("/api/artworks")
def list_artworks(db: Session = Depends(get_db)):
    return [artwork_out(a) for a in db.scalars(select(Artwork).order_by(Artwork.code))]


@app.get("/api/artworks/{artwork_id}")
def get_artwork(artwork_id: int, db: Session = Depends(get_db)):
    a = db.get(Artwork, artwork_id)
    if not a:
        raise HTTPException(404, "Artwork not found")
    return artwork_out(a, full=True)


@app.post("/api/artworks", status_code=201)
async def create_artwork(code: str = Form(...), product_code: str | None = Form(None), file: UploadFile = File(...),
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    code = code.strip().upper()
    if db.scalars(select(Artwork).where(Artwork.code == code)).first():
        raise HTTPException(409, f"Artwork {code} already exists. Upload a new version instead.")
    artwork = Artwork(code=code, product_code=product_code or None)
    db.add(artwork)
    db.flush()
    upload_version(db, artwork, user, await file.read(), file.filename or "artwork.png")
    db.commit()
    return artwork_out(artwork, full=True)


@app.post("/api/artworks/{artwork_id}/versions", status_code=201)
async def new_version(artwork_id: int, file: UploadFile = File(...), user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    artwork = db.get(Artwork, artwork_id)
    if not artwork:
        raise HTTPException(404, "Artwork not found")
    upload_version(db, artwork, user, await file.read(), file.filename or "artwork.png")
    db.commit()
    return artwork_out(artwork, full=True)


class DecisionIn(BaseModel):
    decision: str
    comment: str = ""


@app.post("/api/versions/{version_id}/decision")
def review(version_id: int, body: DecisionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    version = db.get(Version, version_id)
    if not version:
        raise HTTPException(404, "Version not found")
    decide(db, version, user, body.decision, body.comment)
    db.commit()
    return artwork_out(version.artwork, full=True)


@app.get("/api/versions/{version_id}/image")
def version_image(version_id: int, db: Session = Depends(get_db)):
    version = db.get(Version, version_id)
    if not version:
        raise HTTPException(404, "Version not found")
    return FileResponse(version.file_path)


@app.get("/api/versions/{version_id}/report.json")
def report_json(version_id: int, db: Session = Depends(get_db)):
    v = db.get(Version, version_id)
    if not v:
        raise HTTPException(404, "Version not found")
    return {"artwork": v.artwork.code, "version": v.number, "file_sha256": v.file_sha256, **v.check}


@app.get("/api/versions/{version_id}/report.csv")
def report_csv(version_id: int, db: Session = Depends(get_db)):
    v = db.get(Version, version_id)
    if not v:
        raise HTTPException(404, "Version not found")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["artwork", "version", "rule_id", "error_type", "severity", "detail"])
    findings = v.check.get("findings", [])
    for f in findings:
        w.writerow([v.artwork.code, v.number, f["rule_id"], f["error_type"], f["severity"], f["detail"]])
    if not findings:
        w.writerow([v.artwork.code, v.number, "", "NONE", "", "No problems found"])
    name = f"{v.artwork.code}_v{v.number}_check.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/check")
async def quick_check(file: UploadFile = File(...), product_code: str | None = Form(None)):
    """Stateless check of any artwork image. Nothing is stored."""
    return checker().check_bytes(await file.read(), product_code or None).to_dict()


@app.get("/api/audit")
def audit_log(db: Session = Depends(get_db)):
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(500)).all()
    codes = {a.id: a.code for a in db.scalars(select(Artwork))}
    return {
        "verification": audit.verify(db),
        "events": [
            {"id": e.id, "at": _aware(e.created_at).isoformat(), "action": e.action, "actor": user_out(e.actor),
             "artwork": codes.get(e.artwork_id), "artwork_id": e.artwork_id, "version_id": e.version_id,
             "payload": e.payload, "hash": e.hash, "prev_hash": e.prev_hash}
            for e in events
        ],
    }


@app.get("/api/audit/verify")
def audit_verify(db: Session = Depends(get_db)):
    return audit.verify(db)


@app.get("/api/outbox")
def outbox(db: Session = Depends(get_db)):
    rows = db.scalars(select(Outbox).order_by(Outbox.id.desc()).limit(100)).all()
    return [{"id": o.id, "at": _aware(o.created_at).isoformat(), "to": user_out(o.to_user), "subject": o.subject,
             "body": o.body, "channel": o.channel, "delivered": o.delivered} for o in rows]


# Serve the built frontend from the same origin when it exists (single container deploy).
if settings.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=settings.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        target = settings.FRONTEND_DIST / path
        if path and target.is_file():
            return FileResponse(target)
        return FileResponse(settings.FRONTEND_DIST / "index.html")
