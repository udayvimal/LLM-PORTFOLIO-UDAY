"""Loads the rule sheet (rules.yaml) and the product master (CSV)."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[2]
RULES_PATH = BASE / "rules" / "rules.yaml"
MASTER_PATH = BASE / "data" / "product_master.csv"


@dataclass(frozen=True)
class Product:
    code: str
    name: str
    variant: str
    net_quantity: str
    mrp: float
    ingredients: tuple[str, ...]
    approved_claims: tuple[str, ...]

    @property
    def quantity_value(self) -> float:
        return float(self.net_quantity.split()[0])

    @property
    def quantity_unit(self) -> str:
        return self.net_quantity.split()[1].lower()


@lru_cache
def load_rules(path: str | None = None) -> dict:
    with open(path or RULES_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_products(path: str | None = None) -> list[Product]:
    with open(path or MASTER_PATH, encoding="utf-8") as f:
        return [
            Product(
                code=r["product_code"].strip(),
                name=r["product_name"].strip(),
                variant=r["variant"].strip(),
                net_quantity=r["net_quantity"].strip(),
                mrp=float(r["mrp_inr"]),
                ingredients=tuple(i.strip() for i in r["ingredients_in_order"].split(";") if i.strip()),
                approved_claims=tuple(c.strip() for c in r["approved_claims"].split(";") if c.strip()),
            )
            for r in csv.DictReader(f)
        ]
