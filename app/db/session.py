"""Engine e sessões assíncronas do banco de dados."""

from __future__ import annotations

import os

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models.base import Base


class Database:
    """Encapsula engine + session factory. Suporta SQLite (arquivo ou memória)."""

    def __init__(self, url: str) -> None:
        self.url = url
        kwargs: dict = {"echo": False, "future": True}

        if url.startswith("sqlite"):
            if ":memory:" in url:
                # Em memória: precisa de uma única conexão compartilhada.
                kwargs["poolclass"] = StaticPool
                kwargs["connect_args"] = {"check_same_thread": False}
            else:
                # Garante que o diretório do arquivo exista.
                path = url.split("///", 1)[-1]
                directory = os.path.dirname(path)
                if directory:
                    os.makedirs(directory, exist_ok=True)

        self.engine = create_async_engine(url, **kwargs)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def create_all(self) -> None:
        """Cria as tabelas (idempotente)."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        await self.engine.dispose()
