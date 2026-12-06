"""Configuração central da aplicação (12-factor via variáveis de ambiente)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configurações carregadas do ambiente / arquivo .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    # ── Aplicação ────────────────────────────────────────────────────────
    app_name: str = "auditorIA-api"
    public_base_url: str = Field("http://localhost:8000", validation_alias="PUBLIC_BASE_URL")

    # ── Segurança ────────────────────────────────────────────────────────
    api_token: str = Field("dev-token-change-me", validation_alias="CODE_ANALYST_API_TOKEN")

    # ── Persistência ─────────────────────────────────────────────────────
    database_url: str = Field("sqlite+aiosqlite:///./data/auditoria.db", validation_alias="DATABASE_URL")

    # ── LLM ──────────────────────────────────────────────────────────────
    llm_provider: str = Field("openai", validation_alias="LLM_PROVIDER")
    llm_model: str = Field("gpt-4o-mini", validation_alias="LLM_MODEL")
    llm_timeout: float = Field(120.0, validation_alias="LLM_TIMEOUT")
    llm_max_concurrency: int = Field(4, validation_alias="LLM_MAX_CONCURRENCY")
    llm_max_retries: int = Field(3, validation_alias="LLM_MAX_RETRIES")

    openai_api_key: str | None = Field(None, validation_alias="OPENAI_API_KEY")
    anthropic_api_key: str | None = Field(None, validation_alias="ANTHROPIC_API_KEY")
    openrouter_api_key: str | None = Field(None, validation_alias="OPENROUTER_API_KEY")

    # ── Limites de ingestão / hardening ──────────────────────────────────
    max_upload_bytes: int = Field(20 * 1024 * 1024, validation_alias="MAX_UPLOAD_BYTES")
    max_files: int = Field(200, validation_alias="MAX_FILES")
    max_chars_per_file: int = Field(40_000, validation_alias="MAX_CHARS_PER_FILE")
    max_total_chars: int = Field(600_000, validation_alias="MAX_TOTAL_CHARS")
    scan_timeout_seconds: int = Field(300, validation_alias="SCAN_TIMEOUT_SECONDS")

    # ── Quality Gate ─────────────────────────────────────────────────────
    quality_gate_fail_on_any_secret: bool = Field(True, validation_alias="QUALITY_GATE_FAIL_ON_ANY_SECRET")
    quality_gate_fail_on_critical: bool = Field(True, validation_alias="QUALITY_GATE_FAIL_ON_CRITICAL")

    # ── Relatório ────────────────────────────────────────────────────────
    report_llm_summary: bool = Field(False, validation_alias="REPORT_LLM_SUMMARY")

    def report_url(self, scan_id: str) -> str:
        """URL absoluta do relatório HTML de um scan."""
        return f"{self.public_base_url.rstrip('/')}/reports/{scan_id}"


@lru_cache
def get_settings() -> Settings:
    """Retorna a instância única de Settings (cacheada)."""
    return Settings()
