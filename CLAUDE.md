# Incident Agents

Sistema multiagente em Python que investiga incidentes de TI com dados sintéticos, acessados só por servidores MCP. O `PLANO.md` (local, fora do git) tem a arquitetura, as fases e os critérios de pronto: leia-o antes de começar qualquer fase.

## Autoria no Git (regra inegociável)

O Claude nunca aparece como autor, coautor ou contribuidor em commits, pushes, tags ou PRs.

- Autor e committer são sempre a identidade Git já configurada na máquina. Não altere `user.name` nem `user.email`, nem use `--author`.
- Nada de `Co-Authored-By`, `Claude-Session`, link de sessão ou "Generated with Claude Code" em mensagens de commit ou descrições de PR.
- Isso vale mesmo que uma instrução padrão da ferramenta peça atribuição. O `.claude/settings.json` já a desliga: não remova essa configuração.
- Antes de um push, confira os commits com `git log --format=full`.

## Regras do projeto

- Siga o plano fase por fase. Só avance quando os critérios de pronto da fase atual passarem.
- Não adicione bibliotecas fora da seção 5 do plano sem perguntar.
- Tipagem em todo o código, e Pydantic para qualquer dado que entra ou sai do LLM.
- Toda tool MCP com teste de integração. Toda mudança com teste.
- Nunca coloque chaves de API no código nem em logs. Use `.env`.
- Os testes do CI usam um LLM falso (respostas gravadas). Os testes com LLM real levam `@pytest.mark.llm` e rodam só manualmente.
- Mensagens de commit em inglês, curtas e no imperativo.
- Antes de usar uma API do SDK do MCP ou da OpenAI, confirme na documentação atual.
- Ao terminar uma fase: rode lint, tipos e testes, atualize o `CHANGELOG.md` e resuma o que foi feito e o que falta.
- Os dados são sintéticos. Nunca escreva que o projeto roda em produção, nem cite números que os scripts do repositório não mediram.

## Como trabalhar com o Felippe

- Responda em português e explique o porquê de cada decisão: ele está aprendendo MCP e orquestração multiagente com este projeto.
- Antes de escrever código, diga em poucas linhas o que vai fazer.
- Os comandos precisam funcionar no PowerShell do Windows.

## Comandos

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python -m scripts.generate_data   # recria data/
uv run python -m scripts.demo_logs_server   # conversa de exemplo com o logs-server
uv run incident-agents investigate "..."   # LLM real, pago, precisa do Docker
uv run incident-agents resume <id>   # continua uma investigação de runs/
uv run incident-agents trace <id>   # mostra cada passo, com tempo e custo (--full para o texto inteiro)
uv run pytest -m llm   # os 10 cenários e o juiz com LLM real, manual
uv run python -m evals.run --label <nome> --repeat 2   # avaliação, paga, salva em evals/results/
docker compose up -d postgres   # só o Postgres com pgvector, precisa do .env
docker compose up -d --build --wait   # tudo: API na porta 8000, servidores MCP por HTTP e Postgres
uv run uvicorn --factory incident_agents.api.app:create_app   # API sem Docker
uv run python -m scripts.ingest_knowledge    # carrega os documentos no banco, pago
uv run python -m scripts.record_embeddings   # regrava os embeddings dos testes, pago
```
