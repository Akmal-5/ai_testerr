from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession


class Repository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @property
    def dialect(self) -> str:
        return self.session.bind.dialect.name if self.session.bind else ""


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so user input is matched literally (M8)."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
