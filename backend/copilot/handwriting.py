"""Handwriting check: an officer uploads a real handwritten paper with what it truly says, and the same reader used on claims is scored against it."""
import asyncio
import logging
import unicodedata
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from rapidfuzz.distance import Levenshtein
from rapidfuzz import fuzz

from . import ai, extract, pages, rules
from .access import current_member
from .api import MAX_FILE, slow_down
from .store import audit, db, get_blob, new_id, now, put_blob

router = APIRouter(prefix="/api/handwriting")
log = logging.getLogger("handwriting")
FIELDS = {"patient_name": "Patient name", "admission_date": "Admission date", "discharge_date": "Discharge date", "printed_total": "Bill total", "diagnosis": "Diagnosis"}
RUNNING: set[asyncio.Task] = set()
LIST = {"_id": 1, "name": 1, "note": 1, "by": 1, "at": 1, "status": 1, "error": 1, "score": 1, "pages_in_file": 1, "read.handwritten": 1, "read.confidence": 1, "read.language": 1}


def _plain(s) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s or ""))).strip().casefold()


def _name(s) -> list[str]:
    letters = "".join(c if unicodedata.category(c)[0] in "LM" else " " for c in _plain(s))
    return re.sub(r"\b(mr|mrs|ms|miss|smt|shri|sri|master|baby|dr)\b\.?", "", letters).split()


def _same(key: str, truth: str, read) -> bool:
    if key in ("admission_date", "discharge_date"):
        want = rules.iso_date(truth, stay=True)
        return bool(want) and want == rules.iso_date(read, stay=True)
    if key == "printed_total":
        want, got = pages.read_number(truth.replace(" ", "")), pages.read_number(str(read).replace(" ", ""))
        return want is not None and got is not None and abs(got - want) < 0.01
    if key == "patient_name":
        return bool(_name(truth)) and _name(truth) == _name(read)
    return fuzz.ratio(_plain(truth), _plain(read)) >= 90


def score(truth: dict, read: dict) -> dict:
    fields = []
    for key, label in FIELDS.items():
        if want := (truth["fields"].get(key) or "").strip():
            got = read.get(key)
            fields.append({"key": key, "label": label, "truth": want, "read": got, "result": "missed" if got in (None, "") else "right" if _same(key, want, got) else "wrong"})
    text = None
    if want := _plain(truth["text"]):
        got = _plain(read.get("full_text"))
        text = max(0.0, round(1 - Levenshtein.distance(want, got) / len(want), 3))
    right = sum(f["result"] == "right" for f in fields)
    return {"text_accuracy": text, "fields": fields, "fields_right": right, "fields_checked": len(fields)}


async def _read(sid: str):
    sample = await db.handwriting.find_one({"_id": sid})
    try:
        found = await asyncio.to_thread(pages.render, await get_blob(sample["upload"]))
        straight = await asyncio.to_thread(pages.straighten, found[0][0])
        data, usage = await extract.read_page(straight)
        result = {"status": "done", "image": await put_blob(straight, f"{sid}.jpg"), "pages_in_file": len(found), "read": data, "usage": usage,
                  "score": score(sample["truth"], data), "error": None, "read_at": now()}
    except (pages.BadFile, ai.AIError) as exc:
        result = {"status": "failed", "error": str(exc)}
    except Exception as exc:
        log.exception("handwriting %s", sid)
        result = {"status": "failed", "error": f"Reading stopped: {type(exc).__name__}"}
    await db.handwriting.update_one({"_id": sid}, {"$set": result})


def _start(sid: str):
    task = asyncio.create_task(_read(sid))
    RUNNING.add(task)
    task.add_done_callback(RUNNING.discard)


def _summary(rows: list[dict]) -> dict:
    done = [r for r in rows if r["status"] == "done"]
    texts = [r["score"]["text_accuracy"] for r in done if r["score"]["text_accuracy"] is not None]
    per = {}
    for r in done:
        for f in r["score"]["fields"]:
            p = per.setdefault(f["key"], {"label": f["label"], "right": 0, "checked": 0})
            p["checked"] += 1
            p["right"] += f["result"] == "right"
    return {"papers": len(rows), "read": len(done), "text_accuracy": round(sum(texts) / len(texts), 3) if texts else None, "text_papers": len(texts),
            "fields_right": sum(p["right"] for p in per.values()), "fields_checked": sum(p["checked"] for p in per.values()), "by_field": list(per.values())}


