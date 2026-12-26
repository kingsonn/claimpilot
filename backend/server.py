import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

try:
    from backend.clerk_auth import clerk_router
    from backend.copilot import access, api, briefing, handwriting, hook, pipeline, scorecard, settings, store
except ModuleNotFoundError:
    from clerk_auth import clerk_router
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


for r in (clerk_router, access.router, hook.router, api.router, scorecard.router, settings.router, briefing.router, handwriting.router):
    app.include_router(r)

app.add_middleware(CORSMiddleware, allow_credentials=False, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","), allow_methods=["*"], allow_headers=["*"])
