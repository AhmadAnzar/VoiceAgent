# n8n workflows

Exported as JSON so they are versioned with the code. The compose file mounts this folder at
`/workflows` inside the n8n container.

| File | Workflow | Trigger |
|---|---|---|
| `clinic_tools.json` | Clinic MCP Tools: the bot's tools | MCP Server Trigger, bearer auth |
| `doc_ingestion.json` | Clinic Docs Ingestion: PDF to pgvector | `POST /webhook/ingest-doc` |
| `post_call_log.json` | Post-call Log: summary + `calls` row | `POST /webhook/call-log` |
| `clinic_alerts.json` | Clinic Alerts: Telegram messages for bookings, cancellations, callbacks, emergencies | Postgres `LISTEN clinic_events` |
| `dashboard_api.json` | Dashboard API: key-protected JSON snapshot for the owner dashboard | `GET /webhook/dashboard-data` |
| `nightly_digest.json` | Nightly Digest: daily summary to the owner on Telegram | 9 PM India time, or `POST /webhook/send-digest` |
| `docs_sync.json` | Google Docs Sync: keeps the knowledge base up to date | every 15 min, or `POST /webhook/sync-docs` |

## First-time import

1. Copy `credentials.example.json` somewhere outside the repo, fill in the real values and keep
   the ids unchanged (the workflows reference them by id). Never commit the filled-in file.
2. Import and publish (Git Bash users: prefix with `MSYS_NO_PATHCONV=1`):

```bash
docker cp creds.json infra-n8n-1:/tmp/creds.json
docker exec infra-n8n-1 n8n import:credentials --input=/tmp/creds.json
for w in clinic_tools doc_ingestion post_call_log clinic_alerts docs_sync dashboard_api nightly_digest; do
  docker exec infra-n8n-1 n8n import:workflow --input=/workflows/$w.json
done
for id in clinic-mcp-tools clinic-doc-ingestion clinic-call-log clinic-alerts clinic-docs-sync clinic-dashboard-api clinic-nightly-digest; do
  docker exec infra-n8n-1 n8n publish:workflow --id=$id
done
docker restart infra-n8n-1
```

The MCP endpoint is `http://localhost:5678/mcp/clinic-tools`. After a restart, give n8n about
20 seconds to register the webhooks before sending requests.

## Telegram alerts

Create a bot with @BotFather, message it once, then store the chat id on the clinic row
(`UPDATE clinics SET telegram_chat_id = '<id>' WHERE id = 1;`) and add a `telegramApi` credential
with id `telegram-bot`. Database triggers (`db/migrations/003_notifications.sql`) do the rest.

## Syncing Google Docs

Share each doc as "Anyone with the link can view", then register it:

```sql
SELECT add_google_doc('https://docs.google.com/document/d/<id>/edit', 'Fees and hours');
```

The workflow polls every 15 minutes and re-indexes a doc only when its text changed. To sync
immediately: `curl -X POST http://localhost:5678/webhook/sync-docs -H "Authorization: Bearer $N8N_MCP_TOKEN"`.

## Changing a workflow

Edit it in the n8n editor (http://localhost:5678), then export it back over the JSON file so the
repo stays the source of truth.
