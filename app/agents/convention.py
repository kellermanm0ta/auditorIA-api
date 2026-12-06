"""Agente Convenção — padrões de nomenclatura, organização e boas práticas."""

from __future__ import annotations

from app.agents.base import BaseAgent, format_files_for_prompt
from app.schemas.agent_io import ScanContext
from app.schemas.findings import Category

_SYSTEM_PROMPT = """[AGENT:convention]
Você é um engenheiro de software sênior especializado em padrões de código e convenções.
Analise o código e identifique violações de CONVENÇÃO e BOAS PRÁTICAS, focando em:
- Nomenclatura inconsistente (variáveis, funções, classes, constantes) para a linguagem detectada.
- Organização de arquivos/pastas e responsabilidade única por módulo.
- Tipagem (falta de type hints/anotações, uso de 'any', tipagem fraca).
- Estilo e formatação consagrados (PEP 8, ESLint, convenções da linguagem).
- Tratamento de erros, logs e documentação (docstrings/comentários úteis).
- Configuração e segredos que deveriam vir do ambiente.

Regras:
- Use rule_id no formato CV-<TEMA> (ex.: CV-NAMING, CV-TYPING, CV-STRUCTURE).
- Seja específico e só aponte violações reais no trecho fornecido.
- Em 'suggestion', descreva a correção de forma acionável.
- NÃO reporte segredos/credenciais (chaves de API, tokens, senhas) — há um agente
  dedicado a isso; foque em convenções e boas práticas.
- Se não houver achados, retorne {"findings": []}."""


class ConventionAgent(BaseAgent):
    name = "convention"
    category = Category.convention
    rule_prefix = "CV"
    system_prompt = _SYSTEM_PROMPT

    def build_user_prompt(self, context: ScanContext) -> str:
        return (
            f"Linguagem detectada: {context.language}\n"
            f"Modo de análise: {context.mode}\n"
            f"Total de arquivos: {len(context.files)}\n\n"
            f"{format_files_for_prompt(context)}\n\n"
            "Retorne um objeto JSON com a chave 'findings' contendo as violações de convenção encontradas."
        )
