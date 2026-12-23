"""Domain exception hierarchy (T4). Services raise only these, never HTTPException."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    code = "APP_ERROR"
    status_code = 500
    default_message = "Внутренняя ошибка сервера"

    def __init__(self, message: str | None = None, *, details: dict[str, Any] | None = None) -> None:
        self.message = message or self.default_message
        self.details = details or {}
        super().__init__(self.message)


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status_code = 404
    default_message = "Не найдено"


class ConflictError(AppError):
    code = "CONFLICT"
    status_code = 409
    default_message = "Конфликт состояния"


class ValidationAppError(AppError):
    code = "VALIDATION_ERROR"
    status_code = 422
    default_message = "Некорректные данные"


class AuthenticationError(AppError):
    code = "AUTHENTICATION_ERROR"
    status_code = 401
    default_message = "Требуется авторизация"


class PermissionDeniedError(AppError):
    code = "PERMISSION_DENIED"
    status_code = 403
    default_message = "Недостаточно прав"


class RateLimitError(AppError):
    code = "RATE_LIMIT"
    status_code = 429
    default_message = "Слишком много запросов, попробуйте позже"

    def __init__(self, message: str | None = None, *, retry_after: int | None = None) -> None:
        super().__init__(message, details={"retry_after": retry_after} if retry_after else None)
        self.retry_after = retry_after


class ExternalServiceError(AppError):
    code = "EXTERNAL_SERVICE_ERROR"
    status_code = 502
    default_message = "Внешний сервис недоступен"


class LLMError(ExternalServiceError):
    code = "LLM_ERROR"
    default_message = "ИИ-сервис временно недоступен, попробуйте позже"

    def __init__(
        self,
        message: str | None = None,
        *,
        retryable: bool = False,
        status: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details=details)
        self.retryable = retryable
        self.status = status


class LLMInvalidResponseError(LLMError):
    code = "LLM_INVALID_RESPONSE"
    default_message = "ИИ вернул некорректный ответ, попробуйте ещё раз"


class EmailDeliveryError(ExternalServiceError):
    code = "EMAIL_DELIVERY_FAILED"
    default_message = "Не удалось отправить письмо. Проверьте адрес или попробуйте позже"


class VoiceError(ExternalServiceError):
    code = "VOICE_ERROR"
    default_message = "Голосовой сервис временно недоступен, попробуйте позже или напишите текстом"
