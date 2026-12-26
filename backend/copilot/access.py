"""Who may do what. One shared claims desk, two roles, by invitation only. Role and access are read from the database on every request."""
import os

import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool

from .store import audit, db, now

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
    return {"email": email, "name": name, "verified": verified, "admin": bool(admins & set(verified))}


async def _starting_access(profile: dict) -> dict:
    """The named admin and invited people get in. Anyone else waits. Only an address the person has proved is theirs counts."""
    if profile["admin"]:
        return {"role": "admin", "access": "active"}
    invite = await db.invites.find_one({"_id": {"$in": profile["verified"]}, "active": True})
    return {"role": effective_role(invite["role"]), "access": "active"} if invite else {"role": DEFAULT_ROLE, "access": "waiting"}


async def identify(user: dict = Depends(require_user)) -> dict:
    uid = user["user_id"]
    member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member is None or not member.get("role") or not member.get("email"):
        found = await run_in_threadpool(_profile, uid)
        kept = {"role": member["role"], "access": member.get("access", "active")} if member and member.get("role") else await _starting_access(found)
        profile = {"email": found["email"], "name": found["name"], "verified": found["verified"], **kept}
        try:
            member = await db.users.find_one_and_update({"user_id": uid}, {"$set": {**profile, "env": ENV}}, upsert=True, projection={"_id": 0},
                                                        return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:
            member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member.get("env") != ENV:
        await db.users.update_one({"user_id": uid}, {"$set": {"env": ENV}})
    # Accounts from before invitations existed have no access field and keep working.
    return {**member, "env": ENV, "role": effective_role(member["role"]), "access": member.get("access", "active")}


async def current_member(member: dict = Depends(identify)) -> dict:
    if member["access"] != "active":
        raise HTTPException(403, "Your account is waiting for an admin to let you in" if member["access"] == "waiting" else "An admin has closed your access")
    return member


async def require_admin(member: dict = Depends(current_member)) -> dict:
    if member["role"] != "admin":
        raise HTTPException(403, "Only an admin can do this")
    return member


class RoleIn(BaseModel):
    role: str


@router.get("/me")
async def me(member: dict = Depends(identify)):
    return {k: member.get(k) for k in ("user_id", "email", "name", "role", "access", "pilot", "env")}


@router.get("/users")
async def list_users(admin: dict = Depends(require_admin)):
    people = await db.users.find(IN_ENV, {"_id": 0}).to_list(1000)
    joined = {e for p in people for e in [p.get("email"), *p.get("verified", [])]}
    invites = await db.invites.find({"active": True}).sort("at", -1).to_list(1000)
    return {"roles": ROLES, "users": [{**p, "role": effective_role(p.get("role")), "access": p.get("access", "active")} for p in people],
            "invites": [{"email": i["_id"], "role": i["role"]} for i in invites if i["_id"] not in joined]}


class InviteIn(BaseModel):
    email: str = Field(max_length=200, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$")
    role: str = DEFAULT_ROLE


@router.post("/invites", status_code=201)
async def invite(body: InviteIn, admin: dict = Depends(require_admin)):
    """An allow-list: no email is sent. Someone already waiting under this address is let in at once."""
    if body.role not in ROLES:
        raise HTTPException(403, "Not allowed")
    email = body.email.strip().lower()
    await db.invites.update_one({"_id": email}, {"$set": {"role": body.role, "active": True, "by": admin["email"], "at": now()}}, upsert=True)
    let_in = await db.users.update_many({"verified": email, "access": {"$in": ["waiting", "removed"]}, **IN_ENV}, {"$set": {"access": "active", "role": body.role}})
    await audit("system", "SYSTEM", admin["email"], "person_invited", {"email": email, "role": body.role, "was_waiting": bool(let_in.modified_count)})
    return {"email": email, "role": body.role, "let_in": let_in.modified_count}


@router.post("/invites/withdraw")
async def withdraw(body: InviteIn, admin: dict = Depends(require_admin)):
    email = body.email.strip().lower()
    done = await db.invites.update_one({"_id": email, "active": True}, {"$set": {"active": False}})
    if not done.modified_count:
        raise HTTPException(404, "Not found")
    await audit("system", "SYSTEM", admin["email"], "invite_withdrawn", {"email": email})
    return {"email": email}


class AccessIn(BaseModel):
    active: bool


@router.patch("/users/{user_id}/access")
async def set_access(user_id: str, body: AccessIn, admin: dict = Depends(require_admin)):
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if user_id == admin["user_id"]:
        raise HTTPException(409, "You cannot close your own access")
    access = "active" if body.active else "removed"
    await db.users.update_one({"user_id": user_id}, {"$set": {"access": access}})
    if not body.active:
        await db.invites.update_many({"_id": {"$in": [target.get("email"), *target.get("verified", [])]}}, {"$set": {"active": False}})
    await audit("system", "SYSTEM", admin["email"], "access_changed", {"user": target.get("email"), "from": target.get("access", "active"), "to": access})
    return {"user_id": user_id, "access": access}


@router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_admin)):
    if body.role not in ROLES:
        raise HTTPException(403, "Not allowed")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if effective_role(target.get("role")) == "admin" and body.role != "admin" and await db.users.count_documents({"role": "admin", "access": {"$nin": ["waiting", "removed"]}, **IN_ENV}) <= 1:
        raise HTTPException(409, "Keep at least one admin")
    await db.users.update_one({"user_id": user_id}, {"$set": {"role": body.role}})
    await audit("system", "SYSTEM", admin["email"], "role_changed", {"user": target.get("email"), "from": target.get("role"), "to": body.role})
    return {"user_id": user_id, "role": body.role}
