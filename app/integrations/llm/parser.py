"""ResponseParser (T2): pull JSON out of a model reply (code fences, text around it) and validate it."""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"```(?:json|JSON)?\s*\n?(.*?)```", re.DOTALL)


class ResponseParseError(Exception):
    """Reply could not be turned into a valid schema instance. Message is fed back to the model."""


def _balanced_objects(text: str) -> list[str]:
    """All top-level {...} blocks, honouring strings and escapes."""
    found: list[str] = []
    depth = 0
    start = -1
    in_str = False
    escape = False
    for i, ch in enumerate(text):
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                found.append(text[start : i + 1])
    return found


def extract_json(text: str) -> Any:
    if text is None or not text.strip():
        raise ResponseParseError("empty response")
    text = text.strip().lstrip("﻿")
    candidates: list[str] = [text]
    candidates += [m.strip() for m in _FENCE.findall(text)]
    candidates += sorted(_balanced_objects(text), key=len, reverse=True)
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    raise ResponseParseError("no valid JSON object found in the response")


class ResponseParser:
    def parse(self, text: str, schema: type[T]) -> T:
        data = extract_json(text)
        try:
            return schema.model_validate(data)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}" for e in exc.errors()[:8]
            )
            raise ResponseParseError(f"JSON does not match the schema: {problems}") from exc
