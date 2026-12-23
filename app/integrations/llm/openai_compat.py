"""Adapter for any OpenAI-compatible Chat Completions API: Groq, OpenRouter, Together, OpenAI, vLLM..."""

from __future__ import annotations

from typing import Literal

import httpx

from app.integrations.llm.base import LLMRawResponse, LLMRequest
from app.integrations.llm.http_errors import error_from_exception, error_from_status


class OpenAICompatTransport:
    def __init__(
        self,
        *,
        http: httpx.AsyncClient,
        base_url: str,
        api_key: str,
        model: str,
        json_mode: Literal["json_schema", "json_object", "none"] = "json_schema",
        timeout: float = 60.0,
    ) -> None:
        self.name = "openai_compat"
        self._http = http
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._key = api_key
        self.model = model
        self._json_mode = json_mode
        self._timeout = timeout

    def _payload(self, request: LLMRequest) -> dict:
        payload: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if self._json_mode == "json_schema":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": request.schema_name, "schema": request.json_schema, "strict": False},
            }
        elif self._json_mode == "json_object":
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def complete(self, request: LLMRequest) -> LLMRawResponse:
        try:
            response = await self._http.post(
                self._url,
                json=self._payload(request),
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise error_from_exception(self.name, exc) from exc
        if response.status_code != 200:
            raise error_from_status(self.name, response)
        data = response.json()
        choice = (data.get("choices") or [{}])[0]
        usage = data.get("usage") or {}
        return LLMRawResponse(
            text=(choice.get("message") or {}).get("content") or "",
            provider=self.name,
            model=data.get("model", self.model),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            truncated=choice.get("finish_reason") == "length",
        )
