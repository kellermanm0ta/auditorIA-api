"""Dependências compartilhadas da API (auth, sessão de DB, serviços)."""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator

from fastapi import HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Fornece uma sessão de banco por requisição."""
    db = request.app.state.db
    async with db.session_factory() as session:
        yield session


async def require_token(request: Request) -> None:
    """Valida o header ``Authorization: Bearer <token>`` em tempo constante."""
    settings: Settings = request.app.state.settings
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Header Authorization: Bearer ausente.")
    token = header[7:].strip()
    if not secrets.compare_digest(token, settings.api_token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Token inválido.")


def get_orchestrator(request: Request):
    """Retorna o orquestrador, ou 503 se o provedor de LLM não estiver configurado."""
    orchestrator = request.app.state.orchestrator
    if orchestrator is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Serviço de análise indisponível: provedor de LLM não configurado.",
        )
    return orchestrator


def get_config_service(request: Request):
    """Retorna o serviço de configuração em runtime."""
    return request.app.state.config_service
