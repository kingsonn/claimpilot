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


def _flipped(im: Image.Image, engine) -> float | None:
    """Share of the text lines that look upside down, judged by a small local model. None when there is too little text."""
    small = im.copy()
    small.thumbnail((1000, 1000))
    a = np.array(small)[:, :, ::-1]
    boxes, _ = engine.text_det(a)
    wide = []
    for q in boxes if boxes is not None else []:
        (x0, y0), (x1, y1) = np.asarray(q).min(axis=0).astype(int), np.asarray(q).max(axis=0).astype(int)
        if x1 - x0 > 2.5 * (y1 - y0) > 15:
            wide.append(a[max(y0, 0):y1, max(x0, 0):x1])
    if len(wide) < 5:
        return None
    _, labels, _ = engine.text_cls(sorted(wide, key=lambda c: -c.shape[1])[:24])
    return sum(label == "180" for label, _ in labels) / len(labels)


def _legible(im: Image.Image, engine) -> float:
    """Letters read, weighted by how sure the reader is. A page the wrong way up gives almost none."""
    small = im.copy()
    small.thumbnail((1000, 1000))
    found, _ = engine(np.array(small)[:, :, ::-1], use_cls=False)
    return sum(sum(c.isalpha() for c in text) * float(sure) for _, text, sure in found or [])


def upright(im: Image.Image) -> Image.Image:
    """Phone photos often arrive sideways or upside down."""
    engine = _engine()
    try:
        share = _flipped(im, engine)
        if share is None:
            side = im.transpose(Image.ROTATE_90)
            share = _flipped(side, engine)
            im = im if share is None else side
        turned = im.transpose(Image.ROTATE_180)
        if share is not None and 0.2 < share < 0.8:
            share = float(_legible(turned, engine) > _legible(im, engine))
    finally:
        _engines.put(engine)
    return turned if share is not None and share > 0.6 else im


def straighten(jpeg: bytes) -> bytes:
    """A tilt of one degree is enough to shift bill amounts by a row, so pages are turned upright and levelled before anyone reads them."""
    original = Image.open(io.BytesIO(jpeg)).convert("RGB")
    im = upright(original)
    angle = _tilt(im)
    if abs(angle) < 0.15:
        return jpeg if im is original else _jpeg(im)[0]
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


MONEY = re.compile(r"-?\s*(?:rs\.?|inr|₹)?\s*(\d{1,3}(?:[,.:]\d{2,3})+|\d+(?:[.:]\d{1,2})?)\s*[/=-]{0,2}", re.I)


def read_number(text: str) -> float | None:
    """The second reader often sees 9.000.00 or 12,500:00 for 9,000.00 and 12,500.00. Only the last two digits can be paise."""
    m = MONEY.fullmatch(text.strip())
    if not m:
        return None
    whole, _, tail = re.sub(r"[,:]", ".", m[1]).rpartition(".")
    return float(f"{whole.replace('.', '')}.{tail}") if whole and len(tail) < 3 else float((whole + tail).replace(".", ""))


def _row_numbers(words: list[dict], row: list[float]) -> list[tuple[float, float, float]]:
    """(right edge, distance from the row's middle, value) of every plain number to the right on the same row."""
    mid, height, out = (row[1] + row[3]) / 2, row[3] - row[1], []
    for w in words:
        value = read_number(w["text"])
        gap = abs((w["box"][1] + w["box"][3]) / 2 - mid)
        if value is not None and w["box"][0] > row[0] and gap < height * 0.6:
            out.append((w["box"][2], gap, value))
    return out


def row_amount(words: list[dict], label: str, expect: float | None = None) -> float | None:
    """The amount printed on the same row as a bill item, found by position only. Independent of the AI.
    Bills with quantity and rate columns have several numbers on a row: the line amount is the last one."""
    want = _norm(label)
    row = next((w["box"] for w in words if _norm(w["text"]) == want), None)
    found = _row_numbers(words, row) if row and want else []
    if not found:
        return None
    edge = max(right for right, _, _ in found)
    last_column = [x for x in found if x[0] > edge - 0.04]
    return expect if any(v == expect for _, _, v in last_column) else min(last_column, key=lambda x: x[1])[2]


def labelled_amount(words: list[dict], pattern: str) -> float:
    """The last number on the first row whose words match, for example a discount row. 0 when there is none."""
    for w in words:
        if re.search(pattern, w["text"], re.I) and (found := _row_numbers(words, w["box"])):
            return max(found)[2]
    return 0.0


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
