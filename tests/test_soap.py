"""SOAP adapter against a scripted core: session expiry, busy retries, one login for many callers, safe re-sends."""
import asyncio
import re

import httpx
import pytest

from copilot.soap_core import CoreFault, SoapCore


class FakeCore:
    def __init__(self, faults=()):
        self.faults, self.logins, self.submissions, self.ops = list(faults), 0, {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        op = request.headers["SOAPAction"].rsplit("/", 1)[-1]
        self.ops.append(op)
        if op == "Login":
            self.logins += 1
            return self.xml(f"<SessionToken>t{self.logins}</SessionToken>")
        if self.faults:
            fault = self.faults.pop(0)
            if fault == "TIMEOUT":
                raise httpx.ReadTimeout("slow")
            return self.xml(f"<Fault xmlns='http://schemas.xmlsoap.org/soap/envelope/'><faultstring>x</faultstring><ErrorCode>{fault}</ErrorCode></Fault>", 500)
        if op == "SubmitClaimDecision":
            rid = re.search("<RequestId>(.*?)<", body)[1]
            ref = self.submissions.setdefault(rid, f"REF{len(self.submissions) + 1}")
            return self.xml(f"<ReferenceNumber>{ref}</ReferenceNumber><Status>ACCEPTED</Status>")
        return self.xml("<Status>PENDING</Status>")

    @staticmethod
    def xml(inner, code=200):
        return httpx.Response(code, text=f"<Envelope><Body>{inner}</Body></Envelope>")


def adapter(monkeypatch, faults=()):
    for k in ("CORE_SOAP_URL", "CORE_SOAP_USERNAME", "CORE_SOAP_PASSWORD"):
        monkeypatch.setenv(k, "http://core.test")
    fake = FakeCore(faults)
    return fake, SoapCore(httpx.MockTransport(fake), backoff=0)


def test_expired_session_logs_in_again(monkeypatch):
    fake, core = adapter(monkeypatch, ["SESSION_EXPIRED"])
    assert asyncio.run(core.status("C1"))["status"] == "PENDING"
    assert fake.logins == 2


def test_busy_and_timeout_are_retried_with_same_request_id(monkeypatch):
    fake, core = adapter(monkeypatch, ["SYSTEM_BUSY", "TIMEOUT"])
    first = asyncio.run(core.submit("C1", "approve", 100, "ok & fine", "R1"))
    again = asyncio.run(core.submit("C1", "approve", 100, "ok & fine", "R1"))
    assert first == again and len(fake.submissions) == 1


def test_many_callers_share_one_login_and_renew_before_25_calls(monkeypatch):
    fake, core = adapter(monkeypatch)

    async def burst():
        await asyncio.gather(*[core.status(f"C{i}") for i in range(30)])
    asyncio.run(burst())
    assert fake.logins == 2


def test_unknown_policy_is_not_retried(monkeypatch):
    fake, core = adapter(monkeypatch, ["POLICY_NOT_FOUND"])
    with pytest.raises(CoreFault):
        asyncio.run(core.get_policy("X"))
    assert fake.ops.count("GetPolicy") == 1
