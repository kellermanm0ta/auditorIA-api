"""Schemas das respostas HTTP da API de scans."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.agent_io import QualityGateResult, ScanSummary
from app.schemas.findings import Finding


class ScanCreateResponse(BaseModel):
    """Resposta imediata (202 Accepted) ao criar um scan."""

    scan_id: str


class ScanStatusResponse(BaseModel):
    """Resposta de GET /api/v1/scans/{scan_id}."""

    scan_id: str
    status: Literal["processing", "passed", "failed"]
    summary: ScanSummary
    quality_gate: QualityGateResult | None = None
    report_url: str | None = None
    language: str | None = None
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ScanFindingsResponse(BaseModel):
    """Resposta de GET /api/v1/scans/{scan_id}/findings (achados estruturados)."""

    scan_id: str
    status: Literal["processing", "passed", "failed"]
    summary: ScanSummary
    quality_gate: QualityGateResult | None = None
    report_url: str | None = None
    language: str | None = None
    error: str | None = None
    findings: list[Finding] = []
