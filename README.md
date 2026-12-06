# auditorIA-api

Serviço web de **análise estática de código impulsionado por agentes de IA** (nos moldes do SonarQube),
com orquestração **multiagente** assíncrona e relatório HTML interativo.

- **Stack:** Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy async · SQLite (trocável por PostgreSQL)
- **LLM:** abstração multi-provider (OpenAI · Anthropic · OpenRouter)
- **Execução:** `asyncio` + FastAPI `BackgroundTasks` (sem broker, escala depois para fila se preciso)

---

## Arquitetura

```
                    ┌────────────────────────────────────────────────────────┐
   CI/CD (prompt2)  │                        auditorIA-api                     │
   MCP Server(p3)   │                                                        │
        │           │  POST /api/v1/scans ──► 202 {scan_id}                   │
        └──────────►│         │                                              │
                    │         ▼                                              │
                    │   ┌───────────────┐   BackgroundTask (asyncio)         │
                    │   │ Ingestão      │  zip / diff · filtro · linguagem   │
                    │   └───────┬───────┘                                    │
                    │           ▼                                            │
                    │   ┌───────────────────────────┐                        │
                    │   │   AGENTE COORDENADOR      │                        │
                    │   │  (filtra + fan-out + gate)│                        │
                    │   └───┬─────────┬─────────┬───┘                        │
                    │       │         │         │   (paralelo, semáforo)     │
                    │       ▼         ▼         ▼                            │
                    │  CodeSmell  Convenção  Secrets ──► mask() 🔒           │
                    │       └─────────┴─────────┘                            │
                    │                 ▼                                      │
                    │        Consolidado + Quality Gate                      │
                    │                 ▼                                      │
                    │        Report Generator ──► HTML (Tailwind + Chart.js) │
                    └────────────────────────────────────────────────────────┘
        │                     │
        ▼                     ▼
 GET /api/v1/scans/{id}   GET /reports/{id}
```

## Estrutura de diretórios

```
app/
├── main.py                 # application factory + lifespan
├── config.py               # Settings (pydantic-settings)
├── logging.py
├── api/
│   ├── deps.py             # auth Bearer, sessão de DB, orquestrador
│   └── v1/
│       ├── scans.py        # POST/GET /api/v1/scans
│       └── reports.py      # GET /reports/{scan_id}
├── models/                 # ORM: Scan, FindingModel
├── db/                     # Database (engine async) + ScanRepository
├── schemas/                # Pydantic: findings, agent_io, scan
├── llm/                    # LLMProvider + OpenAI/Anthropic/OpenRouter + factory
├── agents/
│   ├── base.py             # BaseAgent (prompt + parse + retry + isolamento)
│   ├── coordinator.py      # Coordenador (fan-out paralelo + Quality Gate)
│   ├── code_smell.py
│   ├── convention.py
│   ├── secrets.py          # regex + LLM, com mascaramento obrigatório
│   └── report_generator.py
├── services/
│   ├── ingest.py           # zip / diff / filtro / hardening
│   ├── language.py         # detecção de linguagem
│   ├── masking.py          # 🔒 redaction de segredos (regra crítica)
│   ├── report_renderer.py  # Jinja2 → HTML
│   └── orchestrator.py     # pipeline assíncrono
└── templates/
    └── report.html.jinja   # dashboards autocontidos
```

## Modelo de dados trocado entre agentes

**`Finding`** (canônico, o que é persistido/exibido):

```json
{
  "id": "uuid", "category": "code_smell|convention|secret",
  "rule_id": "CS-COMPLEXITY", "severity": "critical|high|medium|low|info",
  "title": "...", "description": "...", "file": "src/a.py",
  "line_start": 10, "line_end": 40, "code_snippet": "...",
  "suggestion": "...", "agent": "code_smell", "metadata": {}
}
```

- **Coordenador → especialistas** (`ScanContext`): `scan_id`, `metadata`, `language`, `mode`, `files[]`.
- **Especialista → Coordenador** (`AgentResult`): `agent`, `status`, `findings[]`, `stats`, `error`.
- **Consolidado** (`ConsolidatedReport`): `summary`, `quality_gate`, `findings[]`, `agents[]`.

## Endpoints

