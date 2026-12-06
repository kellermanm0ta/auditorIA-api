"""Modelo ORM de um scan."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Scan(Base):
    """Registro de um scan de análise estática."""

    __tablename__ = "scans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="processing", index=True)

    # Metadados de origem
    repo: Mapped[str | None] = mapped_column(String(300), nullable=True)
    branch: Mapped[str | None] = mapped_column(String(300), nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String(80), nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    language: Mapped[str | None] = mapped_column(String(40), nullable=True)
    mode: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Serializações JSON
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    quality_gate_json: Mapped[str] = mapped_column(Text, default="{}")

    report_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    findings: Mapped[list["FindingModel"]] = relationship(  # noqa: F821
        back_populates="scan", cascade="all, delete-orphan", lazy="selectin"
    )


from app.models.finding import FindingModel  # noqa: E402  (evita import circular)
