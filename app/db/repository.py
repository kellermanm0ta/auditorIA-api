"""Repositório de acesso a dados para scans e findings."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_config import AppConfigModel
from app.models.finding import FindingModel
from app.models.scan import Scan
from app.schemas.agent_io import ConsolidatedReport, QualityGateResult, ScanSummary
from app.schemas.config import AppConfig
from app.schemas.findings import Finding, Severity

# Peso por severidade — usado para ordenar os achados do mais grave ao mais leve.
_SEVERITY_ORDER = {severity.value: severity.weight for severity in Severity}


def to_finding(model: FindingModel) -> Finding:
    """Converte um `FindingModel` (ORM) no schema canônico `Finding`."""
    try:
        metadata = json.loads(model.metadata_json or "{}")
    except (TypeError, ValueError):
        metadata = {}
    if not isinstance(metadata, dict):
        metadata = {}
    return Finding(
        id=model.id,
        category=model.category,  # type: ignore[arg-type]
        rule_id=model.rule_id,
        severity=model.severity,  # type: ignore[arg-type]
        title=model.title,
        description=model.description,
        file=model.file,
        line_start=model.line_start,
        line_end=model.line_end,
        code_snippet=model.code_snippet,
        suggestion=model.suggestion,
        agent=model.agent,
        metadata=metadata,
    )


class ScanRepository:
    """Operações de persistência de scans."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_scan(
        self,
        scan_id: str,
        *,
        repo: str | None,
        branch: str | None,
        commit_sha: str | None,
        pr_number: int | None,
        language: str | None,
        mode: str | None,
    ) -> Scan:
        scan = Scan(
            id=scan_id,
            status="processing",
            repo=repo,
            branch=branch,
            commit_sha=commit_sha,
            pr_number=pr_number,
            language=language,
            mode=mode,
            summary_json=ScanSummary().model_dump_json(),
            quality_gate_json=QualityGateResult().model_dump_json(),
        )
        self.session.add(scan)
        await self.session.commit()
        await self.session.refresh(scan)
        return scan

    async def get_scan(self, scan_id: str) -> Scan | None:
        return await self.session.get(Scan, scan_id)

    async def list_findings(self, scan_id: str) -> list[Finding]:
        """Retorna os achados de um scan ordenados por severidade (mais grave primeiro)."""
        result = await self.session.execute(
            select(FindingModel).where(FindingModel.scan_id == scan_id)
        )
        models = list(result.scalars().all())
        models.sort(
            key=lambda m: (
                -_SEVERITY_ORDER.get(m.severity, 0),
                m.file or "",
                m.line_start or 0,
                m.rule_id or "",
            )
        )
        return [to_finding(model) for model in models]

    async def finalize_scan(
        self,
        scan_id: str,
        report: ConsolidatedReport,
        report_html: str | None,
        *,
        error: str | None = None,
    ) -> None:
        scan = await self.session.get(Scan, scan_id)
        if scan is None:
            return

        scan.status = report.status
        scan.summary_json = report.summary.model_dump_json()
        scan.quality_gate_json = report.quality_gate.model_dump_json()
        scan.language = report.language
        scan.mode = report.mode
        scan.report_html = report_html
        scan.error = error
        scan.updated_at = datetime.now(timezone.utc)

        # Substitui os findings existentes (idempotência em reprocessamento).
        for existing in list(scan.findings):
            await self.session.delete(existing)
        await self.session.flush()

        for finding in report.findings:
            self.session.add(
                FindingModel(
                    id=finding.id,
                    scan_id=scan.id,
                    category=finding.category.value,
                    rule_id=finding.rule_id,
                    severity=finding.severity.value,
                    title=finding.title,
                    description=finding.description,
                    file=finding.file,
                    line_start=finding.line_start,
                    line_end=finding.line_end,
                    code_snippet=finding.code_snippet,
                    suggestion=finding.suggestion,
                    agent=finding.agent,
                    metadata_json=json.dumps(finding.metadata, ensure_ascii=False),
                )
            )

        await self.session.commit()

    async def mark_failed(self, scan_id: str, error: str) -> None:
        scan = await self.session.get(Scan, scan_id)
        if scan is None:
            return
        scan.status = "failed"
        scan.error = error
        scan.updated_at = datetime.now(timezone.utc)
        await self.session.commit()


class ConfigRepository:
    """Acesso à configuração em runtime (linha singleton ``id = 1``)."""

    _SINGLETON_ID = 1

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_row(self) -> AppConfigModel | None:
        return await self.session.get(AppConfigModel, self._SINGLETON_ID)

    async def upsert(self, config: AppConfig) -> AppConfigModel:
        row = await self.session.get(AppConfigModel, self._SINGLETON_ID)
        if row is None:
            row = AppConfigModel(id=self._SINGLETON_ID, data_json=config.model_dump_json())
            self.session.add(row)
        else:
            row.data_json = config.model_dump_json()
            row.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(row)
        return row

    async def delete(self) -> None:
        row = await self.session.get(AppConfigModel, self._SINGLETON_ID)
        if row is not None:
            await self.session.delete(row)
            await self.session.commit()
