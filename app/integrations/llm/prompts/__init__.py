"""Versioned prompt templates (T2). Placeholders use string.Template syntax: $name."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent


@lru_cache
def _template(name: str, version: str) -> Template:
    return Template((PROMPTS_DIR / f"{name}.{version}.md").read_text(encoding="utf-8"))


def render(name: str, version: str = "v1", **values: object) -> str:
    return _template(name, version).substitute(**{k: str(v) for k, v in values.items()})
