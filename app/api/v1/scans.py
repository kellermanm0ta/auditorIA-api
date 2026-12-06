"""Endpoints de criação e consulta de scans."""

from __future__ import annotations

import json
import logging
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_orchestrator, get_session, require_token
from app.db.repository import ScanRepository
from app.models.scan import Scan
from app.schemas.agent_io import QualityGateResult, ScanMetadata, ScanSummary
from app.schemas.config import AppConfigPatch
from app.schemas.scan import ScanCreateResponse, ScanFindingsResponse, ScanStatusResponse
from app.services.ingest import IngestError, enforce_total_limit, extract_zip, parse_diff
from app.services.language import detect_language

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/scans", tags=["scans"])

_FILE_FIELDS = ("source", "file", "archive", "code", "upload")


def _first(data: dict, *keys: str):
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return None


def _extract_metadata(data: dict) -> ScanMetadata:
    pr_raw = _first(data, "pr_number", "pr", "pull_request")
    pr_number: int | None = None
    if pr_raw is not None:
        try:
            pr_number = int(pr_raw)
        except (TypeError, ValueError):
            pr_number = None
    return ScanMetadata(
        repo=_first(data, "repo", "repository"),
        branch=_first(data, "branch", "ref_name", "ref"),
        commit_sha=_first(data, "commit_sha", "sha", "commit"),
        pr_number=pr_number,
    )


def _parse_config_override(raw: object) -> dict | None:
    """Valida o campo opcional `config` (objeto JSON ou string JSON) do request de scan."""
    if raw in (None, "", {}):
        return None
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="ignore")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                422,
                f"Campo 'config' deve ser JSON válido: {exc}",
            ) from exc
    if not isinstance(raw, dict):
        raise HTTPException(422, "Campo 'config' deve ser um objeto JSON.")
    try:
        patch = AppConfigPatch.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"Campo 'config' inválido: {exc}") from exc
    return patch.model_dump(exclude_unset=True, exclude_none=True)


async def _read_request(request: Request) -> tuple[bytes | None, str | None, dict]:
    """Normaliza multipart/form-data, JSON ou urlencoded em (zip_bytes, diff, metadata_raw)."""
    content_type = (request.headers.get("content-type") or "").lower()

    if content_type.startswith("multipart/form-data") or content_type.startswith(
        "application/x-www-form-urlencoded"
    ):
        form = await request.form()
        data = dict(form)
        upload = None
        for field in _FILE_FIELDS:
            candidate = form.get(field)
            if candidate is not None and hasattr(candidate, "read"):
                upload = candidate
                break
        zip_bytes = await upload.read() if upload is not None else None
        diff_text = data.get("diff")
        return zip_bytes, diff_text, data

    # Fallback: JSON
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Corpo inválido: envie multipart/form-data (zip) ou application/json (diff).",
        ) from exc

    if not isinstance(body, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Corpo JSON deve ser um objeto.")

    metadata_raw = {**body, **(body.get("metadata") or {})}
    return None, body.get("diff"), metadata_raw


def _parse_summary_and_gate(scan: Scan) -> tuple[ScanSummary, QualityGateResult]:
    """Desserializa o resumo e o veredito do Quality Gate persistidos no scan."""
    try:
        summary = ScanSummary.model_validate_json(scan.summary_json or "{}")
    except Exception:  # noqa: BLE001
        summary = ScanSummary()
    try:
        quality_gate = QualityGateResult.model_validate_json(scan.quality_gate_json or "{}")
    except Exception:  # noqa: BLE001
        quality_gate = QualityGateResult()
    return summary, quality_gate


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=ScanCreateResponse)
async def create_scan(
    request: Request,
    background_tasks: BackgroundTasks,
    _: None = Depends(require_token),
    session: AsyncSession = Depends(get_session),
) -> ScanCreateResponse:
    """Recebe o código-fonte, registra o scan e inicia a análise em segundo plano."""
    settings = request.app.state.settings
    orchestrator = get_orchestrator(request)

    zip_bytes, diff_text, metadata_raw = await _read_request(request)
    metadata = _extract_metadata(metadata_raw)

    # ── Ingestão ─────────────────────────────────────────────────────────
    try:
        if zip_bytes is not None:
            if len(zip_bytes) > settings.max_upload_bytes:
                raise HTTPException(
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    f"Upload excede o limite de {settings.max_upload_bytes} bytes.",
                )
            files = extract_zip(zip_bytes, settings)
            mode = "archive"
        elif diff_text:
            files = parse_diff(diff_text, settings)
            mode = "diff"
        else:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Nenhum código recebido: envie um arquivo .zip ou um 'diff'.",
            )
    except IngestError as exc:
        raise HTTPException(422, str(exc)) from exc

    files = enforce_total_limit(files, settings)
    language = detect_language([f.path for f in files])
    config_override = _parse_config_override(metadata_raw.get("config"))

    # ── Persistência + disparo em background ─────────────────────────────
    scan_id = str(uuid4())
    repo = ScanRepository(session)
    await repo.create_scan(
        scan_id,
        repo=metadata.repo,
        branch=metadata.branch,
        commit_sha=metadata.commit_sha,
        pr_number=metadata.pr_number,
        language=language,
        mode=mode,
    )

    background_tasks.add_task(
        orchestrator.run_scan, scan_id, metadata, files, language, mode, config_override
    )

    logger.info("Scan %s criado (%d arquivos, modo=%s).", scan_id, len(files), mode)
    return ScanCreateResponse(scan_id=scan_id)


@router.get("/{scan_id}", response_model=ScanStatusResponse)
async def get_scan(
    scan_id: str,
    request: Request,
    _: None = Depends(require_token),
    session: AsyncSession = Depends(get_session),
) -> ScanStatusResponse:
    """Retorna o status atual, o resumo numérico e a URL do relatório."""
    settings = request.app.state.settings
    scan = await ScanRepository(session).get_scan(scan_id)
    if scan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan não encontrado.")

    summary, quality_gate = _parse_summary_and_gate(scan)

    return ScanStatusResponse(
        scan_id=scan.id,
        status=scan.status,  # type: ignore[arg-type]
        summary=summary,
        quality_gate=quality_gate,
        report_url=settings.report_url(scan.id),
        language=scan.language,
        error=scan.error,
        created_at=scan.created_at,
        updated_at=scan.updated_at,
    )


@router.get("/{scan_id}/findings", response_model=ScanFindingsResponse)
async def get_scan_findings(
    scan_id: str,
    request: Request,
    _: None = Depends(require_token),
    session: AsyncSession = Depends(get_session),
) -> ScanFindingsResponse:
    """Retorna os achados estruturados de um scan (code smells, convenções e segredos já mascarados)."""
    settings = request.app.state.settings
    repo = ScanRepository(session)
    scan = await repo.get_scan(scan_id)
    if scan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan não encontrado.")

    summary, quality_gate = _parse_summary_and_gate(scan)
    findings = await repo.list_findings(scan_id)

    return ScanFindingsResponse(
        scan_id=scan.id,
        status=scan.status,  # type: ignore[arg-type]
        summary=summary,
        quality_gate=quality_gate,
        report_url=settings.report_url(scan.id),
        language=scan.language,
        error=scan.error,
        findings=findings,
    )
