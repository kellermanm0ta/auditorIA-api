"""Provedor OpenRouter (API compatível com OpenAI)."""

from __future__ import annotations

from typing import Any

from app.llm.base import LLMError

_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterProvider:
    name = "openrouter"

    def __init__(self, api_key: str, model: str, timeout: float = 120.0) -> None:
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key, base_url=_OPENROUTER_BASE_URL, timeout=timeout)
        self._model = model

    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        import json

        from app.llm.openai_provider import with_schema_instruction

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
            raise LLMError(f"OpenRouter request failed: {exc}") from exc

        content = resp.choices[0].message.content or "{}"
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Resposta não é JSON válido: {exc}") from exc
        if not isinstance(data, dict):
            raise LLMError("Resposta JSON deve ser um objeto.")
        return data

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
            raise LLMError(f"OpenRouter request failed: {exc}") from exc
        return resp.choices[0].message.content or ""
