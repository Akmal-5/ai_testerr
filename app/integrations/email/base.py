from __future__ import annotations

from typing import Protocol


class EmailSender(Protocol):
    async def send(self, *, to: str, subject: str, text: str) -> None:
        """Raises EmailDeliveryError if the provider did not accept the message."""
