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
from app.schemas.config import AppConfig
from app.schemas.findings import Category, Finding, Severity
from app.services.config import default_config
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

    def _resolve_config(self, config: AppConfig | None) -> AppConfig:
        return config if config is not None else default_config(self.settings)

    def filter_files(self, context: ScanContext) -> ScanContext:
        """Remove arquivos irrelevantes (node_modules, lockfiles, binários...)."""
        before = len(context.files)
        context.files = [f for f in context.files if is_relevant_path(f.path)]
        removed = before - len(context.files)
        if removed:
            logger.info("Coordenador filtrou %d de %d arquivos irrelevantes.", removed, before)
        return context

    async def run(
        self, context: ScanContext, config: AppConfig | None = None
    ) -> ConsolidatedReport:
        """Executa os especialistas habilitados em paralelo e consolida o relatório."""
        config = self._resolve_config(config)
        context = self.filter_files(context)

        active: list[BaseAgent] = []
        skipped: list[AgentResult] = []
        for agent in self.specialists:
            if config.agents.is_enabled(agent.name):
                active.append(agent)
            else:
                logger.info("Agente '%s' desabilitado por configuração (bypass).", agent.name)
                skipped.append(
                    AgentResult(
                        agent=agent.name,
                        status="skipped",
                        findings=[],
                        stats={"reason": "desabilitado por configuração"},
                    )
                )

        results = await asyncio.gather(
            *(agent.run(context, self.semaphore) for agent in active),
            return_exceptions=False,
        )
        all_results = list(results) + skipped
        return self.consolidate(context, all_results, config)

    def consolidate(
        self,
        context: ScanContext,
        results: list[AgentResult],
        config: AppConfig | None = None,
    ) -> ConsolidatedReport:
        """Mescla os achados, aplica dedupe/sort, sanitiza e avalia o Quality Gate."""
        config = self._resolve_config(config)
        findings: list[Finding] = []
        for result in results:
            findings.extend(result.findings)

        findings = self._drop_cross_category_secrets(findings)
        findings = self._sanitize(findings)
        findings = self._dedupe(findings)
        findings.sort(key=lambda f: (-f.severity.weight, f.file, f.line_start or 0))

        summary = ScanSummary.from_findings(findings)
        quality_gate = self.apply_quality_gate(summary, config)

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

    def apply_quality_gate(
        self, summary: ScanSummary, config: AppConfig | None = None
    ) -> QualityGateResult:
        """Regra de gate: reprova se houver segredo exposto ou achado crítico."""
        config = self._resolve_config(config)
        reasons: list[str] = []
        if config.quality_gate.fail_on_any_secret and summary.secrets > 0:
            reasons.append(f"{summary.secrets} segredo(s) exposto(s) detectado(s)")
        critical = summary.by_severity.get(Severity.critical.value, 0)
        if config.quality_gate.fail_on_critical and critical > 0:
            reasons.append(f"{critical} problema(s) de severidade crítica")
        return QualityGateResult(passed=not reasons, reasons=reasons)

    @staticmethod
    def _drop_cross_category_secrets(findings: list[Finding]) -> list[Finding]:
        """Remove de agentes não-secret os achados cujo trecho contém um segredo.

        Evita duplicidade: o agente Secrets é a fonte de verdade para credenciais.
        """
        kept: list[Finding] = []
        for finding in findings:
            if finding.category != Category.secret:
                text = " ".join(
                    filter(None, (finding.code_snippet, finding.description, finding.title))
                )
                if text and sanitize_text(text) != text:  # o mascaramento alteraria -> é segredo
                    continue
            kept.append(finding)
        return kept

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
