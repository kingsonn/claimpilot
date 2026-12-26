"""A short start-of-day summary for the signed-in officer. Plain counts from the database, no AI."""
from datetime import timedelta

from fastapi import APIRouter, Depends

from .access import current_member
from .store import db, now

router = APIRouter(prefix="/api")
TURNAROUND = timedelta(days=4)
SOON = timedelta(hours=24)
SHOW = 5
FIELDS = {"claim_id": 1, "status": 1, "received_at": 1, "first_received_at": 1, "result.decision": 1, "result.payable_amount": 1, "result.queries": 1,
          "signals.title": 1, "fast_lane": 1, "papers_request.received_at": 1, "papers_request.at": 1, "record.fields.patient_name.value": 1, "error": 1}


def _row(c: dict, t) -> dict:
    due = (c.get("first_received_at") or c["received_at"]) + TURNAROUND
    return {"id": c["_id"], "claim_id": c["claim_id"], "status": c["status"], "patient": ((c.get("record") or {}).get("fields") or {}).get("patient_name", {}).get("value"),
            "payable_amount": (c.get("result") or {}).get("payable_amount"), "fast": bool(c.get("fast_lane")), "due_at": due.isoformat(), "hours_left": round((due - t).total_seconds() / 3600, 1),
            "why": ", ".join(s["title"] for s in c.get("signals") or []) or ((c.get("result") or {}).get("queries") or [None])[0] or c.get("error")}


@router.get("/briefing")
async def briefing(member: dict = Depends(current_member)):
    t = now()
    rows = await db.claims.find({"superseded": {"$ne": True}, "status": {"$in": ["queued", "processing", "ready", "failed"]}}, FIELDS).to_list(20000)
    waiting = {c["_id"] for c in rows if (c.get("papers_request") or {}).get("at") and not c["papers_request"].get("received_at")}
    every = [_row(c, t) for c in rows]
    live = [r for r in every if r["id"] not in waiting]
    flagged = {c["_id"] for c in rows if c.get("signals") or c["status"] == "failed"}
    urgent = sorted([r for r in live if r["hours_left"] < 0 or r["id"] in flagged], key=lambda r: r["hours_left"])
    soon = sorted([r for r in live if 0 <= r["hours_left"] <= SOON.total_seconds() / 3600 and r["id"] not in flagged], key=lambda r: r["hours_left"])
    quick = [r for r in every if r["status"] == "ready" and r["fast"]]
    opened = {x["claim"] for x in await db.reviews.find({"by": member["email"]}, {"claim": 1}).to_list(20000)}
    mine = [r for r in live if r["status"] == "ready" and r["id"] in opened]
    since = t - timedelta(hours=24)
    decided = await db.claims.count_documents({"status": "decided", "officer.by": member["email"], "decided_at": {"$gte": since}})
    return {"name": member["name"], "at": t.isoformat(), "open": len(rows), "decided_last_day": decided, "waiting_for_papers": len(waiting),
            "urgent": {"count": len(urgent), "overdue": sum(r["hours_left"] < 0 for r in urgent), "claims": urgent[:SHOW]},
            "quick": {"count": len(quick), "amount": sum(r["payable_amount"] or 0 for r in quick), "claims": quick[:SHOW]},
            "due_soon": {"count": len(soon), "claims": soon[:SHOW]}, "mine": {"count": len(mine), "claims": mine[:SHOW]},
            "rule": "Due 4 days after the claim was first received. Claims waiting for papers are left out of urgent and due."}
