import asyncio
import logging
import os
from contextlib import asynccontextmanager

import time
from datetime import timedelta

from fastapi import FastAPI, Response
from starlette.middleware.cors import CORSMiddleware

try:
    from backend.clerk_auth import clerk_router
    from backend.copilot import ai, soap_core
    from backend.copilot import access, api, briefing, handwriting, hook, pipeline, scorecard, settings, store
except ModuleNotFoundError:
    from clerk_auth import clerk_router
    from copilot import ai, soap_core
    from copilot import access, api, briefing, handwriting, hook, pipeline, scorecard, settings, store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    index_task = asyncio.create_task(store.ensure_indexes())
    # Set RUN_WORKERS=false on API pods when workers run as their own deployment (python -m copilot.worker).
    tasks = pipeline.start() if os.environ.get("RUN_WORKERS", "true").lower() == "true" else []
    yield
    for t in [*tasks, index_task]:
        t.cancel()
    await asyncio.gather(*tasks, index_task, return_exceptions=True)
    store.mongo.close()


app = FastAPI(title="Starr Claims Copilot", lifespan=lifespan)


@app.get("/api/health")
async def health():
    await store.mongo.admin.command("ping")
    return {"status": "ok"}


@app.get("/api/health/ready")
async def ready(response: Response):
    """Readiness for load balancers and the runbook: database, queue, workers, AI and core. No claim data."""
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
    if not out["ok"]:
        response.status_code = 503
    return out


for r in (clerk_router, access.router, hook.router, api.router, scorecard.router, settings.router, briefing.router, handwriting.router):
    app.include_router(r)

app.add_middleware(CORSMiddleware, allow_credentials=False, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","), allow_methods=["*"], allow_headers=["*"])
