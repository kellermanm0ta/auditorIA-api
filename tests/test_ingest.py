"""Testes de ingestão: filtro, zip e diff."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.services.ingest import (
    IngestError,
    enforce_total_limit,
    extract_zip,
    is_relevant_path,
    parse_diff,
)
from tests.conftest import make_zip


@pytest.fixture
def settings() -> Settings:
    return Settings(max_files=50, max_chars_per_file=1000, max_total_chars=2000)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("src/main.py", True),
        ("app/models/user.ts", True),
        ("node_modules/pkg/index.js", False),
        (".git/config", False),
        ("dist/bundle.js", False),
        ("package-lock.json", False),
        ("poetry.lock", False),
        ("assets/logo.png", False),
        ("build/output.class", False),
    ],
)
def test_is_relevant_path(path, expected):
    assert is_relevant_path(path) is expected


def test_extract_zip_skips_irrelevant_and_traversal(settings):
    data = make_zip(
        {
            "src/main.py": "print('ok')",
            "node_modules/lib/index.js": "junk",
            "../evil.py": "bad",
            "logo.png": "\x00\x01binary",
        }
    )
    files = extract_zip(data, settings)
    paths = {f.path for f in files}
    assert "src/main.py" in paths
    assert "node_modules/lib/index.js" not in paths
    assert all(".." not in p for p in paths)
    assert "logo.png" not in paths


def test_extract_zip_invalid(settings):
    with pytest.raises(IngestError):
        extract_zip(b"not a zip", settings)


def test_parse_diff_extracts_added_lines(settings):
    diff = """diff --git a/src/a.py b/src/a.py
--- a/src/a.py
+++ b/src/a.py
@@ -1,2 +1,4 @@
 import os
+def foo():
+    return 1
 print('x')
"""
    files = parse_diff(diff, settings)
    assert len(files) == 1
    assert files[0].path == "src/a.py"
    assert "def foo():" in files[0].content
    # Linha 2 é a primeira linha adicionada.
    assert files[0].changed_ranges[0] == (2, 2)


def test_parse_diff_empty_raises(settings):
    with pytest.raises(IngestError):
        parse_diff("   ", settings)


def test_enforce_total_limit(settings):
    from app.schemas.agent_io import ScannedFile

    files = [ScannedFile(path=f"f{i}.py", content="x" * 700) for i in range(10)]
    kept = enforce_total_limit(files, settings)
    total = sum(len(f.content) for f in kept)
    assert total <= settings.max_total_chars
    assert len(kept) < len(files)
