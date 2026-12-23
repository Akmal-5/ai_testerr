"""Native Anthropic Messages API adapter. Structured output via a forced tool call with the JSON schema."""

from __future__ import annotations

import json

import httpx

from app.integrations.llm.base import LLMRawResponse, LLMRequest
from app.integrations.llm.http_errors import error_from_exception, error_from_status

ANTHROPIC_VERSION = "2023-06-01"


class AnthropicTransport:
    def __init__(
        self, *, http: httpx.AsyncClient, api_key: str, model: str, base_url: str = "", timeout: float = 60.0
    ) -> None:
        self.name = "anthropic"
        self._http = http
        self._url = (base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
        self._key = api_key
        self.model = model
        self._timeout = timeout

    async def complete(self, request: LLMRequest) -> LLMRawResponse:
        system = "\n\n".join(m.content for m in request.messages if m.role == "system")
        messages = [{"role": m.role, "content": m.content} for m in request.messages if m.role != "system"]
        tool = {
            "name": "submit_result",
            "description": f"Return the {request.schema_name} result.",
            "input_schema": request.json_schema,
        }
        payload = {
            "model": self.model,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "system": system,
            "messages": messages,
            "tools": [tool],
            "tool_choice": {"type": "tool", "name": "submit_result"},
        }
        try:
            response = await self._http.post(
                self._url,
                json=payload,
                headers={"x-api-key": self._key, "anthropic-version": ANTHROPIC_VERSION},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise error_from_exception(self.name, exc) from exc
        if response.status_code != 200:
            raise error_from_status(self.name, response)
        data = response.json()
        text = ""
        for block in data.get("content", []):
            if block.get("type") == "tool_use":
                text = json.dumps(block.get("input", {}), ensure_ascii=False)
                break
            if block.get("type") == "text":
                text += block.get("text", "")
        usage = data.get("usage") or {}
        return LLMRawResponse(
            text=text,
            provider=self.name,
            model=data.get("model", self.model),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            truncated=data.get("stop_reason") == "max_tokens",
        )
