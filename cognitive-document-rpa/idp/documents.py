"""Generate synthetic claim packets: PDFs and emails with known ground truth.

Each packet is one customer claim: a claim form (PDF) or a claim email, usually
a garage estimate, a police FIR for theft, and sometimes unrelated mail. Three
layouts exist per document type. Layouts A and B are used to build rules and
train models, layout C is held out, so results show how the bot copes with a
format it has never seen.

Run:  python -m idp.documents  (writes data/inbox and data/policies.json)
"""
from __future__ import annotations

import json
import random
import shutil
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TODAY = date(2026, 12, 18)

FIRST = ["Aarav", "Diya", "Kabir", "Ananya", "Vivaan", "Isha", "Arjun", "Meera", "Rohan", "Sara", "Neha", "Karan"]
LAST = ["Mehta", "Sharma", "Singh", "Rao", "Gupta", "Verma", "Nair", "Iyer", "Das", "Khan", "Joshi", "Bose"]
STATES = ["HR", "DL", "UP", "MH", "KA"]
DAMAGE = {
    "accident": ["Rear bumper and tail light damaged in a collision at a traffic signal.",
                 "Front grille and headlight broken after hitting a divider.",
                 "Side door dented by a reversing truck in the parking lot."],
    "flood": ["Engine stalled after the car was parked in flood water overnight.",
              "Water entered the cabin during heavy rain and damaged the seats and wiring."],
    "fire": ["Short circuit under the dashboard caused a fire in the front cabin."],
    "theft": ["Car was stolen from outside the house at night.",
              "Vehicle went missing from the office parking area."],
}
EXCEPTIONS = ["missing_field", "amount_exceeds_cover", "fir_missing", "invalid_date", "policy_inactive", "estimate_mismatch"]


@dataclass
class Policy:
    policy_number: str
    holder: str
    status: str
    sum_insured: int
    start: str
    end: str


@dataclass
class Truth:
    packet: str
    channel: str
    layout: str
    policy_number: str
    claimant_name: str
    incident_date: str
    vehicle_reg: str
    claim_amount: int
    damage_type: str
    expected: str  # "straight_through" or an exception reason
    documents: dict
    noise: str = "none"


def make_policies(rng: random.Random, n: int = 60) -> list[Policy]:
    out = []
    for i in range(n):
        start = TODAY - timedelta(days=rng.randint(20, 340))
        out.append(Policy(f"POL-{rng.randint(100000, 999999)}", f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                          "lapsed" if i % 12 == 11 else "active", rng.choice([300000, 450000, 600000, 900000]),
                          start.isoformat(), (start + timedelta(days=365)).isoformat()))
    return out


def fmt_date(d: date, layout: str) -> str:
    return {"A": d.strftime("%d/%m/%Y"), "B": d.strftime("%d-%b-%Y"), "C": d.strftime("%d %B %Y")}[layout]


def fmt_reg(reg: str, layout: str) -> str:
    return reg if layout == "A" else f"{reg[:2]} {reg[2:4]} {reg[4:6]} {reg[6:]}"


NOISE = ["ocr_o_for_zero", "upper_case_name", "dotted_date", "amount_suffix"]


def _noisy(values: dict, t: Truth, d: date) -> dict:
    """Real scans and emails are messy. Apply the packet's noise to the rendered values."""
    if t.noise == "ocr_o_for_zero":
        values["policy_number"] = values["policy_number"].replace("0", "O")
    elif t.noise == "upper_case_name":
        values["claimant_name"] = values["claimant_name"].upper()
    elif t.noise == "dotted_date":
        values["incident_date"] = d.strftime("%d.%m.%Y")
    elif t.noise == "amount_suffix":
        values["claim_amount"] = f"Rs {t.claim_amount:,}/-"
    return values


