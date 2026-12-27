"""Mongo access, page image store, append-only audit trail."""
import asyncio
import hashlib
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorGridFSBucket
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.errors import DuplicateKeyError

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
mongo = AsyncIOMotorClient(os.environ["MONGO_URL"], tz_aware=True)
db = mongo[os.environ["DB_NAME"]]
# Documents stay in the insurer's own database (GridFS), so nothing is stored outside India or outside the on-prem box.
blobs = AsyncIOMotorGridFSBucket(db, bucket_name="blobs")

INDEXES = {
    "sessions": [IndexModel("expires", expireAfterSeconds=0)],
    "attempts": [IndexModel("expires", expireAfterSeconds=0)],
    "claims": [IndexModel([("status", ASCENDING), ("job.run_after", ASCENDING), ("received_at", ASCENDING)], name="queue"),
               IndexModel([("claim_id", ASCENDING), ("received_at", DESCENDING)], name="claim_id"),
               IndexModel([("received_at", DESCENDING)], name="received"),
               IndexModel([("superseded", ASCENDING), ("status", ASCENDING), ("received_at", DESCENDING)], name="list"),
               IndexModel([("batch", ASCENDING)], name="batch", sparse=True), IndexModel([("officer.by", ASCENDING), ("status", ASCENDING)], name="officer")],
    "pages": [IndexModel([("claim", ASCENDING), ("index", ASCENDING)], name="claim_index", unique=True)],
    "bill_index": [IndexModel([("bill_key", ASCENDING)], name="bill_key"), IndexModel([("fingerprint", ASCENDING)], name="fingerprint"),
                   IndexModel([("claim", ASCENDING)], name="claim")],
    "audit": [IndexModel([("claim", ASCENDING), ("seq", ASCENDING)], name="chain", unique=True), IndexModel([("at", DESCENDING)], name="at"), IndexModel([("actor", ASCENDING), ("at", DESCENDING)], name="actor")],
    "outbox": [IndexModel([("state", ASCENDING), ("next_at", ASCENDING)], name="due"), IndexModel([("claim", ASCENDING)], name="claim")],
    "locks": [IndexModel([("at", ASCENDING)], name="expiry", expireAfterSeconds=60)],
    "users": [IndexModel([("user_id", ASCENDING)], name="user_id", unique=True)],
}


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


async def ensure_indexes():
    for name, models in INDEXES.items():
        await db[name].create_indexes(models)


@asynccontextmanager
async def only_one(key: str):
    """One holder at a time across all servers. A crashed holder's lock expires by itself."""
    mine = new_id()
    while True:
        try:
            await db.locks.insert_one({"_id": key, "by": mine, "at": now()})
            break
        except DuplicateKeyError:
            await asyncio.sleep(0.05)
    try:
        yield
    finally:
        await db.locks.delete_one({"_id": key, "by": mine})


async def put_blob(data: bytes, name: str) -> str:
    key = new_id()
    async with blobs.open_upload_stream_with_id(key, name) as stream:
        await stream.write(data)
    return key


async def get_blob(key: str) -> bytes:
    return await (await blobs.open_download_stream(key)).read()


def _hash(event: dict) -> str:
    body = {k: event[k] for k in ("claim", "seq", "at", "actor", "action", "detail", "prev")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


async def audit(claim: str, claim_id: str, actor: str, action: str, detail: dict | None = None):
    """Each event carries the hash of the one before it, so an edited or deleted row is detectable."""
    while True:
        last = await db.audit.find_one({"claim": claim}, sort=[("seq", -1)])
        event = {"claim": claim, "claim_id": claim_id, "seq": (last["seq"] + 1) if last else 1, "at": now().isoformat(), "actor": actor,
                 "action": action, "detail": json.loads(json.dumps(detail or {}, default=str)), "prev": last["hash"] if last else ""}
        event["hash"] = _hash(event)
        try:
            await db.audit.insert_one({"_id": new_id(), **event})
            return
        except DuplicateKeyError:
            continue


def chain_ok(events: list[dict]) -> bool:
    prev = ""
    for i, e in enumerate(events):
        if e["seq"] != i + 1 or e["prev"] != prev or e["hash"] != _hash(e):
            return False
        prev = e["hash"]
    return True
