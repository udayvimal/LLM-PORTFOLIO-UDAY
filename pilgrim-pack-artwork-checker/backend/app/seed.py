"""Loads demo users, the 8 products and the 13 given artworks.

A02 also gets a realistic review history: version 1 rejected by Regulatory for the
wrong MRP, version 2 approved through every step to ready to print. A few other
artworks are part way through review so the dashboard shows real states.

Run: python -m app.seed  (add --reset to start from an empty database)
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from .checker.config import load_products
from .db import Base, SessionLocal, engine
from .models import Artwork, Product, User, now
from .workflow import decide, upload_version

DATA = Path(__file__).resolve().parents[1] / "data" / "artworks"

USERS = [
    ("Ananya Rao", "designer"),
    ("Kabir Mehta", "designer"),
    ("Riya Sharma", "design_lead"),
    ("Arjun Nair", "brand_manager"),
    ("Neha Iyer", "regulatory"),
    ("Vikram Singh", "quality"),
    ("PrintWorks Ltd", "print_vendor"),
]


def seed(reset: bool = False) -> None:
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.scalars(select(User)).first():
        print("Database already seeded")
        return

    users = {}
    for name, role in USERS:
        email = name.split()[0].lower() + "@example.com"
        u = User(name=name, email=email, role=role)
        db.add(u)
        users.setdefault(role, u)
    for p in load_products():
        db.add(Product(code=p.code, name=p.name, variant=p.variant, net_quantity=p.net_quantity, mrp=p.mrp))
    db.flush()

    designer = users["designer"]
    start = now() - timedelta(days=3)
    files = {p.name.split("_")[0]: p for p in sorted(DATA.glob("A*.png")) if "_v2" not in p.name}
    v2_file = next(DATA.glob("A02_v2*.png"))

    # Review plan: (artwork, [(role, decision, comment, hours after the previous step)]).
    plans = {
        "A02": [("design_lead", "approve", "Layout fine. Automated check flags MRP, over to brand.", 2),
                ("brand_manager", "approve", "Claims match the approved list.", 5),
                ("regulatory", "reject", "MRP printed as Rs 499. Product master says Rs 449. Fix and resubmit.", 3),
                ("upload_v2", "", "", 4),
                ("design_lead", "approve", "", 1), ("brand_manager", "approve", "", 2), ("regulatory", "approve", "", 6),
                ("quality", "approve", "", 3), ("print_vendor", "approve", "Printable. Colours within tolerance.", 8)],
        "A01": [("design_lead", "approve", "", 3), ("brand_manager", "approve", "", 9), ("regulatory", "approve", "", 20)],
        "A08": [("design_lead", "approve", "", 5)],
        "A12": [("design_lead", "approve", "", 2), ("brand_manager", "approve", "", 4)],
        "A04": [("design_lead", "reject", "Remove 'Cures hair fall' and '100% guaranteed'. Not allowed claims.", 1)],
    }

    # Build one timeline and replay it in time order, so the audit log reads chronologically.
    timeline = []
    for i, code in enumerate(files):
        t = start + timedelta(minutes=10 * i)
        timeline.append((t, code, "upload", "", ""))
        for role, decision, comment, hours in plans.get(code, []):
            t = t + timedelta(hours=hours)
            timeline.append((t, code, role, decision, comment))
    timeline.sort(key=lambda e: e[0])

    artworks: dict[str, Artwork] = {}
    for t, code, role, decision, comment in timeline:
        if role == "upload":
            art = Artwork(code=code)
            db.add(art)
            db.flush()
            artworks[code] = art
            upload_version(db, art, designer, files[code].read_bytes(), files[code].name, at=t)
        elif role == "upload_v2":
            upload_version(db, artworks[code], designer, v2_file.read_bytes(), v2_file.name, at=t)
        else:
            decide(db, artworks[code].versions[-1], users[role], decision, comment, at=t)
    db.commit()
    print(f"Seeded {len(USERS)} users, {len(artworks)} artworks")


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