def claim_form_lines(t: Truth, layout: str, drop: str | None) -> list[str]:
    d = date.fromisoformat(t.incident_date)
    rows = {
        "A": [("MOTOR CLAIM FORM", None), ("Policy Number", "policy_number"), ("Name of Insured", "claimant_name"),
              ("Date of Loss", "incident_date"), ("Vehicle Registration No.", "vehicle_reg"),
              ("Claim Amount (INR)", "claim_amount"), ("Nature of Loss", "damage_type")],
        "B": [("CLAIM INTIMATION", None), ("Policy #", "policy_number"), ("Policyholder", "claimant_name"),
              ("Incident Date", "incident_date"), ("Reg. Number", "vehicle_reg"),
              ("Estimated Loss", "claim_amount"), ("Type of Claim", "damage_type")],
        "C": [("REQUEST FOR SETTLEMENT", None), ("Insurance Policy Ref", "policy_number"), ("Claimant", "claimant_name"),
              ("When it happened", "incident_date"), ("Vehicle", "vehicle_reg"),
              ("Amount claimed", "claim_amount"), ("Cause", "damage_type")],
    }[layout]
    values = {
        "policy_number": t.policy_number, "claimant_name": t.claimant_name, "incident_date": fmt_date(d, layout),
        "vehicle_reg": fmt_reg(t.vehicle_reg, layout),
        "claim_amount": {"A": f"{t.claim_amount:,}", "B": f"Rs. {t.claim_amount:,}", "C": f"INR {t.claim_amount:,}"}[layout],
        "damage_type": t.damage_type.title(),
    }
    values = _noisy(values, t, d)
    lines = []
    for label, key in rows:
        if key is None:
            lines += [label, ""]
        elif key != drop:
            lines.append(f"{label}: {values[key]}")
    lines += ["", "Description of loss:", t.documents.get("_description", ""), "", "I declare the above is true.", "Signature: ____________"]
    return lines


def claim_email(t: Truth, layout: str, drop: str | None) -> str:
    d = date.fromisoformat(t.incident_date)
    v = _noisy({"policy_number": t.policy_number, "claimant_name": t.claimant_name,
                "incident_date": fmt_date(d, layout), "claim_amount": f"Rs {t.claim_amount:,}"}, t, d)
    when = "" if drop == "incident_date" else f" on {v['incident_date']}"
    amount = "" if drop == "claim_amount" else f" The garage estimate is {v['claim_amount']}."
    reg = fmt_reg(t.vehicle_reg, layout)
    t_name, t_pol = v["claimant_name"], v["policy_number"]
    desc = t.documents.get("_description", "")
    if layout == "A":
        body = (f"Dear Claims Team,\n\nMy name is {t_name}. My car {reg} (policy {t_pol}) "
                f"had a {t.damage_type} incident{when}. {desc}{amount}\n\nPlease register my claim.\n\nRegards,\n{t_name}")
    elif layout == "B":
        body = (f"Hello,\n\nI want to raise a {t.damage_type} claim under policy {t_pol} for vehicle {reg}. "
                f"It happened{when}. {desc}{amount}\n\nThanks,\n{t_name}")
    else:
        body = (f"Hi there,\n\nWriting about {t_pol}. Vehicle {reg} suffered {t.damage_type} damage{when}. "
                f"{desc}{amount} Kindly process this.\n\nBest wishes,\n{t_name}")
    return "Subject: Motor claim\n\n" + body


def estimate_lines(t: Truth, layout: str, amount: int) -> list[str]:
    head = {"A": "GARAGE REPAIR ESTIMATE", "B": "WORKSHOP QUOTATION", "C": "SERVICE CENTRE COST SHEET"}[layout]
    return [head, "", f"Vehicle: {fmt_reg(t.vehicle_reg, layout)}", "Parts: as listed", "Labour: as listed",
            f"Total payable: Rs {amount:,}", "", "Authorised signatory"]


def fir_lines(t: Truth, layout: str) -> list[str]:
    head = {"A": "FIRST INFORMATION REPORT", "B": "POLICE COMPLAINT (FIR)", "C": "COMPLAINT REGISTERED AT POLICE STATION"}[layout]
    return [head, "", "Police Station: Sector 29", f"Complainant: {t.claimant_name}",
            f"Vehicle reported stolen: {fmt_reg(t.vehicle_reg, layout)}", "Offence: theft of motor vehicle", "Investigating officer: SI R. Kumar"]


def other_lines(layout: str) -> list[str]:
    return {
        "A": ["MONSOON DRIVING TIPS", "", "Check your wipers and tyres before the rains.", "Avoid flooded underpasses."],
        "B": ["RENEWAL OFFER", "", "Renew early and get 10% off your next premium.", "Offer valid till 31 March."],
        "C": ["CUSTOMER NEWSLETTER", "", "Our new mobile app lets you download policy documents.", "Rate us on the app store."],
    }[layout]


def write_pdf(path: Path, lines: list[str]) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 800
    for i, line in enumerate(lines):
        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 13 if i == 0 else 11)
        c.drawString(60, y, line)
        y -= 20
    c.save()