def _out(r: dict) -> dict:
    return {"id": r.pop("_id"), **r}


@router.get("")
async def list_samples(_member: dict = Depends(current_member)):
    rows = await db.handwriting.find({"archived": {"$ne": True}}, LIST).sort("at", -1).to_list(500)
    return {"summary": _summary(rows), "samples": [_out(r) for r in rows]}


@router.post("", status_code=202)
async def add_sample(file: UploadFile = File(), note: str = Form("", max_length=200), truth_text: str = Form("", max_length=5000),
                     patient_name: str = Form("", max_length=120), admission_date: str = Form("", max_length=30), discharge_date: str = Form("", max_length=30),
                     printed_total: str = Form("", max_length=30), diagnosis: str = Form("", max_length=200), member: dict = Depends(current_member)):
    fields = {"patient_name": patient_name, "admission_date": admission_date, "discharge_date": discharge_date, "printed_total": printed_total, "diagnosis": diagnosis}
    if not truth_text.strip() and not any(v.strip() for v in fields.values()):
        raise HTTPException(422, "Type what the paper really says, or at least one value from it, so the reading can be checked")
    if printed_total.strip() and pages.read_number(printed_total.replace(" ", "")) is None:
        raise HTTPException(422, "Bill total should be a number, for example 12,500")
    await slow_down(member, "handwriting_added", 10)
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is larger than 25 MB")
    if not (data[:1024].lstrip().startswith(b"%PDF") or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] in (b"RIFF", b"II*\0", b"MM\0*")):
        raise HTTPException(415, "Upload a photo or scan: PDF, JPG, PNG, WebP or TIFF")
    sid = new_id()
    await db.handwriting.insert_one({"_id": sid, "name": file.filename or "paper", "note": note.strip(), "by": member["email"], "at": now().isoformat(), "started_at": now().isoformat(), "status": "reading",
                                     "upload": await put_blob(data, file.filename or "paper"), "truth": {"text": truth_text, "fields": {k: v.strip() for k, v in fields.items()}}})
    await audit("system", "SYSTEM", member["email"], "handwriting_added", {"sample": sid, "name": file.filename})
    _start(sid)
    return {"id": sid, "status": "reading"}


async def _sample(sid: str) -> dict:
    row = await db.handwriting.find_one({"_id": sid, "archived": {"$ne": True}}, {"usage": 0})
    if not row:
        raise HTTPException(404, "Not found")
    return row


@router.get("/{sid}")
async def get_sample(sid: str, _member: dict = Depends(current_member)):
    return _out(await _sample(sid))


@router.get("/{sid}/image")
async def sample_image(sid: str, _member: dict = Depends(current_member)):
    row = await _sample(sid)
    if not row.get("image"):
        raise HTTPException(404, "Not read yet")
    return Response(await get_blob(row["image"]), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{sid}/read-again", status_code=202)
async def read_again(sid: str, member: dict = Depends(current_member)):
    await _sample(sid)
    await slow_down(member, "handwriting_added", 10)
    stuck = (now() - timedelta(minutes=5)).isoformat()
    done = await db.handwriting.update_one({"_id": sid, "$or": [{"status": {"$ne": "reading"}}, {"started_at": {"$lt": stuck}}]},
                                           {"$set": {"status": "reading", "error": None, "started_at": now().isoformat()}})
    if not done.modified_count:
        raise HTTPException(409, "It is already being read")
    await audit("system", "SYSTEM", member["email"], "handwriting_added", {"sample": sid, "again": True})
    _start(sid)
    return {"id": sid, "status": "reading"}


@router.delete("/{sid}")
async def remove_sample(sid: str, member: dict = Depends(current_member)):
    await _sample(sid)
    await db.handwriting.update_one({"_id": sid}, {"$set": {"archived": True, "archived_by": member["email"], "archived_at": now().isoformat()}})
    await audit("system", "SYSTEM", member["email"], "handwriting_removed", {"sample": sid})
    return {"id": sid}
