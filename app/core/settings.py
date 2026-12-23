"""Application settings, validated once at startup (T6)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LLMProvider = Literal["openai_compat", "anthropic", "fake"]
EmailProvider = Literal["brevo", "console"]
STTProvider = Literal["auto", "openai_compat", "fake", "none"]
TTSProvider = Literal["auto", "edge", "openai_compat", "fake", "none"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- app ---
    app_name: str = "AI Interview Prep"
    environment: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    log_json: bool = True
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # --- database ---
    database_url: str
    db_echo: bool = False

    # --- auth ---
    secret_key: SecretStr
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 14
    verification_code_ttl_minutes: int = 10
    verification_max_attempts: int = 5
    pending_cleanup_interval_seconds: int = 600

    # --- rate limits ---
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    register_per_ip_per_hour: int = 10
    resend_per_email_per_hour: int = 5
    quiz_daily_limit: int = 20
    interview_daily_limit: int = 10

    # --- quiz / interview ---
    quiz_questions_count: int = 10
    quiz_session_ttl_minutes: int = 180
    recent_questions_window: int = 30
    interview_default_max_turns: int = 8
    interview_max_turns_limit: int = 15
    interview_token_budget: int = 60_000

    # --- LLM (T1): provider and model come only from env ---
    llm_provider: LLMProvider = "openai_compat"
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    llm_base_url: str = ""
    llm_json_mode: Literal["json_schema", "json_object", "none"] = "json_schema"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_backoff_base_seconds: float = 1.0
    llm_invalid_response_retries: int = 2
    llm_generation_temperature: float = 0.7
    llm_evaluation_temperature: float = 0.1
    llm_generation_max_tokens: int = 4000
    llm_evaluation_max_tokens: int = 8000

    career_hourly_limit: int = 20
    career_max_tokens: int = 6000

    llm_fallback_provider: LLMProvider | None = None
    llm_fallback_model: str = ""
    llm_fallback_api_key: SecretStr | None = None
    llm_fallback_base_url: str = ""

    # --- voice messages: speech-to-text and natural text-to-speech ---
    # auto: STT = OpenAI-compatible Whisper with the LLM key (Groq), TTS = Microsoft neural voices (edge).
    voice_stt_provider: STTProvider = "auto"
    voice_stt_base_url: str = ""  # empty: LLM_BASE_URL
    voice_stt_api_key: SecretStr | None = None  # empty: LLM_API_KEY
    voice_stt_model: str = "whisper-large-v3-turbo"
    voice_tts_provider: TTSProvider = "auto"
    voice_tts_base_url: str = "https://api.openai.com/v1"  # only for openai_compat TTS
    voice_tts_api_key: SecretStr | None = None
    voice_tts_model: str = "gpt-4o-mini-tts"
    voice_tts_voice_female: str = "nova"  # openai_compat voices
    voice_tts_voice_male: str = "onyx"
    voice_edge_ru_female: str = "ru-RU-SvetlanaNeural"
    voice_edge_ru_male: str = "ru-RU-DmitryNeural"
    voice_edge_en_female: str = "en-US-AvaMultilingualNeural"
    voice_edge_en_male: str = "en-US-AndrewMultilingualNeural"
    voice_edge_rate: str = "+0%"
    voice_edge_proxy: str = ""
    voice_timeout_seconds: float = 60.0
    voice_max_audio_bytes: int = 10 * 1024 * 1024
    voice_max_audio_seconds: int = 180
    voice_max_tts_chars: int = 3000
    voice_stt_hourly_limit: int = 120
    voice_tts_hourly_limit: int = 400
    voice_tts_cache_items: int = 200

    # --- email (T7) ---
    email_provider: EmailProvider = "brevo"
    brevo_api_key: SecretStr | None = None
    brevo_api_url: str = "https://api.brevo.com/v3/smtp/email"
    email_sender_name: str = "AI Interview Prep"
    email_sender_address: str = ""
    email_timeout_seconds: float = 10.0

    @field_validator(
        "llm_fallback_provider",
        "llm_fallback_api_key",
        "brevo_api_key",
        "llm_api_key",
        "voice_stt_api_key",
        "voice_tts_api_key",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        from app.db.url import normalize_database_url

        return normalize_database_url(value) if isinstance(value, str) else value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("["):
                import json

                return json.loads(value)
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("secret_key")
    @classmethod
    def _secret_strength(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters (RFC 7518 for HS256)")
        return value

    @model_validator(mode="after")
    def _check_providers(self) -> Settings:
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must be an explicit whitelist, '*' is not allowed")
        if self.llm_provider != "fake":
            if not self.llm_model:
                raise ValueError("LLM_MODEL is required")
            if self.llm_api_key is None or not self.llm_api_key.get_secret_value():
                raise ValueError("LLM_API_KEY is required")
            if self.llm_provider == "openai_compat" and not self.llm_base_url:
                raise ValueError("LLM_BASE_URL is required for openai_compat provider")
        if self.llm_fallback_provider and self.llm_fallback_provider != "fake":
            if not self.llm_fallback_model or self.llm_fallback_api_key is None:
                raise ValueError("LLM_FALLBACK_MODEL and LLM_FALLBACK_API_KEY are required for fallback")
        if self.voice_tts_provider == "openai_compat" and self.voice_tts_api_key is None:
            raise ValueError("VOICE_TTS_API_KEY is required for openai_compat text-to-speech")
        if self.voice_stt_provider == "openai_compat" and not (self.voice_stt_api_key or self.llm_api_key):
            raise ValueError("VOICE_STT_API_KEY (or LLM_API_KEY) is required for openai_compat speech-to-text")
        if self.email_provider == "brevo":
            if self.brevo_api_key is None or not self.email_sender_address:
                raise ValueError("BREVO_API_KEY and EMAIL_SENDER_ADDRESS are required for brevo")
        return self

    @property
    def stt_provider(self) -> str:
        """Resolved speech-to-text provider ("auto" picks what the current keys allow)."""
        if self.voice_stt_provider != "auto":
            return self.voice_stt_provider
        if self.llm_provider == "fake":
            return "fake"
        if self.voice_stt_api_key is not None:
            return "openai_compat"
        if self.llm_provider == "openai_compat" and self.llm_api_key is not None:
            return "openai_compat"
        return "none"

    @property
    def tts_provider(self) -> str:
        if self.voice_tts_provider != "auto":
            return self.voice_tts_provider
        return "fake" if self.llm_provider == "fake" else "edge"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
