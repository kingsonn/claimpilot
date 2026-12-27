"""Officer workbench API. Every route needs a signed-in officer."""
import json
import asyncio
import re
import statistics
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from . import assemble, assist, clauses, papers, pipeline, rules, scorecard, settings
from .access import current_member, require_admin
from .soap_core import core
from .store import audit, chain_ok, db, get_blob, new_id, now, only_one, put_blob

router = APIRouter(prefix="/api", dependencies=[Depends(current_member)])
LIST_FIELDS = {"claim_id": 1, "policy_number": 1, "source": 1, "status": 1, "stage": 1, "progress": 1, "received_at": 1, "ready_at": 1, "decided_at": 1, "error": 1,
               "result.decision": 1, "result.payable_amount": 1, "result.claim_type": 1, "result.billed_from_lines": 1, "result.queries": 1, "signals.flag": 1,
               "signals.title": 1, "officer": 1, "core": 1, "record.fields.patient_name.value": 1, "record.fields.hospital.value": 1,
               "record.fields.admission_date.value": 1, "record.fields.diagnosis.value": 1, "policy.plan": 1, "batch": 1, "files.name": 1, "fast_lane": 1, "version": 1, "result.reasons": 1, "missing_papers.name.en": 1, "papers_request.at": 1, "papers_request.received_at": 1}
MAX_FILE = 25 * 1024 * 1024


def out(doc: dict) -> dict:
    return {"id": doc.pop("_id"), **doc}


async def load(cid: str) -> dict:
    claim = await db.claims.find_one({"_id": cid})
    if not claim or claim.get("source") == "hook":
        raise HTTPException(404, "Claim not found")
    return claim


async def load_open(cid: str) -> dict:
    claim = await load(cid)
    if claim["status"] not in ("ready", "decided"):
        raise HTTPException(409, "This claim is still being read")
    return claim


async def slow_down(member: dict, action: str, per_minute: int = 20):
    """AI calls cost money, so one account cannot run them in a loop."""
    since = (now() - timedelta(seconds=60)).isoformat()
    if await db.audit.count_documents({"actor": member["email"], "action": action, "at": {"$gte": since}}) >= per_minute:
        raise HTTPException(429, "That is a lot of requests. Wait a minute and try again.")


async def store_files(files: list[UploadFile], taken: set[str] = frozenset()) -> list[dict]:
    if len(files) > 60:
        raise HTTPException(413, "At most 60 files per claim")
    checked, names = [], set(taken)
    for f in files:
        data = await f.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise HTTPException(413, f"{f.filename} is larger than 25 MB")
        if not (data[:1024].lstrip().startswith(b"%PDF") or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] in (b"RIFF", b"II*\0", b"MM\0*")):
            raise HTTPException(415, f"{f.filename} is not a PDF, JPG, PNG, WebP or TIFF")
        name, i = f.filename or "file", 2
        while name in names:
            name, i = f"({i}) {f.filename or 'file'}", i + 1
        names.add(name)
        checked.append((name, data))
    return [{"name": name, "blob": await put_blob(data, name)} for name, data in checked]


@router.get("/claims")
async def list_claims(view: Literal["review", "fast", "flagged", "working", "decided", "all"] = "all", q: str = "", claim_type: str = "", batch: str = "", skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    query = {"source": {"$ne": "hook"}, "superseded": {"$ne": True}}
    query |= {"review": {"status": "ready"}, "fast": {"status": "ready", "fast_lane": True}, "flagged": {"status": "ready", "result.decision": "query"}, "working": {"status": {"$in": ["queued", "processing", "failed"]}},
              "decided": {"status": "decided"}, "all": {}}[view]
    if claim_type in ("inpatient", "daycare"):
        query["result.claim_type"] = claim_type
    if batch:
        query["batch"] = batch
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{k: rx} for k in ("claim_id", "policy_number", "record.fields.patient_name.value", "record.fields.hospital.value")]
    rows = await db.claims.find(query, LIST_FIELDS).sort("received_at", 1 if view in ("review", "fast", "flagged") else -1).skip(skip).limit(limit).to_list(limit)
    return {"total": await db.claims.count_documents(query), "claims": [out(r) for r in rows]}


