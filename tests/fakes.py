"""Fakes reutilizáveis nos testes."""

from __future__ import annotations

from typing import Any

CS_FINDING: dict[str, Any] = {
    "rule_id": "CS-COMPLEXITY",
    "severity": "high",
    "title": "Complexidade ciclomática alta",
    "description": "Função com complexidade 24 excede o limite recomendado de 10.",
    "file": "src/service.py",
    "line_start": 10,
    "line_end": 40,
    "code_snippet": "def process(data):\n    if ...:\n        ...",
    "suggestion": "Divida a função em blocos menores com responsabilidade única.",
    "metadata": {"cyclomatic_complexity": 24},
}

CV_FINDING: dict[str, Any] = {
    "rule_id": "CV-NAMING",
    "severity": "medium",
    "title": "Nome de variável inconsistente",
    "description": "Variável 'Data' deveria ser snake_case.",
    "file": "src/service.py",
    "line_start": 3,
    "line_end": 3,
    "code_snippet": "Data = load()",
    "suggestion": "Renomeie para 'data'.",
    "metadata": {},
}


class FakeLLMProvider:
    """Provedor determinístico inspirado no marcador ``[AGENT:...]`` do system prompt."""

    name = "fake"

    def __init__(self, overrides: dict[str, dict[str, Any]] | None = None) -> None:
        # overrides mapeia marcador -> payload JSON bruto
        self.overrides = overrides or {}

    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        for marker, payload in self.overrides.items():
            if marker in system:
                return payload
        if "[AGENT:code_smell]" in system:
            return {"findings": [dict(CS_FINDING)]}
        if "[AGENT:convention]" in system:
            return {"findings": [dict(CV_FINDING)]}
        if "[AGENT:secrets]" in system:
            return {"findings": []}
        return {"findings": []}

    async def complete_text(self, *, system: str, user: str) -> str:
        return "Resumo executivo de teste."
