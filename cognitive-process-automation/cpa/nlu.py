"""Natural language understanding: intents, entities and claim severity.

The classifiers are small scikit learn pipelines trained on synthetic
utterances in ``data/``. Train and test sets are split by template, so the
reported accuracy reflects new phrasings rather than memorised sentences.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline, make_union

DATA = Path(__file__).resolve().parent.parent / "data"
UNKNOWN = "unknown"

_POLICY = re.compile(r"\bpol[\s\-]?(\d{6})\b", re.I)
_DATE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr)\s?(\d[\d,]*)", re.I)
_PINCODE = re.compile(r"\b([1-8]\d{5})\b")
_PHONE = re.compile(r"\b([6-9]\d{9})\b")
QUESTION = re.compile(r"^\s*(what|which|when|how long|how much|is|does|do i need|are)\b", re.I)


def extract_entities(text: str, today: date | None = None) -> dict[str, Any]:
    """Pull structured values out of free text."""
    today = today or date.today()
    found: dict[str, Any] = {}
    remaining = text

    m = _POLICY.search(remaining)
    if m:
        found["policy_number"] = f"POL-{m.group(1)}"
        remaining = remaining.replace(m.group(0), " ")

    m = _DATE.search(remaining)
    if m:
        d, mth, y = map(int, m.groups())
        try:
            found["incident_date"] = date(y, mth, d).isoformat()
        except ValueError:
            pass
        remaining = remaining.replace(m.group(0), " ")
    elif re.search(r"\byesterday\b", text, re.I):
        found["incident_date"] = (today - timedelta(days=1)).isoformat()
    elif re.search(r"\btoday\b", text, re.I):
        found["incident_date"] = today.isoformat()

    m = _AMOUNT.search(remaining)
    if m:
        found["amount"] = int(m.group(1).replace(",", ""))
        remaining = remaining.replace(m.group(0), " ")

    m = _PHONE.search(remaining)
    if m:
        found["phone"] = m.group(1)
        remaining = remaining.replace(m.group(0), " ")

    m = _PINCODE.search(remaining)
    if m:
        found["pincode"] = m.group(1)
    return found


def _expand(template: str, fills: dict[str, list[str]], limit: int = 5) -> list[str]:
    keys = [k for k in fills if "{" + k + "}" in template]
    if not keys:
        return [template]
    combos = itertools.islice(itertools.product(*(fills[k] for k in keys)), limit)
    return [template.format(**dict(zip(keys, combo))) for combo in combos]


def _split(items: list[str]) -> tuple[list[str], list[str]]:
    train = [t for i, t in enumerate(items) if i % 4 != 3]
    test = [t for i, t in enumerate(items) if i % 4 == 3]
    return train, test


def intent_dataset() -> tuple[list[str], list[str], list[str], list[str]]:
    spec = yaml.safe_load((DATA / "training_templates.yaml").read_text(encoding="utf-8"))
    xtr, ytr, xte, yte = [], [], [], []
    for intent, templates in spec["intents"].items():
        train_t, test_t = _split(templates)
        for t in train_t:
            for s in _expand(t, spec["fills"]):
                xtr.append(s)
                ytr.append(intent)
        for t in test_t:
            for s in _expand(t, spec["fills"]):
                xte.append(s)
                yte.append(intent)
    return xtr, ytr, xte, yte


def severity_dataset() -> tuple[list[str], list[str], list[str], list[str]]:
    spec = yaml.safe_load((DATA / "severity_templates.yaml").read_text(encoding="utf-8"))
    xtr, ytr, xte, yte = [], [], [], []
    for label, texts in spec.items():
        train_t, test_t = _split(texts)
        xtr += train_t
        ytr += [label] * len(train_t)
        xte += test_t
        yte += [label] * len(test_t)
    return xtr, ytr, xte, yte


def _pipeline() -> Pipeline:
    # Word n grams catch phrases ("free look"), character n grams catch spelling
    # variants and word forms ("refunded", "claming") the templates never show.
    features = make_union(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True),
    )
    return make_pipeline(features, LogisticRegression(max_iter=3000, C=8.0, class_weight="balanced"))


@dataclass
class Prediction:
    label: str
    confidence: float


class NLU:
    """Intent and severity models plus entity extraction."""

    def __init__(self, threshold: float = 0.40):
        self.threshold = threshold
        xtr, ytr, _, _ = intent_dataset()
        self.intent_model = _pipeline().fit(xtr, ytr)
        sxtr, sytr, _, _ = severity_dataset()
        self.severity_model = _pipeline().fit(sxtr, sytr)

    def intent(self, text: str) -> Prediction:
        probs = self.intent_model.predict_proba([text])[0]
        best = probs.argmax()
        label = self.intent_model.classes_[best]
        conf = float(probs[best])
        return Prediction(str(label) if conf >= self.threshold else UNKNOWN, round(conf, 3))

    def severity(self, text: str) -> Prediction:
        probs = self.severity_model.predict_proba([text])[0]
        best = probs.argmax()
        return Prediction(str(self.severity_model.classes_[best]), round(float(probs[best]), 3))

    def classify(self, model: str, text: str) -> Prediction:
        if model == "severity":
            return self.severity(text)
        raise KeyError(model)

    @staticmethod
    def models() -> set[str]:
        return {"severity"}
