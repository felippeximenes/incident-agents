# Incident Agents

A Python system in which an orchestrator coordinates specialist agents to investigate IT incidents through MCP servers.

> **Portfolio project, built on synthetic data.** It is not connected to any real system.

**Status:** Phase 7. An orchestrator and three specialist agents investigate the 10 synthetic incidents from end to end, every step is traced, and the results are [measured against an answer key](#evaluation).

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
