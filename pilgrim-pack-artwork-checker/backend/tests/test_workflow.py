"""Approval workflow and audit chain through the API."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import User

ART = Path(__file__).resolve().parents[1] / "data" / "artworks"


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    for name, role in [("Des", "designer"), ("Lead", "design_lead"), ("Brand", "brand_manager"),
                       ("Reg", "regulatory"), ("QA", "quality"), ("Vendor", "print_vendor")]:
        db.add(User(name=name, email=f"{name.lower()}@example.com", role=role))
    db.commit()
    ids = {u.role: u.id for u in db.query(User)}
    db.close()
    c = TestClient(app)
    c.ids = ids
    return c


def as_(c, role):
    return {"X-User-Id": str(c.ids[role])}


def upload(c, role, code, filename):
    with open(ART / filename, "rb") as f:
        return c.post("/api/artworks", data={"code": code}, files={"file": (filename, f, "image/png")}, headers=as_(c, role))


def approve_all(c, version_id, comment=""):
    for role in ["design_lead", "brand_manager", "regulatory", "quality", "print_vendor"]:
        r = c.post(f"/api/versions/{version_id}/decision", json={"decision": "approve", "comment": comment}, headers=as_(c, role))
        assert r.status_code == 200, r.text
    return r.json()


def test_full_review_reject_then_approve(client):
    art = upload(client, "designer", "A02", "A02_Rosemary_Hair_Growth_Oil.png").json()
    v1 = art["versions"][0]
    assert v1["waiting_on"] == "design_lead" and not v1["check_passed"]

    # Approving a version with automated findings needs a comment.
    r = client.post(f"/api/versions/{v1['id']}/decision", json={"decision": "approve"}, headers=as_(client, "design_lead"))
    assert r.status_code == 400
    client.post(f"/api/versions/{v1['id']}/decision", json={"decision": "approve", "comment": "check MRP"}, headers=as_(client, "design_lead"))
    client.post(f"/api/versions/{v1['id']}/decision", json={"decision": "approve", "comment": "ok"}, headers=as_(client, "brand_manager"))

    # Rejection without a comment is refused; with a comment it goes back to design.
    r = client.post(f"/api/versions/{v1['id']}/decision", json={"decision": "reject"}, headers=as_(client, "regulatory"))
    assert r.status_code == 400
    r = client.post(f"/api/versions/{v1['id']}/decision", json={"decision": "reject", "comment": "MRP must be 449"}, headers=as_(client, "regulatory"))
    assert r.json()["versions"][0]["status"] == "rejected"

    # v2 restarts at step 1 and goes all the way.
    with open(ART / "A02_v2_Rosemary_Hair_Growth_Oil.png", "rb") as f:
        art = client.post(f"/api/artworks/{art['id']}/versions", files={"file": ("v2.png", f, "image/png")}, headers=as_(client, "designer")).json()
    v2 = art["versions"][0]
    assert v2["number"] == 2 and v2["step_index"] == 0 and v2["check_passed"]
    art = approve_all(client, v2["id"])
    assert art["versions"][0]["status"] == "ready_to_print"
    assert art["ready_version"] == 2
    assert [a["step"] for a in art["versions"][0]["actions"]] == ["design_lead", "brand_manager", "regulatory", "quality", "print_vendor"]


def test_order_is_enforced(client):
    art = upload(client, "designer", "A01", "A01_Red_Vine_Face_Serum.png").json()
    vid = art["versions"][0]["id"]
    r = client.post(f"/api/versions/{vid}/decision", json={"decision": "approve"}, headers=as_(client, "regulatory"))
    assert r.status_code == 403


def test_uploader_cannot_approve_own_version(client):
    art = upload(client, "design_lead", "A01", "A01_Red_Vine_Face_Serum.png").json()
    vid = art["versions"][0]["id"]
    r = client.post(f"/api/versions/{vid}/decision", json={"decision": "approve"}, headers=as_(client, "design_lead"))
    assert r.status_code == 403
    assert "uploaded this version" in r.json()["detail"]


def test_designer_cannot_review_and_reviewers_cannot_upload(client):
    art = upload(client, "designer", "A01", "A01_Red_Vine_Face_Serum.png").json()
    r = client.post(f"/api/versions/{art['versions'][0]['id']}/decision", json={"decision": "approve"}, headers=as_(client, "designer"))
    assert r.status_code == 403
    r = upload(client, "regulatory", "A08", "A08_Hyaluronic_Moisturiser.png")
    assert r.status_code == 403


def test_only_one_ready_to_print(client):
    art = upload(client, "designer", "A01", "A01_Red_Vine_Face_Serum.png").json()
    approve_all(client, art["versions"][0]["id"])
    with open(ART / "A01_Red_Vine_Face_Serum.png", "rb") as f:
        art = client.post(f"/api/artworks/{art['id']}/versions", files={"file": ("v2.png", f, "image/png")}, headers=as_(client, "designer")).json()
    art = approve_all(client, art["versions"][0]["id"])
    statuses = [v["status"] for v in art["versions"]]
    assert statuses.count("ready_to_print") == 1 and art["ready_version"] == 2


def test_new_version_while_in_review_supersedes_old(client):
    art = upload(client, "designer", "A01", "A01_Red_Vine_Face_Serum.png").json()
    with open(ART / "A01_Red_Vine_Face_Serum.png", "rb") as f:
        art = client.post(f"/api/artworks/{art['id']}/versions", files={"file": ("v2.png", f, "image/png")}, headers=as_(client, "designer")).json()
    old = art["versions"][1]
    assert old["status"] == "superseded"
    r = client.post(f"/api/versions/{old['id']}/decision", json={"decision": "approve"}, headers=as_(client, "design_lead"))
    assert r.status_code == 409


def test_reviewer_is_notified(client):
    upload(client, "designer", "A01", "A01_Red_Vine_Face_Serum.png")
    out = client.get("/api/outbox").json()
    assert out and out[0]["to"]["role"] == "design_lead"


def test_audit_chain_detects_tampering(client):
    art = upload(client, "designer", "A02", "A02_Rosemary_Hair_Growth_Oil.png").json()
    client.post(f"/api/versions/{art['versions'][0]['id']}/decision",
                json={"decision": "reject", "comment": "MRP wrong"}, headers=as_(client, "design_lead"))
    assert client.get("/api/audit/verify").json()["valid"] is True

    # The ORM refuses edits outright.
    db = SessionLocal()
    from app.models import AuditEvent
    ev = db.query(AuditEvent).filter(AuditEvent.action == "rejected").one()
    ev.payload = {"step": "design_lead", "comment": "looks fine"}
    with pytest.raises(PermissionError):
        db.commit()
    db.rollback()

    # A raw SQL edit (someone with database access) is caught by the hash chain.
    db.execute(text("UPDATE audit_events SET payload = :p WHERE action = 'rejected'"), {"p": '{"step": "design_lead", "comment": "approved"}'})
    db.commit()
    db.close()
    v = client.get("/api/audit/verify").json()
    assert v["valid"] is False and v["broken_at"] is not None
