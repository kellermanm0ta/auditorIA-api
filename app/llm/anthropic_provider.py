"""Provedor Anthropic (tool use para saída estruturada)."""

from __future__ import annotations

from typing import Any

from app.llm.base import LLMError

_TOOL_NAME = "emit_findings"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = 120.0) -> None:
        from anthropic import AsyncAnthropic

        self._client = AsyncAnthropic(api_key=api_key, timeout=timeout)
        self._model = model

    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = await self._client.messages.create(
                model=self._model,
                max_tokens=8192,
                temperature=0,
                system=system,
                messages=[{"role": "user", "content": user}],
                tools=[
                    {
                        "name": _TOOL_NAME,
                        "description": "Emite a lista estruturada de achados.",
                        "input_schema": schema,
                    }
                ],
                tool_choice={"type": "tool", "name": _TOOL_NAME},
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Anthropic request failed: {exc}") from exc

        for block in resp.content:
            if getattr(block, "type", None) == "tool_use":
                return dict(block.input)  # type: ignore[arg-type]
        raise LLMError("Anthropic não retornou bloco tool_use.")

    async def complete_text(self, *, system: str, user: str) -> str:
        try:
            resp = await self._client.messages.create(
                model=self._model,
                max_tokens=4096,
                temperature=0,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Anthropic request failed: {exc}") from exc
        return "".join(getattr(b, "text", "") for b in resp.content)
