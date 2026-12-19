"""Rule engine: checks one artwork against rules.yaml and the product master.

Every finding carries the rule it relates to, a plain-English detail and, where
the text was found, a box on the original image. Fixed rules do all of the
checking. Nothing here knows about specific artworks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from .config import Product, load_products, load_rules
from .ocr import Box, Line, OcrResult, read_image, read_small_text

BULLETS = {"e", "•", "*", "-", "°", "o", "«", "»", "©", "@"}


@dataclass
class Finding:
    rule_id: str
    error_type: str
    detail: str
    severity: str = "error"  # "error" blocks printing, "warning" asks for a human look
    panel: str | None = None
    box: Box | None = None

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "error_type": self.error_type,
            "detail": self.detail,
            "severity": self.severity,
            "panel": self.panel,
            "box": self.box.to_dict() if self.box else None,
        }


@dataclass
class CheckResult:
    product_code: str | None
    product_name: str | None
    findings: list[Finding] = field(default_factory=list)
    ocr_confidence: float = 0.0
    ocr_text: str = ""

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def passed(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "product_code": self.product_code,
            "product_name": self.product_name,
            "passed": self.passed,
            "ocr_confidence": round(self.ocr_confidence, 1),
            "findings": [f.to_dict() for f in self.findings],
        }


# ---------- text helpers ----------

def _fix(text: str, fixes: dict[str, str]) -> str:
    for bad, good in fixes.items():
        text = text.replace(bad, good)
    return text


def _norm(text: str) -> str:
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9%+ ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_bullet(text: str) -> str:
    parts = text.split(" ", 1)
    if len(parts) == 2 and parts[0] in BULLETS:
        return parts[1]
    return text


@dataclass
class _L:
    """A line with its OCR slips corrected, linked back to the original Line."""
    text: str
    src: Line

    @property
    def box(self) -> Box:
        return self.src.box


def _word_box(lines: list[_L], token: str) -> Box | None:
    """Box around the words that spell `token` (one or more words) in the given lines."""
    target = _norm(token).split()
    if not target:
        return None
    for l in lines:
        words = l.src.words
        normed = [_norm(w.text) for w in words]
        for i in range(len(words) - len(target) + 1):
            if normed[i: i + len(target)] == target:
                return Box.union([w.box for w in words[i: i + len(target)]])
    return None


# ---------- the engine ----------

class Checker:
    def __init__(self, rules: dict | None = None, products: list[Product] | None = None):
        self.rules = rules or load_rules()
        self.products = products or load_products()
        self.rule_titles = {m["id"]: m for m in self.rules["mandatory"]}

    def check_bytes(self, data: bytes, product_code: str | None = None) -> CheckResult:
        return self.check(read_image(data), data, product_code)

    def check(self, ocr: OcrResult, data: bytes | None = None, product_code: str | None = None) -> CheckResult:
        fixes = self.rules.get("ocr_fixes", {})
        lines = [_L(_fix(l.text, fixes), l) for l in ocr.lines]
        findings: list[Finding] = []

        sections = self._sections(lines)
        ref_height = self._reference_height(sections.get("INGREDIENTS", []))
        product, title = self._identify(lines, product_code)
        result = CheckResult(product.code if product else None, product.name if product else None,
                             ocr_confidence=ocr.mean_conf, ocr_text="\n".join(l.text for l in lines))

        if product is None:
            findings.append(Finding("1.1", "PRODUCT_NOT_IDENTIFIED",
                                    "Could not match the product name to any product in the master."))
            result.findings = findings
            return result

        findings += self._check_name(product, title)
        findings += self._check_quantity(product, lines, ref_height)
        findings += self._check_mrp(product, lines, ref_height, data)
        findings += self._check_simple_fields(lines)
        findings += self._check_manufacturer(lines)
        findings += self._check_customer_care(lines)
        findings += self._check_headings(lines, sections)
        findings += self._check_ingredients(product, sections.get("INGREDIENTS", []))
        findings += self._check_claims(product, lines, title)
        findings += self._check_confidence(lines)
        result.findings = self._dedupe(findings)
        return result

    # --- structure ---

    def _sections(self, lines: list[_L]) -> dict[str, list[_L]]:
        """Group back-panel lines under the heading they follow."""
        heads = self.rules["headings"]
        sections: dict[str, list[_L]] = {}
        current = None
        for l in lines:
            text = l.text.strip()
            if text.isupper() and len(text.split()) == 1:
                match = process.extractOne(text, heads, scorer=fuzz.ratio)
                if match and match[1] >= self.rules["spelling"]["min_similarity"]:
                    current = match[0]
                    sections[current] = []
                    continue
            if current and l.src.panel == "back":
                if re.match(r"^(net\s*q|mrp|batch|mfg|manufactured|marketed|customer)", text, re.I):
                    current = None
                    continue
                sections[current].append(l)
        return sections

    @staticmethod
    def _reference_height(ingredient_lines: list[_L]) -> float:
        hs = sorted(l.src.height for l in ingredient_lines if l.src.height)
        return hs[len(hs) // 2] if hs else 0.0

    def _identify(self, lines: list[_L], product_code: str | None) -> tuple[Product | None, list[_L]]:
        front = [l for l in lines if l.src.panel == "front"] or lines
        tallest = max((l.src.height for l in front), default=0)
        title = [l for l in front if l.src.height >= 0.75 * tallest and tallest > 0]
        title_text = " ".join(l.text for l in title)
        if product_code:
            product = next((p for p in self.products if p.code == product_code), None)
            return product, title
        best = process.extractOne(_norm(title_text), {p.code: _norm(p.name) for p in self.products}, scorer=fuzz.ratio)
        if best and best[1] >= 70:
            return next(p for p in self.products if p.code == best[2]), title
        whole = _norm(" ".join(l.text for l in lines))
        best = process.extractOne(whole, {p.code: _norm(p.name) for p in self.products}, scorer=fuzz.partial_ratio)
        if best and best[1] >= 85:
            return next(p for p in self.products if p.code == best[2]), title
        return None, title

    # --- 1.1 / 2.2 product name ---

    def _check_name(self, product: Product, title: list[_L]) -> list[Finding]:
        box = Box.union([l.box for l in title])
        label = _norm(" ".join(l.text for l in title))
        master = _norm(product.name)
        if label == master:
            return []
        out: list[Finding] = []
        label_words = label.split()
        min_sim = self.rules["spelling"]["min_similarity"]
        for word in master.split():
            if word in label_words:
                continue
            close = process.extractOne(word, label_words, scorer=fuzz.ratio) if label_words else None
            if close and close[1] >= min_sim:
                original = next((w for t in title for w in t.text.split() if _norm(w) == close[0]), close[0])
                correct = next((w for w in product.name.split() if _norm(w) == word), word)
                out.append(Finding("2.2", "SPELLING_ERROR",
                                   f'Product name spelled "{original}" instead of "{correct}" (master: {product.name}).',
                                   panel="front", box=_word_box(title, original) or box))
            else:
                out.append(Finding("1.1", "PRODUCT_NAME_MISMATCH",
                                   f'Product name on pack does not match master "{product.name}".', panel="front", box=box))
                break
        return out

    # --- 1.2 net quantity and 2.1 size ---

    def _check_quantity(self, product: Product, lines: list[_L], ref_height: float) -> list[Finding]:
        patterns = [re.compile(p, re.I) for p in self.rule_titles["1.2"]["patterns"]]
        found = []
        for l in lines:
            for pat in patterns:
                m = pat.search(l.text.strip())
                if m:
                    found.append((float(m.group("value")), m.group("unit").lower(), l))
                    break
        if not found:
            return [Finding("1.2", "NET_QUANTITY_MISSING",
                            f"No net quantity on either panel (master: {product.net_quantity}).")]
        out: list[Finding] = []
        liquid = product.quantity_unit in ("ml", "l")
        for value, unit, l in found:
            unit_ok = unit in (("ml", "l") if liquid else ("g", "kg"))
            if not unit_ok:
                kind = "a liquid" if liquid else "a cream, gel or solid"
                out.append(Finding("1.2", "NET_QUANTITY_WRONG_UNIT",
                                   f'Net quantity printed as "{value:g} {unit}" but this is {kind}; master says {product.net_quantity}.',
                                   panel=l.src.panel, box=l.box))
            elif value != product.quantity_value or unit != product.quantity_unit:
                out.append(Finding("1.2", "NET_QUANTITY_MISMATCH",
                                   f'Net quantity "{value:g} {unit}" does not match master {product.net_quantity}.',
                                   panel=l.src.panel, box=l.box))
            ratio = self.rules["legibility"]["min_height_ratio"]
            if ref_height and l.src.panel == "back" and l.src.height < ratio * ref_height:
                out.append(Finding("2.1", "NET_QUANTITY_TEXT_TOO_SMALL",
                                   "Net quantity is printed smaller than the ingredient list.", panel=l.src.panel, box=l.box))
        return out

    # --- 1.3 / 1.4 MRP and 2.1 size ---

    def _check_mrp(self, product: Product, lines: list[_L], ref_height: float, data: bytes | None) -> list[Finding]:
        pat = re.compile(self.rule_titles["1.3"]["patterns"][0], re.I)
        ratio = self.rules["legibility"]["min_height_ratio"]
        out: list[Finding] = []
        hit = None
        for l in lines:
            m = pat.search(l.text)
            if m:
                hit = (float(m.group("value").replace(",", "")), l, False)
                break
        if hit is None and data is not None and ref_height:
            # A price line can be so small that page OCR garbles it. Re-read tiny lines.
            for l in lines:
                if l.src.height < ratio * ref_height and re.search(r"\d", l.text):
                    reread = read_small_text(data, l.box)
                    m = re.search(r"(\d[\d,]*\.\d{2})", reread)
                    if m:
                        hit = (float(m.group(1).replace(",", "")), l, True)
                        break
        if hit is None:
            return [Finding("1.3", "MRP_MISSING", f"No MRP found (master: Rs {product.mrp:g}).")]

        value, line, tiny = hit
        if value != product.mrp:
            out.append(Finding("1.3", "MRP_MISMATCH", f"MRP printed as Rs {value:g} but master says Rs {product.mrp:g}.",
                               panel=line.src.panel, box=line.box))
        price_height = self._token_height(line, r"mrp|\d")
        if tiny or (ref_height and price_height < ratio * ref_height):
            out.append(Finding("2.1", "MRP_TEXT_TOO_SMALL",
                               f"MRP is printed far smaller than the ingredient list (about {price_height:.0f}px vs {ref_height:.0f}px).",
                               panel=line.src.panel, box=line.box))

        phrase = self.rule_titles["1.4"]["phrase"]
        idx = lines.index(line)
        near = " ".join(l.text for l in lines[idx: idx + 2]).lower()
        if fuzz.partial_ratio(phrase, near) < 80:
            out.append(Finding("1.4", "TAX_INCLUSIVE_NOTE_MISSING",
                               '"Inclusive of all taxes" is not printed next to the MRP.', panel=line.src.panel, box=line.box))
        return out

    @staticmethod
    def _token_height(line: _L, token_re: str) -> float:
        hs = [w.box.h for w in line.src.words if re.search(token_re, w.text, re.I)]
        return float(max(hs)) if hs else line.src.height

    # --- 1.5, 1.6, 1.7, 1.9 ---

    def _check_simple_fields(self, lines: list[_L]) -> list[Finding]:
        out = []
        text = "\n".join(l.text for l in lines)
        for rid in ("1.5", "1.6", "1.7", "1.9"):
            rule = self.rule_titles[rid]
            if not any(re.search(p, text, re.I | re.M) for p in rule["patterns"]):
                out.append(Finding(rid, rule["error_type"], f"Missing: {rule['title']}."))
        return out

    # --- 1.8 ---

    def _check_manufacturer(self, lines: list[_L]) -> list[Finding]:
        rule = self.rule_titles["1.8"]
        for i, l in enumerate(lines):
            if fuzz.partial_ratio(rule["label"], l.text.lower()) >= 85 and "market" not in l.text.lower():
                block = " ".join(x.text for x in lines[i: i + 2])
                if re.search(rule["pin"], block):
                    return []
                return [Finding("1.8", "MANUFACTURER_ADDRESS_INCOMPLETE",
                                "Manufacturer address has no PIN code.", panel=l.src.panel, box=l.box)]
        return [Finding("1.8", "MANUFACTURER_DETAILS_MISSING",
                        'No "Manufactured by" name and address on the pack (a marketer address alone does not count).')]

    # --- 1.10 ---

    def _check_customer_care(self, lines: list[_L]) -> list[Finding]:
        rule = self.rule_titles["1.10"]
        text = " ".join(l.text for l in lines)
        has_email = re.search(rule["email"], text)
        has_phone = re.search(rule["phone"], text)
        if not has_email and not has_phone:
            return [Finding("1.10", "CUSTOMER_CARE_MISSING", "No customer care email or phone number.")]
        if not (has_email and has_phone):
            return [Finding("1.10", "CUSTOMER_CARE_INCOMPLETE",
                            "Only one customer care contact; the rule prefers both email and phone.", severity="warning")]
        return []

    # --- 1.11 / 1.12 / 2.2 headings ---

    def _check_headings(self, lines: list[_L], sections: dict[str, list[_L]]) -> list[Finding]:
        out = []
        min_sim = self.rules["spelling"]["min_similarity"]
        for head in self.rules["headings"]:
            exact = next((l for l in lines if l.text.strip().upper() == head), None)
            if exact:
                continue
            close = None
            for l in lines:
                t = l.text.strip()
                if t.isupper() and len(t.split()) == 1 and fuzz.ratio(t, head) >= min_sim:
                    close = l
                    break
            if close:
                out.append(Finding("2.2", "SPELLING_ERROR", f'Section heading spelled "{close.text.strip()}" instead of "{head}".',
                                   panel=close.src.panel, box=close.box))
            else:
                rid = "1.11" if head == "INGREDIENTS" else "1.12"
                etype = "INGREDIENT_LIST_MISSING" if head == "INGREDIENTS" else f"{head}_SECTION_MISSING"
                out.append(Finding(rid, etype, f'No "{head.title()}" section on the pack.'))
        for head in ("DIRECTIONS", "CAUTION"):
            if head in sections and not sections[head]:
                out.append(Finding("1.12", f"{head}_TEXT_MISSING", f'The "{head.title()}" heading has no text under it.'))
        return out

    # --- 1.11 ingredients, 2.2 ingredient spelling ---

    def _check_ingredients(self, product: Product, section: list[_L]) -> list[Finding]:
        if not section:
            return []
        box = Box.union([l.box for l in section])
        raw = " ".join(l.text for l in section)
        printed = [p.strip(" .") for p in raw.split(",") if p.strip(" .")]
        printed_norm = [_norm(p) for p in printed]
        min_sim = self.rules["spelling"]["min_similarity"]
        out: list[Finding] = []
        positions: list[int] = []
        used: set[int] = set()
        for ing in product.ingredients:
            target = _norm(ing)
            if target in printed_norm:
                i = printed_norm.index(target)
                positions.append(i)
                used.add(i)
                continue
            close = process.extractOne(target, printed_norm, scorer=fuzz.ratio)
            if close and close[1] >= max(min_sim, 88) and close[2] not in used:
                positions.append(close[2])
                used.add(close[2])
                out.append(Finding("2.2", "SPELLING_ERROR",
                                   f'Ingredient spelled "{printed[close[2]]}" instead of "{ing}".', panel="back",
                                   box=_word_box(section, printed[close[2]]) or box))
            else:
                out.append(Finding("1.11", "INGREDIENT_MISSING", f'"{ing}" is in the master formula but not on the pack.',
                                   panel="back", box=box))
        if positions != sorted(positions):
            out.append(Finding("1.11", "INGREDIENT_ORDER_WRONG",
                               "Ingredients are not in the same order as the product master.", panel="back", box=box))
        for i, p in enumerate(printed):
            if i not in used:
                out.append(Finding("1.11", "INGREDIENT_NOT_IN_MASTER", f'"{p}" is printed but is not in the master formula.',
                                   panel="back", box=box))
        return out

    # --- 3.1, 3.2, 3.3 claims ---

    def _check_claims(self, product: Product, lines: list[_L], title: list[_L]) -> list[Finding]:
        cfg = self.rules["claims"]
        out: list[Finding] = []
        banned_lines: set[int] = set()
        for i, l in enumerate(lines):
            low = l.text.lower()
            for word in cfg["medical_words"]:
                if re.search(rf"(?<![\w]){re.escape(word)}(?![\w])", low):
                    out.append(Finding("3.2", "MEDICAL_CLAIM", f'Medical or therapeutic word "{word}" in: "{_strip_bullet(l.text)}".',
                                       panel=l.src.panel, box=l.box))
                    banned_lines.add(i)
            for word in cfg["absolute_words"]:
                pat = r"(?<!\d)100\s?%" if word == "100%" else rf"(?<![\w]){re.escape(word)}(?![\w])"
                if re.search(pat, low):
                    out.append(Finding("3.3", "ABSOLUTE_CLAIM", f'Absolute or guarantee word "{word}" in: "{_strip_bullet(l.text)}".',
                                       panel=l.src.panel, box=l.box))
                    banned_lines.add(i)

        approved = [_norm(c) for c in product.approved_claims]
        title_ids = {id(t) for t in title}
        for i, l in enumerate(lines):
            if l.src.panel != "front" or id(l) in title_ids or i in banned_lines:
                continue
            text = _strip_bullet(l.text).strip()
            norm = _norm(text)
            if (len(norm.split()) < 2 or re.fullmatch(r"[A-Z]{3,}", text)
                    or re.fullmatch(r"\d+(\.\d+)?\s*(ml|l|g|kg)", norm)
                    or fuzz.token_set_ratio(norm, _norm(product.variant)) >= 85):
                continue
            best = max((fuzz.token_set_ratio(norm, a) for a in approved), default=0)
            if best < cfg["approved_match_threshold"]:
                out.append(Finding("3.1", "UNAPPROVED_CLAIM", f'Claim "{text}" is not in the approved claims for {product.name}.',
                                   panel=l.src.panel, box=l.box))
        return out

    # --- confidence ---

    def _check_confidence(self, lines: list[_L]) -> list[Finding]:
        floor = self.rules["min_line_confidence"]
        out = []
        decisive = re.compile(r"(net\s*q|mrp|batch|mfg|use before|expiry|lic|ingredients|\d+\s*(ml|g)\b)", re.I)
        for l in lines:
            if decisive.search(l.text) and l.src.conf < floor:
                out.append(Finding("OCR", "NEEDS_MANUAL_CHECK",
                                   f'Low reading confidence ({l.src.conf:.0f}%) on "{l.text}". Please check this line by eye.',
                                   severity="warning", panel=l.src.panel, box=l.box))
        return out

    @staticmethod
    def _dedupe(findings: list[Finding]) -> list[Finding]:
        seen, out = set(), []
        for f in findings:
            key = (f.error_type, f.detail)
            if key not in seen:
                seen.add(key)
                out.append(f)

        def order(f: Finding) -> tuple:
            parts = f.rule_id.split(".")
            return (0, int(parts[0]), int(parts[1])) if f.rule_id[0].isdigit() else (1, 0, 0)

        return sorted(out, key=order)
