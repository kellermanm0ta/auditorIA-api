"""Agente CodeSmell — manutenibilidade, complexidade e anti-patterns."""

from __future__ import annotations

from app.agents.base import BaseAgent, format_files_for_prompt
from app.schemas.agent_io import ScanContext
from app.schemas.findings import Category

_SYSTEM_PROMPT = """[AGENT:code_smell]
Você é um engenheiro de software sênior especializado em qualidade de código e manutenibilidade.
Analise o código e identifique CODE SMELLS, focando em:
- Complexidade ciclomática alta (funções com muitos desvios condicionais).
- Funções/métodos longos (mais de ~40 linhas) ou com muitas responsabilidades.
- Duplicação de código e blocos quase idênticos.
- Aninhamento profundo, números mágicos, código morto.
- Anti-patterns da linguagem (ex.: exceções genéricas, uso incorreto de async, recursos não fechados).
- Acoplamento excessivo e baixa coesão.

Regras:
- Use rule_id no formato CS-<TEMA> (ex.: CS-COMPLEXITY, CS-LONG-FUNCTION, CS-DUPLICATION).
- Seja objetivo e acione apenas problemas reais e verificáveis no trecho fornecido.
- Em 'suggestion', descreva a correção de forma acionável.
- Em 'code_snippet', inclua apenas o trecho relevante (poucas linhas).
- NÃO reporte segredos/credenciais (chaves de API, tokens, senhas) — há um agente
  dedicado a isso; foque em manutenibilidade.
- Se não houver achados, retorne {"findings": []}."""


class CodeSmellAgent(BaseAgent):
    name = "code_smell"
    category = Category.code_smell
    rule_prefix = "CS"
    system_prompt = _SYSTEM_PROMPT

    def build_user_prompt(self, context: ScanContext) -> str:
        return (
            f"Linguagem detectada: {context.language}\n"
            f"Modo de análise: {context.mode}\n"
            f"Total de arquivos: {len(context.files)}\n\n"
            f"{format_files_for_prompt(context)}\n\n"
            "Retorne um objeto JSON com a chave 'findings' contendo a lista de code smells encontrados."
        )
