import asyncio
import logging
import os
from contextlib import asynccontextmanager

import subprocess
import time
from pathlib import Path
from datetime import timedelta

from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

try:
    from backend.copilot import ai, rules, soap_core
    from backend.copilot import access, api, briefing, handwriting, hook, pipeline, scorecard, settings, store
except ModuleNotFoundError:
    from copilot import ai, rules, soap_core
    from copilot import access, api, briefing, handwriting, hook, pipeline, scorecard, settings, store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await store.ensure_indexes()
    # Set RUN_WORKERS=false on API pods when workers run as their own deployment (python -m copilot.worker).
    tasks = pipeline.start() if os.environ.get("RUN_WORKERS", "true").lower() == "true" else []
    yield
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    store.mongo.close()


app = FastAPI(title="Starr Claims Copilot", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    # Never echo submitted passwords, document text or signed URLs.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()
    ]})


@app.get("/api/health")
async def health():
    await store.mongo.admin.command("ping")
    return {"status": "ok"}


def _build_commit() -> tuple[str, bool | None]:
    """(commit, whether backend code differs from it). None when that cannot be told."""
    if sha := os.environ.get("BUILD_COMMIT", "").strip():
        return sha, None
    root = Path(__file__).resolve().parents[1]
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=root, timeout=5).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "backend"], capture_output=True, text=True, cwd=root, timeout=5).stdout.strip()
        return (sha, bool(dirty)) if sha else ("unknown", None)
    except Exception:
        return "unknown", None


@app.get("/api/version")
async def version():
    """Build commit of the running code: BUILD_COMMIT if the image was given one, else git in the checkout, else unknown."""
    commit, dirty = await asyncio.to_thread(_build_commit)
    return {"commit": commit, "uncommitted_backend_changes": dirty, "source": "BUILD_COMMIT" if os.environ.get("BUILD_COMMIT", "").strip() else ("git" if commit != "unknown" else "unknown"),
            "rules_versions": [r.version for r in rules.RULESETS]}


@app.get("/api/health/ready")
async def ready(response: Response, require_workers: bool = False):
    """Readiness: database, queue, workers, AI and core. No claim data.
    ok: the API can serve and nothing is stuck. can_process_new_claims: a worker is alive to take a new claim. ?require_workers=true makes the second one decide the status code."""
    db, t = store.db, store.now()
    await store.mongo.admin.command("ping")
    oldest = await db.claims.find_one({"status": "queued"}, {"received_at": 1}, sort=[("received_at", 1)])
    workers = await db.workers.count_documents({"at": {"$gte": t - timedelta(seconds=60)}})
    queued = await db.claims.count_documents({"status": "queued"})
    out = {"database": "ok", "workers_alive": workers,
           "queue": {"queued": queued, "processing": await db.claims.count_documents({"status": "processing"}),
                     "failed_last_day": await db.claims.count_documents({"status": "failed", "failed_at": {"$gte": t - timedelta(days=1)}}),
                     "oldest_queued_seconds": round((t - oldest["received_at"]).total_seconds()) if oldest else 0},
           "core_outbox": {s: await db.outbox.count_documents({"state": s}) for s in ("pending", "sent", "needs_check", "mismatch", "failed")},
           "ai_paused": time.monotonic() < ai.breaker.open_until, "core": {k: soap_core.core.stats[k] for k in ("calls", "retries", "session_renewals", "last_error")}}
    out["ok"] = workers > 0 or queued == 0
    out["can_process_new_claims"] = workers > 0
    if not out["ok"] or (require_workers and not out["can_process_new_claims"]):
        response.status_code = 503
    return out


for r in (access.router, hook.router, api.router, scorecard.router, settings.router, briefing.router, handwriting.router):
    app.include_router(r)

app.add_middleware(CORSMiddleware, allow_credentials=False, allow_origins=os.environ.get("CORS_ORIGINS", "").split(","), allow_methods=["*"], allow_headers=["*"])
