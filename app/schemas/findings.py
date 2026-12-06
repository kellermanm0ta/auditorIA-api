"""Schemas canônicos de achados (findings) produzidos pelos agentes."""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


_SEVERITY_ALIASES: dict[str, str] = {
    "critical": "critical", "critico": "critical", "crítico": "critical",
    "critica": "critical", "crítica": "critical", "blocker": "critical",
    "fatal": "critical", "grave": "critical",
    "high": "high", "alto": "high", "alta": "high", "major": "high", "severo": "high",
    "medium": "medium", "medio": "medium", "médio": "medium", "media": "medium",
    "média": "medium", "moderate": "medium",
    "low": "low", "baixo": "low", "baixa": "low", "minor": "low",
    "info": "info", "information": "info", "informativo": "info",
    "trivial": "info", "hint": "info",
}


def normalize_severity(value: Any) -> str:
    """Normaliza a severidade para um valor do enum (aceita variações em pt/en)."""
    if isinstance(value, Severity):
        return value.value
    key = str(value or "").strip().lower()
    return _SEVERITY_ALIASES.get(key, Severity.medium.value)


class AgentFinding(BaseModel):
    """Achado como o LLM o produz — com **coerção tolerante** de campos.

    Modelos reais variam os nomes dos campos (ex.: ``line`` em vez de ``line_start``)
    e às vezes omitem ``severity``/``title``. Aqui normalizamos em vez de descartar.
    """

    model_config = ConfigDict(extra="ignore")

    rule_id: str = "GEN"
    severity: Severity = Severity.medium
    title: str = ""
    description: str = ""
    file: str = "unknown"
    line_start: int | None = None
    line_end: int | None = None
    code_snippet: str = ""
    suggestion: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)

        # Aliases de linha -> line_start / line_end.
        if d.get("line_start") is None:
            for key in ("line", "line_number", "lineno", "linenumber", "start_line", "startLine"):
                if d.get(key) is not None:
                    d["line_start"] = d[key]
                    break
        if d.get("line_end") is None:
            for key in ("end_line", "endLine", "lineEnd", "line_end_number"):
                if d.get(key) is not None:
                    d["line_end"] = d[key]
                    break
        for key in ("line_start", "line_end"):
            if d.get(key) is not None:
                try:
                    d[key] = int(d[key])
                except (TypeError, ValueError):
                    d[key] = None

        # Severidade: default + normalização.
        d["severity"] = normalize_severity(d.get("severity"))

        # rule_id / file: nunca vazios (evita descartar o item).
        if not d.get("rule_id"):
            d["rule_id"] = "GEN"
        if not d.get("file"):
            d["file"] = "unknown"

        # title: deriva de description/rule_id quando ausente.
        if not d.get("title"):
            desc = str(d.get("description") or "").strip()
            d["title"] = (desc.splitlines()[0][:120] if desc else str(d["rule_id"]))

        return d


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
