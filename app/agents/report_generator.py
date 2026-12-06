"""Agente Report Generator — transforma o JSON consolidado em relatório HTML."""

from __future__ import annotations

import logging

from app.config import Settings
from app.llm.base import LLMProvider
from app.schemas.agent_io import ConsolidatedReport
from app.schemas.config import AppConfig
from app.services.report_renderer import render_report

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """[AGENT:report_generator]
Você é um tech lead que escreve resumos executivos de auditorias de código.
Com base no resumo numérico fornecido, escreva 2 a 4 frases objetivas em português,
destacando os riscos mais relevantes e a prioridade de correção. Não invente dados."""


class ReportGeneratorAgent:
    name = "report_generator"

    def __init__(self, provider: LLMProvider, settings: Settings) -> None:
        self.provider = provider
        self.settings = settings

    async def generate(self, report: ConsolidatedReport, config: AppConfig | None = None) -> str:
        """Gera o HTML do relatório (com narrativa opcional via LLM)."""
        use_llm = config.report.llm_summary if config is not None else self.settings.report_llm_summary
        narrative: str | None = None
        if use_llm:
            try:
                narrative = await self._narrative(report)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Falha ao gerar narrativa do relatório: %s", exc)
        return render_report(report, narrative)

    async def _narrative(self, report: ConsolidatedReport) -> str:
        summary = report.summary
        user = (
            f"Status do Quality Gate: {'APROVADO' if report.quality_gate.passed else 'REPROVADO'}\n"
            f"Motivos: {', '.join(report.quality_gate.reasons) or 'nenhum'}\n"
            f"Total de achados: {summary.total}\n"
            f"Segredos: {summary.secrets} | Code smells: {summary.code_smells} | Convenções: {summary.conventions}\n"
            f"Por severidade: {summary.by_severity}\n"
        )
        return await self.provider.complete_text(system=_SYSTEM_PROMPT, user=user)