@router.post("/claims", status_code=202)
async def upload(claim_id: str = Form(min_length=1, max_length=60), policy_number: str = Form("", max_length=40), batch: str = Form("", pattern=r"^[A-Za-z0-9-]{0,64}$"),
                 network: Literal["yes", "no", "unknown"] = Form("unknown"), files: list[UploadFile] = File(), member: dict = Depends(current_member)):
    if await db.claims.count_documents({"scope": "desk", "claim_id": claim_id.strip(), "officer": {"$ne": None}}):
        raise HTTPException(409, "This claim number is already decided")
    saved = await store_files(files)
    claim = await pipeline.enqueue(claim_id.strip(), policy_number, "upload", saved, {"yes": True, "no": False, "unknown": None}[network], member["email"], batch or None)
    return {"id": claim["_id"]}


class ClaimNumbers(BaseModel):
    claim_ids: list[str] = Field(max_length=500)


@router.post("/claims/known")
async def known_claims(body: ClaimNumbers):
    """Lets the batch screen say what will be replaced or skipped before anything is uploaded."""
    rows = await db.claims.find({"scope": "desk", "claim_id": {"$in": body.claim_ids}, "superseded": {"$ne": True}}, {"claim_id": 1, "officer.at": 1}).to_list(1000)
    decided = {r["claim_id"] for r in rows if r.get("officer")}
    return {r["claim_id"]: "decided" if r["claim_id"] in decided else "open" for r in rows}


@router.post("/claims/{cid}/files", status_code=202)
async def add_files(cid: str, files: list[UploadFile] = File(), member: dict = Depends(current_member)):
    """Papers that arrive later. Only the new pages are read. A claim sent back for papers opens again."""
    claim = await load_open(cid)
    if claim["status"] == "decided" and claim["officer"]["decision"] != "query":
        raise HTTPException(409, "This claim is decided. Papers can be added only if it was sent back for papers.")
    if len(claim["files"]) + len(files) > 60:
        raise HTTPException(413, "At most 60 files per claim")
    saved = await store_files(files, {f["name"] for f in claim["files"]})
    change = {"files": [{**f, "done": True} for f in claim["files"]] + saved, "rendered": False, "status": "queued", "stage": "Waiting", "job": {"run_after": now(), "attempts": 0}, "officer": None}
    if claim.get("papers_request"):
        change["papers_request.received_at"] = now()
    done = await db.claims.update_one({"_id": cid, "version": claim["version"], "status": claim["status"]}, {"$set": change})
    if not done.modified_count:
        raise HTTPException(409, "Someone else changed this claim. Reload it and check.")
    await audit(cid, claim["claim_id"], member["email"], "papers_added", {"files": [f["name"] for f in saved], "reopened": claim["status"] == "decided"})
    pipeline.wake.set()
    return {"ok": True}


class PapersIn(BaseModel):
    keys: list[str] | None = Field(None, max_length=60)


@router.post("/claims/{cid}/papers-request")
async def request_papers(cid: str, body: PapersIn, member: dict = Depends(current_member)):
    claim = await load_open(cid)
    items = [x for x in claim.get("missing_papers") or [] if body.keys is None or x["key"] in body.keys]
    if not items:
        raise HTTPException(409, "No papers are missing on this claim")
    saved = {"items": items, "at": now(), "by": member["name"], "letters": [papers.request_letter(claim, items, lang) for lang in ("en", "hi")], "received_at": None}
    await db.claims.update_one({"_id": cid}, {"$set": {"papers_request": saved}})
    await audit(cid, claim["claim_id"], member["email"], "papers_requested", {"papers": [x["name"]["en"] for x in items]})
    return saved


class PolicyIn(BaseModel):
    policy_number: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9 /-]+$")


