# Developer guide

How to run each part without Docker, except for the database. For the shortest way to run everything, see the [quick start](../README.md#quick-start).

## Development

Requires [uv](https://docs.astral.sh/uv/) and Git. Commands work in PowerShell.

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

To run the API on your machine, after the setup of the sections below:

```powershell
uv run uvicorn --factory incident_agents.api.app:create_app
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
docker compose up -d postgres
uv run python -m scripts.ingest_knowledge
uv run python -m scripts.demo_metrics_and_knowledge
```

If port 5432 is in use, change `POSTGRES_PORT` in `.env`.

Tests use real embeddings recorded in `tests/recordings`, so they need no key. Without Postgres, the knowledge tests are skipped locally, but never in CI.

## stdio or HTTP

Each server speaks both transports of MCP, with the same tools:

- **stdio** (default): the client starts the server as a child process and talks through its input and output. Simple and private, but only on the same machine.
- **Streamable HTTP**: the server runs on its own and clients connect to a URL. Docker uses this one.

```powershell
uv run python -m servers.logs_server --http --port 8001
```

The agents connect to `LOGS_SERVER_URL`, `METRICS_SERVER_URL` and `KNOWLEDGE_SERVER_URL` when these variables are set, for example `http://127.0.0.1:8001/mcp`. Otherwise they start the servers over stdio. Over HTTP, a server refuses requests addressed to a host name that it does not know, which protects it from web pages (DNS rebinding).

## Investigate an incident

Needs the generated data and the knowledge base of the sections above. It calls the paid OpenAI API.

```powershell
uv run incident-agents investigate "Checkout returns error 500 since 14:05 UTC on 2026-03-02"
```

[How it works](../README.md#how-it-works) explains the steps. Each investigation is saved in `runs/<id>/` after every step. If it stops halfway, continue without repeating the finished work:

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
