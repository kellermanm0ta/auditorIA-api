"""Testes dos endpoints de scans."""

from __future__ import annotations

import json

from tests.conftest import AUTH, DIFF_WITH_SECRET, make_zip

SIMPLE_DIFF = """diff --git a/src/app.py b/src/app.py
index 0000000..1111111 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,2 +1,3 @@
 import os
+def hello():
+    return 1
"""


async def test_create_scan_json_diff_returns_202_and_processes(client):
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": SIMPLE_DIFF, "repo": "org/repo", "branch": "main", "commit_sha": "abc123"},
        headers=AUTH,
    )
    assert resp.status_code == 202
    scan_id = resp.json()["scan_id"]
    assert scan_id

    status_resp = await client.get(f"/api/v1/scans/{scan_id}", headers=AUTH)
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert body["status"] in {"passed", "failed"}
    assert body["summary"]["total"] >= 1
    assert body["report_url"] == f"http://testserver/reports/{scan_id}"
    assert body["language"] == "python"


async def test_create_scan_zip_multipart(client):
    zip_bytes = make_zip({"src/main.py": "def main():\n    return 0\n", "node_modules/x.js": "junk"})
    files = {"source": ("source.zip", zip_bytes, "application/zip")}
    data = {"repo": "org/repo", "ref_name": "develop", "sha": "deadbeef"}
    resp = await client.post("/api/v1/scans", files=files, data=data, headers=AUTH)
    assert resp.status_code == 202
    scan_id = resp.json()["scan_id"]

    status_resp = await client.get(f"/api/v1/scans/{scan_id}", headers=AUTH)
    body = status_resp.json()
    assert body["status"] in {"passed", "failed"}
    assert body["summary"]["code_smells"] >= 1


async def test_missing_code_returns_400(client):
    resp = await client.post("/api/v1/scans", json={"repo": "org/repo"}, headers=AUTH)
    assert resp.status_code == 400


async def test_invalid_zip_returns_422(client):
    files = {"source": ("source.zip", b"not a zip", "application/zip")}
    resp = await client.post("/api/v1/scans", files=files, headers=AUTH)
    assert resp.status_code == 422


async def test_auth_required(client):
    resp = await client.post("/api/v1/scans", json={"diff": SIMPLE_DIFF})
    assert resp.status_code == 401

    bad = await client.post("/api/v1/scans", json={"diff": SIMPLE_DIFF}, headers={"Authorization": "Bearer wrong"})
    assert bad.status_code == 403


async def test_get_scan_findings_returns_ordered_structured_findings(client):
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": SIMPLE_DIFF, "repo": "org/repo", "branch": "main"},
        headers=AUTH,
    )
    assert resp.status_code == 202
    scan_id = resp.json()["scan_id"]

    findings_resp = await client.get(f"/api/v1/scans/{scan_id}/findings", headers=AUTH)
    assert findings_resp.status_code == 200
    body = findings_resp.json()

    assert body["scan_id"] == scan_id
    assert body["status"] in {"passed", "failed"}
    assert body["report_url"] == f"http://testserver/reports/{scan_id}"
    assert body["findings"]
    assert body["summary"]["total"] == len(body["findings"])

    # Achados por severidade (mais grave primeiro).
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    severities = [f["severity"] for f in body["findings"]]
    assert severities == sorted(severities, key=lambda s: order[s])

    categories = {f["category"] for f in body["findings"]}
    assert {"code_smell", "convention"} & categories

    first = body["findings"][0]
    for key in ("id", "rule_id", "title", "file", "suggestion", "agent"):
        assert key in first


async def test_scan_findings_masks_secrets(client):
    resp = await client.post(
        "/api/v1/scans",
        json={"diff": DIFF_WITH_SECRET, "repo": "org/secret-repo"},
        headers=AUTH,
    )
    scan_id = resp.json()["scan_id"]

    body = (await client.get(f"/api/v1/scans/{scan_id}/findings", headers=AUTH)).json()
    blob = json.dumps(body)

    # O valor cru nunca aparece nos achados estruturados.
    assert "sk-proj-abc123def456ghi789jkl012mno345pqr678" not in blob
    assert "sk-proj-****678" in blob

    secrets = [f for f in body["findings"] if f["category"] == "secret"]
    assert secrets
    assert body["summary"]["secrets"] == len(secrets)


async def test_get_unknown_scan_findings_returns_404(client):
    resp = await client.get("/api/v1/scans/does-not-exist/findings", headers=AUTH)
    assert resp.status_code == 404


async def test_get_unknown_scan_returns_404(client):
    resp = await client.get("/api/v1/scans/does-not-exist", headers=AUTH)
    assert resp.status_code == 404


async def test_report_unknown_scan_returns_404(client):
    resp = await client.get("/reports/does-not-exist")
    assert resp.status_code == 404


async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
