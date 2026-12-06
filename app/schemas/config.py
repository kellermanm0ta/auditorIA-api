"""Schemas da configuração em runtime do serviço.

A configuração efetiva (`AppConfig`) é sempre válida e completa; os *patches*
(`AppConfigPatch` e aninhados) permitem atualização parcial. Os defaults são
derivados de `Settings`, de modo que "restore to default" volta ao comportamento
de fábrica.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


# ── Configuração efetiva (completa) ──────────────────────────────────────
class AgentToggle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True


class AgentsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code_smell: AgentToggle = Field(default_factory=AgentToggle)
    convention: AgentToggle = Field(default_factory=AgentToggle)
    secrets: AgentToggle = Field(default_factory=AgentToggle)

    def is_enabled(self, agent_name: str) -> bool:
        """Retorna True se o agente está habilitado (agente desconhecido = habilitado)."""
        toggle: AgentToggle | None = getattr(self, agent_name, None)
        return toggle.enabled if toggle is not None else True


class QualityGateConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fail_on_any_secret: bool = True
    fail_on_critical: bool = True


class ReportConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    llm_summary: bool = False


class AppConfig(BaseModel):
    """Configuração efetiva do serviço."""

    model_config = ConfigDict(extra="forbid")

    agents: AgentsConfig = Field(default_factory=AgentsConfig)
    quality_gate: QualityGateConfig = Field(default_factory=QualityGateConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)


# ── Patches parciais (todos os campos opcionais) ─────────────────────────
class AgentTogglePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None


class AgentsConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code_smell: AgentTogglePatch | None = None
    convention: AgentTogglePatch | None = None
    secrets: AgentTogglePatch | None = None


class QualityGateConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fail_on_any_secret: bool | None = None
    fail_on_critical: bool | None = None


class ReportConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    llm_summary: bool | None = None


class AppConfigPatch(BaseModel):
    """Corpo aceito em `PUT /api/v1/config` (merge parcial)."""

    model_config = ConfigDict(extra="forbid")

    agents: AgentsConfigPatch | None = None
    quality_gate: QualityGateConfigPatch | None = None
    report: ReportConfigPatch | None = None


class ConfigResponse(BaseModel):
    """Resposta de GET/PUT/DELETE /api/v1/config."""

    config: AppConfig
    defaults: AppConfig
    is_overridden: bool
    updated_at: datetime | None = None