@router.patch("/claims/{cid}/policy")
async def set_policy(cid: str, body: PolicyIn, member: dict = Depends(current_member)):
    claim = await load_open(cid)
    if claim["status"] == "decided":
        raise HTTPException(409, "This claim is decided. Change the decision instead.")
    number = re.sub(r"\s", "", body.policy_number.upper())
    await db.claims.update_one({"_id": cid}, {"$set": {"policy_number": number, "policy_from": "officer", "status": "queued", "stage": "Waiting", "job": {"run_after": now(), "attempts": 0}}})
    await audit(cid, claim["claim_id"], member["email"], "policy_number_set", {"from": claim["policy_number"], "to": number})
    pipeline.wake.set()
    return {"ok": True}


@router.get("/claims/{cid}")
async def get_claim(cid: str):
    claim = await load(cid)
    pages = await db.pages.find({"claim": cid}, {"words": 0, "blob": 0}).sort("index", 1).to_list(1000)
    events = await db.audit.find({"claim": cid}, {"_id": 0}).sort("seq", 1).to_list(1000)
    claim.pop("discharge_text", None)
    plan = (claim.get("policy") or {}).get("plan")
    cited = {c: clauses.clause_text(plan, c) for c in {*claim.get("result", {}).get("clauses", []), "2.1", "3.1", "3.2", "7.4", *(x["clause"] for x in claim.get("result", {}).get("lines", []))}} if plan else {}
    if claim.get("result", {}).get("claim_type") == "daycare":
        cited["CR-2027.1"] = clauses.clause_text(plan, "CR-2027.1")
    return {**out(claim), "pages": [out(p) for p in pages], "audit": events, "audit_intact": chain_ok(events), "clause_texts": cited}


