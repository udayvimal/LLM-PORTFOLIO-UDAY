"""RPA bot that keys straight through claims into the legacy portal.

Uses Playwright to drive a real browser the way a person would: open the form,
type each field in the format the screen expects, pick the loss type, save, and
read back the reference number. Each claim is retried once on failure, and the
first confirmation screen is saved as audit evidence.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from playwright.sync_api import Browser, sync_playwright


@dataclass
class BotResult:
    packet: str
    ok: bool
    reference: str | None
    seconds: float
    attempts: int
    error: str | None = None


def to_portal_format(fields: dict) -> dict:
    """Translate clean extracted values into what the legacy screen accepts."""
    return {
        "#policy_no": fields["policy_number"],
        "#insured_name": fields["claimant_name"],
        "#loss_date": date.fromisoformat(fields["incident_date"]).strftime("%d/%m/%Y"),
        "#reg_no": fields["vehicle_reg"],
        "#amount": str(int(fields["claim_amount"])),
    }


class ClaimEntryBot:
    def __init__(self, base_url: str = "http://127.0.0.1:5055", evidence_dir: Path | None = None, headless: bool = True):
        self.base_url = base_url.rstrip("/")
        self.evidence_dir = evidence_dir
        self.headless = headless

    def _launch(self, p) -> Browser:
        try:  # use the installed Chrome when present, else Playwright's own Chromium
            return p.chromium.launch(channel="chrome", headless=self.headless, args=["--no-sandbox"])
        except Exception:
            return p.chromium.launch(headless=self.headless)

    def submit_all(self, claims: list[tuple[str, dict]]) -> list[BotResult]:
        results = []
        with sync_playwright() as p:
            browser = self._launch(p)
            page = browser.new_page(viewport={"width": 900, "height": 560})
            for i, (packet, fields) in enumerate(claims):
                results.append(self._submit_one(page, packet, fields, screenshot=(i == 0)))
            browser.close()
        return results

    def _submit_one(self, page, packet: str, fields: dict, screenshot: bool) -> BotResult:
        start, error = time.perf_counter(), None
        for attempt in (1, 2):
            try:
                page.goto(f"{self.base_url}/claims/new")
                for selector, value in to_portal_format(fields).items():
                    page.fill(selector, value)
                page.select_option("#loss_type", fields["damage_type"].upper())
                page.fill("#remarks", f"Auto entered by bot from {packet}")
                if screenshot and self.evidence_dir and attempt == 1:
                    page.screenshot(path=str(self.evidence_dir / "bot_filled_form.png"))
                page.click("#save")
                page.wait_for_selector("#reference, #error", timeout=5000)
                if page.locator("#error").count():
                    raise RuntimeError(page.inner_text("#error"))
                ref = page.inner_text("#reference")
                if screenshot and self.evidence_dir:
                    page.screenshot(path=str(self.evidence_dir / "bot_confirmation.png"))
                return BotResult(packet, True, ref, round(time.perf_counter() - start, 2), attempt)
            except Exception as exc:
                error = str(exc).splitlines()[0]
        return BotResult(packet, False, None, round(time.perf_counter() - start, 2), 2, error)
