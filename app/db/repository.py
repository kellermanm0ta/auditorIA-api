"""Repositório de acesso a dados para scans e findings."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finding import FindingModel
from app.models.scan import Scan
from app.schemas.agent_io import ConsolidatedReport, QualityGateResult, ScanSummary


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
