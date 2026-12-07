# auditorIA-api — Coleção Bruno (OpenCollection YAML)

Coleção de testes manuais da API `auditorIA-api`, no formato **OpenCollection YAML** (Bruno v3.1+).

## Como abrir

1. Abra o Bruno → **Open Collection** → selecione esta pasta (`bruno/`).
2. Selecione o ambiente **Local** (canto superior direito).
3. Ajuste `baseUrl` e `token` no ambiente, se necessário (`environments/Local.yml`).

## Variáveis (ambiente Local)

| Variável | Valor padrão | Descrição |
|---|---|---|
| `baseUrl` | `http://localhost:8000` | URL base da API |
| `token` | `dev-token-change-me` | Bearer token (marcado como `secret`) |
| `scanId` | `""` | Preenchido automaticamente pelos requests de criação |
| `sourceZip` | `caminho/para/source.zip` | Arquivo `.zip` do request **Create Scan (Zip)** — ajuste localmente |

## Fluxo de teste sugerido

1. **Health → Health Check** — confirma que a API está no ar (`ready: true` exige uma chave de LLM no `.env`).
2. **Scans → Create Scan (Diff)** — cria um scan (202) e salva `scanId` automaticamente.
3. **Scans → Get Scan Status** — consulta status/resumo/`report_url` usando `{{scanId}}`.
4. **Reports → Get Report** — abre o dashboard HTML.
5. **Scans → Create Scan (Diff + Segredo)** + **Get Scan Status** — valida o Quality Gate (`failed`) e o mascaramento (`sk-proj-****678`).
6. **Scans → Get Findings** — lista os achados estruturados (o que o MCP consome).
7. **Config → Get / Update / Reset** — configura o comportamento em runtime (ex.: `agents.convention.enabled=false`) e restaura o padrão.
8. Casos de erro: **Sem Token (401)**, **Sem Codigo (400)**, **Nao Encontrado (404)**.

## Rodar via CLI

```bash
npm install -g @usebruno/cli
bru run . --env Local
```

## Observações

- Rotas `/api/v1/*` exigem `Authorization: Bearer <token>`; `/reports/*` e `/health` são públicas.
- Os corpos de scan usam `form-urlencoded` (a API aceita `diff` + metadados nativamente).
- No request **Create Scan (Zip)**, o arquivo é referenciado pela variável `{{sourceZip}}` — defina o caminho na sua cópia local do ambiente (ou selecione o arquivo pela UI do Bruno).