@router.get("/pages/{page_id}/image")
async def page_image(page_id: str):
    page = await db.pages.find_one({"_id": page_id}, {"blob": 1})
    if not page:
        raise HTTPException(404, "Page not found")
    return Response(await get_blob(page["blob"]), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


class FieldFix(BaseModel):
    field: str
    value: str
    reason: str = Field(min_length=5, max_length=500)


@router.patch("/claims/{cid}/fields")
async def fix_field(cid: str, body: FieldFix, member: dict = Depends(current_member)):
    claim = await load_open(cid)
    if claim["status"] == "decided":
        raise HTTPException(409, "This claim is decided. Change the decision instead.")
    value = body.value.strip()
    if body.field in ("admission_date", "discharge_date"):
        if not rules.parse_date(value):
            raise HTTPException(422, "Use a date like 2027-01-15")
        old = claim["record"]["fields"][body.field]["value"]
    elif body.field in ("patient_name", "diagnosis", "procedure", "hospital"):
        old = claim["record"]["fields"][body.field]["value"]
    elif m := re.fullmatch(r"line_(\d+)", body.field):
        if int(m[1]) >= len(claim["lines_raw"]) or not re.fullmatch(r"\d{1,8}(\.\d{1,2})?", value):
            raise HTTPException(422, "Enter an amount such as 4500")
        old = claim["lines_raw"][int(m[1])]["amount"]
    else:
        raise HTTPException(422, "This field cannot be edited")
    if not value:
        raise HTTPException(422, "Enter a value")
    before = claim["result"]
    await db.claims.update_one({"_id": cid}, {"$set": {f"corrections.{body.field}": value}})
    out = await pipeline.recompute(cid)
    if body.field in ("diagnosis", "procedure") and claim.get("policy"):
        out = await _reread_clauses(cid, claim, out)
    after = out["result"]
    await audit(cid, claim["claim_id"], member["email"], "field_corrected", {"field": body.field, "from": old, "to": value, "reason": body.reason,
                                                                          "payable_before": before["payable_amount"], "payable_after": after["payable_amount"],
                                                                          "decision_before": before["decision"], "decision_after": after["decision"],
                                                                          "claim_type_before": before.get("claim_type"), "claim_type_after": after.get("claim_type")})
    return after


async def _reread_clauses(cid: str, claim: dict, out: dict) -> dict:
    """A new diagnosis or procedure can change waiting periods and exclusions, so the old clause reading is not reused."""
    facts = assemble.facts({**out["record"], "lines": out["lines_raw"], "discharge_text": out["discharge_text"]}, None)
    try:
        interpretation, _ = await clauses.interpret(claim["policy"]["plan"], facts)
    except Exception:
        interpretation = clauses.by_rules_only(facts, "unavailable")
    await db.claims.update_one({"_id": cid}, {"$set": {"interpretation": interpretation}})
    return await pipeline.recompute(cid)


class NetworkIn(BaseModel):
    network: bool
    remember: bool = False


@router.patch("/claims/{cid}/network")
async def set_network(cid: str, body: NetworkIn, member: dict = Depends(current_member)):
    claim = await load_open(cid)
    if claim["status"] == "decided":
        raise HTTPException(409, "This claim is decided. Change the decision instead.")
    await db.claims.update_one({"_id": cid}, {"$set": {"network": body.network, "network_source": "officer"}})
    hospital = claim["record"]["fields"]["hospital"]["value"]
    if body.remember and hospital:
        await db.hospitals.update_one({"_id": pipeline.hospital_key(hospital)}, {"$set": {"name": hospital, "network": body.network, "set_by": member["email"], "set_at": now()}}, upsert=True)
    result = (await pipeline.recompute(cid))["result"]
    await audit(cid, claim["claim_id"], member["email"], "network_set", {"hospital": hospital, "network": body.network, "saved_for_hospital": body.remember, "payable_after": result["payable_amount"]})
    return result


class ClearFlag(BaseModel):
    flag: str
    reason: str = Field(min_length=10, max_length=500)


@router.post("/claims/{cid}/clear-flag")
async def clear_flag(cid: str, body: ClearFlag, member: dict = Depends(current_member)):
    claim = await load_open(cid)
    if claim["status"] == "decided" or body.flag not in [s["flag"] for s in claim["signals"]]:
        raise HTTPException(409, "This warning is not open")
    await db.claims.update_one({"_id": cid}, {"$addToSet": {"cleared_flags": body.flag}})
    result = (await pipeline.recompute(cid))["result"]
    await audit(cid, claim["claim_id"], member["email"], "flag_cleared", {"flag": body.flag, "reason": body.reason, "decision_after": result["decision"]})
    return result


class DecisionIn(BaseModel):
    action: Literal["approve", "override"]
    version: int
    decision: Literal["approve", "partial", "reject", "query"] | None = None
    payable_amount: int | None = Field(None, ge=0, le=100_000_000)
    reason: str = Field("", max_length=1000)


async def save_decision(claim: dict, *details, **more) -> dict:
    """Decisions on one policy are saved one at a time, so two of them can never spend the same sum insured."""
    async with only_one(f"policy-{claim['policy_number']}"):
        return await _save_decision(claim, *details, **more)


async def _save_decision(claim: dict, member: dict, action: str, decision: str, amount: int, reason: str, fast: bool = False) -> dict:
    """The version check means two officers can never both decide the same claim."""
    cid, r, version = claim["_id"], claim["result"], claim["version"] + 1
    if decision in ("approve", "partial"):
        used = await pipeline.left_this_year(claim, claim["record"]["fields"]["admission_date"]["value"])
        if used and amount > used[1]:
            raise HTTPException(409, f"Only ₹{rules.inr(used[1])} of the sum insured is left this policy year. Change the amount.")
    officer = {"action": action, "decision": decision, "payable_amount": amount, "reason": reason, "by": member["email"], "name": member["name"], "at": now(), "fast_lane": fast,
               "review_seconds": await scorecard.seconds_on(cid, member), "engine_decision": r["decision"], "engine_amount": r["payable_amount"], "rules_version": r["rules_version"], "approve_share_pct": r.get("approve_share_pct")}
    only = {"status": "ready", "fast_lane": True} if fast else {}
    done = await db.claims.update_one({"_id": cid, "version": claim["version"], **only}, {"$set": {"status": "decided", "officer": officer, "version": version, "decided_at": now(),
                                                                                                "core": {"state": "pending", "reference": None, "at": now()}}})
    if not done.modified_count:
        raise HTTPException(409, "Someone else changed this claim. Reload it and check.")
    await pipeline.queue_for_core(cid)
    await audit(cid, claim["claim_id"], member["email"], "decision_overridden" if action == "override" else "decision_approved",
                {"decision": decision, "payable_amount": amount, "reason": reason, "engine_decision": r["decision"], "engine_amount": r["payable_amount"], "version": version, "fast_lane": fast,
                 "rules_version": r["rules_version"], "approve_share_pct": r.get("approve_share_pct")})
    return officer


class SignOff(BaseModel):
    id: str = Field(max_length=64)
    version: int
    payable_amount: int


class SignOffs(BaseModel):
    claims: list[SignOff] = Field(min_length=1, max_length=20)


@router.post("/fast-lane/sign-off")
async def sign_off(body: SignOffs, member: dict = Depends(current_member)):
    """Accepts clean claims together. Each is checked again here, so one that changed since the list was drawn is left alone."""
    out_rows = []
    for item in {x.id: x for x in body.claims}.values():
        claim = await db.claims.find_one({"_id": item.id})
        try:
            if not claim or claim["status"] != "ready" or not claim.get("fast_lane") or claim["version"] != item.version or claim["result"]["payable_amount"] != item.payable_amount:
                raise HTTPException(409, "Changed or already decided. Open it and check.")
            await save_decision(claim, member, "approve", claim["result"]["decision"], claim["result"]["payable_amount"], "", fast=True)
            out_rows.append({"id": item.id, "ok": True})
        except HTTPException as exc:
            out_rows.append({"id": item.id, "ok": False, "claim_id": claim and claim["claim_id"], "error": exc.detail})
    return {"signed": sum(x["ok"] for x in out_rows), "results": out_rows}


@router.post("/claims/{cid}/decision")
async def decide(cid: str, body: DecisionIn, member: dict = Depends(current_member)):
    claim = await load_open(cid)
    r = claim["result"]
    if body.action == "approve":
        if claim["status"] == "decided":
            raise HTTPException(409, "Already decided")
        decision, amount = r["decision"], r["payable_amount"]
    else:
        if len(body.reason.strip()) < 10:
            raise HTTPException(422, "Write a reason of at least 10 characters")
        if body.decision is None or body.payable_amount is None:
            raise HTTPException(422, "Choose a decision and an amount")
        decision, amount = body.decision, body.payable_amount
        if (decision == "reject") != (amount == 0) and decision != "query":
            raise HTTPException(422, "A rejection pays ₹0; an approval pays more than ₹0")
        if amount > (r["billed_from_lines"] or 0):
            raise HTTPException(422, "The amount cannot be more than the bill")
    if claim["version"] != body.version:
        raise HTTPException(409, "Someone else changed this claim. Reload it and check.")
    return await save_decision(claim, member, body.action, decision, amount, body.reason.strip())


@router.post("/claims/{cid}/core-retry")
async def core_retry(cid: str, member: dict = Depends(current_member)):
    claim = await load(cid)
    row = await db.outbox.find_one({"claim": cid, "version": claim["version"]})
    if not row:
        raise HTTPException(409, "Nothing was sent for this claim yet")
    if row["state"] not in ("failed", "mismatch", "needs_check") and not row.get("last_error"):
        raise HTTPException(409, "The core system has nothing to retry for this claim")
    await db.outbox.update_one({"_id": row["_id"]}, {"$set": {"state": "sent" if row.get("reference") else "pending", "next_at": now(), "attempts": 0, "status_checks": 0}})
    await audit(cid, claim["claim_id"], member["email"], "core_check_requested")
    return {"ok": True}


@router.post("/claims/{cid}/reprocess")
async def reprocess(cid: str, member: dict = Depends(current_member)):
    claim = await load(cid)
    backup = await db.pages.count_documents({"claim": cid, "data.source": "backup"})
    if claim["status"] != "failed" and not (claim["status"] == "ready" and (backup or (claim.get("interpretation") or {}).get("manual"))):
        raise HTTPException(409, "Only a claim the AI could not read can be read again")
    if backup:
        await db.pages.update_many({"claim": cid, "data.source": "backup"}, {"$set": {"data": None}})
        await db.claims.update_one({"_id": cid}, {"$inc": {"progress.done": -backup}})
    await db.claims.update_one({"_id": cid}, {"$set": {"status": "queued", "job": {"run_after": now(), "attempts": 0}, "error": None}})
    await audit(cid, claim["claim_id"], member["email"], "reprocess_requested")
    pipeline.wake.set()
    return {"ok": True}


class ChatIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@router.get("/claims/{cid}/chat")
async def chat_history(cid: str):
    return [out(m) for m in await db.chats.find({"claim": cid}).sort("at", 1).to_list(200)]


@router.post("/claims/{cid}/chat")
async def chat(cid: str, body: ChatIn, member: dict = Depends(current_member)):
    await slow_down(member, "assistant_asked")
    claim = await load_open(cid)
    pages = await db.pages.find({"claim": cid}, {"words": 0}).sort("index", 1).to_list(1000)
    history = await db.chats.find({"claim": cid}).sort("at", -1).to_list(6)
    answer = await assist.ask(claim, pages, body.question, history[::-1])
    asked = {"_id": new_id(), "claim": cid, "role": "user", "text": body.question, "by": member["email"], "at": now()}
    reply = {"_id": new_id(), "claim": cid, "role": "assistant", "text": answer["answer"], "at": now() + timedelta(milliseconds=1), **{k: answer[k] for k in ("citations", "found", "unverified", "fallback")}}
    await db.chats.insert_many([asked, reply])
    await audit(cid, claim["claim_id"], member["email"], "assistant_asked", {"question": body.question, "answer": answer["answer"], "cost_inr": answer["usage"]["cost_inr"]})
    return out(reply)


@router.post("/claims/{cid}/letter")
async def letter(cid: str, member: dict = Depends(current_member)):
    """Always both languages, from the same result, so the two can be compared before sending."""
    await slow_down(member, "letter_drafted", 10)
    claim = await load_open(cid)
    letters = await asyncio.gather(assist.letter(claim, "en"), assist.letter(claim, "hi"))
    await audit(cid, claim["claim_id"], member["email"], "letter_drafted", {"languages": ["en", "hi"], "clauses": letters[0]["clauses"]})
    return {"letters": letters}


@router.get("/hospitals")
async def hospitals():
    return [out(h) for h in await db.hospitals.find({}).sort("name", 1).to_list(1000)]


class HospitalIn(BaseModel):
    network: bool | None


@router.patch("/hospitals/{key}")
async def set_hospital(key: str, body: HospitalIn, background: BackgroundTasks, admin: dict = Depends(require_admin)):
    h = await db.hospitals.find_one_and_update({"_id": key}, {"$set": {"network": body.network, "set_by": admin["email"], "set_at": now()}})
    if not h:
        raise HTTPException(404, "Hospital not found")
    await audit("system", "SYSTEM", admin["email"], "hospital_network_set", {"hospital": h["name"], "from": h.get("network"), "to": body.network})
    affected = await db.claims.find({"status": "ready", "network": None, "record.fields.hospital.value": h["name"]}, {"_id": 1}).to_list(5000)
    background.add_task(_recompute_all, [c["_id"] for c in affected])
    return {"updated_claims": len(affected)}


async def _recompute_all(ids: list[str]):
    for cid in ids:
        await pipeline.recompute(cid)


def _minutes(rows, a, b):
    vals = [(r[b] - r[a]).total_seconds() / 60 for r in rows if r.get(a) and r.get(b)]
    return round(statistics.median(vals), 2) if vals else None


@router.get("/metrics")
async def metrics():
    """Covers the 5,000 most recent claims."""
    rows = await db.claims.find({"source": {"$ne": "hook"}, "superseded": {"$ne": True}}, {"status": 1, "source": 1, "received_at": 1, "ready_at": 1, "decided_at": 1, "officer": 1, "usage": 1, "timing": 1,
                                                              "result.decision": 1, "result.payable_amount": 1, "result.billed_from_lines": 1, "signals.flag": 1, "core": 1}).sort("received_at", -1).to_list(5000)
    live = [r for r in rows if r["source"] != "pack"]
    decided = [r for r in rows if r["status"] == "decided"]
    costs = [r["usage"]["cost_inr"] for r in rows if r.get("usage")]
    steps = {k: round(statistics.median([r["timing"][k] for r in live if k in (r.get("timing") or {})]) / 1000, 1)
             for k in ("open_files", "read_pages", "core_policy", "second_look", "clause_reading", "rules_and_fraud", "total") if any(k in (r.get("timing") or {}) for r in live)}
    start = date.today() - timedelta(days=13)
    days = Counter(r["received_at"].date() for r in rows)
    dec = Counter(r["decided_at"].date() for r in decided)
    return {"status": Counter(r["status"] for r in rows), "engine_decisions": Counter(r["result"]["decision"] for r in rows if r.get("result")),
            "flags": Counter(s["flag"] for r in rows for s in r.get("signals", [])), "minutes_to_ready": _minutes(live, "received_at", "ready_at"),
            "hours_to_decision": round((_minutes(decided, "received_at", "decided_at") or 0) / 60, 2) if decided else None,
            "overrides": sum(1 for r in decided if r["officer"]["action"] == "override"), "decided": len(decided), "within_day": sum((r["decided_at"] - r["received_at"]) <= timedelta(days=1) for r in decided),
            "waiting": sum(r["status"] == "ready" for r in rows), "late": sum(r["status"] == "ready" and now() - r["received_at"] > timedelta(days=1) for r in rows),
            "billed": sum((r.get("result") or {}).get("billed_from_lines") or 0 for r in rows), "payable": sum((r.get("result") or {}).get("payable_amount") or 0 for r in rows),
            "cost_per_claim_inr": round(statistics.mean(costs), 2) if costs else None, "core_states": Counter(r["core"]["state"] for r in decided if r.get("core")),
            "core_session": core.stats, "step_seconds": steps,
            "days": [{"day": (start + timedelta(days=i)).isoformat(), "received": days[start + timedelta(days=i)], "decided": dec[start + timedelta(days=i)]} for i in range(14)]}


@router.get("/network")
async def fraud_network():
    rows = await db.claims.find({"source": {"$ne": "hook"}, "superseded": {"$ne": True}, "result": {"$exists": True}}, {"claim_id": 1, "policy_number": 1, "status": 1, "signals": 1, "result.payable_amount": 1, "result.billed_from_lines": 1,
                                "record.fields.hospital.value": 1, "record.fields.patient_name.value": 1, "record.bills": 1}).to_list(5000)
    groups = {}
    for r in rows:
        name = r["record"]["fields"]["hospital"]["value"] or "Unknown hospital"
        groups.setdefault(pipeline.hospital_key(name), {"name": name, "rows": []})["rows"].append(r)
    by_claim, by_policy = {r["claim_id"]: r["_id"] for r in rows}, {}
    for r in rows:
        by_policy.setdefault(r["policy_number"], []).append(r["_id"])
    nodes, links = [], []
    for key, g in groups.items():
        flagged = sum(1 for r in g["rows"] if r["signals"])
        nodes.append({"id": f"h-{key}", "kind": "hospital", "label": g["name"], "claims": len(g["rows"]), "flagged": flagged,
                      "billed": sum(r["result"]["billed_from_lines"] for r in g["rows"])})
        for r in g["rows"]:
            nodes.append({"id": r["_id"], "kind": "claim", "label": r["claim_id"], "patient": r["record"]["fields"]["patient_name"]["value"], "flags": [s["title"] for s in r["signals"]],
                          "detail": [s["detail"] for s in r["signals"]], "billed": r["result"]["billed_from_lines"], "status": r["status"]})
            links.append({"source": f"h-{key}", "target": r["_id"], "kind": "treated"})
            for other in {o for s in r["signals"] for o in s.get("other_claims", [])}:
                if other in by_claim:
                    links.append({"source": r["_id"], "target": by_claim[other], "kind": "same_bill"})
    for ids in by_policy.values():
        links += [{"source": ids[0], "target": x, "kind": "same_policy"} for x in ids[1:]]
    return {"nodes": nodes, "links": links}


class Simulation(BaseModel):
    base: Literal["dated", "2026.1", "2027.1"] = "dated"
    room_pct: float | None = Field(None, ge=0, le=20)
    smart_copay_pct: float | None = Field(None, ge=0, le=100)
    senior_copay_pct: float | None = Field(None, ge=0, le=100)
    family_room_limit: float | None = Field(None, ge=0, le=100000)
    senior_room_limit: float | None = Field(None, ge=0, le=100000)
    non_network_copay_pct: float | None = Field(None, ge=0, le=100)
    copay_cap_pct: float | None = Field(None, ge=0, le=100)
    specific_wait_months: int | None = Field(None, ge=0, le=60)
    assume_non_network: bool = False


@router.get("/simulator/defaults")
async def simulator_defaults():
    return {"room_pct": 1, "smart_copay_pct": 10, "senior_copay_pct": 20, "family_room_limit": 6000, "senior_room_limit": 5000, "non_network_copay_pct": 15, "copay_cap_pct": 30, "specific_wait_months": 24}


@router.post("/simulate")
async def simulate(body: Simulation):
    """Replays the real rules engine over stored claims with changed numbers. Nothing is saved."""
    rows = await db.claims.find({"source": {"$ne": "hook"}, "superseded": {"$ne": True}, "policy": {"$ne": None}, "result": {"$exists": True}}, {"claim_id": 1, "policy": 1, "record": 1, "lines_raw": 1, "interpretation": 1,
                                "discharge_text": 1, "effective_network": 1}).to_list(5000)
    changes = {"plans": {"SMART": {"room_pct": body.room_pct, "copay_pct": body.smart_copay_pct}, "FAMILY": {"room_limit": body.family_room_limit},
                         "SENIOR": {"room_limit": body.senior_room_limit, "copay_pct": body.senior_copay_pct}},
               **{k: getattr(body, k) for k in ("non_network_copay_pct", "copay_cap_pct", "specific_wait_months")}}
    plans, claims_out, ratio = {}, [], await settings.approve_ratio()
    for r in rows:
        record = {**r["record"], "lines": r["lines_raw"], "discharge_text": r["discharge_text"]}
        f = assemble.facts(record, r["effective_network"], r["interpretation"])
        dated = rules.ruleset_for(rules.parse_date(f["admission_date"]))
        start = dated if body.base == "dated" else next(x for x in rules.RULESETS if x.version == body.base)
        before = rules.adjudicate(f, r["policy"], dated, ratio)
        after = rules.adjudicate({**f, "network": False} if body.assume_non_network else f, r["policy"], rules.what_if(start, changes), ratio)
        p = plans.setdefault(r["policy"]["plan"], {"plan": rules.PLANS[r["policy"]["plan"]].name, "claims": 0, "before": 0, "after": 0})
        p["claims"] += 1
        p["before"] += before["payable_amount"]
        p["after"] += after["payable_amount"]
        if before["payable_amount"] != after["payable_amount"]:
            claims_out.append({"id": r["_id"], "claim_id": r["claim_id"], "plan": p["plan"], "before": before["payable_amount"], "after": after["payable_amount"], "reasons": after["reasons"]})
    claims_out.sort(key=lambda c: -abs(c["after"] - c["before"]))
    return {"claims": len(rows), "changed": len(claims_out), "before": sum(p["before"] for p in plans.values()), "after": sum(p["after"] for p in plans.values()),
            "plans": sorted(plans.values(), key=lambda p: p["plan"]), "top": claims_out[:15]}


@router.get("/evals")
async def evals():
    here = Path(__file__).parent
    if not (here / "eval_results.json").exists():
        raise HTTPException(404, "No eval run yet")
    safety = here / "safety_results.json"
    return {**json.loads((here / "eval_results.json").read_text()), "safety": json.loads(safety.read_text()) if safety.exists() else None}


@router.get("/audit")
async def audit_log(q: str = "", action: str = "", skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), _admin: dict = Depends(require_admin)):
    query = {}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"claim_id": rx}, {"actor": rx}]
    if action:
        query["action"] = action
    rows = await db.audit.find(query, {"_id": 0}).sort("at", -1).skip(skip).limit(limit).to_list(limit)
    return {"total": await db.audit.count_documents(query), "events": rows, "actions": await db.audit.distinct("action")}
