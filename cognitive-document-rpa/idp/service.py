"""Skills as a REST API, described in OpenAPI so an orchestrator can import them.

Three skills: extract a claim from document text, validate a claim against the
business rules, and submit a validated claim through the RPA bot.

Run:  uvicorn idp.service:app --port 8000
Export the spec:  python -m idp.service  (writes orchestrate/openapi.json)
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .bot import ClaimEntryBot
from .extract import FieldExtractor
from .pipeline import Decision, Pipeline

app = FastAPI(
    title="Claims Cognitive Automation Skills",
    version="1.0.0",
    description="Skills that read motor claim documents, check them against business rules and key them into the claims portal.",
)
app.openapi_version = "3.0.3"
_pipeline: Pipeline | None = None


def pipeline() -> Pipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = Pipeline()
    return _pipeline


class DocumentIn(BaseModel):
    text: str = Field(..., description="Plain text of a claim form or claim email")


class Claim(BaseModel):
    policy_number: str = Field(..., examples=["POL-104233"])
    claimant_name: str
    incident_date: str = Field(..., description="ISO date, YYYY-MM-DD")
    vehicle_reg: str = Field(..., examples=["HR26DK8337"])
    claim_amount: int
    damage_type: str = Field(..., description="accident, theft, flood or fire")


class ExtractOut(BaseModel):
    fields: dict
    confidence: dict
    missing: list[str]


class ValidateIn(Claim):
    estimate_amount: int = Field(0, description="Total from the garage estimate, 0 if there is none")
    has_fir: bool = Field(False, description="True if a police FIR is attached")


class ValidateOut(BaseModel):
    route: str = Field(..., description="straight_through or human_review")
    reasons: list[str]


class SubmitOut(BaseModel):
    reference: str
    attempts: int
    seconds: float


@app.post("/skills/extract-claim", response_model=ExtractOut, operation_id="extractClaim",
          summary="Extract claim fields from a document")
def extract_claim(doc: DocumentIn) -> ExtractOut:
    ex = FieldExtractor().extract(doc.text)
    missing = [k for k in Claim.model_fields if k not in ex.values]
    return ExtractOut(fields=ex.values, confidence=ex.confidence, missing=missing)


@app.post("/skills/validate-claim", response_model=ValidateOut, operation_id="validateClaim",
          summary="Check a claim against the business rules")
def validate_claim(claim: ValidateIn) -> ValidateOut:
    fields = claim.model_dump(exclude={"estimate_amount", "has_fir"})
    d = Decision("api", {}, fields, {k: 1.0 for k in fields}, {}, claim.estimate_amount or None, claim.has_fir)
    d.reasons = pipeline().validate(d)
    return ValidateOut(route=d.route, reasons=d.reasons)


@app.post("/skills/submit-claim", response_model=SubmitOut, operation_id="submitClaim",
          summary="Key a validated claim into the claims portal with the RPA bot")
def submit_claim(claim: Claim) -> SubmitOut:
    result = ClaimEntryBot().submit_all([("api", claim.model_dump())])[0]
    if not result.ok:
        raise HTTPException(status_code=502, detail=result.error)
    return SubmitOut(reference=result.reference, attempts=result.attempts, seconds=result.seconds)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "orchestrate" / "openapi.json"
    out.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
    print(f"wrote {out}")
