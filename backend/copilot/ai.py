"""Azure OpenAI client. Only regional (South India) deployments are used so prompts stay in India."""
import asyncio
import json
import os
import re
import time

import httpx

USD_INR = 90.0
# USD per 1M tokens (input, output); regional list price assumption, documented in docs/EVALS.md
PRICES = {"claims-vision-in": (0.44, 1.76), "claims-gpt4o-in": (2.75, 11.0)}
_thinking: set[str] = set()  # learnt from Azure's reply, so an automatic model upgrade does not stop the service
_client: httpx.AsyncClient | None = None


class AIError(Exception):
    """blocked: Azure's safety filter refused the content. throttled: over quota, so waiting helps."""

    def __init__(self, message: str, retryable: bool = True, blocked: bool = False, throttled: bool = False):
        super().__init__(message)
        self.retryable, self.blocked, self.throttled = retryable, blocked, throttled


class Breaker:
    """After three outages in a row, stop calling Azure for 30 seconds so nobody waits on a dead service."""
    fails, open_until = 0, 0.0

    def check(self):
        if time.monotonic() < self.open_until:
            raise AIError("Azure is not answering; calls are paused for a moment")

    def failed(self):
        self.fails += 1
        if self.fails >= 3:
            self.open_until = time.monotonic() + 30

    def worked(self):
        self.fails, self.open_until = 0, 0.0


breaker = Breaker()


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(90, connect=10), limits=httpx.Limits(max_connections=40))
    return _client


def vision_model() -> str:
    return os.environ["AZURE_VISION_DEPLOYMENT"]


def reasoning_model() -> str:
    return os.environ["AZURE_REASONING_DEPLOYMENT"]


def strict_schema(name: str, properties: dict) -> dict:
    schema = {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}


def _style(model: str, max_tokens: int) -> dict:
    """Newer models think before answering: they refuse a temperature and need room for the thinking."""
    if model in _thinking:
        return {"reasoning_effort": "low", "max_completion_tokens": max_tokens * 3}
    return {"temperature": 0, "max_completion_tokens": max_tokens}


async def chat(messages: list, model: str, response_format: dict | None = None, max_tokens: int = 4000, attempts: int = 5, timeout: float = 90):
    """Returns (content, usage). Retries 429/5xx/timeouts with backoff, honouring Retry-After."""
    if not os.environ.get("AZURE_API_KEY"):
        raise AIError("No AI key is set", retryable=False)
    breaker.check()
    url = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/") + "/openai/v1/chat/completions"
    body = {"model": model, "messages": messages, **_style(model, max_tokens)}
    if response_format:
        body["response_format"] = response_format
    started, last = time.monotonic(), "no attempt"
    for attempt in range(attempts):
        delay = min(2**attempt, 20)
        try:
            r = await client().post(url, json=body, headers={"api-key": os.environ["AZURE_API_KEY"]}, timeout=httpx.Timeout(timeout, connect=10))
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        else:
            if r.status_code == 200:
                breaker.worked()
                data = r.json()
                choice, u = data["choices"][0], data.get("usage", {})
                if choice.get("finish_reason") in ("length", "content_filter") or not choice["message"].get("content"):
                    raise AIError(f"incomplete model answer: {choice.get('finish_reason')}", blocked=choice.get("finish_reason") == "content_filter")
                tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
                pin, pout = PRICES.get(model, (0, 0))
                usage = {"model": model, "tokens_in": tin, "tokens_out": tout,
                         "cost_inr": round((tin * pin + tout * pout) / 1e6 * USD_INR, 4),
                         "ms": int((time.monotonic() - started) * 1000)}
                return choice["message"]["content"], usage
            last = f"HTTP {r.status_code}"
            if r.status_code == 400 and re.search(r"content_filter|ResponsibleAI|jailbreak", r.text):
                raise AIError("Azure's safety filter refused this content", retryable=False, blocked=True)
            if r.status_code == 400 and "temperature" in body and "temperature" in r.text:
                _thinking.add(model)
                del body["temperature"]
                body.update(_style(model, max_tokens))
                continue
            if r.status_code not in (408, 409, 429) and r.status_code < 500:
                raise AIError(f"Azure rejected the request ({last})", retryable=False)
            try:
                delay = max(delay, float(r.headers.get("retry-after", 0)))
            except ValueError:
                pass
        if attempt < attempts - 1:
            await asyncio.sleep(min(delay, 30))
    if last != "HTTP 429":
        breaker.failed()
    raise AIError(f"Azure unavailable after {attempts} attempts ({last})", throttled=last == "HTTP 429")


async def chat_json(messages: list, model: str, schema: dict, max_tokens: int = 4000, **limits):
    content, usage = await chat(messages, model, schema, max_tokens, **limits)
    try:
        return json.loads(content), usage
    except ValueError as exc:
        raise AIError("the model answer was not valid") from exc
