# Runbook

Day-to-day operation. For how the pieces fit together see [architecture.md](architecture.md); for
first-time setup see the [README](../README.md) and [n8n/README.md](../n8n/README.md).

## Start everything

```bash
docker compose -f infra/docker-compose.yml --env-file infra/.env up -d     # Postgres, n8n, Ollama
python db/migrate.py                                                       # apply any new migrations
cd bot && uv run python ../scripts/preflight.py                            # checks every link; wait for READY
.\scripts\start_bot.ps1                                                    # the bot, logs to logs/bot.log
python -m http.server 8080 -d dashboard                                    # the dashboard
cd bot && uv run python ../scripts/telegram_poller.py                         # only if patient reminders are used
```

| What | Address |
|---|---|
| Talk to the bot (patient call page) | http://localhost:7860/ (opens `/call/`) |
| Pipecat's developer client, for debugging | http://localhost:7860/client/ |
| n8n | http://localhost:5678 |
| Dashboard | http://localhost:8080 (connect with the dashboard key) |
| Dashboard with sample data | http://localhost:8080/?demo=1 |
| API reference | `python -m http.server 8081 -d docs/api`, then http://localhost:8081 |
| Postgres | `127.0.0.1:5433` (not 5432; use the IP, because on Windows `localhost` tries IPv6 first and stalls) |

Everything listens on localhost only. Logs go to `logs/`, never the project root.

## Check health

`scripts/preflight.py` is the first thing to run when something feels wrong. It checks, in order: n8n,
the webhooks reject a missing key, the dashboard API, the MCP tools (and that the expected ones exist),
Ollama, the Groq key, Telegram, and the bot. It prints one line per check and ends with READY or the
list of what failed.

## When something breaks

| Symptom | Likely cause | What to do |
|---|---|---|
| Bot greets but never books | Tools failed to load (see `logs/bot.log`: "continuing without them") | Is n8n up and the **Clinic MCP Tools** workflow published? Does `N8N_MCP_TOKEN` match the `mcp-bearer` credential? Restart the bot after fixing. |
| `429` or "rate limit" in the bot log | A Groq daily limit is used up (LLM tokens, or Orpheus speech: 100 requests a day) | Use `GROQ_MODEL=openai/gpt-oss-20b`, or switch speech to Sarvam (`STT_PROVIDER=sarvam TTS_PROVIDER=sarvam`). Limits reset daily. |
| Silence for several seconds | Local Kokoro speech is slow, or a tool is slow | Use Sarvam for speech. Check `scripts/latency_report.py`. |
| Dashboard shows "Key rejected" | Wrong dashboard key (it is not the bot key) | Settings (the sliders icon) and enter the key from your clinic setup. |
| Dashboard says it cannot reach the server | n8n is down, wrong address, or the workflow is not published | Open the address from Settings in a browser tab. `403` means up but wrong key; no response means down. |
| An action says "invalid_request" | A field is missing or malformed | The message names the field. Times need an offset, for example `2026-12-01T10:00:00+05:30`. |
| An action says "conflicts" | Blocking time that has booked patients | Cancel or move those bookings first, then block. |
| No Telegram alerts | The bot token or chat id is wrong, or the Telegram credential is missing in n8n | Run preflight; send a test with `POST /webhook/send-digest` and the bot key. |
| New documents are not answered about | Not indexed yet | `POST /webhook/sync-docs` (Google Docs) or `/webhook/ingest-doc` (PDF), then ask again. Check the document is shared as "anyone with the link can view". |
| Patients' Telegram replies (code, CANCEL, STOP) get no answer | The poller is not running, or the **Patient Reminders** workflow is not published | Start `scripts/telegram_poller.py`; it prints each failure without the token. Reminders themselves go out hourly from n8n and do not need the poller. |
| A workflow change in the repo is not live | n8n keeps the version you imported | Re-import and publish it, then restart n8n (see n8n/README.md). |

## Routine tasks

**Change a workflow.** Edit it in n8n or edit the JSON in `n8n/workflows/`, export it back to the repo,
run `pytest tests` and commit. Never put a key into the JSON; tests check for that. The dashboard
actions workflow is generated: edit `n8n/generators/dashboard_actions.py` instead.

**Change a rule or the schema.** Add a new numbered file in `db/migrations/` (never edit an applied
one: the runner refuses). Use a repeatable `R__` file for views and functions that are replaced as a whole.

**Add a tool for the bot.** Add a node to the **Clinic MCP Tools** workflow with a clear description
and `$fromAI` parameters, then run `python n8n/generators/tools_reference.py` so the reference stays current.

**Rotate a key.** Bot key: change `N8N_MCP_TOKEN` in `bot/.env` and, in n8n, the same value in both the `mcp-bearer` and `ingest-header` credentials; restart the bot.
Dashboard key: change the `dashboard-header` credential in n8n, then enter the new key in the dashboard's Settings.
Groq, Sarvam and Telegram keys: update `bot/.env` or the n8n credential and restart.

**Back up.** The data is one Postgres database:

```bash
python scripts/dev.py backup --verify     # dumps to logs/backups, keeps the newest 7, proves the dump restores
```

`--verify` restores the new dump into a scratch database, compares every table with the live one and drops
the scratch database again. Dumps hold patient data: keep them private. Restore into an empty database
with `psql`, then run `python db/migrate.py --status` to confirm it matches. Back up the n8n volume too if you
rely on credentials stored in n8n. Nothing runs this automatically yet: schedule `dev.py backup` with Windows
Task Scheduler (or cron) if you want it daily.

**Data retention.** The weekly **Data Retention** workflow runs `purge_old_data()`: call transcripts and done
callbacks are deleted after 90 days, appointment names and phone numbers are anonymised after a year, stale
Telegram links are removed ([decision record](adr/0008-data-retention.md)). To change the periods, call it
with other numbers or edit the query in the workflow. Old backups still contain old data, so prune them.

**Remove the sample data.** `db/demo/demo_data_remove.sql` deletes only what `demo_data.sql` created.

## Before a demo

1. `preflight.py` ends with READY.
2. Say one sentence to the bot and confirm it answers within about a second.
3. Book a test appointment, then cancel it from the dashboard.
4. Check the Telegram alert arrived.
5. Confirm today's Groq and Sarvam limits are not nearly used up (README, "Known limits").
