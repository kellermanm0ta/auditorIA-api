"""Endpoints da configuração em runtime (`/api/v1/config`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_config_service, get_session, require_token
from app.schemas.config import AppConfigPatch, ConfigResponse

router = APIRouter(prefix="/config", tags=["config"])


@router.get("", response_model=ConfigResponse)
async def get_config(
    request: Request,
    _: None = Depends(require_token),
    session: AsyncSession = Depends(get_session),
) -> ConfigResponse:
    """Retorna a configuração efetiva, os defaults e se há override ativo."""
    service = get_config_service(request)
    config, is_overridden, updated_at = await service.get_with_meta(session)
    return ConfigResponse(
        config=config,
        defaults=service.defaults(),
        is_overridden=is_overridden,
        updated_at=updated_at,
    )


@router.put("", response_model=ConfigResponse)
async def update_config(
    patch: AppConfigPatch,
    request: Request,
    _: None = Depends(require_token),
    session: AsyncSession = Depends(get_session),
) -> ConfigResponse:
    """Aplica um patch parcial; passa a valer nos próximos scans."""
    service = get_config_service(request)
    data = patch.model_dump(exclude_unset=True, exclude_none=True)
    config = await service.update(session, data)
    _, is_overridden, updated_at = await service.get_with_meta(session)
    return ConfigResponse(
        config=config,
        defaults=service.defaults(),
        is_overridden=is_overridden,
        updated_at=updated_at,
    )


@router.delete("", response_model=ConfigResponse)
async def reset_config(
    request: Request,
    _: None = Depends(require_token),
    session: AsyncSession = Depends(get_session),
) -> ConfigResponse:
    """Restaura a configuração padrão (remove o override)."""
    service = get_config_service(request)
    await service.reset(session)
    config, is_overridden, updated_at = await service.get_with_meta(session)
    return ConfigResponse(
        config=config,
        defaults=service.defaults(),
        is_overridden=is_overridden,
        updated_at=updated_at,
    )
