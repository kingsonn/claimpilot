"""Adapter for the legacy SOAP core: one shared session, renewal, retries and idempotent writes."""
import asyncio
import os
import time
from xml.sax.saxutils import escape

import httpx
from defusedxml import ElementTree as ET

NS = "http://starrhealth.example/core/v1"
SESSION_CALLS = 24
SESSION_SECONDS = 280


class CoreFault(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def _amount(text: str | None) -> float | None:
    try:
        return float((text or "").replace(",", ""))
    except ValueError:
        return None


class SoapCore:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, backoff: float = 0.5):
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(25, connect=10), transport=transport)
        self._lock = asyncio.Lock()
        self._token: str | None = None
        self._calls = 0
        self._born = 0.0
        self._backoff = backoff
        self.stats = {"calls": 0, "logins": 0, "retries": 0, "session_renewals": 0, "last_ok": None, "last_error": None}

    async def _post(self, op: str, fields: dict) -> dict:
        body = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in fields.items())
        envelope = (f'<?xml version="1.0" encoding="UTF-8"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
                    f'<soap:Body><{op} xmlns="{NS}">{body}</{op}></soap:Body></soap:Envelope>')
        self.stats["calls"] += 1
        r = await self._http.post(os.environ["CORE_SOAP_URL"], content=envelope.encode(),
                                  headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f"{NS}/{op}"})
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError as exc:
            raise CoreFault("BAD_RESPONSE", f"HTTP {r.status_code}, not XML") from exc
        leaves = {el.tag.split("}")[-1]: (el.text or "").strip() for el in root.iter() if len(el) == 0}
        if any(el.tag.endswith("}Fault") for el in root.iter()):
            raise CoreFault(leaves.get("ErrorCode", "SOAP_FAULT"), leaves.get("faultstring", ""))
        return leaves

    async def _session(self, stale: str | None = None) -> str:
        """A live token. Concurrent callers share one login."""
        async with self._lock:
            expired = self._calls >= SESSION_CALLS or time.monotonic() - self._born > SESSION_SECONDS
            if self._token is None or expired or self._token == stale:
                self._token = None
                out = await self._post("Login", {"Username": os.environ["CORE_SOAP_USERNAME"], "Password": os.environ["CORE_SOAP_PASSWORD"]})
                self._token, self._calls, self._born = out["SessionToken"], 0, time.monotonic()
                self.stats["logins"] += 1
            self._calls += 1
            return self._token

    async def call(self, op: str, fields: dict, attempts: int = 6) -> dict:
        stale, error = None, None
        for attempt in range(attempts):
            try:
                token = await self._session(stale)
                out = await self._post(op, {"SessionToken": token, **fields})
                self.stats["last_ok"] = time.time()
                return out
            except CoreFault as fault:
                error = fault
                if fault.code == "SESSION_EXPIRED":
                    stale = token
                    self.stats["session_renewals"] += 1
                    continue
                if fault.code not in ("SYSTEM_BUSY", "BAD_RESPONSE"):
                    raise
            except httpx.HTTPError as exc:
                error = CoreFault("UNREACHABLE", type(exc).__name__)
            self.stats["retries"] += 1
            self.stats["last_error"] = str(error)
            if attempt < attempts - 1:
                await asyncio.sleep(min(self._backoff * 2**attempt, 8))
        raise error

    async def get_policy(self, number: str) -> dict:
        p = await self.call("GetPolicy", {"PolicyNumber": number})
        return {"policy_number": p["PolicyNumber"], "plan": p["Plan"].upper(), "member_name": p["MemberName"], "age": int(p["Age"]),
                "gender": p["Gender"], "dob": p["DateOfBirth"], "sum_insured": float(p["SumInsured"]), "start_date": p["FirstPolicyStartDate"]}

    async def submit(self, claim_id: str, decision: str, amount: int, remarks: str, request_id: str) -> dict:
        out = await self.call("SubmitClaimDecision", {"ClaimId": claim_id, "Decision": decision.upper(), "PayableAmount": amount,
                                                      "Remarks": remarks[:480], "RequestId": request_id})
        return {"reference": out["ReferenceNumber"], "status": out["Status"]}

    async def status(self, claim_id: str) -> dict:
        out = await self.call("GetClaimStatus", {"ClaimId": claim_id})
        return {"status": out["Status"], "reference": out.get("ReferenceNumber"), "payable_amount": _amount(out.get("PayableAmount"))}


core = SoapCore()
