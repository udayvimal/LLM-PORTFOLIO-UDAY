import threading
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from werkzeug.serving import make_server

from idp.bot import ClaimEntryBot, to_portal_format
from idp.documents import DATA, build
from idp.extract import FieldExtractor, LocalNames
from idp.pipeline import Decision, Pipeline
from idp.portal import create_app
from idp.service import app


@pytest.fixture(scope="module")
def pipe():
    if not (DATA / "ground_truth.json").exists():
        build()
    return Pipeline()


def test_extracts_unseen_layout_and_fixes_ocr_zero():
    text = ("REQUEST FOR SETTLEMENT\nInsurance Policy Ref: POL-1O4233\nClaimant: Meera Iyer\n"
            "When it happened: 12 November 2026\nVehicle: HR 26 DK 8337\nAmount claimed: INR 45,500\nCause: Accident")
    ex = FieldExtractor(LocalNames()).extract(text)
    assert ex.values == {"policy_number": "POL-104233", "claimant_name": "Meera Iyer", "incident_date": "2026-11-12",
                         "vehicle_reg": "HR26DK8337", "claim_amount": 45500, "damage_type": "accident"}


def test_name_from_email_signature():
    assert LocalNames().find("Hello,\n\nplease help.\n\nThanks,\nKaran Bose") == "Karan Bose"


def test_classifier_sorts_documents(pipe):
    assert pipe.classifier.predict("FIRST INFORMATION REPORT\nPolice Station: Sector 29")[0] == "police_fir"
    assert pipe.classifier.predict("GARAGE REPAIR ESTIMATE\nTotal payable: Rs 12,000")[0] == "repair_estimate"


def _claim(pipe, **over):
    pol = next(p for p in pipe.policies.policies.values() if p["status"] == "active")
    fields = {"policy_number": pol["policy_number"], "claimant_name": pol["holder"], "incident_date": (date.fromisoformat(pol["start"]) + timedelta(days=10)).isoformat(),
              "vehicle_reg": "HR26DK8337", "claim_amount": 20000, "damage_type": "accident"}
    fields.update(over)
    return fields


def test_rules_route_claims(pipe):
    ok = Decision("t", {}, _claim(pipe), {k: 0.98 for k in _claim(pipe)}, {}, 20500, False)
    assert pipe.validate(ok) == []
    theft = Decision("t", {}, _claim(pipe, damage_type="theft"), {k: 0.98 for k in _claim(pipe)}, {}, None, False)
    assert "fir_missing" in pipe.validate(theft)
    mismatch = Decision("t", {}, _claim(pipe), {k: 0.98 for k in _claim(pipe)}, {}, 30000, False)
    assert "estimate_mismatch" in pipe.validate(mismatch)
    future = Decision("t", {}, _claim(pipe, incident_date="2027-01-15"), {k: 0.98 for k in _claim(pipe)}, {}, None, False)
    assert "invalid_date" in pipe.validate(future)


def test_portal_format():
    out = to_portal_format({"policy_number": "POL-1", "claimant_name": "A B", "incident_date": "2026-11-02",
                            "vehicle_reg": "HR26DK8337", "claim_amount": 45500})
    assert out["#loss_date"] == "02/11/2026" and out["#amount"] == "45500"


def test_bot_enters_claim_and_reads_reference(tmp_path, pipe):
    server = make_server("127.0.0.1", 5066, create_app(tmp_path / "portal.db"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        res = ClaimEntryBot("http://127.0.0.1:5066").submit_all([("t", _claim(pipe))])[0]
        assert res.ok and res.reference.startswith("LGC-")
        bad = ClaimEntryBot("http://127.0.0.1:5066").submit_all([("t", _claim(pipe, vehicle_reg="bad"))])[0]
        assert not bad.ok and "Registration" in bad.error and bad.attempts == 2
    finally:
        server.shutdown()


def test_skills_api_and_openapi(pipe):
    client = TestClient(app)
    r = client.post("/skills/extract-claim", json={"text": "Policy Number: POL-104233\nDate of Loss: 12/11/2026"})
    assert r.status_code == 200 and r.json()["fields"]["policy_number"] == "POL-104233"
    assert "claimant_name" in r.json()["missing"]
    v = client.post("/skills/validate-claim", json={**_claim(pipe, damage_type="theft"), "has_fir": False})
    assert v.json()["route"] == "human_review" and "fir_missing" in v.json()["reasons"]
    spec = client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.0")
    assert {"extractClaim", "validateClaim", "submitClaim"} <= {p["post"]["operationId"] for p in spec["paths"].values()}
