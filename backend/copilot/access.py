"""Who may do what. One shared claims desk, two roles; roles are read from the database on every request."""
import os

import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool

from .store import audit, db

try:
    from backend.clerk_auth import require_user
except ModuleNotFoundError:
    from clerk_auth import require_user

ROLES = ["admin", "officer"]
DEFAULT_ROLE = "officer"
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}
router = APIRouter(prefix="/api")


def effective_role(role) -> str:
    return role if role in ROLES else DEFAULT_ROLE


def _profile(user_id: str) -> dict:
    admins = {e.strip().lower() for e in os.environ.get("ADMIN_EMAIL", "").split(",") if e.strip()}
    r = requests.get(f"https://api.clerk.com/v1/users/{user_id}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "emergent-app"})
    r.raise_for_status()
    u = r.json()
    verified = [e["email_address"].lower() for e in u["email_addresses"] if (e.get("verification") or {}).get("status") == "verified"]
    email = verified[0] if verified else (u["email_addresses"][0]["email_address"] if u["email_addresses"] else user_id)
    name = " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x) or email.split("@")[0]
    return {"email": email, "name": name, "role": "admin" if admins & set(verified) else DEFAULT_ROLE}


async def current_member(user: dict = Depends(require_user)) -> dict:
    uid = user["user_id"]
    member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member is None or not member.get("role") or not member.get("email"):
        profile = await run_in_threadpool(_profile, uid)
        if member and member.get("role"):
            profile["role"] = member["role"]
        try:
            member = await db.users.find_one_and_update({"user_id": uid}, {"$set": {**profile, "env": ENV}}, upsert=True, projection={"_id": 0},
                                                        return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:
            member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member.get("env") != ENV:
        await db.users.update_one({"user_id": uid}, {"$set": {"env": ENV}})
    return {**member, "env": ENV, "role": effective_role(member["role"])}


async def require_admin(member: dict = Depends(current_member)) -> dict:
    if member["role"] != "admin":
        raise HTTPException(403, "Only an admin can do this")
    return member


class RoleIn(BaseModel):
    role: str


@router.get("/me")
async def me(member: dict = Depends(current_member)):
    return member


@router.get("/users")
async def list_users(admin: dict = Depends(require_admin)):
    people = await db.users.find(IN_ENV, {"_id": 0}).to_list(1000)
    return {"roles": ROLES, "users": [{**p, "role": effective_role(p.get("role"))} for p in people]}


@router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_admin)):
    if body.role not in ROLES:
        raise HTTPException(403, "Not allowed")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if effective_role(target.get("role")) == "admin" and body.role != "admin" and await db.users.count_documents({"role": "admin", **IN_ENV}) <= 1:
        raise HTTPException(409, "Keep at least one admin")
    await db.users.update_one({"user_id": user_id}, {"$set": {"role": body.role}})
    await audit("system", "SYSTEM", admin["email"], "role_changed", {"user": target.get("email"), "from": target.get("role"), "to": body.role})
    return {"user_id": user_id, "role": body.role}
