"""Claim processing: a durable Mongo queue with leases, retries and page-level checkpoints."""
import asyncio
import logging
import os
import re
import socket
import time
import uuid
from collections import Counter
from datetime import timedelta

from pymongo import ReturnDocument

from . import ai, assemble, clauses, download, extract, fallback, fastlane, fraud, pages as page_tools, rules
from . import papers, settings
from .soap_core import CoreFault, core
from .store import audit, db, get_blob, new_id, now, put_blob

log = logging.getLogger("copilot.pipeline")
MAX_ATTEMPTS = 4
LEASE = timedelta(seconds=90)
WORKER = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
wake = asyncio.Event()


def hospital_key(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def scope(source):
    return source if source in ("hook", "pack") else "desk"


async def enqueue(claim_id: str, policy_number: str, source: str, files: list[dict], network=None, actor="system", batch: str | None = None) -> dict:
    """files: [{name, blob}] for uploads or [{name, url}] for the test hook."""
    # A claim sent again keeps its first arrival time, so it is never called a copy of a claim that came later.
    earlier = await db.claims.find_one({"scope": scope(source), "claim_id": claim_id}, {"received_at": 1}, sort=[("received_at", 1)])
    claim = {"_id": new_id(), "claim_id": claim_id, "first_received_at": earlier["received_at"] if earlier else now(), "policy_number": policy_number.strip().upper(), "source": source, "scope": scope(source), "files": files,
             "network": network, "network_source": "claim" if network is not None else None, "status": "queued", "stage": "Waiting",
             "progress": {"done": 0, "total": 0}, "received_at": now(), "job": {"run_after": now(), "attempts": 0}, "corrections": {},
             "version": 0, "superseded": False, "batch": batch}
    await db.claims.update_many({"scope": scope(source), "claim_id": claim_id, "officer": None}, {"$set": {"superseded": True}})
    await db.claims.insert_one(claim)
    await audit(claim["_id"], claim_id, actor, "claim_received", {"files": [f["name"] for f in files], "source": source, "extraction": "live", "network": network})
    wake.set()
    return claim


async def _lease() -> dict | None:
    t = now()
    return await db.claims.find_one_and_update(
        {"$or": [{"status": "queued", "job.run_after": {"$lte": t}}, {"status": "processing", "job.lease_until": {"$lt": t}}]},
        {"$set": {"status": "processing", "job.lease_until": t + LEASE, "job.worker": WORKER, "started_at": t}, "$inc": {"job.attempts": 1}},
        sort=[("received_at", 1)], return_document=ReturnDocument.AFTER)


async def _heartbeat(cid: str):
    while True:
        await asyncio.sleep(25)
        await db.claims.update_one({"_id": cid, "job.worker": WORKER}, {"$set": {"job.lease_until": now() + LEASE}})


async def worker():
    while True:
        try:
            claim = await _lease()
        except Exception:
            log.exception("queue read failed")
            await asyncio.sleep(3)
            continue
        if claim is None:
            wake.clear()
            try:
                await asyncio.wait_for(wake.wait(), 1.5)
            except asyncio.TimeoutError:
                pass
            continue
        beat = asyncio.create_task(_heartbeat(claim["_id"]))
        try:
            await process(claim)
        except asyncio.CancelledError:
            await db.claims.update_one({"_id": claim["_id"], "status": "processing", "job.worker": WORKER}, {"$set": {"status": "queued", "job.run_after": now()}, "$inc": {"job.attempts": -1}})
            raise
        except Exception as exc:
            await _failed(claim, exc)
        finally:
            beat.cancel()


async def _failed(claim: dict, exc: Exception):
    log.exception("claim %s failed", claim["claim_id"])
    attempts, final = claim["job"]["attempts"], isinstance(exc, (page_tools.BadFile, download.Refused))
    message = str(exc)[:300] if isinstance(exc, (page_tools.BadFile, download.Refused, ai.AIError, CoreFault)) else "Unexpected processing error"
    mine = {"_id": claim["_id"], "status": "processing", "job.worker": WORKER}
    if final or attempts >= MAX_ATTEMPTS:
        await db.claims.update_one(mine, {"$set": {"status": "failed", "stage": "Failed", "error": message, "failed_at": now()}})
        await audit(claim["_id"], claim["claim_id"], "system", "processing_failed", {"error": message, "attempts": attempts})
        return
    wait = 5 * 2 ** (attempts - 1)
    await db.claims.update_one(mine, {"$set": {"status": "queued", "stage": f"Retrying in {wait}s", "error": message,
                                                               "job.run_after": now() + timedelta(seconds=wait)}})
    await audit(claim["_id"], claim["claim_id"], "system", "processing_retry", {"error": message, "attempt": attempts, "wait_seconds": wait})


async def _stage(cid: str, stage: str):
    await db.claims.update_one({"_id": cid}, {"$set": {"stage": stage}})


async def _render(claim: dict) -> tuple[list[dict], list[str]]:
    """One page row per page image. Skipped on retry when it already happened."""
    if claim.get("rendered"):
        return await db.pages.find({"claim": claim["_id"]}).sort("index", 1).to_list(1000), claim.get("bad_files", [])
    rows = await db.pages.find({"claim": claim["_id"], "file": {"$in": [f["name"] for f in claim["files"] if f.get("done")]}}).sort("index", 1).to_list(1000)
    kept, bad = len(rows), list(claim.get("bad_files", [])) if any(f.get("done") for f in claim["files"]) else []

    async def load(f):
        t = time.monotonic()
        data = await (get_blob(f["blob"]) if f.get("blob") else download.fetch(f["url"]))
        claim["_fetch_ms"] = max(claim.get("_fetch_ms", 0), int((time.monotonic() - t) * 1000))
        try:
            return f, await asyncio.to_thread(page_tools.render, data)
        except page_tools.BadFile:
            return f, None
    for f, rendered in await asyncio.gather(*[load(f) for f in claim["files"] if not f.get("done")]):
        if rendered is None:
            bad.append(f["name"])
            continue
        for i, (jpeg, w, h) in enumerate(rendered):
            rows.append({"_id": f"{claim['_id']}-{len(rows)}", "claim": claim["_id"], "index": len(rows), "file": f["name"], "page_in_file": i, "width": w, "height": h,
                         "blob": await put_blob(jpeg, f"{claim['claim_id']}-{len(rows)}.jpg"), "data": None})
    if not rows:
        raise page_tools.BadFile("None of the files could be opened as a PDF or image")
    await asyncio.gather(*[db.pages.replace_one({"_id": r["_id"]}, r, upsert=True) for r in rows[kept:]])
    await db.claims.update_one({"_id": claim["_id"]}, {"$set": {"rendered": True, "bad_files": bad, "progress": {"done": sum(bool(r["data"]) for r in rows), "total": len(rows)}}})
    return rows, bad


def _give_up(claim: dict, exc: ai.AIError) -> bool:
    """Short outages are waited out. After that, or when the AI refuses, plain code takes over so the claim still reaches an officer."""
    attempts = claim["job"]["attempts"]
    return not exc.retryable or exc.blocked or attempts >= MAX_ATTEMPTS or (attempts >= 3 and not exc.throttled)


def policy_on_papers(rows: list[dict]) -> str:
    found = Counter(re.sub(r"\W", "", p["data"]["policy_number"].upper()) for p in rows if p["data"]["policy_number"])
    return found.most_common(1)[0][0] if found else ""


async def _read(claim: dict, page: dict):
    if page.get("data"):
        return
    jpeg = await get_blob(page["blob"])

    straight = await asyncio.to_thread(page_tools.straighten, jpeg)
    blob = page["blob"] if straight is jpeg else await put_blob(straight, f"{page['_id']}.jpg")
    data, usage, words = None, {"model": "backup reader", "tokens_in": 0, "tokens_out": 0, "cost_inr": 0, "ms": 0}, None
    try:
        data, usage = await extract.read_page(straight)
    except ai.AIError as exc:
        if not _give_up(claim, exc):
            raise
        words = await asyncio.to_thread(page_tools.read_words, straight)
        data = fallback.read_page(words, "blocked" if exc.blocked else "unavailable")
        await audit(claim["_id"], claim["claim_id"], "system", "backup_reader_used", {"page": page["index"] + 1, "why": str(exc)})
    t = time.monotonic()
    if words is None:
        words = await asyncio.to_thread(page_tools.read_words, straight) if page_tools.needs_positions(data) else []
    ocr_ms = int((time.monotonic() - t) * 1000)
    update = {"words": words, "data": data, "usage": usage, "ocr_ms": ocr_ms, "blob": blob}
    page.update(update)
    await db.pages.update_one({"_id": page["_id"]}, {"$set": update})
    await db.claims.update_one({"_id": claim["_id"]}, {"$inc": {"progress.done": 1}})


async def get_policy(number: str) -> dict | None:
    cached = await db.policies.find_one({"_id": number})
    if cached and now() - cached["fetched_at"] < timedelta(hours=6):
        return cached["policy"]
    try:
        policy = await core.get_policy(number)
    except CoreFault as fault:
        if fault.code == "POLICY_NOT_FOUND":
            return None
        raise
    await db.policies.replace_one({"_id": number}, {"policy": policy, "fetched_at": now()}, upsert=True)
    return policy


async def _second_look(record: dict, rows: list[dict]) -> list[dict]:
    """Before accusing a bill of a wrong total, a stronger model in the same region reads that page again."""
    used = []
    for bill in record["bills"]:
        if not assemble.total_is_off(bill):
            continue
        for page in [p for p in rows if p["index"] in bill["pages"]]:
            if page["data"].get("source") == "backup":
                continue
            try:
                data, usage = await extract.read_page(await get_blob(page["blob"]), ai.reasoning_model())
            except ai.AIError:
                continue
            used.append(usage)
            before, page["data"] = page["data"], data
            views = _views(rows)
            if not assemble.reread_helps(views, next(i for i, v in enumerate(views) if v["_id"] == page["_id"]), before):
                page["data"] = before
            else:
                await db.pages.update_one({"_id": page["_id"]}, {"$set": {"data": data, "reread": True}})
    return used + await _dates_again(rows)


async def _dates_again(rows: list[dict]) -> list[dict]:
    """One misread digit must not look like fraud. A new reading counts only when it matches another document."""
    used = []
    for page, others in assemble.odd_dates(rows):
        try:
            data, usage = await extract.read_page(await get_blob(page["blob"]), ai.reasoning_model())
        except ai.AIError:
            continue
        used.append(usage)
        if assemble.dates_of({"data": data}) in others:
            page["data"].update({k: data[k] for k in ("admission_date", "discharge_date", "bill_date")})
            await db.pages.update_one({"_id": page["_id"]}, {"$set": {"data": page["data"], "reread": True}})
    return used


def _views(rows: list[dict]) -> list[dict]:
    return [{**p, "id": p["_id"]} for p in rows]


async def process(claim: dict):
    cid, t0, timing = claim["_id"], time.monotonic(), {}

    def lap(name):
        nonlocal t0
        timing[name] = int((time.monotonic() - t0) * 1000)
        t0 = time.monotonic()

    await _stage(cid, "Opening files")
    rows, _ = await _render(claim)
    lap("open_files")
    await _stage(cid, "Reading pages")
    async def timed_policy(number):
        t = time.monotonic()
        try:
            return await get_policy(number)
        finally:
            timing["policy_fetch_parallel"] = int((time.monotonic() - t) * 1000)
    policy_task = asyncio.create_task(timed_policy(claim["policy_number"])) if claim["policy_number"] else None
    reads = await asyncio.gather(*[_read(claim, p) for p in rows], return_exceptions=True)
    lap("read_pages")
    policy = (await asyncio.gather(policy_task, return_exceptions=True))[0] if policy_task else None
    for outcome in [*reads, policy]:
        if isinstance(outcome, BaseException):
            raise outcome
    if policy_task is None and (number := policy_on_papers(rows)):
        await db.claims.update_one({"_id": cid}, {"$set": {"policy_number": number, "policy_from": "papers"}})
        claim["policy_number"], policy = number, await get_policy(number)
    lap("core_policy")
    record = assemble.assemble(_views(rows))
    extra = await _second_look(record, rows)
    if extra:
        record = assemble.assemble(_views(rows))
    lap("second_look")
    await _stage(cid, "Applying policy")
    interpretation, usage = None, None
    if policy:
        facts = assemble.facts(record, None)
        try:
            interpretation, usage = await clauses.interpret(policy["plan"], facts)
        except ai.AIError as exc:
            if not _give_up(claim, exc):
                raise
            interpretation = clauses.by_rules_only(facts, "blocked" if exc.blocked else "unavailable")
    lap("clause_reading")
    usages = [p["usage"] for p in rows if p.get("usage")] + extra + ([usage] if usage else [])
    await db.claims.update_one({"_id": cid}, {"$set": {
        "policy": policy, "interpretation": interpretation,
        "usage": {"cost_inr": round(sum(u["cost_inr"] for u in usages), 3), "calls": len(usages),
                  "tokens_in": sum(u["tokens_in"] for u in usages), "tokens_out": sum(u["tokens_out"] for u in usages)}}})
    await db.bill_index.update_many({"claim": cid}, {"$set": {"active": False}})
    index = [{"_id": f"{cid}-{i}", "scope": claim.get("scope"), "active": True, "claim": cid, "claim_id": claim["claim_id"], "received_at": first_seen(claim), "hospital": b["hospital"],
              **assemble.index_row(b)} for i, b in enumerate(record["bills"])]
    for row in index:
        await db.bill_index.replace_one({"_id": row["_id"]}, row, upsert=True)
    await db.bill_index.update_many({"scope": claim.get("scope"), "claim_id": claim["claim_id"], "claim": {"$ne": cid}}, {"$set": {"active": False}})
    result = await recompute(cid)
    lap("rules_and_fraud")
    timing["download_parallel"] = claim.pop("_fetch_ms", 0)
    timing["total"] = sum(v for k, v in timing.items() if not k.endswith("_parallel"))
    done = await db.claims.update_one({"_id": cid, "status": "processing", "job.worker": WORKER}, {"$set": {"status": "ready", "stage": "Ready", "ready_at": now(), "timing": timing, "error": None}})
    if not done.modified_count:
        return  # another worker took over while this one was stuck, and it reports the result
    await audit(cid, claim["claim_id"], "system", "adjudicated", {k: result["result"].get(k) for k in ("decision", "payable_amount", "claim_type", "rules_version", "approve_share_pct", "eligibility_checks", "reasons", "clauses", "queries")}
                | {"fraud_flags": [s["flag"] for s in result["signals"]]})
    for later in await _matches(claim, record, later=True):
        if await db.claims.count_documents({"_id": later["claim"], "status": "ready"}):
            await recompute(later["claim"])


def first_seen(claim: dict):
    return claim.get("first_received_at") or claim["received_at"]


async def _matches(claim: dict, record: dict, later=False) -> list[dict]:
    keys = [k for k in {b["bill_key"] for b in record["bills"]} if k]
    prints = [k for k in {b["fingerprint"] for b in record["bills"]} if k]
    if not keys and not prints:
        return []
    return await db.bill_index.find({"scope": claim.get("scope"), "active": True, "claim_id": {"$ne": claim["claim_id"]}, "received_at": {"$gt" if later else "$lt": first_seen(claim)},
                                     "$or": [{"bill_key": {"$in": keys}}, {"fingerprint": {"$in": prints}}]}, {"_id": 0}).to_list(20)


def _apply_corrections(record: dict, corrections: dict):
    for name, value in corrections.items():
        if name.startswith("line_"):
            line = record["lines"][int(name[5:])]
            line.update(amount=float(value), verified=True)
        else:
            record["fields"][name] = {**record["fields"][name], "value": value, "corrected": True, "inferred": None, "confidence": 1}
    if any(k.startswith("line_") for k in corrections):
        for b in record["bills"]:
            b["line_sum"] = round(sum(x["amount"] for x in b["lines"]), 2)
        record["fields"]["total_billed"].update(value=round(sum(b["line_sum"] for b in record["bills"]), 2), corrected=True)


def _ask_officer(result: dict, record: dict, rows: list[dict], claim: dict):
    """Anything the AI could not do, or where two readings disagree, stops an automatic suggestion."""
    asks = []
    for why, text in (("unavailable", "the AI was not available"), ("blocked", "the AI refused to read it")):
        if backup := [str(p["index"] + 1) for p in rows if p["data"].get("backup_reason") == why]:
            asks.append(f"Page {', '.join(backup)} was read by the backup reader because {text}. Check the values on the page")
    unsure = assemble.doubtful(record)
    if unsure:
        asks.append(f"Two readings do not agree on: {', '.join(unsure[:4])}. Correct or confirm the amount")
    if (claim.get("interpretation") or {}).get("manual"):
        asks.append("The AI did not check the policy wording. Check the diagnosis against clause 3.2 and the items against clause 5.1")
    for bill in record["bills"]:
        for kind, amount in bill["adjusted"].items():
            if kind != "advance":
                asks.append(f"The bill shows a {'discount' if kind == 'discount' else 'tax charge'} of ₹{rules.inr(amount)}. {'Its share was taken off' if kind == 'discount' else 'The policy does not mention it'}, so check the amount to pay")
    if asks:
        result["queries"] += asks
        result["decision"] = "query"


def policy_year(start, day) -> tuple | None:
    """First and last day of the policy year that contains this day."""
    if not start or not day or day < start:
        return None
    years = day.year - start.year - ((day.month, day.day) < (start.month, start.day))
    return rules.add_months(start, 12 * years), rules.add_months(start, 12 * (years + 1))


async def left_this_year(claim: dict, admission) -> tuple[float, float] | None:
    """Clause 1.3 limits a whole policy year, so what was already paid on this policy counts. (paid, left)"""
    policy = claim.get("policy")
    year = policy_year(rules.parse_date(policy["start_date"]), rules.parse_date(admission)) if policy else None
    if not year:
        return None
    others = await db.claims.find({"scope": claim.get("scope"), "policy_number": claim["policy_number"], "status": "decided", "superseded": {"$ne": True}, "claim_id": {"$ne": claim["claim_id"]}, "officer.decision": {"$in": ["approve", "partial"]}},
                                  {"officer.payable_amount": 1, "record.fields.admission_date.value": 1}).to_list(1000)
    paid = sum(o["officer"]["payable_amount"] for o in others if (d := rules.parse_date(o["record"]["fields"]["admission_date"]["value"])) and year[0] <= d < year[1])
    return paid, max(policy["sum_insured"] - paid, 0)


async def recompute(cid: str) -> dict:
    """Rules and fraud from stored readings. No AI call, so it is instant and repeatable."""
    claim = await db.claims.find_one({"_id": cid})
    rows = _views(await db.pages.find({"claim": cid}).sort("index", 1).to_list(1000))
    record = assemble.assemble(rows)
    _apply_corrections(record, claim["corrections"])
    network, source = claim.get("network"), claim.get("network_source")
    hospital = record["fields"]["hospital"]["value"]
    if network is None and hospital:
        await db.hospitals.update_one({"_id": hospital_key(hospital)}, {"$setOnInsert": {"name": hospital, "network": None}}, upsert=True)
        known = await db.hospitals.find_one({"_id": hospital_key(hospital)})
        network, source = known["network"], "hospital" if known["network"] is not None else None
    policy = claim.get("policy")
    signals, advice = fraud.detect(record, rows, policy, await _matches(claim, record))
    if claim.get("policy_from") == "papers":
        advice.append(f"The policy number {claim['policy_number']} was read from the papers. Nobody typed it in.")
    if claim.get("bad_files"):
        advice.append(f"Could not open: {', '.join(claim['bad_files'])}")
    cleared = [s for s in signals if s["flag"] in claim.get("cleared_flags", [])]
    signals = [s for s in signals if s not in cleared]
    if policy:
        result = rules.adjudicate(assemble.facts(record, network, claim.get("interpretation")), policy, approve_ratio=await settings.approve_ratio())
    else:
        result = {"rules_version": None, "claim_type": "inpatient", "decision": "query", "payable_amount": 0, "lines": [], "steps": [], "clauses": [],
                  "billed_from_lines": record["fields"]["total_billed"]["value"] or 0, "copay": None, "age_at_admission": None, "notes": [],
                  "reasons": [], "queries": [f"Policy {claim['policy_number']} was not found in the core system" if claim["policy_number"] else "No policy number was found on the papers"]}
    _ask_officer(result, record, rows, claim)
    used = await left_this_year(claim, record["fields"]["admission_date"]["value"])
    if used and used[0]:
        advice.append(f"₹{rules.inr(used[0])} was already paid on this policy in the same policy year. ₹{rules.inr(used[1])} of the sum insured is left (clause 1.3).")
        if result["payable_amount"] > used[1]:
            result["queries"].append(f"Only ₹{rules.inr(used[1])} of the sum insured is left this policy year (clause 1.3)")
            result["decision"] = "query"
    if signals:
        result["decision"] = "query"
        result["clauses"] = sorted({*result["clauses"], "7.4"})
        result["reasons"] = [f"{s['title']} (clause 7.4)" for s in signals] + result["reasons"]
    if claim.get("bad_files") and not result["queries"]:
        result["queries"].append("Some files could not be opened")
        result["decision"] = "query"
    record["pages"] = None
    out = {"result": result, "signals": signals, "cleared_signals": cleared, "advice": advice, "effective_network": network, "network_from": source,
           "record": {k: record[k] for k in ("fields", "bills", "repeated_pages", "is_accident")}, "lines_raw": record["lines"],
           "discharge_text": record["discharge_text"], "missing_papers": papers.missing({"result": result, "signals": signals, "bad_files": claim.get("bad_files")}, rows)}
    out["fast_lane_blocks"] = fastlane.blocks(claim, out, rows)
    out["fast_lane"] = not out["fast_lane_blocks"]
    await db.claims.update_one({"_id": cid}, {"$set": out})
    return out


async def queue_for_core(cid: str):
    """RequestId is fixed per decision version, so running this twice still means one submission."""
    c = await db.claims.find_one({"_id": cid})
    o = c["officer"]
    remarks = o["reason"] if o["action"] == "override" else "; ".join(c["result"]["reasons"] + c["result"]["queries"])
    row = {"claim": cid, "claim_id": c["claim_id"], "version": c["version"], "decision": o["decision"], "amount": o["payable_amount"], "remarks": remarks,
           "state": "pending", "attempts": 0, "next_at": now(), "created_at": now()}
    await db.outbox.update_one({"_id": f"{cid}-v{c['version']}"}, {"$setOnInsert": row}, upsert=True)


async def rescue_decisions():
    """Covers a crash between saving a decision and queueing it for the core."""
    stuck = await db.claims.find({"status": "decided", "core.state": "pending", "decided_at": {"$lt": now() - timedelta(seconds=60)}}, {"_id": 1}).to_list(100)
    for c in stuck:
        await queue_for_core(c["_id"])


async def push_due():
    """Outbox: every officer decision reaches the core exactly once, then is read back and compared."""
    t = now()
    item = await db.outbox.find_one_and_update({"state": {"$in": ["pending", "sent"]}, "next_at": {"$lte": t}},
                                               {"$set": {"next_at": t + timedelta(seconds=120)}, "$inc": {"attempts": 1}}, sort=[("next_at", 1)],
                                               return_document=ReturnDocument.AFTER)
    if not item:
        return False
    newest = await db.outbox.find_one({"claim": item["claim"]}, sort=[("version", -1)])
    if newest["_id"] != item["_id"]:
        await db.outbox.update_one({"_id": item["_id"]}, {"$set": {"state": "superseded"}})
        return True
    try:
        if item["state"] == "pending":
            sent = await core.submit(item["claim_id"], item["decision"], item["amount"], item["remarks"], item["_id"])
            await db.outbox.update_one({"_id": item["_id"]}, {"$set": {"state": "sent", "next_at": now(), "reference": sent["reference"], "core_status": sent["status"]}})
            await _core_state(item, "sent", sent["reference"])
            await audit(item["claim"], item["claim_id"], "system", "core_submitted", {"reference": sent["reference"], "request_id": item["_id"], "status": sent["status"]})
            return True
        live = await core.status(item["claim_id"])
        state, why = reconcile(item, live)
        if state == "sent":
            waits = item.get("status_checks", 0) + 1
            stuck = waits >= 10
            await db.outbox.update_one({"_id": item["_id"]}, {"$set": {"state": "needs_check" if stuck else "sent", "core_status": live["status"], "core_reply": live, "status_checks": waits,
                                                                      "next_at": now() + timedelta(seconds=min(15 * 2 ** waits, 1800)), "why": why},
                                                             "$inc": {"attempts": -1}})  # a "still working" answer is not a failed try
            await _core_state(item, "needs_check" if stuck else "processing", item["reference"])
            if stuck:
                await audit(item["claim"], item["claim_id"], "system", "core_needs_check", {**live, "why": why})
            return True
        await db.outbox.update_one({"_id": item["_id"]}, {"$set": {"state": state, "core_status": live["status"], "core_reply": live, "why": why}})
        await _core_state(item, state, item["reference"])
        await audit(item["claim"], item["claim_id"], "system", {"reconciled": "core_reconciled", "mismatch": "core_mismatch"}.get(state, "core_needs_check"), {**live, "why": why})
    except CoreFault as fault:
        dead = fault.code == "INVALID_REQUEST" or item["attempts"] >= 12
        await db.outbox.update_one({"_id": item["_id"]}, {"$set": {"last_error": fault.code, "next_at": now() + timedelta(seconds=min(10 * 2 ** item["attempts"], 1800)),
                                                                  **({"state": "failed"} if dead else {})}})
        await _core_state(item, "failed" if dead else "retrying", item.get("reference"))
        await audit(item["claim"], item["claim_id"], "system", "core_error", {"code": fault.code, "attempt": item["attempts"]})
    return True


CORE_WORKING = {"RECEIVED", "PENDING", "QUEUED", "PROCESSING", "IN_PROGRESS", "SUBMITTED", "ACCEPTED"}
CORE_GENERIC_DONE = {"DECIDED", "CLOSED", "COMPLETED"}  # the sandbox answers DECIDED for every decision
CORE_SAYS = {"APPROVED": {"approve"}, "APPROVE": {"approve"}, "PARTIAL": {"partial"}, "PARTIALLY_APPROVED": {"partial"},
             "REJECTED": {"reject"}, "REJECT": {"reject"}, "DENIED": {"reject"}, "DECLINED": {"reject"},
             "QUERY": {"query"}, "QUERIED": {"query"}, "ON_HOLD": {"query"}, "PAID": {"approve", "partial"}, "SETTLED": {"approve", "partial"}}


def reconcile(item: dict, live: dict) -> tuple[str, str]:
    """reconciled only when the core has finished, shows our reference and amount, and any decision its status states is ours."""
    status = (live.get("status") or "").upper()
    if status in CORE_WORKING:
        return "sent", f"Core status {status}: still working"
    if live.get("reference") != item["reference"]:
        return "mismatch", f"Core shows reference {live.get('reference')}, we sent {item['reference']}"
    if live.get("payable_amount") is None or abs(float(live["payable_amount"]) - float(item["amount"])) > 0.5:
        return "mismatch", f"Core shows ₹{live.get('payable_amount')}, we sent ₹{item['amount']}"
    if status in CORE_SAYS:
        if item.get("decision") not in CORE_SAYS[status]:
            return "mismatch", f"Core status {status} contradicts our decision {item.get('decision')}"
    elif status not in CORE_GENERIC_DONE:
        return "needs_check", f"Core answered an unknown status {status or 'none'}"
    return "reconciled", f"Core status {status}, reference, amount and decision agree"


async def _core_state(item: dict, state: str, reference):
    await db.claims.update_one({"_id": item["claim"], "version": item["version"]}, {"$set": {"core": {"state": state, "reference": reference, "at": now()}}})


async def outbox_worker():
    rescued = 0.0
    while True:
        try:
            if time.monotonic() - rescued > 60:
                rescued = time.monotonic()
                await rescue_decisions()
            busy = await push_due()
        except Exception:
            log.exception("outbox failed")
            busy = False
        await asyncio.sleep(0.2 if busy else 2)


async def presence(slots: int):
    """Lets the health check see which worker processes are alive."""
    while True:
        try:
            await db.workers.update_one({"_id": WORKER}, {"$set": {"at": now(), "slots": slots}}, upsert=True)
        except Exception:
            log.exception("presence failed")
        await asyncio.sleep(15)


def start() -> list[asyncio.Task]:
    slots = int(os.environ["WORKER_CONCURRENCY"])
    return [asyncio.create_task(worker()) for _ in range(slots)] + [asyncio.create_task(outbox_worker()), asyncio.create_task(presence(slots))]
