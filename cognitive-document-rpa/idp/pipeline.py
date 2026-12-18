"""The cognitive pipeline: classify, extract, validate, decide.

Every claim packet ends in one of two places: the straight through queue that
the RPA bot keys into the claims portal, or the human review queue with the
reasons and the fields already filled in.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import yaml

from .documents import DATA, ROOT, TODAY
from .extract import DocumentClassifier, FieldExtractor, estimate_total, read_text

RULES = yaml.safe_load((ROOT / "rules" / "claim_rules.yaml").read_text(encoding="utf-8"))


@dataclass
class Decision:
    packet: str
    documents: dict
    fields: dict
    confidence: dict
    sources: dict
    estimate: int | None
    has_fir: bool
    reasons: list = field(default_factory=list)

    @property
    def route(self) -> str:
        return "straight_through" if not self.reasons else "human_review"

    @property
    def primary_reason(self) -> str:
        return self.reasons[0] if self.reasons else "straight_through"


class PolicyAPI:
    """Read only lookup against the policy administration system."""

    def __init__(self, path: Path = DATA / "policies.json"):
        self.policies = {p["policy_number"]: p for p in json.loads(path.read_text(encoding="utf-8"))}

    def get(self, number: str | None) -> dict | None:
        return self.policies.get(number or "")


class Pipeline:
    def __init__(self, today: date = TODAY):
        self.today = today
        self.classifier = DocumentClassifier()
        self.extractor = FieldExtractor()
        self.policies = PolicyAPI()

    def process(self, folder: Path) -> Decision:
        docs, texts = {}, {}
        for path in sorted(folder.iterdir()):
            text = read_text(path)
            label, conf = self.classifier.predict(text)
            docs[path.name] = {"type": label, "confidence": conf}
            texts[path.name] = text
        claim_docs = [n for n, d in docs.items() if d["type"] == "claim_form"]
        claim_doc = max(claim_docs, key=lambda n: docs[n]["confidence"]) if claim_docs else None
        ex = self.extractor.extract(texts[claim_doc]) if claim_doc else None
        estimates = [estimate_total(texts[n]) for n, d in docs.items() if d["type"] == "repair_estimate"]
        dec = Decision(
            packet=folder.name, documents=docs,
            fields=ex.values if ex else {}, confidence=ex.confidence if ex else {}, sources=ex.source if ex else {},
            estimate=next((e for e in estimates if e), None),
            has_fir=any(d["type"] == "police_fir" for d in docs.values()),
        )
        dec.reasons = self.validate(dec) if claim_doc else ["no_claim_document"]
        return dec

    def validate(self, d: Decision) -> list[str]:
        f, reasons = d.fields, []
        missing = [k for k in RULES["required_fields"] if k not in f]
        if missing:
            return ["missing_field"]
        if any(c < RULES["min_field_confidence"] for c in d.confidence.values()):
            reasons.append("low_confidence")
        policy = self.policies.get(f["policy_number"])
        if not policy or policy["status"] != "active":
            reasons.append("policy_inactive")
        incident = date.fromisoformat(f["incident_date"])
        if incident > self.today or (policy and not policy["start"] <= f["incident_date"] <= policy["end"]):
            reasons.append("invalid_date")
        if policy and f["claim_amount"] > policy["sum_insured"]:
            reasons.append("amount_exceeds_cover")
        if f["damage_type"] in RULES["fir_required_for"] and not d.has_fir:
            reasons.append("fir_missing")
        if d.estimate and abs(f["claim_amount"] - d.estimate) / d.estimate * 100 > RULES["estimate_tolerance_pct"]:
            reasons.append("estimate_mismatch")
        return reasons

    def run(self, inbox: Path = DATA / "inbox") -> list[Decision]:
        return [self.process(folder) for folder in sorted(inbox.iterdir()) if folder.is_dir()]


def save(decisions: list[Decision], path: Path = DATA / "decisions.json") -> None:
    rows = [{**asdict(d), "route": d.route, "primary_reason": d.primary_reason} for d in decisions]
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
