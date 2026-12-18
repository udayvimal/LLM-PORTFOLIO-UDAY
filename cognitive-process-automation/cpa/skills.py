"""Skill catalog: the business system actions an automation can call.

Each skill is registered with a name, a plain English description and its
inputs and outputs, the same shape an orchestration catalog uses. Here the
skills run against an in memory SQLite database that stands in for the
policy administration, claims and payments systems.
"""
from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable

FREE_LOOK_DAYS = 15


@dataclass
class SkillSpec:
    name: str
    description: str
    inputs: list[str]
    outputs: list[str]
    fn: Callable[..., dict[str, Any]]


class SkillCatalog:
    def __init__(self, today: date | None = None, seed: int = 7):
        self.today = today or date.today()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._seed(seed)
        self.calls: list[dict[str, Any]] = []
        self.specs: dict[str, SkillSpec] = {}
        self._register_all()

    # ----- system of record -------------------------------------------------
    def _seed(self, seed: int) -> None:
        rng = random.Random(seed)
        c = self.db
        c.execute("""create table policies (policy_number text primary key, customer text, vehicle text,
                     status text, start_date text, premium integer, sum_insured integer, address text, pincode text)""")
        c.execute("""create table claims (claim_id text primary key, policy_number text, incident_date text,
                     description text, severity text, amount integer, status text)""")
        c.execute("create table refunds (reference text primary key, policy_number text, amount integer)")
        names = ["Aarav Mehta", "Diya Sharma", "Kabir Singh", "Ananya Rao", "Vivaan Gupta", "Isha Verma",
                 "Arjun Nair", "Meera Iyer", "Rohan Das", "Sara Khan"]
        vehicles = ["Maruti Swift", "Hyundai Creta", "Honda City", "Tata Nexon", "Royal Enfield Classic", "Honda Activa"]
        fixed = {"104233": ("active", 6), "208871": ("active", 120), "330912": ("active", 300),
                 "412290": ("active", 10), "517764": ("lapsed", 400)}
        numbers = list(fixed) + [str(rng.randint(100000, 999999)) for _ in range(45)]
        for num in numbers:
            status, age = fixed.get(num, ("active" if rng.random() > 0.1 else "lapsed", rng.randint(1, 360)))
            premium = rng.choice([6200, 8400, 11800, 15600, 23400])
            c.execute("insert or ignore into policies values (?,?,?,?,?,?,?,?,?)", (
                f"POL-{num}", rng.choice(names), rng.choice(vehicles), status,
                (self.today - timedelta(days=age)).isoformat(), premium, premium * 40,
                "Old address on file", "110001"))
        c.commit()

    def _log(self, name: str, args: dict[str, Any], out: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"skill": name, "inputs": args, "outputs": out})
        return out

    # ----- skills -------------------------------------------------------------
    def lookup_policy(self, policy_number: str) -> dict[str, Any]:
        row = self.db.execute("select * from policies where policy_number=?", (policy_number,)).fetchone()
        if not row:
            out = {"policy_found": False, "policy_active": False}
        else:
            out = {"policy_found": True, "policy_active": row["status"] == "active", "customer_name": row["customer"],
                   "vehicle": row["vehicle"], "sum_insured": row["sum_insured"], "premium": row["premium"]}
        return self._log("lookup_policy", {"policy_number": policy_number}, out)

    def create_claim(self, policy_number: str, incident_date: str, description: str, severity: str,
                     amount: int | None = None) -> dict[str, Any]:
        n = self.db.execute("select count(*) from claims").fetchone()[0] + 1
        claim_id = f"CLM-{self.today.strftime('%y%m')}{n:04d}"
        self.db.execute("insert into claims values (?,?,?,?,?,?,?)",
                        (claim_id, policy_number, incident_date, description, severity, amount or 0, "registered"))
        self.db.commit()
        return self._log("create_claim", {"policy_number": policy_number, "severity": severity},
                         {"claim_id": claim_id})

    def update_address(self, policy_number: str, new_address: str, pincode: str) -> dict[str, Any]:
        cur = self.db.execute("update policies set address=?, pincode=? where policy_number=?",
                              (new_address, pincode, policy_number))
        self.db.commit()
        return self._log("update_address", {"policy_number": policy_number, "pincode": pincode},
                         {"address_updated": cur.rowcount == 1})

    def check_refund_eligibility(self, policy_number: str) -> dict[str, Any]:
        row = self.db.execute("select start_date, premium from policies where policy_number=?",
                              (policy_number,)).fetchone()
        days = (self.today - date.fromisoformat(row["start_date"])).days
        eligible = days <= FREE_LOOK_DAYS
        out = {"refund_eligible": eligible, "days_since_start": days,
               "refund_amount": row["premium"] if eligible else 0}
        return self._log("check_refund_eligibility", {"policy_number": policy_number}, out)

    def issue_refund(self, policy_number: str, refund_amount: int) -> dict[str, Any]:
        n = self.db.execute("select count(*) from refunds").fetchone()[0] + 1
        ref = f"RFD-{n:05d}"
        self.db.execute("insert into refunds values (?,?,?)", (ref, policy_number, refund_amount))
        self.db.commit()
        return self._log("issue_refund", {"policy_number": policy_number, "refund_amount": refund_amount},
                         {"refund_reference": ref})

    def _register_all(self) -> None:
        for spec in [
            SkillSpec("lookup_policy", "Find a policy and check that it is active", ["policy_number"],
                      ["policy_found", "policy_active", "customer_name", "vehicle", "sum_insured", "premium"],
                      self.lookup_policy),
            SkillSpec("create_claim", "Register a motor claim in the claims system",
                      ["policy_number", "incident_date", "description", "severity"], ["claim_id"], self.create_claim),
            SkillSpec("update_address", "Update the policyholder address", ["policy_number", "new_address", "pincode"],
                      ["address_updated"], self.update_address),
            SkillSpec("check_refund_eligibility", f"Check the {FREE_LOOK_DAYS} day free look rule and refund amount",
                      ["policy_number"], ["refund_eligible", "days_since_start", "refund_amount"],
                      self.check_refund_eligibility),
            SkillSpec("issue_refund", "Send the premium refund to the payments system",
                      ["policy_number", "refund_amount"], ["refund_reference"], self.issue_refund),
        ]:
            self.specs[spec.name] = spec

    def names(self) -> set[str]:
        return set(self.specs)

    def run(self, name: str, context: dict[str, Any]) -> dict[str, Any]:
        spec = self.specs[name]
        args = {k: context.get(k) for k in spec.inputs}
        if name == "create_claim":
            args["amount"] = context.get("amount")
        return spec.fn(**args)
