# Incident Agents

A Python system in which an orchestrator coordinates specialist agents to investigate IT incidents through MCP servers.

> **Portfolio project, built on synthetic data.** It is not connected to any real system.

**Status:** Phase 8. An orchestrator and three specialist agents investigate the 10 synthetic incidents from end to end, every step is traced, everything runs with one Docker command, and the results are [measured against an answer key](#evaluation).

## Quick start with Docker

Requires Git, [Docker Desktop](https://www.docker.com/products/docker-desktop/) and an OpenAI API key. Commands work in PowerShell.

```powershell
git clone https://github.com/felippeximenes/incident-agents
cd incident-agents
Copy-Item .env.example .env
notepad .env
```

Set `OPENAI_API_KEY` in the file, save it, and start everything:

```powershell
docker compose up -d --build --wait
```

The first start builds the image, generates the synthetic data and loads the runbooks into the database, which costs a fraction of a cent in embeddings. If it stops at `ingest-knowledge`, read the reason with `docker compose logs ingest-knowledge`. If a port is in use, change `API_PORT` or `POSTGRES_PORT` in `.env`.

Ask for an investigation. This calls the paid OpenAI API, for about US$ 0.01 to 0.03:

```powershell
$run = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/investigations -ContentType "application/json" -Body '{"incident": "Checkout returns error 500 since 14:05 UTC on 2026-03-02"}'
```

It takes about a minute. Ask for the status until it is `done`, then read the report:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/investigations/$($run.id)"
Invoke-RestMethod "http://127.0.0.1:8000/investigations/$($run.id)/report"
```

You can also do all this in the browser, at http://127.0.0.1:8000/docs. To see every step of the investigation:

```powershell
docker compose exec api incident-agents trace $run.id
```

Stop everything with `docker compose down`. The database and the investigations are kept.

```mermaid
flowchart TB
    U[You] -->|HTTP, port 8000| A[api: orchestrator and agents]
    subgraph Docker Compose
        A -->|MCP over HTTP| L[logs-server]
        A -->|MCP over HTTP| M[metrics-server]
        A -->|MCP over HTTP| K[knowledge-server]
        K --> P[(postgres + pgvector)]
        I[ingest-knowledge, once] --> P
    end
```

| Request | Answer |
|---|---|
| `POST /investigations` | Starts an investigation and returns its id at once |
| `GET /investigations/{id}` | Status (`running`, `done` or `failed`) and the report as JSON |
| `GET /investigations/{id}/report` | The report as Markdown |

The API has no login, so it only listens on this machine, and it runs at most three investigations at a time. The MCP servers and their data are reachable only from the other containers.

The rest of this file explains each part, and how to run it without Docker for the Python code.

## Development

Requires [uv](https://docs.astral.sh/uv/) and Git. Commands work in PowerShell.

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

To run the API on your machine, with the local setup of the sections below:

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

### stdio or HTTP

Each server speaks both transports of MCP, with the same tools:

- **stdio** (default): the client starts the server as a child process and talks through its input and output. Simple and private, but only on the same machine.
- **Streamable HTTP**: the server runs on its own and clients connect to a URL. Docker uses this one.

```powershell
uv run python -m servers.logs_server --http --port 8001
```

The agents connect to `LOGS_SERVER_URL`, `METRICS_SERVER_URL` and `KNOWLEDGE_SERVER_URL` when these variables are set, for example `http://127.0.0.1:8001/mcp`. Otherwise they start the servers over stdio. Over HTTP, a server refuses requests addressed to a host name that it does not know, which protects it from web pages (DNS rebinding).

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

## Evaluation

Each incident was investigated twice by the real model (`gpt-6-luna`) in three rounds, with a change to the prompts between them:

| Measure | [1. Baseline](evals/results/2026-12-30-baseline.md) | [2. No hedging](evals/results/2026-12-30-after-review-fix.md) | [3. Current](evals/results/2026-12-30-after-trigger-search.md) |
|---|---|---|---|
| Root cause right | 13 of 20 | 15 of 20 | **17 of 20** |
| Root cause partial | 7 of 20 | 2 of 20 | **3 of 20** |
| Root cause wrong | 0 of 20 | 3 of 20 | **0 of 20** |
| Expected evidence cited in the report | 72 of 76 | 71 of 76 | 70 of 76 |
| Investigations that used every expected tool | 17 of 20 | 19 of 20 | 17 of 20 |
| Average time | 45 s | 38 s | 53 s |
| Average estimated cost | US$ 0.0115 | US$ 0.0093 | US$ 0.0136 |

1. **Baseline.** The system usually found the culprit but called it only "a plausible contributor".
2. **No hedging.** The orchestrator was told to state the most likely cause. Vague answers fell, but the review sometimes stopped too early: two reports said "not confirmed" although the cause was in the data, and one named slow queries without the migration behind them.
3. **Current.** The review asks what started the chain of causes, the logs agent looks for deploys, migrations and jobs before the failure, and the model lists its doubts before it writes the cause. The wrong answers disappeared, for more time and cost. The weak spot is the campaign incident: both reports blame the traffic peak but leave out the campaign that caused it.

The incident without an identifiable cause was answered "not confirmed" in every round, and also in [5 extra investigations](evals/results/2026-12-30-unexplained-case.md) after round 2.

How a root cause is graded:

- **Rubric, in code:** the answer must mention the facts listed in `required_facts` of the case, such as the name of the job.
- **Judge, an LLM with fixed questions:** is it the same cause, does the report commit to it, and does it also blame something else? It is asked three times and the majority counts.
- **Right** needs both. **Wrong** means that neither accepts it, or that the report gave no cause when there was one. Anything between is **partial**.

What these numbers do not show:

- 20 investigations are few, and answers vary between runs. A difference of two between rounds could be chance.
- The prompts were changed after looking at these same 10 incidents. There is no separate set of unseen incidents.
- The judge is the same model that investigates.
- The incidents are synthetic and cleaner than real ones.

Run it again (paid, about US$ 0.30 and 20 minutes for two investigations per incident):

```powershell
uv run python -m evals.run --label my-test --repeat 2
```

The table and the raw results are saved in `evals/results/`. Because the model varies, expect similar numbers, not identical ones. `--case 01` runs one incident, `--max-cost` sets a limit in US dollars, and `--run-id <id>` grades an investigation already saved in `runs/`.
