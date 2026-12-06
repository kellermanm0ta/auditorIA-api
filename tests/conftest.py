"""Fixtures compartilhadas."""

from __future__ import annotations

import io
import zipfile

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app
from tests.fakes import FakeLLMProvider

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        api_token="test-token",
        database_url="sqlite+aiosqlite:///:memory:",
        llm_provider="openai",
        openai_api_key="dummy-key",
        public_base_url="http://testserver",
        report_llm_summary=False,
        llm_max_retries=1,
    )


@pytest.fixture
def provider() -> FakeLLMProvider:
    return FakeLLMProvider()


@pytest.fixture
async def app(settings: Settings, provider: FakeLLMProvider):
    application = create_app(settings=settings, provider=provider)
    await application.state.db.create_all()
    yield application
    await application.state.db.dispose()


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


DIFF_WITH_SECRET = """diff --git a/src/config.py b/src/config.py
index 0000000..1111111 100644
--- a/src/config.py
+++ b/src/config.py
@@ -1,2 +1,4 @@
 import os
+OPENAI_API_KEY = "sk-proj-abc123def456ghi789jkl012mno345pqr678"
+password = "supersecretvalue123"
 print("hello")
"""
