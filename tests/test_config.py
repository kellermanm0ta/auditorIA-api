"""Testes do módulo de configuração em runtime."""

from __future__ import annotations

from tests.conftest import AUTH, DIFF_WITH_SECRET

SMALL_DIFF = """diff --git a/src/app.py b/src/app.py
index 0000000..1111111 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,2 +1,3 @@
 import os
+def hello():
+    return 1
"""


async def _create_scan(client, **extra) -> str:
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": SMALL_DIFF, "repo": "org/repo", **extra},
        headers=AUTH,
    )
    assert resp.status_code == 202
    return resp.json()["scan_id"]


async def _findings(client, scan_id) -> dict:
    resp = await client.get(f"/api/v1/scans/{scan_id}/findings", headers=AUTH)
    assert resp.status_code == 200
    return resp.json()


async def test_get_config_returns_defaults(client):
    resp = await client.get("/api/v1/config", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()

    assert body["is_overridden"] is False
    assert body["config"] == body["defaults"]
    assert body["config"]["agents"]["code_smell"]["enabled"] is True
    assert body["config"]["agents"]["convention"]["enabled"] is True
    assert body["config"]["agents"]["secrets"]["enabled"] is True


async def test_update_config_partial_persists_override(client):
    resp = await client.put(
        "/api/v1/config",
        json={"agents": {"convention": {"enabled": False}}},
        headers=AUTH,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_overridden"] is True
    assert body["config"]["agents"]["convention"]["enabled"] is False
    # Campos não informados mantêm o default.
    assert body["config"]["agents"]["code_smell"]["enabled"] is True
    assert body["config"]["quality_gate"] == body["defaults"]["quality_gate"]


async def test_disabled_agent_is_bypassed_in_scan(client):
    await client.put(
        "/api/v1/config",
        json={"agents": {"convention": {"enabled": False}}},
        headers=AUTH,
    )

    scan_id = await _create_scan(client)
    body = await _findings(client, scan_id)

    categories = {f["category"] for f in body["findings"]}
    assert "convention" not in categories
    assert "code_smell" in categories
    assert body["summary"]["conventions"] == 0


async def test_reset_config_restores_defaults_and_behavior(client):
    await client.put(
        "/api/v1/config",
        json={"agents": {"convention": {"enabled": False}}},
        headers=AUTH,
    )

    reset = await client.delete("/api/v1/config", headers=AUTH)
    assert reset.status_code == 200
    assert reset.json()["is_overridden"] is False

    scan_id = await _create_scan(client)
    body = await _findings(client, scan_id)
    assert body["summary"]["conventions"] >= 1


async def test_per_scan_override_does_not_change_global_config(client):
    scan_id = await _create_scan(
        client, config={"agents": {"code_smell": {"enabled": False}}}
    )
    body = await _findings(client, scan_id)
    categories = {f["category"] for f in body["findings"]}
    assert "code_smell" not in categories
    assert body["summary"]["code_smells"] == 0

    # A configuração global permanece intacta.
    cfg = (await client.get("/api/v1/config", headers=AUTH)).json()
    assert cfg["is_overridden"] is False
    assert cfg["config"]["agents"]["code_smell"]["enabled"] is True


async def test_quality_gate_can_be_relaxed(client):
    # Desabilita o bloqueio por segredo no gate.
    await client.put(
        "/api/v1/config",
        json={"quality_gate": {"fail_on_any_secret": False, "fail_on_critical": False}},
        headers=AUTH,
    )
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": DIFF_WITH_SECRET, "repo": "org/secret-repo"},
        headers=AUTH,
    )
    scan_id = resp.json()["scan_id"]
    body = await _findings(client, scan_id)
    # Ainda há segredo detectado, mas o gate não reprova.
    assert body["summary"]["secrets"] >= 1
    assert body["status"] == "passed"


async def test_invalid_config_key_returns_422(client):
    resp = await client.put(
        "/api/v1/config",
        json={"agents": {"convencao": {"enabled": False}}},
        headers=AUTH,
    )
    assert resp.status_code == 422


async def test_invalid_per_scan_config_returns_422(client):
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": SMALL_DIFF, "config": {"agents": {"foo": {"enabled": False}}}},
        headers=AUTH,
    )
    assert resp.status_code == 422


async def test_config_requires_auth(client):
    assert (await client.get("/api/v1/config")).status_code == 401
    assert (await client.put("/api/v1/config", json={})).status_code == 401
    assert (await client.delete("/api/v1/config")).status_code == 401
