"""Testes do parsing tolerante dos agentes (regressão do bug '0 achados')."""

from __future__ import annotations

from app.agents.code_smell import CodeSmellAgent
from app.agents.coordinator import CoordinatorAgent
from app.config import Settings
from app.schemas.findings import AgentFinding, Category, Finding, Severity, normalize_severity
from tests.fakes import FakeLLMProvider


def _settings() -> Settings:
    return Settings(api_token="t", database_url="sqlite+aiosqlite:///:memory:")


def _agent() -> CodeSmellAgent:
    return CodeSmellAgent(FakeLLMProvider(), _settings())


# ── Coerção do schema ────────────────────────────────────────────────────
def test_agent_finding_coerces_loose_shape():
    """Formatos reais dos modelos: 'line', sem 'severity'/'title'."""
    raw = {"rule_id": "CS-COMPLEXITY", "file": "a.py", "line": 23, "description": "Muito complexo"}
    f = AgentFinding.model_validate(raw)
    assert f.severity is Severity.medium          # default
    assert f.line_start == 23                      # 'line' -> 'line_start'
    assert f.title                                 # derivado da description
    assert f.line_end is None


def test_normalize_severity_accepts_variations():
    assert normalize_severity("Critical") == "critical"
    assert normalize_severity("ALTO") == "high"
    assert normalize_severity("crítico") == "critical"
    assert normalize_severity("major") == "high"
    assert normalize_severity("desconhecido") == "medium"
    assert normalize_severity(None) == "medium"


# ── Parsing item a item ──────────────────────────────────────────────────
def test_parse_accepts_model_native_field_names():
    agent = _agent()
    data = {
        "findings": [
            {
                "rule_id": "CS-COMPLEXITY",
                "file": "calculator.py",
                "line": 23,
                "description": "alta complexidade ciclomatica",
                "suggestion": "refatore",
            },
            {
                "rule_id": "CS-DUP",
                "file": "calculator.py",
                "line_start": 90,
                "line_end": 95,
                "severity": "HIGH",
                "title": "duplicacao",
            },
        ]
    }
    findings = agent.parse(data)
    assert len(findings) == 2
    assert findings[0].line_start == 23
    assert findings[0].severity is Severity.medium
    assert findings[1].severity is Severity.high
    assert {f.category for f in findings} == {Category.code_smell}


def test_parse_is_tolerant_to_bad_items():
    agent = _agent()
    data = {
        "findings": [
            {"rule_id": "OK", "file": "a.py", "line": 1},
            "isso nao e um objeto",  # item ruim — deve ser descartado isoladamente
            {"rule_id": "OK2", "file": "b.py", "line": 2},
        ]
    }
    findings = agent.parse(data)
    assert len(findings) == 2  # os dois bons sobrevivem


def test_parse_accepts_alternative_keys():
    agent = _agent()
    for key in ("findings", "results", "issues", "problems", "items"):
        assert len(agent.parse({key: [{"rule_id": "X", "file": "a.py", "line": 1}]})) == 1
    assert len(agent.parse([{"rule_id": "Y", "file": "a.py", "line": 1}])) == 1


def test_parse_empty_returns_empty():
    agent = _agent()
    assert agent.parse({"findings": []}) == []
    assert agent.parse({}) == []


# ── Anti-duplicidade: segredo detectado por agente não-secret é descartado ──
def test_coordinator_drops_secret_from_code_smell():
    co = CoordinatorAgent(FakeLLMProvider(), _settings())
    findings = [
        Finding(
            category=Category.code_smell,
            rule_id="CS-HARDCODED",
            severity=Severity.high,
            title="chave hardcoded",
            file="config.py",
            code_snippet='OPENAI_API_KEY = "sk-proj-abc123def456ghi789jkl012mno345pqr678"',
        ),
        Finding(
            category=Category.code_smell,
            rule_id="CS-DUPLICATION",
            severity=Severity.medium,
            title="duplicacao",
            file="calculator.py",
            code_snippet="print(1)",
        ),
    ]
    kept = co._drop_cross_category_secrets(findings)
    assert [f.rule_id for f in kept] == ["CS-DUPLICATION"]
