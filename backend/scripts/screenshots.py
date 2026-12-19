"""Captures README screenshots from the running app (python scripts/screenshots.py)."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
OUT = Path(__file__).resolve().parents[2] / "docs" / "screenshots"


def get(path: str):
    with urllib.request.urlopen(BASE + path) as r:
        return json.load(r)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    users = {u["role"]: u for u in get("/api/users")}
    arts = {a["code"]: a["id"] for a in get("/api/artworks")}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)

        page.goto(BASE + "/")
        page.wait_for_selector("text=Choose a demo user")
        page.screenshot(path=OUT / "login.png")

        def as_role(role: str):
            page.evaluate("u => localStorage.setItem('artwork-checker-user', JSON.stringify(u))", users[role])

        as_role("regulatory")
        page.goto(BASE + "/")
        page.wait_for_selector("text=A12")
        page.screenshot(path=OUT / "dashboard.png")

        page.goto(f"{BASE}/artworks/{arts['A07']}")
        page.wait_for_selector("text=SPELLING_ERROR")
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / "artwork_findings.png", full_page=True)

        page.goto(f"{BASE}/artworks/{arts['A11']}")
        page.wait_for_selector("text=MRP_TEXT_TOO_SMALL")
        page.wait_for_timeout(300)
        page.get_by_text("MRP_TEXT_TOO_SMALL").click()
        page.wait_for_timeout(300)
        page.screenshot(path=OUT / "artwork_small_mrp.png", full_page=True)

        page.goto(f"{BASE}/artworks/{arts['A02']}")
        page.wait_for_selector("text=Version history")
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / "version_history.png", full_page=True)

        as_role("design_lead")
        page.goto(f"{BASE}/artworks/{arts['A03']}")
        page.wait_for_selector("text=Approve as")
        page.wait_for_timeout(400)
        page.screenshot(path=OUT / "review_panel.png")

        page.goto(BASE + "/audit")
        page.wait_for_selector("text=Chain verified")
        page.screenshot(path=OUT / "audit_log.png")

        page.goto(BASE + "/notifications")
        page.wait_for_selector("text=Your turn")
        page.screenshot(path=OUT / "notifications.png")

        as_role("designer")
        page.goto(BASE + "/upload")
        page.wait_for_selector("text=Upload a new artwork")
        page.screenshot(path=OUT / "upload.png")
        browser.close()
    print("saved to", OUT)


if __name__ == "__main__":
    main()
