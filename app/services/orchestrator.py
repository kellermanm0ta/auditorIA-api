"""Orquestração assíncrona do pipeline de análise."""

from __future__ import annotations

import asyncio
import logging

from app.agents.coordinator import CoordinatorAgent
from app.agents.report_generator import ReportGeneratorAgent
from app.config import Settings
from app.db.repository import ScanRepository
from app.schemas.agent_io import ScanContext, ScanMetadata, ScannedFile
from app.services.config import ConfigService
from app.services.report_renderer import render_status_page

logger = logging.getLogger(__name__)


class Orchestrator:
    """Executa o pipeline completo de um scan em segundo plano."""

    def __init__(
        self,
        settings: Settings,
        session_factory,
        coordinator: CoordinatorAgent,
        report_generator: ReportGeneratorAgent,
        config_service: ConfigService,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.coordinator = coordinator
        self.report_generator = report_generator
        self.config_service = config_service

    async def run_scan(
        self,
        scan_id: str,
        metadata: ScanMetadata,
        files: list[ScannedFile],
        language: str,
        mode: str,
        config_override: dict | None = None,
    ) -> None:
        """Ponto de entrada do BackgroundTask. Nunca propaga exceções."""
        logger.info("Iniciando análise do scan %s (%d arquivos).", scan_id, len(files))
        try:
            async with asyncio.timeout(self.settings.scan_timeout_seconds):
                # Configuração efetiva (global) + eventual override por scan.
                async with self.session_factory() as session:
                    base_config = await self.config_service.get_effective(session)
                config = self.config_service.merge(base_config, config_override)

                context = ScanContext(
                    scan_id=scan_id,
                    metadata=metadata,
                    language=language,
                    mode=mode,  # type: ignore[arg-type]
                    files=files,
                    limits={
                        "max_files": self.settings.max_files,
                        "max_chars_per_file": self.settings.max_chars_per_file,
                        "max_total_chars": self.settings.max_total_chars,
                    },
                )
                report = await self.coordinator.run(context, config)
                report_html = await self.report_generator.generate(report, config)

            async with self.session_factory() as session:
                await ScanRepository(session).finalize_scan(scan_id, report, report_html)

            logger.info(
                "Scan %s concluído: status=%s, total=%d.",
                scan_id,
                report.status,
                report.summary.total,
            )
        except Exception as exc:  # noqa: BLE001 — falha isolada por scan
            logger.exception("Scan %s falhou: %s", scan_id, exc)
            await self._mark_failed(scan_id, str(exc))

    async def _mark_failed(self, scan_id: str, error: str) -> None:
        try:
            async with self.session_factory() as session:
                await ScanRepository(session).mark_failed(scan_id, error)
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao registrar erro do scan %s.", scan_id)

    @staticmethod
    def build_error_page(scan_id: str, error: str) -> str:
        return render_status_page("Falha na análise", error, scan_id)
