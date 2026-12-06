Atue como um Especialista em DevOps e CI/CD no GitHub Actions.

Preciso criar um workflow reutilizável (ou Composite Action) do GitHub Actions para integrar os repositórios da minha organização à minha API própria de análise de código via IA.

**Requisitos do fluxo (Modelo Assíncrono com Polling):**
1. **Gatilhos:** Deve rodar em `pull_request` (branches `main` e `develop`) e `push` na `main`.
2. **Coleta inteligente de código:** 
   - Em eventos de `pull_request`, extraia apenas o `git diff` entre a branch base e o head (para economizar tokens na análise de IA), mas também envie a lista de arquivos alterados.
   - Em eventos de `push`, compacte o repositório em `source.zip` ignorando `.git`, `node_modules`, `dist`, `build` e arquivos binários.
3. **Envio para a API:** Faça um `POST` para `${{ secrets.CODE_ANALYST_API_URL }}/api/v1/scans` enviando `Authorization: Bearer ${{ secrets.CODE_ANALYST_API_TOKEN }}`, os metadados do GitHub (`repository`, `ref_name`, `sha`, `pr_number`) e o código. Capture o `scan_id` retornado (`202 Accepted`).
4. **Loop de Polling com Timeout:**
   - Consulte `GET /api/v1/scans/{scan_id}` a cada 5 segundos.
   - Defina um limite máximo de 60 tentativas (5 minutos) para evitar loops infinitos e consumo excessivo de minutos do runner.
   - Trate erros de rede temporários (HTTP 502/503/504) sem quebrar o loop imediatamente.
5. **Relatório e Quality Gate:**
   - Quando o status deixar de ser `processing`, extraia `status`, `report_url` e o objeto `summary`.
   - Escreva uma tabela formatada em Markdown no `$GITHUB_STEP_SUMMARY` contendo os contadores de problemas e um link clicável destacado para abrir o dashboard HTML hospedado no serviço.
   - Se `status == "failed"`, encerre o step com `exit 1` para bloquear o merge do Pull Request.

Forneça o arquivo `.github/workflows/code-analysis.yml` completo, limpo, bem comentado e pronto para produção usando `curl` e `jq`.
