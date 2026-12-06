"""Testes do mascaramento de segredos — regra crítica de segurança."""

from __future__ import annotations

from app.services.masking import fingerprint, mask_secret, sanitize_text
from tests.conftest import AUTH, DIFF_WITH_SECRET

RAW_OPENAI = "sk-proj-abc123def456ghi789jkl012mno345pqr678"
RAW_PASSWORD = "supersecretvalue123"


def test_mask_secret_format():
    assert mask_secret(RAW_OPENAI) == "sk-proj-****678"
    assert mask_secret("short") == "*****"
    assert mask_secret("") == ""


def test_fingerprint_is_stable_and_hides_value():
    fp = fingerprint(RAW_OPENAI)
    assert fp == fingerprint(RAW_OPENAI)
    assert RAW_OPENAI not in fp
    assert len(fp) == 64


def test_sanitize_text_masks_embedded_secrets():
    text = f'OPENAI_API_KEY = "{RAW_OPENAI}"\npassword = "{RAW_PASSWORD}"'
    sanitized = sanitize_text(text)
    assert RAW_OPENAI not in sanitized
    assert RAW_PASSWORD not in sanitized
    assert "sk-proj-****678" in sanitized


async def test_raw_secret_never_persisted_or_rendered(client):
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": DIFF_WITH_SECRET, "repo": "org/secret-repo"},
        headers=AUTH,
    )
    assert resp.status_code == 202
    scan_id = resp.json()["scan_id"]

    status = (await client.get(f"/api/v1/scans/{scan_id}", headers=AUTH)).json()
    # Segredo exposto => Quality Gate reprovado.
    assert status["status"] == "failed"
    assert status["summary"]["secrets"] >= 1

    report = await client.get(f"/reports/{scan_id}")
    assert report.status_code == 200
    html = report.text

    # O valor cru NUNCA aparece no relatório.
    assert RAW_OPENAI not in html
    assert RAW_PASSWORD not in html
    # A versão mascarada aparece.
    assert "sk-proj-****678" in html
