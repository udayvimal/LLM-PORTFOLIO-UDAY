"""The rule engine against the 12 numbered artworks and the revised A02.

Expected problems were confirmed by looking at each artwork by eye.
"""
from pathlib import Path

import pytest

from app.checker.engine import Checker

ART = Path(__file__).resolve().parents[1] / "data" / "artworks"

EXPECTED = {
    "A01": set(),
    "A02": {"MRP_MISMATCH"},
    "A02_v2": set(),
    "A03": {"NET_QUANTITY_MISSING"},
    "A04": {"MEDICAL_CLAIM", "ABSOLUTE_CLAIM"},
    "A05": {"INGREDIENT_MISSING"},
    "A06": {"BATCH_NUMBER_MISSING", "EXPIRY_DATE_MISSING"},
    "A07": {"SPELLING_ERROR"},
    "A08": set(),
    "A09": {"NET_QUANTITY_WRONG_UNIT"},
    "A10": {"MANUFACTURER_DETAILS_MISSING", "LICENCE_NUMBER_MISSING", "CUSTOMER_CARE_MISSING"},
    "A11": {"MRP_TEXT_TOO_SMALL", "TAX_INCLUSIVE_NOTE_MISSING"},
    "A12": set(),
}


@pytest.fixture(scope="module")
def results():
    checker = Checker()
    out = {}
    for code in EXPECTED:
        path = next(ART.glob(f"{code}_*.png")) if code != "A02" else ART / "A02_Rosemary_Hair_Growth_Oil.png"
        out[code] = checker.check_bytes(path.read_bytes())
    return out


@pytest.mark.parametrize("code", list(EXPECTED))
def test_expected_problems(results, code):
    got = {f.error_type for f in results[code].errors}
    assert got == EXPECTED[code]


def test_every_finding_cites_a_rule(results):
    for r in results.values():
        for f in r.findings:
            assert f.rule_id and f.detail


def test_spelling_details(results):
    details = " ".join(f.detail for f in results["A07"].errors)
    assert "Niacinamde" in details and "DIRECTONS" in details


def test_banned_words_named(results):
    details = " ".join(f.detail for f in results["A04"].errors)
    for word in ("cures", "100%", "guaranteed"):
        assert word in details


def test_products_identified(results):
    assert results["A01"].product_code == "P1"
    assert results["A09"].product_code == "P2"
    assert results["A10"].product_code == "P5"
