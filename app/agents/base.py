"""Classe base para os agentes especialistas."""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import Settings
from app.llm.base import LLMProvider
from app.schemas.agent_io import AgentResult, ScanContext
from app.schemas.findings import AgentFinding, AgentOutput, Category, Finding

logger = logging.getLogger(__name__)


def format_files_for_prompt(context: ScanContext) -> str:
    """Serializa os arquivos do contexto em um bloco compacto para o prompt."""
    blocks: list[str] = []
    for scanned in context.files:
        ranges = ""
        if scanned.changed_ranges:
            ranges = " (linhas alteradas: " + ", ".join(
                f"{s}-{e}" if s != e else str(s) for s, e in scanned.changed_ranges
            ) + ")"
        blocks.append(f"### Arquivo: {scanned.path}{ranges}\n```\n{scanned.content}\n```")
    if not blocks:
        return "(nenhum arquivo relevante)"
    return "\n\n".join(blocks)


class BaseAgent(ABC):
    """Agente especialista: monta prompt, chama o LLM e normaliza os achados.

    Falhas são isoladas: nunca propagam para os demais agentes.
    """

    name: str = "base"
    category: Category = Category.code_smell
    rule_prefix: str = "GEN"
    system_prompt: str = ""

    def __init__(self, provider: LLMProvider, settings: Settings) -> None:
        self.provider = provider
        self.settings = settings

    # ── API pública ──────────────────────────────────────────────────────
    async def run(self, context: ScanContext, semaphore: asyncio.Semaphore) -> AgentResult:
        start = time.perf_counter()
        try:
            async with semaphore:
                findings = await self._analyze_with_retry(context)
            duration = int((time.perf_counter() - start) * 1000)
            return AgentResult(
                agent=self.name,
                status="ok",
                findings=findings,
                stats={"files_analyzed": len(context.files), "findings": len(findings)},
                duration_ms=duration,
            )
        except Exception as exc:  # noqa: BLE001 — isolamento de falhas
            duration = int((time.perf_counter() - start) * 1000)
            logger.exception("Agente %s falhou: %s", self.name, exc)
            return AgentResult(
                agent=self.name,
                status="error",
                findings=[],
                error=str(exc),
                duration_ms=duration,
            )

    # ── Internos ─────────────────────────────────────────────────────────
    async def _analyze_with_retry(self, context: ScanContext) -> list[Finding]:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self.settings.llm_max_retries),
            wait=wait_exponential(multiplier=1, min=1, max=10),
            retry=retry_if_exception_type(Exception),
            reraise=True,
        ):
            with attempt:
                return await self._analyze(context)
        return []  # pragma: no cover

    async def _analyze(self, context: ScanContext) -> list[Finding]:
        user_prompt = self.build_user_prompt(context)
        data = await self.provider.complete_json(
            system=self.system_prompt,
            user=user_prompt,
            schema=self.output_schema(),
        )
        return self.parse(data)

    @abstractmethod
    def build_user_prompt(self, context: ScanContext) -> str:
        """Monta o prompt do usuário para este agente."""

    def output_schema(self) -> dict[str, Any]:
        """JSON schema do objeto esperado como saída do LLM."""
        return {
            "type": "object",
            "properties": {
                "findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "rule_id": {"type": "string"},
                            "severity": {
                                "type": "string",
                                "enum": ["critical", "high", "medium", "low", "info"],
                            },
                            "title": {"type": "string"},
                            "description": {"type": "string"},
                            "file": {"type": "string"},
                            "line_start": {"type": ["integer", "null"]},
                            "line_end": {"type": ["integer", "null"]},
                            "code_snippet": {"type": "string"},
                            "suggestion": {"type": "string"},
                            "metadata": {"type": "object"},
                        },
                        "required": ["rule_id", "severity", "title", "file"],
                    },
                }
            },
            "required": ["findings"],
        }

    def parse(self, data: dict[str, Any]) -> list[Finding]:
        """Converte a saída bruta do LLM em ``Finding`` canônicos."""
        try:
            output = AgentOutput.model_validate(data)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Saída inválida do agente %s: %s", self.name, exc)
            return []

        findings: list[Finding] = []
        for item in output.findings:
            findings.append(self._to_finding(item))
        return findings

    def _to_finding(self, item: AgentFinding) -> Finding:
        rule_id = item.rule_id or self.rule_prefix
        if not rule_id.startswith(self.rule_prefix):
            rule_id = f"{self.rule_prefix}-{rule_id}"
        return Finding(
            category=self.category,
            rule_id=rule_id,
            severity=item.severity,
            title=item.title,
            description=item.description,
            file=item.file,
            line_start=item.line_start,
            line_end=item.line_end,
            code_snippet=item.code_snippet,
            suggestion=item.suggestion,
            agent=self.name,
            metadata=item.metadata,
        )
