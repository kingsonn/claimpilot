"""Test hook used by the automated tests. Contract is fixed by the brief; on only when EVAL_HOOK_ENABLED=true."""
import os
from urllib.parse import unquote, urlparse

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .fraud import LABELS as CLIENT_FLAGS
from .pipeline import enqueue
from .store import db

router = APIRouter(prefix="/api/eval")


class HookClaim(BaseModel):
    claim_id: str = Field(min_length=1, max_length=100)
    policy_number: str = Field(min_length=1, max_length=50)
    files: list[str] = Field(min_length=1, max_length=60)
    network: bool | None = None


def _enabled():
    if os.environ.get("EVAL_HOOK_ENABLED", "").lower() != "true":
        raise HTTPException(404, "Not found")


def _base(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}"


@router.post("/claims")
async def submit(body: HookClaim, request: Request):
    _enabled()
    files = [{"name": unquote(urlparse(u).path.rsplit("/", 1)[-1]) or f"file-{i + 1}", "url": u} for i, u in enumerate(body.files)]
    claim = await enqueue(body.claim_id, body.policy_number, "hook", files, body.network, "test hook")
    return {"status_url": f"{_base(request)}/api/eval/claims/{claim['_id']}"}


def hook_result(claim: dict) -> dict:
    f, r = claim["record"]["fields"], claim["result"]
    fields = {k: f[k]["value"] for k in ("patient_name", "admission_date", "diagnosis", "total_billed")}
    fields["discharge_date"] = f["discharge_date"].get("inferred") or f["discharge_date"]["value"]
    return {"decision": r["decision"], "payable_amount": r["payable_amount"], "claim_type": r["claim_type"], "fields": fields,
            "fraud_flags": [s["flag"] for s in claim["signals"] if s["flag"] in CLIENT_FLAGS]}


@router.get("/claims/{run_id}")
async def status(run_id: str):
    _enabled()
    claim = await db.claims.find_one({"_id": run_id})
    if not claim:
        raise HTTPException(404, "Not found")
    if claim["status"] != "ready":
        return {"status": claim["status"] if claim["status"] != "decided" else "ready", **({"result": hook_result(claim)} if claim["status"] == "decided" else {})}
    return {"status": "ready", "result": hook_result(claim)}
