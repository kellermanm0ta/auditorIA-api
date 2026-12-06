"""Testes da orquestração multiagente e do Quality Gate."""

from __future__ import annotations

from app.agents.coordinator import CoordinatorAgent
from app.config import Settings
from app.schemas.agent_io import ScanContext, ScanMetadata, ScannedFile
from app.schemas.findings import Category, Finding, Severity
from tests.fakes import FakeLLMProvider


def _settings(**overrides) -> Settings:
    base = {
        "api_token": "t",
        "database_url": "sqlite+aiosqlite:///:memory:",
        "llm_max_retries": 1,
    }
    base.update(overrides)
    return Settings(**base)


def _context(files: list[ScannedFile]) -> ScanContext:
    return ScanContext(
        scan_id="scan-1",
        metadata=ScanMetadata(repo="org/repo"),
        language="python",
        mode="archive",
        files=files,
    )


async def test_coordinator_consolidates_and_passes():
    coordinator = CoordinatorAgent(FakeLLMProvider(), _settings())
    ctx = _context([ScannedFile(path="src/service.py", content="def f(): pass")])
    report = await coordinator.run(ctx)

    assert report.status == "passed"
    assert report.summary.code_smells == 1
    assert report.summary.conventions == 1
    assert report.summary.secrets == 0
    # dedupe/ordenação por severidade (high antes de medium)
    severities = [f.severity for f in report.findings]
    assert severities == sorted(severities, key=lambda s: -s.weight)


async def test_coordinator_filters_irrelevant_files():
    coordinator = CoordinatorAgent(FakeLLMProvider(), _settings())
    ctx = _context(
        [
            ScannedFile(path="src/service.py", content="x"),
            ScannedFile(path="node_modules/lib/index.js", content="junk"),
        ]
    )
    filtered = coordinator.filter_files(ctx)
    assert [f.path for f in filtered.files] == ["src/service.py"]


def test_quality_gate_fails_on_secret():
    coordinator = CoordinatorAgent(FakeLLMProvider(), _settings())
    findings = [
        Finding(
            category=Category.secret,
            rule_id="SEC-OPENAI",
            severity=Severity.critical,
            title="segredo",
            file="a.py",
        )
    ]
    from app.schemas.agent_io import ScanSummary

    gate = coordinator.apply_quality_gate(ScanSummary.from_findings(findings))
    assert gate.passed is False
    assert gate.reasons


def test_quality_gate_fails_on_critical_even_without_secret():
    coordinator = CoordinatorAgent(FakeLLMProvider(), _settings())
    findings = [
        Finding(
            category=Category.code_smell,
            rule_id="CS-X",
            severity=Severity.critical,
            title="crítico",
            file="a.py",
        )
    ]
    from app.schemas.agent_io import ScanSummary

    gate = coordinator.apply_quality_gate(ScanSummary.from_findings(findings))
    assert gate.passed is False


async def test_agent_failure_is_isolated():
    """Um provedor que explode não deve derrubar os demais agentes."""

    class ExplodingProvider(FakeLLMProvider):
        async def complete_json(self, *, system, user, schema):
            if "[AGENT:code_smell]" in system:
                raise RuntimeError("boom")
            return await super().complete_json(system=system, user=user, schema=schema)

    coordinator = CoordinatorAgent(ExplodingProvider(), _settings())
    ctx = _context([ScannedFile(path="src/service.py", content="x")])
    report = await coordinator.run(ctx)

    statuses = {r.agent: r.status for r in report.agents}
    assert statuses["code_smell"] == "error"
    assert statuses["convention"] == "ok"
    # Ainda consolidou os achados dos agentes que funcionaram.
    assert report.summary.conventions == 1
