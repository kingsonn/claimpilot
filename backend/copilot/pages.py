"""File bytes -> page images, plus local OCR that gives word positions for the source highlights."""
import io
import re
import os
import queue
import threading

import pymupdf as fitz
import numpy as np
from PIL import Image, ImageOps

MAX_SIDE = 1700
OCR_SIDE = 1250
MAX_PAGES = 60
_engines: queue.Queue = queue.Queue()
_made = 0
_lock = threading.Lock()


class BadFile(ValueError):
    pass


def _jpeg(im: Image.Image) -> tuple[bytes, int, int]:
    im = im.convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue(), im.width, im.height


def render(data: bytes) -> list[tuple[bytes, int, int]]:
    """Detects the type from content, never from the file name."""
    try:
        if data[:1024].lstrip().startswith(b"%PDF"):
            with fitz.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise BadFile("PDF is password protected")
                pages = []
                for page in list(doc)[:MAX_PAGES]:
                    zoom = MAX_SIDE / max(page.rect.width, page.rect.height)
                    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                    pages.append(_jpeg(Image.frombytes("RGB", (pix.width, pix.height), pix.samples)))
                return pages
        return [_jpeg(ImageOps.exif_transpose(Image.open(io.BytesIO(data))))]
    except BadFile:
        raise
    except Exception as exc:
        raise BadFile("File is not a readable PDF or image") from exc


def _engine():
    """Up to OCR_WORKERS engines; each is used by one thread at a time."""
    global _made
    with _lock:
        if _made < int(os.environ.get("OCR_WORKERS", "2")) and _engines.empty():
            from rapidocr_onnxruntime import RapidOCR
            _made += 1
            return RapidOCR(intra_op_num_threads=2)
    return _engines.get()


def _tilt(im: Image.Image) -> float:
    """Angle that lines the text up best: rows of ink and gaps are sharpest when the page is level."""
    g = im.convert("L")
    g.thumbnail((700, 700))
    w, h = g.size
    # The middle of the page, so table edges and desk around a photo do not count.
    box = (int(w * 0.12), int(h * 0.08), int(w * 0.88), int(h * 0.92))

    def sharpness(angle):
        rows = np.asarray(g.rotate(angle, resample=Image.BILINEAR, fillcolor=255).crop(box), dtype=float).mean(axis=1)
        return float(((rows[1:] - rows[:-1]) ** 2).sum())
    best = max(np.arange(-8, 8.01, 0.5), key=sharpness)
    best = max(np.arange(best - 0.4, best + 0.41, 0.1), key=sharpness)
    return float(best)


def straighten(jpeg: bytes) -> bytes:
    """A tilt of one degree is enough to shift bill amounts by a row, so pages are levelled before anyone reads them."""
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    angle = _tilt(im)
    if abs(angle) < 0.15:
        return jpeg
    return _jpeg(im.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255)))[0]


def read_words(jpeg: bytes) -> list[dict]:
    """Local OCR of a level page: [{text, box:[x0,y0,x1,y1] as fractions of the page}] in reading order."""
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    im.thumbnail((OCR_SIDE, OCR_SIDE))
    engine = _engine()
    try:
        result, _ = engine(np.array(im)[:, :, ::-1], use_cls=False)
    finally:
        _engines.put(engine)
    words = []
    for pts, text, _conf in result or []:
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        words.append({"text": text, "box": [round(float(v), 4) for v in (min(xs) / im.width, min(ys) / im.height, max(xs) / im.width, max(ys) / im.height)]})
    return words


def needs_positions(data: dict) -> bool:
    """Prescriptions and lab reports feed no amounts, so the slower position reading is skipped for them."""
    return data["doc_type"] in ("bill", "discharge", "id")


def row_amount(words: list[dict], label: str) -> float | None:
    """The amount printed on the same row as a bill item, found by position only. Independent of the AI."""
    want = _norm(label)
    row = next((w["box"] for w in words if _norm(w["text"]) == want), None)
    if not row or not want:
        return None
    mid, height = (row[1] + row[3]) / 2, row[3] - row[1]
    best = None
    for w in words:
        m = re.fullmatch(r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d{1,2})?)", w["text"].strip(), re.I)
        gap = abs((w["box"][1] + w["box"][3]) / 2 - mid)
        if m and w["box"][0] > row[0] and gap < height * 0.6 and (best is None or gap < best[0]):
            best = (gap, float(m[1].replace(",", "")))
    return best[1] if best else None


def dhash(jpeg: bytes) -> str:
    im = Image.open(io.BytesIO(jpeg)).convert("L").resize((17, 16))
    a = np.asarray(im, dtype=int)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):064x}"


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9ऀ-ॿ]", "", str(s).lower())


def amount_forms(v: float) -> set[str]:
    return {str(int(v)), f"{v:.2f}".replace(".", "")} if v == int(v) else {f"{v:.2f}".replace(".", "")}


def locate(words: list[dict], value, label: str | None = None) -> list[float] | None:
    """Box of a value on the page. For amounts, prefers the value on the same row as its label."""
    if value in (None, "") or not words:
        return None
    is_num = isinstance(value, (int, float))
    targets = amount_forms(float(value)) if is_num else {_norm(value)}
    hits = []
    for w in words:
        n = _norm(w["text"])
        if is_num:
            n = n.removeprefix("rs").removeprefix("inr")
            ok = n in targets
        else:
            ok = any(t and (t in n or (len(n) > 5 and n in t)) for t in targets)
        if ok:
            hits.append(w["box"])
    row = None
    if label:
        ln = _norm(label)
        row = next((w["box"] for w in words if ln and (_norm(w["text"]) == ln or ln in _norm(w["text"]))), None)
    if not hits:
        return row
    if row:
        mid = (row[1] + row[3]) / 2
        hits.sort(key=lambda b: abs((b[1] + b[3]) / 2 - mid))
        return [min(row[0], hits[0][0]), min(row[1], hits[0][1]), max(row[2], hits[0][2]), max(row[3], hits[0][3])]
    return hits[0]
