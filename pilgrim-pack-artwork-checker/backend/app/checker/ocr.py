"""OCR layer: turns an artwork image into words and lines with positions.

Tesseract reads small print far better when the image is enlarged, so every
image is upscaled 2x before OCR. Boxes are converted back to the original
image's pixels so the frontend can draw them on the uploaded file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO

import pytesseract
from PIL import Image, ImageOps

SCALE = 2


@dataclass
class Box:
    x: int
    y: int
    w: int
    h: int

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}

    @staticmethod
    def union(boxes: list["Box"]) -> "Box | None":
        if not boxes:
            return None
        x0 = min(b.x for b in boxes)
        y0 = min(b.y for b in boxes)
        x1 = max(b.x + b.w for b in boxes)
        y1 = max(b.y + b.h for b in boxes)
        return Box(x0, y0, x1 - x0, y1 - y0)


@dataclass
class Word:
    text: str
    conf: float
    box: Box


@dataclass
class Line:
    words: list[Word] = field(default_factory=list)
    panel: str = "front"

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def box(self) -> Box:
        return Box.union([w.box for w in self.words])  # type: ignore[return-value]

    @property
    def height(self) -> float:
        """Median word height, a stable proxy for font size."""
        hs = sorted(w.box.h for w in self.words if w.text.strip())
        return float(hs[len(hs) // 2]) if hs else 0.0

    @property
    def conf(self) -> float:
        cs = [w.conf for w in self.words if w.conf >= 0]
        return sum(cs) / len(cs) if cs else 0.0


@dataclass
class OcrResult:
    width: int
    height: int
    lines: list[Line]

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)

    @property
    def mean_conf(self) -> float:
        cs = [w.conf for l in self.lines for w in l.words if w.conf >= 0]
        return sum(cs) / len(cs) if cs else 0.0


def _panel_split(img: Image.Image) -> list[tuple[str, int, int]]:
    """Return (panel, x_start, x_end). Wide artworks hold a front and a back panel
    side by side; OCR them separately so lines never merge across the gutter."""
    width, height = img.size
    if width < height * 1.1:
        return [("front", 0, width)]
    gray = img.convert("L")
    px = gray.load()
    bg = px[3, 3]  # the margin around the panels is also the gutter colour
    ys = range(0, height, 4)

    def is_gutter(x: int) -> bool:
        return sum(1 for y in ys if abs(px[x, y] - bg) <= 6) >= 0.9 * len(ys)

    best, run_start, best_x = 0, None, width // 2
    for x in range(int(width * 0.3), int(width * 0.7)):
        if is_gutter(x):
            run_start = x if run_start is None else run_start
            if x - run_start + 1 > best:
                best, best_x = x - run_start + 1, (run_start + x) // 2
        else:
            run_start = None
    return [("front", 0, best_x), ("back", best_x, width)]


def _words(big: Image.Image, psm: int, x_off: int, y_off: int) -> list[tuple[tuple[int, int, int], Word]]:
    raw = pytesseract.image_to_data(big, config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
    out = []
    for i, text in enumerate(raw["text"]):
        text = text.strip()
        conf = float(raw["conf"][i])
        if not text or (conf < 30 and not any(c.isalnum() for c in text)):
            continue
        box = Box(
            raw["left"][i] // SCALE + x_off,
            raw["top"][i] // SCALE + y_off,
            max(1, raw["width"][i] // SCALE),
            max(1, raw["height"][i] // SCALE),
        )
        key = (raw["block_num"][i], raw["par_num"][i], raw["line_num"][i])
        out.append((key, Word(text, conf, box)))
    return out


def _overlaps(a: Box, b: Box) -> bool:
    return not (a.x + a.w < b.x or b.x + b.w < a.x or a.y + a.h < b.y or b.y + b.h < a.y)


def _ocr_region(img: Image.Image, panel: str, x_off: int, y_off: int) -> list[Line]:
    """Page mode (psm 3) keeps paragraphs and reading order. Sparse mode (psm 11)
    then picks up isolated text that page mode skips, such as a net quantity
    printed alone on a gradient at the bottom of a front panel."""
    w, h = img.size
    big = img.resize((w * SCALE, h * SCALE), Image.LANCZOS)
    grouped: dict[tuple[int, int, int], Line] = {}
    for key, word in _words(big, 3, x_off, y_off):
        grouped.setdefault(key, Line(panel=panel)).words.append(word)
    lines = list(grouped.values())

    taken = [wd.box for l in lines for wd in l.words]
    extra = [wd for _, wd in _words(big, 11, x_off, y_off) if wd.conf >= 50 and not any(_overlaps(wd.box, b) for b in taken)]
    extra.sort(key=lambda wd: (wd.box.y, wd.box.x))
    for wd in extra:
        cy = wd.box.y + wd.box.h / 2
        home = next((l for l in lines if l.words and getattr(l, "_sparse", False)
                     and abs(l.box.y + l.box.h / 2 - cy) < wd.box.h * 0.6), None)
        if home is None:
            home = Line(panel=panel)
            home._sparse = True  # type: ignore[attr-defined]
            lines.append(home)
        home.words.append(wd)

    lines = [l for l in lines if any(c.isalnum() for c in l.text)]
    lines.sort(key=lambda l: (l.box.y, l.box.x))
    return lines


def _panel_rect(img: Image.Image, x0: int, x1: int) -> tuple[int, int, int, int]:
    """Bounding box of the panel inside [x0, x1), trimmed just inside its border.
    Dashed panel borders confuse Tesseract's page layout analysis, so they are cut off."""
    gray = img.convert("L")
    px = gray.load()
    _, height = img.size
    bg = px[3, 3]
    cols = [x for x in range(x0, x1) if any(abs(px[x, y] - bg) > 12 for y in range(0, height, 6))]
    rows = [y for y in range(height) if any(abs(px[x, y] - bg) > 12 for x in range(x0, x1, 6))]
    if not cols or not rows:
        return x0, 0, x1, height
    inset = 12
    left, right = cols[0] + inset, cols[-1] - inset
    top, bottom = rows[0] + inset, rows[-1] - inset
    if right - left < 50 or bottom - top < 50:
        return x0, 0, x1, height
    return left, top, right, bottom


def read_image(data: bytes) -> OcrResult:
    img = Image.open(BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    width, height = img.size
    lines: list[Line] = []
    for panel, x0, x1 in _panel_split(img):
        left, top, right, bottom = _panel_rect(img, x0, x1)
        lines += _ocr_region(img.crop((left, top, right, bottom)), panel, left, top)
    return OcrResult(width, height, lines)


def read_small_text(data: bytes, box: Box, scale: int = 6) -> str:
    """Re-read one tiny line at high zoom. Used when a line is far smaller than the
    body text, which is exactly where page-level OCR loses characters."""
    img = Image.open(BytesIO(data)).convert("RGB")
    pad = 6
    crop = img.crop((max(0, box.x - pad), max(0, box.y - pad), box.x + box.w + 3 * pad, box.y + box.h + pad))
    crop = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
    return " ".join(pytesseract.image_to_string(crop, config="--psm 7").split())
