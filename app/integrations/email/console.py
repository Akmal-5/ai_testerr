"""Development sender: writes the message to the log instead of sending it (EMAIL_PROVIDER=console)."""

from __future__ import annotations

import logging
import sys

logger = logging.getLogger("app.email")


class ConsoleEmailSender:
    def __init__(self) -> None:
        self.outbox: list[dict[str, str]] = []

    async def send(self, *, to: str, subject: str, text: str) -> None:
        self.outbox.append({"to": to, "subject": subject, "text": text})
        logger.warning("email_console", extra={"to": to, "subject": subject, "text": text})
        # Plain text too: with LOG_JSON=false the log formatter hides extra fields, and the code must stay visible.
        print(f"\n===== EMAIL (console) to: {to} | {subject}\n{text}\n=====", file=sys.stdout, flush=True)
