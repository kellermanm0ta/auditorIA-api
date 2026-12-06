"""Provedor OpenAI (chat completions com JSON mode)."""

from __future__ import annotations

import json
from typing import Any

from app.llm.base import LLMError


def with_schema_instruction(system: str, schema: dict[str, Any]) -> str:
    """Anexa o JSON Schema à instrução do sistema (provedores que não usam schema nativo)."""
    return (
        f"{system}\n\n"
        "Responda APENAS com um objeto JSON válido, aderente a este JSON Schema. "
        "Cada item de 'findings' DEVE conter os campos 'rule_id', 'severity', 'title' e 'file' "
        "(use 'line_start'/'line_end' para as linhas):\n"
        f"{json.dumps(schema, ensure_ascii=False)}"
    )


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, model: str, timeout: float = 120.0) -> None:
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key, timeout=timeout)
        self._model = model

    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = await self._client.chat.completions.create(
                model=self._model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": with_schema_instruction(system, schema)},
                    {"role": "user", "content": user},
                ],
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"OpenAI request failed: {exc}") from exc

        content = resp.choices[0].message.content or "{}"
        return self._parse_json(content)

    async def complete_text(self, *, system: str, user: str) -> str:
        try:
            resp = await self._client.chat.completions.create(
                model=self._model,
                temperature=0,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"OpenAI request failed: {exc}") from exc
        return resp.choices[0].message.content or ""

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any]:
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Resposta não é JSON válido: {exc}") from exc
        if not isinstance(data, dict):
            raise LLMError("Resposta JSON deve ser um objeto.")
        return data
