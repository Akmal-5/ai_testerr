"""Helpers to pass untrusted user content to the model as delimited data (T2, H4)."""

from __future__ import annotations

import json
from typing import Any


def data_block(tag: str, payload: Any) -> str:
    """JSON inside <tag>...</tag>. '</' is escaped so user text cannot close the block early."""
    body = json.dumps(payload, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return f"<{tag}>\n{body}\n</{tag}>"
