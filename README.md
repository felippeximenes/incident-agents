# Incident Agents

[![CI](https://github.com/felippeximenes/incident-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/felippeximenes/incident-agents/actions/workflows/ci.yml)

A team of AI agents that investigates IT incidents. Give it a symptom, such as "checkout returns error 500 since 14:05", and it searches logs, metrics and runbooks through [MCP](https://modelcontextprotocol.io) servers, then writes a report with the probable root cause, the evidence and what to do.

Written in Python without an agent framework: the orchestrator, the agent loop, the tracing and the evaluation are all in this repository.

> **Portfolio project, built on synthetic data.** It is not connected to any real system, and it only recommends actions. It never executes them.

![A real investigation in the terminal: the agents call tools in parallel, then the report names the job that leaked database connections](docs/demo.gif)

*A real run at three times the speed. It took 63 seconds and cost about US$ 0.01.*

## Results

The system investigated 10 synthetic incidents twice each, and a script compared the reports with the known answers:

| Measure | First version | Current version |
|---|---|---|
| Root cause right | 13 of 20 | **17 of 20** |
| Root cause partial | 7 of 20 | **3 of 20** |
| Root cause wrong | 0 of 20 | **0 of 20** |
| Average time | 45 s | 53 s |
| Average estimated cost | US$ 0.0115 | US$ 0.0136 |

One incident has no identifiable cause on purpose, and the right answer is "not confirmed". The system gave it every time.

The sample is small, and the prompts were improved on these same incidents, so expect a lower score on new ones. [Evaluation](docs/evaluation.md) explains the grading, a change that made things worse on the way, and what the numbers do not show.

## How it works

```mermaid
flowchart TB
    U[Incident] --> O[Orchestrator<br/>plans, reviews, concludes]
    O --> R[Report]
    O <--> L[Logs Agent]
    O <--> M[Metrics Agent]
    O <--> K[Knowledge Agent]
    L <-->|MCP| LS[logs-server]
    M <-->|MCP| MS[metrics-server]
    K <-->|MCP| KS[knowledge-server]
    LS --- LD[(JSONL logs)]
    MS --- MD[(SQLite metrics)]
    KS --- KD[(Runbooks and postmortems<br/>PostgreSQL + pgvector)]
```

1. **Plan.** The orchestrator decides which specialist answers which question. It never sees raw data.
2. **Investigate.** Independent specialists run in parallel. Each one only has the tools of its own MCP server.
3. **Review.** The orchestrator looks for contradictions and missing causes, and may ask one more round of questions.
4. **Conclude.** It writes the report, or answers "not confirmed" when the evidence is not enough.

The model decides what to investigate, and the code checks it. Quoted log lines, numbers and timestamps must exist in a tool result, and the report can only cite evidence and documents that the team really found. Every step is saved, so an investigation can be resumed, and [traced](docs/guide.md#trace-an-investigation) with its time and cost.

## Quick start

Requires Git, [Docker Desktop](https://www.docker.com/products/docker-desktop/) and an OpenAI API key. The commands are for PowerShell.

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

| Request | Answer |
|---|---|
| `POST /investigations` | Starts an investigation and returns its id at once |
| `GET /investigations/{id}` | Status (`running`, `done` or `failed`) and the report as JSON |
| `GET /investigations/{id}/report` | The report as Markdown |

The API has no login, so it only listens on this machine, and it runs at most three investigations at a time. The MCP servers and their data are reachable only from the other containers.

To work on the code, or to run each part on its own, see the [developer guide](docs/guide.md).

## Architecture decisions

| Decision | Why | What it costs |
|---|---|---|
| Orchestrator written by hand, no agent framework | The loop is short, and every decision in it can be read, tested and traced | No ready-made integrations |
| Agents reach data only through MCP servers | A data source can change without touching the agents, and each agent is limited to its own tools | More processes to run |
| MCP over stdio on one machine, over HTTP in Docker | The simplest option for development, and separate services when they are needed. The tools are the same | Two ways to start a server |
| Specialists instead of one agent with every tool | Short prompts, parallel work, and one failure does not stop the others | More model calls. It was not compared with a single agent |
| Structured outputs validated with Pydantic, plus checks in code | An invalid answer or an invented log line is sent back once, then reported as a failure | Extra calls when an answer is rejected |
| The LLM provider is behind a small interface | Agents do not depend on OpenAI, and tests use a fake model for free | Only OpenAI is implemented |
| Synthetic data from a script | Every incident has a known answer, so quality can be measured | Cleaner than real data |
| State in JSON files | Easy to inspect and to resume | One machine only |

## Limitations

- The incidents are synthetic, and there are only 10 of them.
- In the traffic peak incident, both reports of the last evaluation blamed the peak but did not name the campaign behind it.
- Answers vary between runs, and the confidence in a report is the model's own estimate, not a measured probability.
- The API has no login or user accounts. It is meant for one person on one machine.
- Log lines and documents are treated as data in the prompts, but resistance to prompt injection was not tested.

## Next steps

- New incidents that were never used to improve the prompts, for a fairer score.
- Long-term memory: past reports that the Knowledge Agent can search.
- Other model providers, such as Azure OpenAI and Ollama.
- Hybrid search and reranking for the documents.
- The same orchestrator in LangGraph, to compare.

## Repository

| Folder | Content |
|---|---|
| `src/incident_agents/` | Orchestrator, agents, MCP client, LLM interface, tracing, CLI and API |
| `servers/` | The three MCP servers |
| `evals/` | Incidents with their answers, the evaluation script and its results |
| `knowledge/` | Runbooks and postmortems of the fictional store |
| `scripts/` | Data generation, document loading and demos |
| `tests/` | Unit, integration and end-to-end tests |
