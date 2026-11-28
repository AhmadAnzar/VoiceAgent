# 6. Repository layout: top-level folders by deployable, depth inside

Status: accepted

## Context
Early on the repo was shallow: a few big files per folder. As features arrived, files grew past
what one person can hold in their head, and tests, docs and generated files were mixed in.

## Decision
Top level is one folder per thing that runs or is deployed, plus shared ones:

```
bot/         the voice bot, as an installable Python package (src/voiceagent/), with its own tests and evals
n8n/         workflows/ (what is imported), generators/ (scripts that write them), credentials template
db/          migrations/ (ordered, checksummed), demo/ (optional sample data), migrate.py
dashboard/   static page: index.html, css/, js/ modules, tests/
infra/       docker-compose for Postgres, n8n and Ollama
tests/       cross-cutting tests that need a database or read several folders: db/, n8n/, api/
scripts/     operator tools: preflight, start_bot, latency_report
docs/        architecture, ADRs, API spec, runbook, sample documents
```

Within a folder, split by responsibility, not by size: the bot has separate modules for config,
providers, tools, observers, session, guardrails and call logging.

## Consequences
- Each folder can be understood, run and tested on its own.
- Tests that span folders live in `tests/`, grouped by what they check.
- Generated files (`docs/agent-tools.md`, the dashboard-actions workflow) say so at the top and have tests that fail when stale.
