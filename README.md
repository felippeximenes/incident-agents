# Incident Agents

A Python system in which an orchestrator coordinates specialist agents to investigate IT incidents through MCP servers.

> **Portfolio project, built on synthetic data.** It is not connected to any real system.

**Status:** Phase 0, project setup. The agents and MCP servers are not implemented yet.

## Development

Requires [uv](https://docs.astral.sh/uv/) and Git. Commands work in PowerShell.

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

Postgres with pgvector is not used by the code yet. To start it, with Docker installed:

```powershell
Copy-Item .env.example .env
docker compose up -d
```
