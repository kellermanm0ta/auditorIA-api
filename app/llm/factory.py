"""Fábrica de provedores de LLM conforme a configuração."""

from __future__ import annotations

from app.config import Settings
from app.llm.base import LLMError, LLMProvider


def build_provider(settings: Settings) -> LLMProvider:
    """Instancia o provedor configurado em ``LLM_PROVIDER``."""
    provider = settings.llm_provider.lower().strip()

    if provider == "openai":
        if not settings.openai_api_key:
            raise LLMError("OPENAI_API_KEY não configurada.")
        from app.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(settings.openai_api_key, settings.llm_model, settings.llm_timeout)

    if provider == "anthropic":
        if not settings.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY não configurada.")
        from app.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(settings.anthropic_api_key, settings.llm_model, settings.llm_timeout)

    if provider == "openrouter":
        if not settings.openrouter_api_key:
            raise LLMError("OPENROUTER_API_KEY não configurada.")
        from app.llm.openrouter_provider import OpenRouterProvider

        return OpenRouterProvider(settings.openrouter_api_key, settings.llm_model, settings.llm_timeout)

    raise LLMError(f"LLM_PROVIDER desconhecido: {settings.llm_provider!r}")
