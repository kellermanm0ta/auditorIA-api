"""Testes dos endpoints de scans."""

from __future__ import annotations

from tests.conftest import AUTH, make_zip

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