def build(n_packets: int = 90, seed: int = 11) -> list[Truth]:
    rng = random.Random(seed)
    inbox = DATA / "inbox"
    if inbox.exists():
        shutil.rmtree(inbox)
    inbox.mkdir(parents=True)
    policies = make_policies(rng)
    (DATA / "policies.json").write_text(json.dumps([asdict(p) for p in policies], indent=2), encoding="utf-8")
    active = [p for p in policies if p.status == "active"]
    lapsed = [p for p in policies if p.status != "active"]
    truths = []
    for i in range(n_packets):
        layout = "ABC"[i % 3]
        expected = "straight_through" if rng.random() < 0.55 else rng.choice(EXCEPTIONS)
        pol = rng.choice(lapsed if expected == "policy_inactive" else active)
        if expected == "fir_missing":
            damage = "theft"
        elif expected == "estimate_mismatch":  # only non theft claims carry a garage estimate
            damage = rng.choice(["accident", "flood", "fire"])
        else:
            damage = rng.choice(["accident", "accident", "accident", "flood", "fire", "theft"])
        start = date.fromisoformat(pol.start)
        incident = TODAY + timedelta(days=rng.randint(3, 20)) if expected == "invalid_date" else \
            min(TODAY - timedelta(days=1), start + timedelta(days=rng.randint(5, max(6, (TODAY - start).days - 1))))
        amount = rng.choice([8500, 18200, 32000, 46500, 71000, 125000]) if damage != "theft" else rng.choice([250000, 380000])
        if expected == "amount_exceeds_cover":
            amount = pol.sum_insured + rng.choice([25000, 90000])
        amount = min(amount, pol.sum_insured) if expected != "amount_exceeds_cover" else amount
        reg = f"{rng.choice(STATES)}{rng.randint(10, 99)}{rng.choice('ABCDEFGHJK')}{rng.choice('ABCDEFGHJK')}{rng.randint(1000, 9999)}"
        name = pol.holder
        pid = f"packet_{i + 1:03d}"
        t = Truth(pid, rng.choice(["pdf", "pdf", "email"]), layout, pol.policy_number, name, incident.isoformat(),
                  reg, amount, damage, expected, {"_description": rng.choice(DAMAGE[damage])})
        if rng.random() < 0.25:
            t.noise = rng.choice(NOISE)
        folder = inbox / pid
        folder.mkdir()
        drop = rng.choice(["incident_date", "claim_amount"]) if expected == "missing_field" else None
        docs = {}
        if t.channel == "pdf":
            write_pdf(folder / "claim_form.pdf", claim_form_lines(t, layout, drop))
            docs["claim_form.pdf"] = "claim_form"
        else:
            (folder / "claim_email.txt").write_text(claim_email(t, layout, drop), encoding="utf-8")
            docs["claim_email.txt"] = "claim_form"
        if damage != "theft":
            est = int(amount * (1.35 if expected == "estimate_mismatch" else rng.uniform(0.97, 1.03)))
            write_pdf(folder / "estimate.pdf", estimate_lines(t, layout, est))
            docs["estimate.pdf"] = "repair_estimate"
        elif expected != "fir_missing":
            write_pdf(folder / "fir.pdf", fir_lines(t, layout))
            docs["fir.pdf"] = "police_fir"
        if rng.random() < 0.3:
            write_pdf(folder / "attachment.pdf", other_lines(layout))
            docs["attachment.pdf"] = "other"
        t.documents = docs
        truths.append(t)
    (DATA / "ground_truth.json").write_text(json.dumps([asdict(t) for t in truths], indent=2), encoding="utf-8")
    return truths


def training_texts() -> list[tuple[str, str, str]]:
    """(text, doc_type, layout) for every layout, used to train and test the classifier."""
    rng = random.Random(3)
    samples = []
    for layout in "ABC":
        for _ in range(12):
            name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            reg = f"{rng.choice(STATES)}{rng.randint(10, 99)}AB{rng.randint(1000, 9999)}"
            dmg = rng.choice(list(DAMAGE))
            t = Truth("x", "pdf", layout, f"POL-{rng.randint(100000, 999999)}", name,
                      (TODAY - timedelta(days=rng.randint(5, 90))).isoformat(), reg, rng.randint(5, 90) * 1000, dmg,
                      "straight_through", {"_description": rng.choice(DAMAGE[dmg])})
            samples.append(("\n".join(claim_form_lines(t, layout, None)), "claim_form", layout))
            samples.append((claim_email(t, layout, None), "claim_form", layout))
            samples.append(("\n".join(estimate_lines(t, layout, t.claim_amount)), "repair_estimate", layout))
            samples.append(("\n".join(fir_lines(t, layout)), "police_fir", layout))
            samples.append(("\n".join(other_lines(layout)), "other", layout))
    return samples


if __name__ == "__main__":
    truths = build()
    print(f"wrote {len(truths)} packets to {DATA / 'inbox'}")
