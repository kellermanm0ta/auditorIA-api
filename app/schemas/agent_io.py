"""Schemas de entrada/saída trocados entre o orquestrador e os agentes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.findings import Category, Finding, Severity


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ScanMetadata(BaseModel):
    """Metadados de origem do scan (vindos do CI/CD ou do MCP Server)."""

    repo: str | None = None
    branch: str | None = None
    commit_sha: str | None = None
    pr_number: int | None = None


class ScannedFile(BaseModel):
    """Um arquivo de código a ser analisado."""

    path: str
    content: str
    changed_ranges: list[tuple[int, int]] = Field(default_factory=list)
    is_new: bool = False


class ScanContext(BaseModel):
    """Pacote enviado pelo Coordenador aos agentes especialistas."""

    scan_id: str
    metadata: ScanMetadata
    language: str = "unknown"
    mode: Literal["diff", "archive"] = "archive"
    files: list[ScannedFile] = Field(default_factory=list)
    limits: dict[str, int] = Field(default_factory=dict)


class AgentResult(BaseModel):
    """Resultado bruto de um agente especialista (com isolamento de falhas)."""

    agent: str
    status: Literal["ok", "error", "skipped"] = "ok"
    findings: list[Finding] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    duration_ms: int = 0


class ScanSummary(BaseModel):
    """Resumo numérico exibido na API e nos cards do relatório."""

    total: int = 0
    secrets: int = 0
    code_smells: int = 0
    conventions: int = 0
    by_severity: dict[str, int] = Field(
        default_factory=lambda: {s.value: 0 for s in Severity}
    )

    @classmethod
    def from_findings(cls, findings: list[Finding]) -> "ScanSummary":
        summary = cls()
        summary.total = len(findings)
        for f in findings:
            if f.category == Category.secret:
                summary.secrets += 1
            elif f.category == Category.code_smell:
                summary.code_smells += 1
            elif f.category == Category.convention:
                summary.conventions += 1
            summary.by_severity[f.severity.value] = summary.by_severity.get(f.severity.value, 0) + 1
        return summary


class QualityGateResult(BaseModel):
    """Veredito do Quality Gate."""

    passed: bool = True
    reasons: list[str] = Field(default_factory=list)


class ConsolidatedReport(BaseModel):
    """Relatório consolidado — entrada do Report Generator e do persistence."""

    scan_id: str
    status: Literal["passed", "failed"] = "passed"
    metadata: ScanMetadata = Field(default_factory=ScanMetadata)
    language: str = "unknown"
    mode: Literal["diff", "archive"] = "archive"
    summary: ScanSummary = Field(default_factory=ScanSummary)
    quality_gate: QualityGateResult = Field(default_factory=QualityGateResult)
    findings: list[Finding] = Field(default_factory=list)
    agents: list[AgentResult] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=_utcnow)
