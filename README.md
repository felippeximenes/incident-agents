# Incident Agents

A Python system in which an orchestrator coordinates specialist agents to investigate IT incidents through MCP servers.

> **Portfolio project, built on synthetic data.** It is not connected to any real system.

**Status:** Phase 6. An orchestrator and three specialist agents investigate the 10 synthetic incidents from end to end, and every step is traced. A measured evaluation is not implemented yet.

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

## Metrics and knowledge MCP servers

- `servers/metrics_server` returns metrics over time and detects when one leaves its normal range, compared with the period just before.
- `servers/knowledge_server` searches the runbooks and postmortems by meaning, using OpenAI embeddings stored in PostgreSQL with pgvector. Every result has its source and date.

The knowledge server needs Docker and a `.env` file: copy `.env.example` and set `OPENAI_API_KEY`. Start the database and load the documents once:

```powershell
docker compose up -d
uv run python -m scripts.ingest_knowledge
uv run python -m scripts.demo_metrics_and_knowledge
```

If port 5432 is in use, change `POSTGRES_PORT` in `.env`.

Tests use real embeddings recorded in `tests/recordings`, so they need no key. Without Postgres, the knowledge tests are skipped locally, but never in CI.

## Investigate an incident

Needs the generated data and the knowledge base of the sections above, and calls the paid OpenAI API.

```powershell
uv run incident-agents investigate "Checkout returns error 500 since 14:05 UTC on 2026-03-02"
```

```mermaid
flowchart LR
    I[Incident] --> P[Orchestrator: plan]
    P --> L[Logs Agent] & M[Metrics Agent]
    L & M --> K[Knowledge Agent]
    K --> R[Orchestrator: review]
    R -->|weak findings, once| L & M
    R --> C[Orchestrator: conclude]
    C --> F[Report]
```

1. The orchestrator plans which specialist answers which question. It never sees raw data.
2. Independent specialists run in parallel, each with the tools of its own MCP server. The diagram shows the usual order, but the plan decides it.
3. The orchestrator reviews the findings and may ask one more round of questions.
4. It writes the conclusion, or answers "not confirmed" when the evidence is not enough.

The model decides what to investigate, and the code checks it: quoted log lines, numbers and timestamps must exist in a tool result, and the conclusion can only cite evidence and documents that the team really found. The code builds the timeline from that evidence. If one agent fails, the others continue and the report lists what was not analyzed.

Each investigation is saved in `runs/<id>/` after every step. If it stops halfway, continue without repeating the finished work:

```powershell
uv run incident-agents resume <id>
```

`uv run pytest` uses a fake LLM and costs nothing. `uv run pytest -m llm` runs the 10 incidents against the paid API.

## Trace an investigation

```powershell
uv run incident-agents trace <id>
uv run incident-agents trace <id> --full
```

This shows every step of a saved investigation: what each agent was asked, the tools it called with their arguments and results, the answers that were rejected and why, and which agent found each piece of evidence of the conclusion. Each step has its duration, tokens and estimated cost. `--full` does not shorten any text.

The steps are stored in `runs/<id>/trace.jsonl`, one JSON object per line, written as soon as each step ends. The cost comes from the tokens reported by the API and the price table in `observability/cost.py`. It leaves out the embedding of each document search.
