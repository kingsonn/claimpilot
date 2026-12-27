"""Test hook used by the automated tests. Contract is fixed by the brief; on only when EVAL_HOOK_ENABLED=true."""
import os
from urllib.parse import unquote, urlparse

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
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
    if fixed := os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/"):
        return fixed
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


FIXTURE_SETS = {"latency_cases", "claims", "change_request_cases", "blind_cases", "blind_cases_2", "blind_cases_3", "blind_cases_4", "blind_cases_5"}
DATA = Path(__file__).resolve().parents[2] / "data"


@router.get("/fixtures/{name}/{claim}/{file}")
async def fixture(name: str, claim: str, file: str):
    """The synthetic client pack, so evals/e2e_hook.py can give the hook real public links. Only while the hook is on; nothing outside data/."""
    _enabled()
    path = (DATA / name / claim / file).resolve()
    if name not in FIXTURE_SETS or DATA not in path.parents or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path)


@router.get("/claims/{run_id}/timing")
async def timing(run_id: str):
    """Stage times for the evaluator's latency report. Separate from the fixed status contract; only while the hook is on."""
    _enabled()
    c = await db.claims.find_one({"_id": run_id, "source": "hook"}, {"received_at": 1, "started_at": 1, "ready_at": 1, "timing": 1, "status": 1, "progress": 1, "usage": 1})
    if not c:
        raise HTTPException(404, "Not found")
    total = (c["ready_at"] - c["received_at"]).total_seconds() if c.get("ready_at") else None
    # Use the persisted lease time. Subtracting a sum of stage durations can
    # produce negative waits when stages overlap or the host clock adjusts.
    wait = (c["started_at"] - c["received_at"]).total_seconds() if c.get("started_at") else None
    return {"status": c["status"], "pages": (c.get("progress") or {}).get("total"), "stage_ms": c.get("timing"), "estimated_cost_inr": (c.get("usage") or {}).get("cost_inr"),
            "received_to_ready_s": total, "queue_wait_s": round(wait, 2) if wait is not None and wait >= 0 else None}


@router.get("/claims/{run_id}")
async def status(run_id: str):
    _enabled()
    claim = await db.claims.find_one({"_id": run_id, "source": "hook"})
    if not claim:
        raise HTTPException(404, "Not found")
    if claim["status"] != "ready":
        return {"status": claim["status"] if claim["status"] != "decided" else "ready", **({"result": hook_result(claim)} if claim["status"] == "decided" else {})}
    return {"status": "ready", "result": hook_result(claim)}
