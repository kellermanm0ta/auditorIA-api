"""Agente Coordenador — orquestra os especialistas e consolida o resultado."""

from __future__ import annotations

import asyncio
import logging

from app.agents.base import BaseAgent
from app.agents.code_smell import CodeSmellAgent
from app.agents.convention import ConventionAgent
from app.agents.secrets import SecretsAgent
from app.config import Settings
from app.llm.base import LLMProvider
from app.schemas.agent_io import (
    AgentResult,
    ConsolidatedReport,
    QualityGateResult,
    ScanContext,
    ScanSummary,
)
from app.schemas.findings import Category, Finding, Severity
from app.services.ingest import is_relevant_path
from app.services.masking import sanitize_text

logger = logging.getLogger(__name__)


class CoordinatorAgent:
    """Recebe o contexto, filtra ruído, dispara os 3 especialistas em paralelo
    e consolida tudo aplicando o Quality Gate."""

    def __init__(self, provider: LLMProvider, settings: Settings) -> None:
        self.settings = settings
        self.semaphore = asyncio.Semaphore(settings.llm_max_concurrency)
        self.specialists: list[BaseAgent] = [
            CodeSmellAgent(provider, settings),
            ConventionAgent(provider, settings),
            SecretsAgent(provider, settings),
        ]

    def filter_files(self, context: ScanContext) -> ScanContext:
        """Remove arquivos irrelevantes (node_modules, lockfiles, binários...)."""
        before = len(context.files)
        context.files = [f for f in context.files if is_relevant_path(f.path)]
        removed = before - len(context.files)
        if removed:
            logger.info("Coordenador filtrou %d de %d arquivos irrelevantes.", removed, before)
        return context

    async def run(self, context: ScanContext) -> ConsolidatedReport:
        """Executa os especialistas em paralelo e consolida o relatório final."""
        context = self.filter_files(context)

        results = await asyncio.gather(
            *(agent.run(context, self.semaphore) for agent in self.specialists),
            return_exceptions=False,
        )
        results = list(results)

        report = self.consolidate(context, results)
        return report

    def consolidate(self, context: ScanContext, results: list[AgentResult]) -> ConsolidatedReport:
        """Mescla os achados, aplica dedupe/sort, sanitiza e avalia o Quality Gate."""
        findings: list[Finding] = []
        for result in results:
            findings.extend(result.findings)

        findings = self._sanitize(findings)
        findings = self._dedupe(findings)
        findings.sort(key=lambda f: (-f.severity.weight, f.file, f.line_start or 0))

        summary = ScanSummary.from_findings(findings)
        quality_gate = self.apply_quality_gate(summary)

        report = ConsolidatedReport(
            scan_id=context.scan_id,
            status="passed" if quality_gate.passed else "failed",
            metadata=context.metadata,
            language=context.language,
            mode=context.mode,
            summary=summary,
            quality_gate=quality_gate,
            findings=findings,
            agents=results,
        )
        return report

    def apply_quality_gate(self, summary: ScanSummary) -> QualityGateResult:
        """Regra de gate: reprova se houver segredo exposto ou achado crítico."""
        reasons: list[str] = []
        if self.settings.quality_gate_fail_on_any_secret and summary.secrets > 0:
            reasons.append(f"{summary.secrets} segredo(s) exposto(s) detectado(s)")
        critical = summary.by_severity.get(Severity.critical.value, 0)
        if self.settings.quality_gate_fail_on_critical and critical > 0:
            reasons.append(f"{critical} problema(s) de severidade crítica")
        return QualityGateResult(passed=not reasons, reasons=reasons)

    @staticmethod
    def _sanitize(findings: list[Finding]) -> list[Finding]:
        """Defesa em profundidade: mascara segredos em qualquer trecho exibido."""
        for finding in findings:
            finding.code_snippet = sanitize_text(finding.code_snippet)
            finding.description = sanitize_text(finding.description)
            finding.suggestion = sanitize_text(finding.suggestion)
            finding.title = sanitize_text(finding.title)
        return findings

    @staticmethod
    def _dedupe(findings: list[Finding]) -> list[Finding]:
        seen: set[tuple[str, str, int | None]] = set()
        unique: list[Finding] = []
        for finding in findings:
            key = (finding.rule_id, finding.file, finding.line_start)
            if key in seen:
                continue
            seen.add(key)
            unique.append(finding)
        return unique
