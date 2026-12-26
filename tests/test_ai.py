"""Azure may upgrade a deployment by itself. A newer model refuses a temperature, and the service must carry on."""
import asyncio
import json

import httpx

from copilot import ai


def test_adapts_when_the_model_refuses_a_temperature(monkeypatch):
    sent = []

    def azure(request):
        body = json.loads(request.content)
        sent.append(body)
        if "temperature" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature' does not support 0 with this model."}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}], "usage": {}})
    for k, v in {"AZURE_API_KEY": "k", "AZURE_OPENAI_ENDPOINT": "https://azure.test"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(ai, "_thinking", set())
    monkeypatch.setattr(ai, "_client", httpx.AsyncClient(transport=httpx.MockTransport(azure)))

    async def twice():
        return [(await ai.chat([], "new-model", max_tokens=100))[0] for _ in range(2)]
    async def together():
        return [r[0] for r in await asyncio.gather(*[ai.chat([], "other-model") for _ in range(4)])]
    assert asyncio.run(together()) == ["ok"] * 4
    sent.clear()
    monkeypatch.setattr(ai, "_client", httpx.AsyncClient(transport=httpx.MockTransport(azure)))
    assert asyncio.run(twice()) == ["ok", "ok"]
    assert ["temperature" in b for b in sent] == [True, False, False] and sent[-1]["max_completion_tokens"] == 300
