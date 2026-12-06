# auditorIA-api

Serviço web de **análise estática de código impulsionado por agentes de IA** (nos moldes do SonarQube),
com orquestração **multiagente** assíncrona e relatório HTML interativo.

- **Stack:** Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy async · SQLite (trocável por PostgreSQL)
- **LLM:** abstração multi-provider (OpenAI · Anthropic · OpenRouter)
- **Execução:** `asyncio` + FastAPI `BackgroundTasks` (sem broker, escala depois para fila se preciso)
- **Integrações:** MCP Server ([`auditorIA-mcp`](https://github.com/kellermanm0ta/auditorIA-mcp)) e coleção de testes Bruno em [`bruno/`](bruno/)

---

## Arquitetura

```
                    ┌────────────────────────────────────────────────────────┐
   CI/CD            │                        auditorIA-api                     │
   MCP Server       │                                                        │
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

## Orquestração dos agentes

O fluxo é **assíncrono e em duas fases**: a API responde `202` imediatamente e o pipeline roda em
background. O **Coordenador** faz *fan-out* paralelo para os 3 especialistas e só então consolida e
aplica o Quality Gate.

### Diagrama de sequência

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente (CI/CD · MCP)
    participant API as API FastAPI
    participant BG as BackgroundTask
    participant O as Orchestrator
    participant CO as Coordenador
    participant CS as CodeSmell
    participant CV as Convenção
    participant SE as Secrets
    participant LLM as LLM Provider
    participant RG as Report Generator
    participant DB as SQLite

    C->>API: POST /api/v1/scans (zip | diff + metadados)
    API->>API: auth + validação + ingestão + filtro + linguagem
    API->>DB: INSERT Scan (status=processing)
    API-->>C: 202 { scan_id }
    API->>BG: add_task(run_scan)
    BG->>O: run_scan(scan_id, metadata, files, language, mode)
    O->>CO: run(ScanContext)  [asyncio.timeout]

    par Fan-out paralelo (asyncio.gather + Semaphore)
        CO->>CS: run()
        CS->>LLM: complete_json(findings)
        LLM-->>CS: JSON
    and
        CO->>CV: run()
        CV->>LLM: complete_json(findings)
        LLM-->>CV: JSON
    and
        CO->>SE: run()
        SE->>SE: regex scan + mask_secret() [redaction]
        SE->>LLM: complete_json(findings)
        LLM-->>SE: JSON
    end

    CS-->>CO: AgentResult (findings, status, stats)
    CV-->>CO: AgentResult
    SE-->>CO: AgentResult
    CO->>CO: sanitize > dedupe > sort > summary > Quality Gate
    CO-->>O: ConsolidatedReport
    O->>RG: generate(report)
    RG->>RG: (opcional) narrativa LLM + Jinja2 > HTML
    RG-->>O: report_html
    O->>DB: UPDATE Scan + INSERT Findings
    C->>API: GET /api/v1/scans/{scan_id} (polling)
    API->>DB: SELECT Scan
    API-->>C: status + summary + report_url
```

### Diagrama de dependência entre os agentes

Enquanto o diagrama de sequência mostra o fluxo **no tempo**, este mostra a **topologia de
dependências** entre os agentes e os serviços compartilhados que eles usam.

```mermaid
flowchart TD
    O["Orchestrator<br/>(services/orchestrator.py)"]
    CO["CoordinatorAgent<br/>(agents/coordinator.py)"]
    BA["BaseAgent (abstrato)<br/>(agents/base.py)"]
    CS["CodeSmellAgent"]
    CV["ConventionAgent"]
    SE["SecretsAgent"]
    RG["ReportGeneratorAgent"]

    P["LLMProvider (interface)"]
    FACT["factory.build_provider()"]
    OP["OpenAIProvider"]
    AP["AnthropicProvider"]
    ORP["OpenRouterProvider"]

    MASK["masking<br/>mask_secret · sanitize_text"]
    ING["ingest.is_relevant_path"]
    RR["report_renderer<br/>Jinja2 → HTML"]
    REPO[("ScanRepository")]

    subgraph ORCH["Orquestração"]
        O
        CO
    end
    subgraph SPEC["Agentes especialistas"]
        CS
        CV
        SE
    end
    subgraph LLML["Camada de LLM"]
        P
        FACT
        OP
        AP
        ORP
    end
    subgraph SVC["Serviços compartilhados"]
        MASK
        ING
        RR
    end

    O -->|compõe| CO
    O -->|compõe| RG
    O -->|persiste via| REPO
    CO -->|filtra arquivos| ING
    CO -->|sanitiza achados| MASK
    CO -.->|fan-out paralelo| CS
    CO -.->|fan-out paralelo| CV
    CO -.->|fan-out paralelo| SE

    CS -->|extends| BA
    CV -->|extends| BA
    SE -->|extends| BA
    BA -->|usa| P
    SE -->|detecta + mascara| MASK
    RG -->|renderiza| RR
    RG -.->|resumo opcional| P

    FACT -->|instancia| OP
    FACT -->|instancia| AP
    FACT -->|instancia| ORP
    OP -.->|implementa| P
    AP -.->|implementa| P
    ORP -.->|implementa| P
```

**Legenda das arestas:**

| Aresta | Significado |
|---|---|
| `-->` sólida | composição / uso direto |
| `-.->` tracejada | fan-out, implementação ou uso opcional |
| `-->|extends|` | herança de `BaseAgent` |
| `-->|implementa|` | provider concreto implementando o `LLMProvider` |

### Fluxo por estágios (com o contrato que trafega)

```
┌─ Estágio ─────────────────┬─ Contrato que trafega ─────────────────────────────────┐
│ 1. Ingestão               │ bytes (zip) | diff text   ─►  ScannedFile[]             │
│    e filtro de ruído      │ (remove .git, node_modules, lockfiles, binários)       │
│ 2. Fan-out paralelo       │ ScanContext               ─►  AgentResult[3]            │
│    (Coordenador)          │ (3 especialistas + Semaphore de concorrência)          │
│ 3. Consolidação + Gate    │ AgentResult[3]            ─►  ConsolidatedReport         │
│    (Coordenador)          │ (sanitize → dedupe → sort → summary → quality_gate)    │
│ 4. Relatório              │ ConsolidatedReport        ─►  HTML autocontido           │
│    (Report Generator)     │ (Jinja2 + Tailwind + Chart.js)                         │
│ 5. Persistência           │ ConsolidatedReport + HTML ─►  Scan/Finding (SQLite)     │
└───────────────────────────┴─────────────────────────────────────────────────────────┘
```

### Propriedades de robustez

- **Isolamento de falhas:** cada especialista roda dentro de `BaseAgent.run()` e devolve um
  `AgentResult` com `status = ok | error`; uma falha (ex.: erro do LLM) **não** derruba os demais.
- **Parsing tolerante:** as saídas do LLM são normalizadas (aliases como `line` → `line_start`,
  severidade em pt/en, `title` derivado) e validadas **item a item** — um achado malformado é
  descartado isoladamente, sem zerar o lote.
- **Retry com backoff:** cada chamada de LLM usa `tenacity` (`LLM_MAX_RETRIES`, backoff exponencial).
- **Concorrência limitada:** um `asyncio.Semaphore` (`LLM_MAX_CONCURRENCY`) controla quantas chamadas
  de LLM acontecem ao mesmo tempo.
- **Timeout global:** `Orchestrator` envolve o pipeline em `asyncio.timeout` (`SCAN_TIMEOUT_SECONDS`);
  ao estourar, o scan vira `failed` com o erro registrado.
- **Mascaramento antes da escrita:** o `SecretsAgent` aplica `mask_secret()` na origem e o Coordenador
  roda uma sanitização de defesa em profundidade — nada sensível chega ao banco nem ao HTML.

### Onde está no código

| Etapa | Arquivo |
|---|---|
| Enfileira o pipeline (`202`) | `app/api/v1/scans.py` |
| Pipeline assíncrono + timeout | `app/services/orchestrator.py` |
| Fan-out paralelo + consolidação + gate | `app/agents/coordinator.py` |
| Especialistas | `app/agents/{code_smell,convention,secrets}.py` |
| Base (prompt, parse, retry, isolamento) | `app/agents/base.py` |
| Mascaramento de segredos | `app/services/masking.py` |
| Configuração em runtime | `app/api/v1/config.py` + `app/services/config.py` |
| Renderização do relatório | `app/services/report_renderer.py` + `app/agents/report_generator.py` |

## Estrutura de diretórios

```
auditorIA-api/
├── app/
│   ├── main.py                       # application factory + lifespan
│   ├── config.py                     # Settings (pydantic-settings)
│   ├── logging.py
│   ├── api/
│   │   ├── deps.py                   # auth Bearer, sessão de DB, orquestrador, config
│   │   └── v1/
│   │       ├── scans.py              # POST/GET /api/v1/scans + /{id}/findings
│   │       ├── config.py             # GET/PUT/DELETE /api/v1/config
│   │       └── reports.py            # GET /reports/{scan_id}
│   ├── models/                       # ORM: Scan, FindingModel, AppConfigModel
│   ├── db/                           # Database (engine async) + ScanRepository + ConfigRepository
│   ├── schemas/                      # Pydantic: findings, agent_io, scan, config
│   ├── llm/                          # LLMProvider + OpenAI/Anthropic/OpenRouter + factory
│   ├── agents/
│   │   ├── base.py                   # BaseAgent (prompt + parse tolerante + retry + isolamento)
│   │   ├── coordinator.py            # Coordenador (fan-out paralelo + Quality Gate)
│   │   ├── code_smell.py
│   │   ├── convention.py
│   │   ├── secrets.py                # regex + LLM, com mascaramento obrigatório
│   │   └── report_generator.py
│   ├── services/
│   │   ├── ingest.py                 # zip / diff / filtro / hardening
│   │   ├── language.py               # detecção de linguagem
│   │   ├── masking.py                # 🔒 redaction de segredos (regra crítica)
│   │   ├── config.py                 # configuração em runtime (defaults / merge / reset)
│   │   ├── report_renderer.py        # Jinja2 → HTML
│   │   └── orchestrator.py           # pipeline assíncrono
│   └── templates/
│       └── report.html.jinja         # dashboards autocontidos
├── tests/                            # pytest (50 testes; FakeLLMProvider determinístico)
└── bruno/                            # coleção Bruno (OpenCollection YAML) para testes manuais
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

### `GET /api/v1/scans/{scan_id}/findings`
Retorna os **achados estruturados** ordenados por severidade (`critical → info`), já com os segredos
mascarados — é o que o MCP Server consome para listar os problemas ao agente.

```json
{
  "scan_id": "...", "status": "failed",
  "summary": { "total": 3, "secrets": 1, "code_smells": 1, "conventions": 1 },
  "quality_gate": { "passed": false },
  "report_url": "http://localhost:8000/reports/...",
  "findings": [
    { "id": "...", "category": "secret", "rule_id": "SEC-OPENAI", "severity": "critical",
      "title": "...", "file": "src/config.py", "line_start": 2, "code_snippet": "...",
      "suggestion": "...", "agent": "secrets", "metadata": { "masked_value": "sk-proj-****678" } }
  ]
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

## Configuração em runtime

Além das variáveis de ambiente, o comportamento pode ser ajustado em runtime por um **recurso
único** (`/api/v1/config`). O serviço sempre parte de um **padrão de fábrica** (derivado do `.env`);
ao aplicar uma configuração, ela passa a valer para os **próximos scans**, e é possível **reverter**
com um `DELETE` (*restore to default*).

| Método | Rota | Ação |
|---|---|---|
| `GET` | `/api/v1/config` | Configuração efetiva + defaults + `is_overridden` |
| `PUT` | `/api/v1/config` | Aplica um patch parcial (merge) |
| `DELETE` | `/api/v1/config` | **Restore to default** (remove o override) |

```bash
TOKEN=$CODE_ANALYST_API_TOKEN
# Desabilita o agente de convenção (bypass)
curl -X PUT http://localhost:8000/api/v1/config \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"agents": {"convention": {"enabled": false}}}'

# Restaura o padrão de fábrica
curl -X DELETE http://localhost:8000/api/v1/config -H "Authorization: Bearer $TOKEN"
```

### Schema

```json
{
  "agents": {
    "code_smell": { "enabled": true },
    "convention": { "enabled": true },
    "secrets":    { "enabled": true }
  },
  "quality_gate": { "fail_on_any_secret": true, "fail_on_critical": true },
  "report":       { "llm_summary": false }
}
```

- Um agente com `enabled: false` é **ignorado** (bypass) e aparece no relatório como `bypass`.
- O `GET` retorna também `defaults` (fábrica) e `is_overridden`, para saber se há override ativo.

### Override por scan

O `POST /api/v1/scans` aceita um campo opcional **`config`** (mesmo formato, parcial) que vale
**apenas para aquele scan**, sem alterar a configuração global:

```bash
curl -X POST http://localhost:8000/api/v1/scans \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"diff":"...", "config": {"agents": {"secrets": {"enabled": false}}}}'
```

### Contrato para o MCP

Os tools do MCP Server mapeiam 1:1 nos endpoints acima (JSON simples + Bearer):

| Tool MCP | Endpoint |
|---|---|
| `get_project_config` | `GET /api/v1/config` |
| `update_project_config` | `PUT /api/v1/config` |
| `reset_project_config` | `DELETE /api/v1/config` |

## Como rodar

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env         # preencha OPENAI_API_KEY (ou ANTHROPIC/OPENROUTER)
uvicorn app.main:app --reload
```

- Docs interativas: http://localhost:8000/docs
- Health: http://localhost:8000/health

### Coleção de testes (Bruno)

A pasta [`bruno/`](bruno/) traz uma coleção **OpenCollection YAML** com requests prontos (Health,
Scans, Findings, Config, Reports) e testes embutidos. Abra a pasta no [Bruno](https://www.usebruno.com/),
selecione o ambiente **Local** e rode — ou pela CLI: `bru run bruno --env Local`.

### Docker

```bash
docker build -t auditoria-api .
docker run -p 8000:8000 -e OPENAI_API_KEY=... -e CODE_ANALYST_API_TOKEN=... auditoria-api
```

## Testes

A suíte usa um `FakeLLMProvider` determinístico (sem custo de tokens) e cobre: endpoints
(scans/findings/config), ingestão (zip/diff/filtro), mascaramento de segredos, **parsing tolerante**
das saídas do LLM e orquestração/Quality Gate.

```bash
pytest -q        # 50 testes
```

## Configuração (variáveis de ambiente)

| Variável | Padrão | Descrição |
|---|---|---|
| `CODE_ANALYST_API_TOKEN` | `dev-token-change-me` | Bearer token da API |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Base para montar o `report_url` |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/auditoria.db` | SQLAlchemy async URL |
| `LLM_PROVIDER` | `openai` | `openai` \| `anthropic` \| `openrouter` |
| `LLM_MODEL` | `gpt-4o-mini` | Modelo usado pelos agentes (slug do provedor) |
| `LLM_TIMEOUT` | `120` | Timeout por chamada de LLM (s) |
| `LLM_MAX_CONCURRENCY` | `4` | Chamadas LLM simultâneas |
| `LLM_MAX_RETRIES` | `3` | Tentativas por agente (backoff exponencial) |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `OPENROUTER_API_KEY` | — | Chave do provedor selecionado |
| `MAX_UPLOAD_BYTES` | `20971520` | Limite de upload (20 MB) |
| `MAX_FILES` | `200` | Nº máximo de arquivos analisados |
| `MAX_CHARS_PER_FILE` | `40000` | Trunca cada arquivo |
| `MAX_TOTAL_CHARS` | `600000` | Orçamento total de caracteres enviados ao LLM |
| `SCAN_TIMEOUT_SECONDS` | `300` | Timeout global do pipeline |
| `QUALITY_GATE_FAIL_ON_ANY_SECRET` | `true` | Reprova se houver segredo |
| `QUALITY_GATE_FAIL_ON_CRITICAL` | `true` | Reprova se houver achado crítico |
| `REPORT_LLM_SUMMARY` | `false` | Gera resumo executivo narrativo via LLM |

## Ecossistema

- ✅ **API** (este repositório) — serviço de análise estática multiagente.
- ✅ **MCP Server** — [`auditorIA-mcp`](https://github.com/kellermanm0ta/auditorIA-mcp): tools
  `analyze_local_changes`, `analyze_directory`, `get_scan_report` + `get/update/reset_project_config`.
- ⏳ **GitHub Actions** — workflow reutilizável (diff em PR, `source.zip` em push, polling + Quality Gate) — ainda não implementado.

Todos consomem exatamente os endpoints implementados aqui.
