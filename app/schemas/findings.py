"""Schemas canônicos de achados (findings) produzidos pelos agentes."""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class Severity(str, Enum):
    """Severidade padronizada — usada nos gráficos e no Quality Gate."""

    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"

    @property
    def weight(self) -> int:
        return {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}[self.value]


class Category(str, Enum):
    """Categoria do achado (mapeia 1:1 com os agentes especialistas)."""

    code_smell = "code_smell"
    convention = "convention"
    secret = "secret"


def _new_id() -> str:
    return str(uuid4())


class AgentFinding(BaseModel):
    """Achado como o LLM o produz (sem id/agente/categoria — preenchidos no parse)."""

    rule_id: str = Field(description="Identificador da regra, ex: CS-COMPLEXITY")
    severity: Severity
    title: str
    description: str = ""
    file: str
    line_start: int | None = None
    line_end: int | None = None
    code_snippet: str = ""
    suggestion: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentOutput(BaseModel):
    """Contrato de saída esperado de um agente especialista via LLM."""

    findings: list[AgentFinding] = Field(default_factory=list)


class Finding(BaseModel):
    """Achado canônico consolidado (o que é persistido e exibido)."""

    id: str = Field(default_factory=_new_id)
    category: Category
    rule_id: str
    severity: Severity
    title: str
    description: str = ""
    file: str
    line_start: int | None = None
    line_end: int | None = None
    code_snippet: str = ""
    suggestion: str = ""
    agent: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)

    def location(self) -> str:
        if self.line_start is None:
            return self.file
        if self.line_end and self.line_end != self.line_start:
            return f"{self.file}:{self.line_start}-{self.line_end}"
        return f"{self.file}:{self.line_start}"
