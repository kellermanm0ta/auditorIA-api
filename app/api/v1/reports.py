"""Rota web do relatório HTML."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.db.repository import ScanRepository
from app.services.report_renderer import render_status_page

router = APIRouter(tags=["reports"])


@router.get("/reports/{scan_id}", response_class=HTMLResponse)
async def get_report(scan_id: str, session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    """Serve o relatório HTML autocontido (ou uma página de estado transitório)."""
    scan = await ScanRepository(session).get_scan(scan_id)

    if scan is None:
        return HTMLResponse(
            render_status_page("Relatório não encontrado", "Nenhum scan com esse identificador.", scan_id),
            status_code=404,
        )

    if scan.report_html:
        return HTMLResponse(scan.report_html)

    if scan.status == "processing":
        return HTMLResponse(
            render_status_page(
                "Análise em andamento",
                "O relatório será exibido assim que a análise terminar. Esta página recarrega sozinha.",
                scan_id,
                refresh=True,
            )
        )

    return HTMLResponse(
        render_status_page("Falha na análise", scan.error or "Erro desconhecido durante a análise.", scan_id)
    )
