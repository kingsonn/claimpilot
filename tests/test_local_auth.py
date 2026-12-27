"""Exercise real MongoDB cookies and roles in an isolated database."""
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError


def test_accounts():
    url = os.getenv("MONGO_URL", "mongodb://localhost:27017")
    client = MongoClient(url, serverSelectionTimeoutMS=1500)
    try:
        client.admin.command("ping")
    except PyMongoError:
        pytest.skip("Requires MongoDB")
    name = "auth_test_" + uuid4().hex
    try:
        subprocess.run([sys.executable, str(Path(__file__).resolve())], check=True, timeout=90,
                       env={**os.environ, "DB_NAME": name, "MONGO_URL": url, "RUN_WORKERS": "false",
                            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "backend"),
                            "COOKIE_SECURE": "true", "EVAL_HOOK_ENABLED": "true"})
    finally:
        client.drop_database(name)


async def exercise():
    import secrets
    import httpx
    from pydantic import SecretStr
    from fastapi import HTTPException
    from copilot import access, store, pipeline, handwriting
    assert not handwriting._same("patient_name", "राहुल शर्मा", "सीमा देवी")
    assert handwriting._same("patient_name", "राहुल शर्मा", "राहुल शर्मा")
    assert not handwriting._same("admission_date", "unknown", "invalid")
    from server import app

    pw = secrets.token_urlsafe()
    admin = dict(email="admin@example.org", password=pw)
    officer = dict(email="officer@example.org", password=secrets.token_urlsafe())
    await access.bootstrap(admin["email"], SecretStr(pw))
    with pytest.raises(HTTPException):
        await access.bootstrap("other@example.org", SecretStr(pw))
    opts = dict(transport=httpx.ASGITransport(app=app), base_url="https://local")
    async with httpx.AsyncClient(**opts) as a, httpx.AsyncClient(**opts) as b:
        assert (await a.get("/api/pages/test/image")).status_code == 401
        assert (await a.get("/api/claims")).status_code == 401
        assert (await a.post("/api/auth/login", json=admin)).status_code == 403
        hook = dict(claim_id="X", policy_number="P", files=["https://example.org/a.pdf"], network=False)
        await pipeline.enqueue("X", "P", "pack", [])
        r = await a.post("/api/eval/claims", json=hook)
        assert set(r.json()) == {"status_url"}
        assert (await store.db.claims.find_one({"scope": "hook"}))["network"] is False
        from datetime import timedelta
        queued = await store.db.claims.find_one({"scope": "hook"})
        await store.db.claims.update_one({"_id": queued["_id"]}, {"$set": {
            "started_at": queued["received_at"] + timedelta(seconds=2),
            "ready_at": queued["received_at"] + timedelta(seconds=4), "timing.total": 5000}})
        timing = await a.get("/api/eval/claims/" + queued["_id"] + "/timing")
        assert timing.json()["queue_wait_s"] == 2
        demo = await store.db.claims.find_one({"scope": "pack"})
        assert not demo["superseded"]
        assert (await a.get("/api/eval/claims/" + demo["_id"])).status_code == 404
        a.headers["X-ClaimPilot"] = b.headers["X-ClaimPilot"] = "1"
        assert (await a.post("/api/auth/login", json={**admin, "password": "wrong"})).status_code == 401
        r = await a.post("/api/auth/login", json=admin)
        assert r.status_code == 200 and "HttpOnly" in r.headers["set-cookie"] and "Secure" in r.headers["set-cookie"]
        assert (await a.post("/api/invites", json=officer)).status_code == 201
        assert "hash" not in (await a.get("/api/users")).text
        assert (await b.post("/api/auth/login", json=officer)).status_code == 200
        assert (await b.get("/api/users")).status_code == 403
        assert (await b.get("/api/claims")).json()["total"] == 1
        # A separate interpreter must see the same server-side session.
        probe = """
import asyncio, sys, httpx
from server import app
async def check():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://local') as c:
        c.cookies.set('cp_session', sys.stdin.read())
        assert (await c.get('/api/me')).json()['role'] == 'officer'
asyncio.get_event_loop().run_until_complete(check())
"""
        subprocess.run([sys.executable, "-c", probe], input=b.cookies["cp_session"], text=True, check=True, timeout=45)
        blob = await store.put_blob(b"synthetic", "test.jpg")
        await store.db.pages.insert_one({"_id": "test", "blob": blob})
        assert (await b.get("/api/pages/test/image")).content == b"synthetic"
        uid = (await b.get("/api/me")).json()["user_id"]
        path = "/api/users/" + uid
        assert (await b.patch(path + "/role", json={"role": "admin"})).status_code == 403
        del a.headers["X-ClaimPilot"]
        assert (await a.patch(path + "/access", json={"active": False})).status_code == 403
        a.headers["X-ClaimPilot"] = "1"
        officer["password"] = secrets.token_urlsafe()
        assert (await a.post(path + "/password", json={"password": officer["password"]})).status_code == 200
        assert (await b.get("/api/me")).status_code == 401
        assert (await b.post("/api/auth/login", json=officer)).status_code == 200
        assert (await a.patch(path + "/access", json={"active": False})).status_code == 200
        assert (await b.get("/api/me")).status_code == 401
        assert (await b.post("/api/auth/login", json=officer)).status_code == 401
        assert (await a.post("/api/auth/logout")).status_code == 200
        assert (await a.get("/api/me")).status_code == 401
        await a.post("/api/auth/login", json=admin)
        await store.db.sessions.update_many({}, {"$set": {"expires": store.now()}})
        assert (await a.get("/api/me")).status_code == 401


if __name__ == "__main__":
    import asyncio
    asyncio.get_event_loop().run_until_complete(exercise())
