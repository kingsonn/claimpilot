"""Local accounts and revocable, opaque sessions."""
import asyncio
import hashlib
import os
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .store import audit, db, now, new_id, only_one, ensure_indexes

ENV = "local"
IN_ENV = {"env": ENV}
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe())
COOKIE = "cp_session"
PUBLIC = {"_id": 0, "hash": 0, "generation": 0}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def csrf(request: Request):
    # Cross-origin forms cannot supply this header. Credentialed CORS stays off.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-claimpilot") != "1":
        raise HTTPException(403, "Missing request header")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Cross-site request")


ROLES = ["admin", "officer"]
DEFAULT_ROLE = "officer"
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
router = APIRouter(prefix="/api")


def effective_role(role) -> str:
    return role if role in ROLES else DEFAULT_ROLE


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: SecretStr = Field(max_length=256)


class Password(BaseModel):
    password: SecretStr = Field(min_length=14, max_length=256)


async def create_account(email, role, password):
    try:
        await db.users.insert_one({"_id": email, "email": email, "name": email.split("@")[0],
                                   "user_id": new_id(), "env": ENV, "role": role, "access": "active",
                                   "generation": new_id(), "hash": await asyncio.to_thread(hasher.hash, password)})
    except DuplicateKeyError:
        raise HTTPException(409, "Account already exists")


async def bootstrap(email, password):
    await ensure_indexes()
    async with only_one("bootstrap"):
        if await db.users.count_documents({}):
            raise HTTPException(409, "Already initialized")
        await create_account(email, "admin", password.get_secret_value())
        await audit("system", "SYSTEM", "bootstrap", "admin_created", {"email": email})


@router.post("/auth/login", dependencies=[Depends(csrf)])
async def login(body: Login, request: Request, response: Response):
    email = body.email.strip().lower()
    t = now()
    peer = request.headers.get("x-real-ip") or request.client.host
    for key, limit in (("account:" + email, 8), ("peer:" + peer, 60)):
        bucket = digest(key) + str(int(t.timestamp()) // 600)
        counter = await db.attempts.find_one_and_update({"_id": bucket},
            {"$inc": {"n": 1}, "$setOnInsert": {"expires": t + timedelta(minutes=11)}},
            upsert=True, return_document=ReturnDocument.AFTER)
        if counter["n"] > limit:
            raise HTTPException(429, "Try again later")
    user = await db.users.find_one({"_id": email, "access": "active", **IN_ENV})
    try:
        await asyncio.to_thread(hasher.verify, user["hash"] if user else dummy, body.password.get_secret_value())
    except VerificationError:
        user = None
    if not user:
        raise HTTPException(401, "Invalid email or password")
    token = secrets.token_urlsafe(32)
    await db.sessions.insert_one({"_id": digest(token), "user_id": user["user_id"], "generation": user["generation"],
                                  "expires": t + timedelta(hours=1), "until": t + timedelta(hours=12)})
    response.set_cookie(COOKIE, token, max_age=43200, httponly=True, samesite="strict",
                        secure=os.getenv("COOKIE_SECURE", "true").lower() != "false", path="/api")
    return {"ok": True}


@router.post("/auth/logout", dependencies=[Depends(csrf)])
async def logout(request: Request, response: Response):
    await db.sessions.delete_one({"_id": digest(request.cookies.get(COOKIE, ""))})
    response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}


async def identify(request: Request, _=Depends(csrf)) -> dict:
    t = now()
    session = await db.sessions.find_one_and_update(
        {"_id": digest(request.cookies.get(COOKIE, "")), "expires": {"$gt": t}, "until": {"$gt": t}},
        {"$max": {"expires": t + timedelta(hours=1)}})
    if session:
        user = await db.users.find_one({"user_id": session["user_id"], "generation": session["generation"],
                                       "access": "active", **IN_ENV}, PUBLIC)
        if user:
            return user
    raise HTTPException(401, "Sign in required")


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
    people = await db.users.find(IN_ENV, PUBLIC).to_list(1000)
    return {"roles": ROLES, "users": people, "invites": []}


class InviteIn(Password):
    email: str = Field(max_length=200, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$")
    role: str = DEFAULT_ROLE


@router.post("/invites", status_code=201)
async def invite(body: InviteIn, admin: dict = Depends(require_admin)):
    if body.role not in ROLES:
        raise HTTPException(403, "Not allowed")
    email = body.email.strip().lower()
    await create_account(email, body.role, body.password.get_secret_value())
    await audit("system", "SYSTEM", admin["email"], "account_created", {"email": email, "role": body.role})
    return {"email": email, "role": body.role}


@router.post("/users/{user_id}/password")
async def reset(user_id: str, body: Password, admin: dict = Depends(require_admin)):
    value = await asyncio.to_thread(hasher.hash, body.password.get_secret_value())
    target = await db.users.find_one_and_update({"user_id": user_id, **IN_ENV},
                                                 {"$set": {"generation": new_id(), "hash": value}}, projection=PUBLIC)
    if not target:
        raise HTTPException(404, "Not found")
    await audit("system", "SYSTEM", admin["email"], "password_reset", {"email": target["email"]})
    return {"ok": True}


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
    await db.users.update_one({"user_id": user_id}, {"$set": {"access": access, "generation": new_id()}})
    await audit("system", "SYSTEM", admin["email"], "access_changed", {"user": target.get("email"), "from": target.get("access", "active"), "to": access})
    return {"user_id": user_id, "access": access}


@router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_admin)):
    if body.role not in ROLES:
        raise HTTPException(403, "Not allowed")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if user_id == admin["user_id"] and body.role != "admin":
        raise HTTPException(409, "You cannot demote your own account")
    await db.users.update_one({"user_id": user_id}, {"$set": {"role": body.role}})
    await audit("system", "SYSTEM", admin["email"], "role_changed", {"user": target.get("email"), "from": target.get("role"), "to": body.role})
    return {"user_id": user_id, "role": body.role}


if __name__ == "__main__":
    import sys
    from getpass import getpass

    if not sys.stdin.isatty():
        sys.exit("Interactive terminal required")
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    if not email or "@" not in email or "," in email:
        sys.exit("Configure one ADMIN_EMAIL")
    password = getpass("Administrator password (14-256 characters): ")
    if not 14 <= len(password) <= 256 or password != getpass("Confirm: "):
        sys.exit("Length or confirmation failed")
    asyncio.get_event_loop().run_until_complete(bootstrap(email, SecretStr(password)))
    print("Administrator created")
