"""Azure OpenAI client. Only regional (South India) deployments are used so prompts stay in India."""
import asyncio
import json
import os
import time

import httpx

USD_INR = 90.0
# USD per 1M tokens (input, output); regional list price assumption, documented in docs/EVALS.md
PRICES = {"claims-vision-in": (0.44, 1.76), "claims-gpt4o-in": (2.75, 11.0)}
_client: httpx.AsyncClient | None = None


class AIError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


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


async def chat(messages: list, model: str, response_format: dict | None = None, max_tokens: int = 4000, attempts: int = 5):
    """Returns (content, usage). Retries 429/5xx/timeouts with backoff, honouring Retry-After."""
    url = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/") + "/openai/v1/chat/completions"
    body = {"model": model, "messages": messages, "temperature": 0, "max_completion_tokens": max_tokens}
    if response_format:
        body["response_format"] = response_format
    started, last = time.monotonic(), "no attempt"
    for attempt in range(attempts):
        delay = min(2**attempt, 20)
        try:
            r = await client().post(url, json=body, headers={"api-key": os.environ["AZURE_API_KEY"]})
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        else:
            if r.status_code == 200:
                data = r.json()
                choice, u = data["choices"][0], data.get("usage", {})
                if choice.get("finish_reason") in ("length", "content_filter") or not choice["message"].get("content"):
                    raise AIError(f"incomplete model answer: {choice.get('finish_reason')}")
                tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
                pin, pout = PRICES.get(model, (0, 0))
                usage = {"model": model, "tokens_in": tin, "tokens_out": tout,
                         "cost_inr": round((tin * pin + tout * pout) / 1e6 * USD_INR, 4),
                         "ms": int((time.monotonic() - started) * 1000)}
                return choice["message"]["content"], usage
            last = f"HTTP {r.status_code}"
            if r.status_code not in (408, 409, 429) and r.status_code < 500:
                raise AIError(f"Azure rejected the request ({last})", retryable=False)
            try:
                delay = max(delay, float(r.headers.get("retry-after", 0)))
            except ValueError:
                pass
        if attempt < attempts - 1:
            await asyncio.sleep(min(delay, 30))
    raise AIError(f"Azure unavailable after {attempts} attempts ({last})")


async def chat_json(messages: list, model: str, schema: dict, max_tokens: int = 4000):
    content, usage = await chat(messages, model, schema, max_tokens)
    return json.loads(content), usage
