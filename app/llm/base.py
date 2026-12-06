"""Interface comum aos provedores de LLM."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


class LLMError(RuntimeError):
    """Erro genérico de comunicação com o provedor de LLM."""


@runtime_checkable
class LLMProvider(Protocol):
    """Contrato mínimo que todo provedor deve cumprir.

    Os agentes só dependem deste Protocol — trocar OpenAI por Anthropic/OpenRouter
    não exige alteração em nenhum agente.
    """

    name: str

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
    ) -> dict[str, Any]:
        """Executa uma completion forçando saída estruturada (JSON) e devolve o dict."""
        ...

    async def complete_text(self, *, system: str, user: str) -> str:
        """Executa uma completion em texto livre."""
        ...