### `POST /api/v1/scans` → `202 Accepted`
Aceita `multipart/form-data` (arquivo `.zip` no campo `source`/`file` **ou** `diff` como texto)
ou `application/json` com `{ "diff": "...", "repo", "branch", "commit_sha", "pr_number" }`.

```bash
curl -X POST http://localhost:8000/api/v1/scans \
  -H "Authorization: Bearer $CODE_ANALYST_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"diff":"'"$(git diff)"'","repo":"org/repo","branch":"main","commit_sha":"abc"}'
# → 202 {"scan_id":"..."}
```

### `GET /api/v1/scans/{scan_id}`
```json
{
  "status": "processing|passed|failed",
  "summary": { "total": 27, "secrets": 1, "code_smells": 18, "conventions": 8,
               "by_severity": { "critical": 1, "high": 5, "medium": 12, "low": 9, "info": 0 } },
  "quality_gate": { "passed": false, "reasons": ["1 segredo(s) exposto(s) detectado(s)"] },
  "report_url": "http://localhost:8000/reports/..."
}
```

### `GET /reports/{scan_id}`
Dashboard HTML autocontido (Tailwind + Chart.js): cards de resumo, gráficos de severidade e
categoria, filtros por severidade/categoria/busca e detalhamento linha a linha com sugestão de correção.
Enquanto `processing`, exibe página com auto-refresh.

## Segurança — mascaramento de segredos 🔒

`app/services/masking.py` combina padrões regex (OpenAI, AWS, GitHub, Google, Slack, JWT,
chaves privadas, credenciais genéricas) com a análise contextual do LLM. **Todo valor sensível é
mascarado antes de virar `Finding`**, preservando prefixo/sufixo:

```
sk-proj-abc123def456ghi789jkl012mno345pqr678  →  sk-proj-****678
```

O valor cru **nunca** chega ao banco nem ao HTML (há teste dedicado garantindo isso). O Coordenador
ainda roda uma sanitização de defesa em profundidade sobre todos os achados.

## Quality Gate

Reprova (`status=failed`) quando há **qualquer segredo exposto** ou **achado de severidade crítica**
(configurável por `QUALITY_GATE_FAIL_ON_*`).

## Como rodar

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env         # preencha OPENAI_API_KEY (ou ANTHROPIC/OPENROUTER)
uvicorn app.main:app --reload
```

- Docs interativas: http://localhost:8000/docs
- Health: http://localhost:8000/health

### Docker

```bash
docker build -t auditoria-api .
docker run -p 8000:8000 -e OPENAI_API_KEY=... -e CODE_ANALYST_API_TOKEN=... auditoria-api
```

## Testes

```bash
pytest -q
```

A suíte usa um `FakeLLMProvider` determinístico (sem custo de tokens) e cobre: endpoints,
ingestão (zip/diff/filtro), mascaramento de segredos e orquestração/Quality Gate.

## Configuração (variáveis de ambiente)

| Variável | Padrão | Descrição |
|---|---|---|
| `CODE_ANALYST_API_TOKEN` | `dev-token-change-me` | Bearer token da API |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Base para montar o `report_url` |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/auditoria.db` | SQLAlchemy async URL |
| `LLM_PROVIDER` | `openai` | `openai` \| `anthropic` \| `openrouter` |
| `LLM_MODEL` | `gpt-4o-mini` | Modelo usado pelos agentes |
| `LLM_MAX_CONCURRENCY` | `4` | Chamadas LLM simultâneas |
| `LLM_MAX_RETRIES` | `3` | Tentativas por agente (backoff exponencial) |
| `MAX_UPLOAD_BYTES` | `20971520` | Limite de upload |
| `MAX_FILES` / `MAX_CHARS_PER_FILE` | `200` / `40000` | Limites de ingestão |
| `QUALITY_GATE_FAIL_ON_ANY_SECRET` | `true` | Reprova se houver segredo |
| `QUALITY_GATE_FAIL_ON_CRITICAL` | `true` | Reprova se houver achado crítico |
| `REPORT_LLM_SUMMARY` | `false` | Gera resumo executivo narrativo via LLM |

## Roadmap

- **prompt2** — workflow reutilizável do GitHub Actions (diff em PR, `source.zip` em push, polling + Quality Gate).
- **prompt3** — MCP Server local (`analyze_local_changes`, `analyze_directory`, `get_scan_report`).

Ambos consomem exatamente os endpoints implementados aqui.
