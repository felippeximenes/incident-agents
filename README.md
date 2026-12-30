# Incident Agents

A Python system in which an orchestrator coordinates specialist agents to investigate IT incidents through MCP servers.

> **Portfolio project, built on synthetic data.** It is not connected to any real system.

**Status:** Phase 4. The three MCP servers work, and a single agent investigates incidents through the logs. The other agents and the orchestrator are not implemented yet.

## Development

Requires [uv](https://docs.astral.sh/uv/) and Git. Commands work in PowerShell.

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## Synthetic data

```powershell
uv run python -m scripts.generate_data
```

This writes logs (JSONL) and per-minute metrics (SQLite) of ShopLite, a fictional online store, to `data/`. The output is always the same for a given seed.

The dataset has 10 incidents, one per day. Nothing in it names the scenario. The answer key of each incident is in `evals/cases/`, and the runbooks and postmortems are in `knowledge/`. One runbook is outdated on purpose, and one incident has no identifiable cause.

## Logs MCP server

`servers/logs_server` gives read-only access to the logs through three tools: `list_services`, `error_summary` and `search_logs`. Generate the data first, then watch a client talk to it:

```powershell
uv run python -m scripts.demo_logs_server
```

To explore it in the browser with the [MCP Inspector](https://github.com/modelcontextprotocol/inspector) (requires Node.js):

```powershell
npx @modelcontextprotocol/inspector@2.21.0 uv run python -m servers.logs_server
```

## Investigate an incident

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. This calls the paid OpenAI API.

```powershell
uv run incident-agents investigate "Checkout returns error 500 since 14:05 UTC on 2026-03-02"
```

The Logs Agent chooses which tools to call, reads the results and returns a validated finding. Every evidence excerpt must exist in a tool result, so invented evidence is rejected.

`uv run pytest` uses a fake LLM and costs nothing. `uv run pytest -m llm` runs the paid tests.

## Metrics and knowledge MCP servers

- `servers/metrics_server` returns metrics over time and detects when one leaves its normal range, compared with the period just before.
- `servers/knowledge_server` searches the runbooks and postmortems by meaning, using OpenAI embeddings stored in PostgreSQL with pgvector. Every result has its source and date.

The knowledge server needs Docker and the `.env` file. Start the database and load the documents once:

```powershell
docker compose up -d
uv run python -m scripts.ingest_knowledge
uv run python -m scripts.demo_metrics_and_knowledge
```

If port 5432 is in use, change `POSTGRES_PORT` in `.env`.

Tests use real embeddings recorded in `tests/recordings`, so they need no key. Without Postgres, the knowledge tests are skipped locally, but never in CI.
