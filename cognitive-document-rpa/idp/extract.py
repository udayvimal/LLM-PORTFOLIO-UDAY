"""Read documents, classify them and extract claim fields.

Extraction runs in three layers, from most to least certain:
1. known form labels learned from layouts A and B ("Policy Number: ...")
2. format patterns that work on any layout (policy numbers, dates, amounts, registrations)
3. language understanding for names: the Watson Natural Language Understanding
   API when credentials are set, otherwise local heuristics (signatures,
   "my name is", unlabelled "Label: Firstname Lastname" lines)
Each field carries a confidence so the pipeline can send weak reads to a human.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union

from .documents import training_texts

log = logging.getLogger(__name__)

FIELDS = ["policy_number", "claimant_name", "incident_date", "vehicle_reg", "claim_amount", "damage_type"]
LABELS = {  # learned from layouts A and B only
    "policy_number": ["Policy Number", "Policy #"],
    "claimant_name": ["Name of Insured", "Policyholder"],
    "incident_date": ["Date of Loss", "Incident Date"],
    "vehicle_reg": ["Vehicle Registration No.", "Reg. Number"],
    "claim_amount": ["Claim Amount (INR)", "Estimated Loss"],
    "damage_type": ["Nature of Loss", "Type of Claim"],
}
CONF_LABEL, CONF_PATTERN, CONF_NLU = 0.98, 0.85, 0.75

_POLICY = re.compile(r"\bPOL[- ]?([\dO]{6})\b", re.I)  # O allowed: scans often read 0 as O
_REG = re.compile(r"\b([A-Z]{2})\s?(\d{2})\s?([A-Z]{1,2})\s?(\d{4})\b")
_AMOUNT = re.compile(r"(?:₹|\bRs\.?|\bINR)\s?(\d[\d,]*)", re.I)
_DATES = [
    (re.compile(r"\b(\d{1,2}/\d{1,2}/\d{4})\b"), "%d/%m/%Y"),
    (re.compile(r"\b(\d{1,2}\.\d{1,2}\.\d{4})\b"), "%d.%m.%Y"),
    (re.compile(r"\b(\d{1,2}-[A-Za-z]{3}-\d{4})\b"), "%d-%b-%Y"),
    (re.compile(r"\b(\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4})\b"), "%d %B %Y"),
]
_DAMAGE = re.compile(r"\b(accident|theft|flood|fire)\b", re.I)
_SIGNOFF = re.compile(r"(?:Regards|Thanks|Best wishes|Sincerely),?\s*\n\s*([A-Z][a-z]+ [A-Z][a-z]+)")
_MY_NAME = re.compile(r"[Mm]y name is ([A-Z][a-z]+ [A-Z][a-z]+)")
_LABELLED_NAME = re.compile(r"^([A-Za-z][A-Za-z .#()]{2,30}):\s*([A-Z][a-z]+ [A-Z][a-z]+)\s*$", re.M)


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8", errors="ignore")


# ------------------------------------------------------------------ classifier
class DocumentClassifier:
    """Sorts each document into claim_form, repair_estimate, police_fir or other."""

    def __init__(self, train_layouts: str = "AB"):
        samples = training_texts()
        train = [(t, y) for t, y, lay in samples if lay in train_layouts]
        self.test = [(t, y) for t, y, lay in samples if lay not in train_layouts]
        feats = make_union(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                           TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True))
        self.model = make_pipeline(feats, LogisticRegression(max_iter=3000, C=8.0))
        self.model.fit([t for t, _ in train], [y for _, y in train])

    def predict(self, text: str) -> tuple[str, float]:
        probs = self.model.predict_proba([text])[0]
        i = probs.argmax()
        return str(self.model.classes_[i]), round(float(probs[i]), 3)


# ------------------------------------------------------------------ name finding
class WatsonNLUNames:
    """Person names from the Watson Natural Language Understanding API."""

    name = "Watson NLU"

    def __init__(self):
        from ibm_cloud_sdk_core.authenticators import IAMAuthenticator
        from ibm_watson import NaturalLanguageUnderstandingV1

        self.client = NaturalLanguageUnderstandingV1(version="2022-04-07",
                                                     authenticator=IAMAuthenticator(os.environ["WATSON_NLU_APIKEY"]))
        self.client.set_service_url(os.environ["WATSON_NLU_URL"])

    def find(self, text: str) -> str | None:
        from ibm_watson.natural_language_understanding_v1 import EntitiesOptions, Features

        result = self.client.analyze(text=text, features=Features(entities=EntitiesOptions(limit=10))).get_result()
        people = [e["text"] for e in result.get("entities", []) if e.get("type") == "Person"]
        return people[0] if people else None


class LocalNames:
    """Rule based fallback that needs no service."""

    name = "local rules"

    def find(self, text: str) -> str | None:
        for pattern in (_MY_NAME, _SIGNOFF):
            m = pattern.search(text)
            if m:
                return m.group(1)
        for label, value in _LABELLED_NAME.findall(text):
            if not any(w in label.lower() for w in ("vehicle", "station", "officer", "signatory")):
                return value
        return None


def name_finder():
    if os.getenv("WATSON_NLU_APIKEY") and os.getenv("WATSON_NLU_URL"):
        try:
            return WatsonNLUNames()
        except Exception as exc:
            log.warning("Watson NLU unavailable, using local rules: %s", exc)
    return LocalNames()


# ------------------------------------------------------------------ extraction
@dataclass
class Extraction:
    values: dict = field(default_factory=dict)
    confidence: dict = field(default_factory=dict)
    source: dict = field(default_factory=dict)

    def set(self, key, value, conf, source):
        if value is not None and key not in self.values:
            self.values[key] = value
            self.confidence[key] = conf
            self.source[key] = source


def _norm(key: str, raw: str):
    raw = raw.strip()
    if key == "policy_number":
        m = _POLICY.search(raw)
        return f"POL-{m.group(1).upper().replace('O', '0')}" if m else None
    if key == "incident_date":
        return _parse_date(raw)
    if key == "vehicle_reg":
        m = _REG.search(raw.upper())
        return "".join(m.groups()) if m else None
    if key == "claim_amount":
        digits = re.sub(r"[^\d]", "", raw)
        return int(digits) if digits else None
    if key == "damage_type":
        m = _DAMAGE.search(raw)
        return m.group(1).lower() if m else None
    return raw or None


def _parse_date(text: str) -> str | None:
    for pattern, fmt in _DATES:
        m = pattern.search(text)
        if m:
            try:
                return datetime.strptime(m.group(1), fmt).date().isoformat()
            except ValueError:
                continue
    return None


class FieldExtractor:
    def __init__(self, names=None):
        self.names = names or name_finder()

    def extract(self, text: str) -> Extraction:
        ex = Extraction()
        for key, labels in LABELS.items():  # layer 1: known labels
            for label in labels:
                m = re.search(rf"^{re.escape(label)}\s*:\s*(.+)$", text, re.M)
                if m:
                    ex.set(key, _norm(key, m.group(1)), CONF_LABEL, f"label '{label}'")
                    break
        m = _POLICY.search(text)  # layer 2: patterns on any layout
        ex.set("policy_number", f"POL-{m.group(1).upper().replace('O', '0')}" if m else None, CONF_PATTERN, "pattern")
        ex.set("incident_date", _parse_date(text), CONF_PATTERN, "pattern")
        m = _REG.search(text)
        ex.set("vehicle_reg", "".join(m.groups()) if m else None, CONF_PATTERN, "pattern")
        m = _AMOUNT.search(text)
        ex.set("claim_amount", int(m.group(1).replace(",", "")) if m else None, CONF_PATTERN, "pattern")
        m = _DAMAGE.search(text)
        ex.set("damage_type", m.group(1).lower() if m else None, CONF_PATTERN, "keyword")
        try:  # layer 3: language understanding for names
            ex.set("claimant_name", self.names.find(text), CONF_NLU, self.names.name)
        except Exception as exc:
            log.warning("name service failed, falling back to local rules: %s", exc)
            ex.set("claimant_name", LocalNames().find(text), CONF_NLU, "local rules")
        return ex


def estimate_total(text: str) -> int | None:
    m = re.search(r"Total payable:\s*Rs\s*([\d,]+)", text)
    if m:
        return int(m.group(1).replace(",", ""))
    amounts = [int(a.replace(",", "")) for a in _AMOUNT.findall(text)]
    return max(amounts) if amounts else None
