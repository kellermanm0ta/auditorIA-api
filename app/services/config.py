"""Serviço de configuração em runtime.

Responsabilidades:
- derivar os **defaults** a partir de `Settings` (comportamento de fábrica);
- ler a **configuração efetiva** (override persistido ou defaults);
- aplicar **patches parciais** (deep-merge);
- **resetar** para os defaults.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.repository import ConfigRepository
from app.schemas.config import AppConfig, QualityGateConfig, ReportConfig


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge recursivo de dicionários; valores ``None`` no override são ignorados."""
    result = dict(base)
    for key, value in override.items():
        if value is None:
            continue
        current = result.get(key)
        if isinstance(value, dict) and isinstance(current, dict):
            result[key] = _deep_merge(current, value)
        else:
            result[key] = value
    return result


def default_config(settings: Settings) -> AppConfig:
    """Configuração de fábrica, derivada das variáveis de ambiente."""
    return AppConfig(
        quality_gate=QualityGateConfig(
            fail_on_any_secret=settings.quality_gate_fail_on_any_secret,
            fail_on_critical=settings.quality_gate_fail_on_critical,
        ),
        report=ReportConfig(llm_summary=settings.report_llm_summary),
    )


class ConfigService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    # ── Defaults ─────────────────────────────────────────────────────────
    def defaults(self) -> AppConfig:
        """Configuração de fábrica, derivada das variáveis de ambiente."""
        return default_config(self.settings)

    # ── Leitura ──────────────────────────────────────────────────────────
    async def get_with_meta(
        self, session: AsyncSession
    ) -> tuple[AppConfig, bool, datetime | None]:
        """Retorna ``(config_efetiva, is_overridden, updated_at)``."""
        row = await ConfigRepository(session).get_row()
        defaults = self.defaults()
        if row is None:
            return defaults, False, None
        try:
            stored = AppConfig.model_validate_json(row.data_json or "{}")
        except Exception:  # noqa: BLE001 — dado corrompido cai para o default
            return defaults, True, row.updated_at
        return stored, True, row.updated_at

    async def get_effective(self, session: AsyncSession) -> AppConfig:
        config, _, _ = await self.get_with_meta(session)
        return config

    # ── Escrita ──────────────────────────────────────────────────────────
    async def update(self, session: AsyncSession, patch: dict[str, Any]) -> AppConfig:
        """Aplica um patch parcial sobre a configuração efetiva e persiste."""
        current, _, _ = await self.get_with_meta(session)
        merged = _deep_merge(current.model_dump(), patch)
        new_config = AppConfig.model_validate(merged)
        await ConfigRepository(session).upsert(new_config)
        return new_config

    async def reset(self, session: AsyncSession) -> AppConfig:
        """Remove o override e volta ao comportamento de fábrica."""
        await ConfigRepository(session).delete()
        return self.defaults()

    # ── Utilitários ──────────────────────────────────────────────────────
    def merge(self, base: AppConfig, override: dict[str, Any] | None) -> AppConfig:
        """Merge de um override (ex.: por scan) sobre uma config base."""
        if not override:
            return base
        return AppConfig.model_validate(_deep_merge(base.model_dump(), override))
