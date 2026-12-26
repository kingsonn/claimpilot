"""Pilot scorecard: agreement and hands-on time per officer. Officers see only their own row."""
import statistics
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .access import IN_ENV, current_member, require_admin
from .store import audit, db, now

router = APIRouter(prefix="/api")
PILOT_SIZE = 5
BEAT = timedelta(seconds=20)


@router.post("/claims/{cid}/seen", status_code=204)
async def seen(cid: str, member: dict = Depends(current_member)):
    """Sent every 15 seconds while the claim is open and visible, so a forgotten tab adds nothing."""
    claim = await db.claims.find_one({"_id": cid, "status": "ready"}, {"claim_id": 1})
    if not claim:
        return
    t = now()
    gap = {"$subtract": [t, {"$ifNull": ["$last", t]}]}
    step = {"$cond": [{"$lte": [gap, BEAT / timedelta(milliseconds=1) * 2]}, {"$divide": [{"$min": [gap, BEAT / timedelta(milliseconds=1)]}, 1000]}, 0]}
    first = await db.reviews.update_one({"_id": f"{cid}:{member['user_id']}"}, [{"$set": {"claim": cid, "by": member["email"], "last": t, "seconds": {"$add": [{"$ifNull": ["$seconds", 0]}, step]}}}], upsert=True)
    if first.upserted_id:
        await audit(cid, claim["claim_id"], member["email"], "claim_opened")


async def seconds_on(cid: str, member: dict) -> int | None:
    row = await db.reviews.find_one({"_id": f"{cid}:{member['user_id']}"})
    return round(row["seconds"]) if row and row["seconds"] >= 1 else None


def summarise(claims: list[dict], manual_minutes: float | None) -> dict:
    n, agreed = len(claims), sum(c["officer"]["action"] == "approve" and not c.get("corrections") and not c.get("cleared_flags") for c in claims)
    timed = [c["officer"]["review_seconds"] for c in claims if c["officer"].get("review_seconds")]
    return {"decided": n, "agreed": agreed, "agreement": round(agreed / n, 4) if n else None, "changed": sum(c["officer"]["action"] == "override" for c in claims),
            "readings_fixed": sum(bool(c.get("corrections")) for c in claims), "warnings_cleared": sum(bool(c.get("cleared_flags")) for c in claims),
            "timed": len(timed), "median_minutes": round(statistics.median(timed) / 60, 1) if timed else None,
            "saved_minutes": round(len(timed) * manual_minutes - sum(timed) / 60, 1) if timed and manual_minutes else None}


@router.get("/scorecard")
async def scorecard(member: dict = Depends(current_member)):
    admin = member["role"] == "admin"
    people = await db.users.find({"pilot": True, **IN_ENV}, {"_id": 0}).to_list(100)
    pilot = bool(people)
    query = {"superseded": {"$ne": True}, "status": "decided"}
    if not admin:
        query["officer.by"], people = member["email"], [member]
    elif pilot:
        query["officer.by"] = {"$in": [p["email"] for p in people]}
    rows = await db.claims.find(query, {"claim_id": 1, "officer": 1, "corrections": 1, "cleared_flags": 1, "decided_at": 1}).sort("decided_at", -1).to_list(5000)
    if admin and not pilot:
        people = list({r["officer"]["by"]: {"email": r["officer"]["by"], "name": r["officer"]["name"]} for r in rows}.values())
    settings = await db.settings.find_one({"_id": "pilot"}) or {}
    minutes = settings.get("manual_minutes")
    changes = [{"id": r["_id"], "claim_id": r["claim_id"], "by": r["officer"]["name"], "reason": r["officer"]["reason"], "from": r["officer"]["engine_amount"], "to": r["officer"]["payable_amount"],
                "from_decision": r["officer"]["engine_decision"], "to_decision": r["officer"]["decision"]} for r in rows if r["officer"]["action"] == "override"][:20]
    return {"scope": "all" if admin else "own", "pilot": pilot, "pilot_size": PILOT_SIZE, "manual_minutes": minutes, "total": summarise(rows, minutes), "changes": changes,
            "officers": [{"email": p["email"], "name": p["name"], **summarise([r for r in rows if r["officer"]["by"] == p["email"]], minutes)} for p in sorted(people, key=lambda p: p["name"].lower())]}


class Baseline(BaseModel):
    manual_minutes: float = Field(gt=0, le=600)


@router.put("/scorecard/baseline")
async def set_baseline(body: Baseline, admin: dict = Depends(require_admin)):
    old = await db.settings.find_one({"_id": "pilot"}) or {}
    await db.settings.update_one({"_id": "pilot"}, {"$set": {"manual_minutes": body.manual_minutes, "set_by": admin["email"], "set_at": now()}}, upsert=True)
    await audit("system", "SYSTEM", admin["email"], "pilot_baseline_set", {"from": old.get("manual_minutes"), "to": body.manual_minutes})
    return {"manual_minutes": body.manual_minutes}


class PilotIn(BaseModel):
    pilot: bool


@router.patch("/users/{user_id}/pilot")
async def set_pilot(user_id: str, body: PilotIn, admin: dict = Depends(require_admin)):
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if body.pilot and not target.get("pilot") and await db.users.count_documents({"pilot": True, **IN_ENV}) >= PILOT_SIZE:
        raise HTTPException(409, f"The pilot already has {PILOT_SIZE} officers. Remove one first.")
    await db.users.update_one({"user_id": user_id}, {"$set": {"pilot": body.pilot}})
    await audit("system", "SYSTEM", admin["email"], "pilot_member_set", {"user": target.get("email"), "pilot": body.pilot})
    return {"user_id": user_id, "pilot": body.pilot}
