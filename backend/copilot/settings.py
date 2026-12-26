"""Desk-wide settings an admin may change. Every change is written to the audit trail with who, when, from, to and why."""
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import rules
from .access import current_member, require_admin
from .store import audit, db, now, only_one

router = APIRouter(prefix="/api/settings")
DEFAULT_PERCENT = int(rules.APPROVE_RATIO * 100)


async def approve_percent() -> int:
    row = await db.settings.find_one({"_id": "approval"})
    return row["percent"] if row else DEFAULT_PERCENT


async def approve_ratio() -> Decimal:
    return Decimal(await approve_percent()) / 100


async def _history() -> list[dict]:
    rows = await db.audit.find({"claim": "system", "action": "approval_share_changed"}, {"_id": 0, "at": 1, "actor": 1, "detail": 1}).sort("at", -1).to_list(50)
    return [{"at": r["at"], "by": r["actor"], **r["detail"]} for r in rows]


@router.get("/approval")
async def get_approval(_member: dict = Depends(current_member)):
    row = await db.settings.find_one({"_id": "approval"}) or {}
    return {"percent": row.get("percent", DEFAULT_PERCENT), "default": DEFAULT_PERCENT, "by": row.get("by"), "at": row.get("at"), "history": await _history()}


class ApprovalIn(BaseModel):
    percent: int = Field(ge=50, le=100)
    reason: str = Field(min_length=5, max_length=300)


@router.put("/approval")
async def set_approval(body: ApprovalIn, admin: dict = Depends(require_admin)):
    """Relabels only suggestions still waiting for an officer, and only between Approve and Pay part. No amount moves; decided claims keep what was signed."""
    async with only_one("setting:approval"):
        before = await approve_percent()
        relabelled = 0
        if body.percent != before:
            await db.settings.update_one({"_id": "approval"}, {"$set": {"percent": body.percent, "by": admin["email"], "at": now().isoformat()}}, upsert=True)
            label = {"$cond": [{"$gte": [{"$multiply": ["$result.payable_amount", 100]}, {"$multiply": ["$result.billed_from_lines", body.percent]}]}, "approve", "partial"]}
            done = await db.claims.update_many({"status": "ready", "superseded": {"$ne": True}, "result.decision": {"$in": ["approve", "partial"]}, "result.payable_amount": {"$gt": 0}},
                                               [{"$set": {"result.decision": label}}])
            relabelled = done.modified_count
        await audit("system", "SYSTEM", admin["email"], "approval_share_changed", {"from": before, "to": body.percent, "reason": body.reason.strip(), "relabelled": relabelled})
    return {"percent": body.percent, "from": before, "rechecked_claims": relabelled}
