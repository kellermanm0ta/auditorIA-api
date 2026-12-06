"""Agente Secrets Verifier — detecção de credenciais com mascaramento obrigatório.

Combina um scanner determinístico por regex (alta confiança) com a análise
contextual do LLM. TODO valor sensível é mascarado antes de virar ``Finding``,
garantindo que nada em texto claro chegue ao banco ou ao HTML.
"""

from __future__ import annotations

import logging

from app.agents.base import BaseAgent, format_files_for_prompt
from app.schemas.agent_io import ScanContext
from app.schemas.findings import Category, Finding
from app.services.masking import PATTERNS, fingerprint, mask_secret, sanitize_text

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """[AGENT:secrets]
Você é um especialista em segurança de aplicações (AppSec) focado em segredos expostos no código.
Procure por:
- Tokens e chaves de API hardcoded (OpenAI, AWS, GCP, GitHub, Slack, etc.).
- Senhas, client secrets e credenciais em texto claro.
- Chaves privadas, JWTs e strings de conexão com credenciais.
- Valores que claramente deveriam vir de variáveis de ambiente / secret manager.

REGRAS CRÍTICAS:
- NUNCA reproduza o valor completo do segredo. Mostre apenas uma versão mascarada (ex.: sk-proj-****89a).
- Use rule_id no formato SEC-<TIPO> (ex.: SEC-HARDCODED-CREDENTIAL).
- Severidade 'critical' para chaves reais/altamente sensíveis; 'high' para credenciais genéricas.
- Em 'suggestion', indique como remediar (revogar a credencial e usar variáveis de ambiente).
- Se não houver achados, retorne {"findings": []}."""


class SecretsAgent(BaseAgent):
    name = "secrets"
    category = Category.secret
    rule_prefix = "SEC"
    system_prompt = _SYSTEM_PROMPT

    async def _analyze(self, context: ScanContext) -> list[Finding]:
        findings = self._regex_findings(context)
        try:
            findings.extend(await self._llm_findings(context))
        except Exception as exc:  # noqa: BLE001 — regex já garante cobertura mínima
            logger.warning("LLM de secrets falhou; mantendo apenas o scanner regex: %s", exc)
        return self._dedupe(findings)

    def build_user_prompt(self, context: ScanContext) -> str:
        return (
            f"Linguagem detectada: {context.language}\n"
            f"Modo de análise: {context.mode}\n\n"
            f"{format_files_for_prompt(context)}\n\n"
            "Retorne um objeto JSON com a chave 'findings' contendo os segredos encontrados "
            "(SEMPRE com o valor mascarado)."
        )

    # ── Scanner determinístico ───────────────────────────────────────────
    def _regex_findings(self, context: ScanContext) -> list[Finding]:
        findings: list[Finding] = []
        for scanned in context.files:
            lines = scanned.content.splitlines()
            for pattern in PATTERNS:
                for match in pattern.regex.finditer(scanned.content):
                    line_no = scanned.content.count("\n", 0, match.start()) + 1
                    raw = match.group(pattern.group) if pattern.group else match.group(0)
                    if not raw:
                        continue
                    snippet = lines[line_no - 1] if 0 < line_no <= len(lines) else raw
                    findings.append(
                        Finding(
                            category=Category.secret,
                            rule_id=pattern.rule_id,
                            severity=pattern.severity,
                            title=f"Possível segredo exposto: {pattern.name}",
                            description=(
                                f"Padrão compatível com {pattern.name} encontrado no código. "
                                "Credenciais em texto claro podem vazar no histórico do Git."
                            ),
                            file=scanned.path,
                            line_start=line_no,
                            line_end=line_no,
                            code_snippet=sanitize_text(snippet),
                            suggestion=(
                                "Remova o segredo do código-fonte, mova-o para uma variável de "
                                "ambiente ou secret manager e REVOQUE a credencial exposta."
                            ),
                            agent=self.name,
                            metadata={
                                "pattern": pattern.name,
                                "masked_value": mask_secret(raw),
                                "fingerprint": fingerprint(raw),
                                "source": "regex",
                            },
                        )
                    )
        return findings

    # ── Detecção via LLM (contextual) ────────────────────────────────────
    async def _llm_findings(self, context: ScanContext) -> list[Finding]:
        data = await self.provider.complete_json(
            system=self.system_prompt,
            user=self.build_user_prompt(context),
            schema=self.output_schema(),
        )
        findings = self.parse(data)
        # Sanitização de defesa em profundidade: o LLM pode ter ecoado um valor cru.
        for finding in findings:
            finding.description = sanitize_text(finding.description)
            finding.code_snippet = sanitize_text(finding.code_snippet)
            finding.suggestion = sanitize_text(finding.suggestion)
            finding.title = sanitize_text(finding.title)
            finding.metadata.setdefault("source", "llm")
        return findings

    @staticmethod
    def _dedupe(findings: list[Finding]) -> list[Finding]:
        seen: set[tuple[str, int | None, str]] = set()
        unique: list[Finding] = []
        for finding in findings:
            key = (finding.file, finding.line_start, finding.rule_id)
            if key in seen:
                continue
            seen.add(key)
            unique.append(finding)
        return unique
