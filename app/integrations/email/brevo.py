"""Brevo adapter (T7, H7): shared client, timeout, response status check, EmailDeliveryError."""

from __future__ import annotations

import logging

import httpx

from app.core.exceptions import EmailDeliveryError

logger = logging.getLogger("app.email")


class BrevoEmailSender:
    def __init__(
        self,
        *,
        http: httpx.AsyncClient,
        api_key: str,
        api_url: str,
        sender_name: str,
        sender_address: str,
        timeout: float,
    ) -> None:
        self._http = http
        self._key = api_key
        self._url = api_url
        self._sender = {"name": sender_name, "email": sender_address}
        self._timeout = timeout

    async def send(self, *, to: str, subject: str, text: str) -> None:
        try:
            response = await self._http.post(
                self._url,
                headers={"api-key": self._key, "accept": "application/json"},
                json={"sender": self._sender, "to": [{"email": to}], "subject": subject, "textContent": text},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            logger.error("email_failed", extra={"reason": type(exc).__name__})
            raise EmailDeliveryError() from exc
        if response.status_code not in (200, 201, 202):
            logger.error("email_rejected", extra={"status": response.status_code, "body": response.text[:300]})
            raise EmailDeliveryError()
        logger.info("email_sent", extra={"message_id": (response.json() or {}).get("messageId")})
