"""Ponto de entrada da aplicação FastAPI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.agents.coordinator import CoordinatorAgent
from app.agents.report_generator import ReportGeneratorAgent
from app.api.v1 import config as config_routes
from app.api.v1 import reports, scans
from app.config import Settings, get_settings
from app.db.session import Database
from app.llm import LLMProvider, build_provider
from app.logging import setup_logging
from app.services.config import ConfigService
from app.services.orchestrator import Orchestrator

logger = logging.getLogger(__name__)

_DESCRIPTION = """
Serviço de análise estática de código impulsionado por agentes de IA.

- **POST /api/v1/scans** — envia código (zip ou diff) e inicia a análise (202).
- **GET /api/v1/scans/{scan_id}** — status, resumo e URL do relatório.
- **GET /api/v1/scans/{scan_id}/findings** — achados estruturados do scan.
- **GET/PUT/DELETE /api/v1/config** — configuração em runtime.
- **GET /reports/{scan_id}** — dashboard HTML interativo.
"""


def create_app(settings: Settings | None = None, provider: LLMProvider | None = None) -> FastAPI:
    """Application factory (facilita testes com settings/provider injetados)."""
    settings = settings or get_settings()
    setup_logging()

    db = Database(settings.database_url)
    config_service = ConfigService(settings)

    if provider is None:
        try:
            provider = build_provider(settings)
        except Exception as exc:  # noqa: BLE001 — app sobe mesmo sem provider
            logger.warning("Provedor de LLM indisponível (%s). Scans retornarão 503.", exc)
            provider = None

    orchestrator: Orchestrator | None = None
    if provider is not None:
        orchestrator = Orchestrator(
            settings=settings,
            session_factory=db.session_factory,
            coordinator=CoordinatorAgent(provider, settings),
            report_generator=ReportGeneratorAgent(provider, settings),
            config_service=config_service,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await db.create_all()
        logger.info("Banco inicializado em %s.", settings.database_url)
        try:
            yield
        finally:
            await db.dispose()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=_DESCRIPTION,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.provider = provider
    app.state.orchestrator = orchestrator
    app.state.config_service = config_service

    app.include_router(scans.router, prefix="/api/v1")
    app.include_router(config_routes.router, prefix="/api/v1")
    app.include_router(reports.router)

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "version": __version__,
            "llm_provider": getattr(provider, "name", None),
            "ready": orchestrator is not None,
        }

    return app


app = create_app()
