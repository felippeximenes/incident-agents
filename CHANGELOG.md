# Changelog

## Unreleased

- Phase 0: repository structure, uv project, lint, type checking, tests, CI and local Postgres with pgvector.
- Phase 1: deterministic ShopLite dataset with 10 incidents, their answer keys, and a knowledge base of 10 runbooks and 5 postmortems.
- Phase 2: read-only logs MCP server over stdio, with integration tests and a demo client.
- Phase 3: MCP client, provider-neutral LLM interface with OpenAI, and a Logs Agent behind `incident-agents investigate`.
- Phase 4: metrics MCP server with anomaly detection, and knowledge MCP server with semantic search on pgvector.
- Phase 5: metrics and knowledge agents, and an orchestrator that plans, runs agents in parallel, reviews once and writes a checked report. Investigations are saved at every step and can be resumed. Loading documents no longer deletes the tables of another schema.
- Phase 6: trace of every step with duration, tokens, estimated cost and errors, shown by `incident-agents trace <id>`.
- Phase 7: evaluation with a rubric and an LLM judge (`python -m evals.run`), with saved results of three rounds. Between them, the prompts learned to state the most likely cause and to look for what started it.
- Phase 8: HTTP API with FastAPI, MCP servers over Streamable HTTP, and `docker compose up` for everything. `docker compose up -d postgres` starts only the database, as before.
- Phase 9: README for newcomers with a recorded demo, architecture decisions and limitations. The details moved to `docs/guide.md` and `docs/evaluation.md`. The terminal shows each agent in its own color.
