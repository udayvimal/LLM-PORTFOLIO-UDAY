"""Writes output/check_results.csv for the 12 numbered artworks (A01 to A12).

One row per problem. An artwork with no problems gets one NONE row.
Warnings (NEEDS_MANUAL_CHECK) are not problems and are left out of this file;
they are shown in the app and in each artwork's own report.

Run from backend/: python scripts/generate_check_results.py
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.checker.engine import Checker  # noqa: E402

ARTWORKS = ROOT / "data" / "artworks"
OUT = ROOT.parent / "output" / "check_results.csv"


def main() -> None:
    checker = Checker()
    files = sorted(p for p in ARTWORKS.glob("A*.png") if re.match(r"A\d{2}_(?!v\d)", p.name))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["artwork", "error_type", "detail"])
        for path in files:
            code = path.name.split("_")[0]
            result = checker.check_bytes(path.read_bytes())
            if not result.errors:
                w.writerow([code, "NONE", f"All checks passed ({result.product_name})"])
            for finding in result.errors:
                w.writerow([code, finding.error_type, f"Rule {finding.rule_id}: {finding.detail}"])
            print(code, "NONE" if not result.errors else ", ".join(x.error_type for x in result.errors))
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
