"""Accept the URL forms hosting providers hand out (Render, Heroku, Neon) and make them SQLAlchemy-async ready."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_database_url(url: str) -> str:
    url = url.strip()
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            url = "postgresql+asyncpg://" + url[len(old) :]
            break
    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = []
        for key, val in parse_qsl(parts.query, keep_blank_values=True):
            if key == "sslmode":  # asyncpg spells it "ssl"
                key = "ssl"
            elif key == "channel_binding":  # not understood by asyncpg
                continue
            query.append((key, val))
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url
