"""Topic labels of the skill map: one stable key per topic, whatever wording the model chose.

"Замыкания", "замыкания." and "Замыкания в Python" (for Python) all get the key "замыкания".
"""

from __future__ import annotations

import re
from collections.abc import Iterable

MAX_TOPIC_LEN = 120
DEFAULT_KEY = "общее"

# '#' and '+' stay: they carry meaning in "C#" and "C++".
_PUNCT = re.compile(r"[^\w\s#+]", re.UNICODE)
# Connectors left dangling once the language name is removed ("замыкания в python" -> "замыкания").
_EDGE_WORDS = {"в", "во", "на", "для", "и", "c", "с", "in", "for", "of", "and"}


def _tokens(text: str) -> list[str]:
    text = text.lower().replace("ё", "е")
    return _PUNCT.sub(" ", text.replace("_", " ")).split()


def topic_key(topic: str, language: str | None = None) -> str:
    """Case, spaces, punctuation and ё/е do not matter; the language name itself is dropped."""
    tokens = _tokens(topic)
    if language:
        lang = set(_tokens(language))
        stripped = [t for t in tokens if t not in lang]
        while stripped and stripped[-1] in _EDGE_WORDS:
            stripped.pop()
        while stripped and stripped[0] in _EDGE_WORDS:
            stripped.pop(0)
        if stripped:  # a topic that is only the language name keeps it
            tokens = stripped
    return " ".join(tokens)[:MAX_TOPIC_LEN].strip() or DEFAULT_KEY


def clean_label(topic: str) -> str:
    return re.sub(r"\s+", " ", topic).strip()[:MAX_TOPIC_LEN] or DEFAULT_KEY


def canonical_label(topic: str, known: Iterable[str], language: str | None = None) -> str:
    """The user's existing label for the same topic, if there is one; otherwise the cleaned label."""
    key = topic_key(topic, language)
    for label in known:
        if topic_key(label, language) == key:
            return label
    return clean_label(topic)
