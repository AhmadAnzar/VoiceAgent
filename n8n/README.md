# n8n workflows

Exported as JSON so they are versioned with the code. The compose file mounts this folder at
`/workflows` inside the n8n container.

| File | Workflow | Trigger |
|---|---|---|
| `clinic_tools.json` | Clinic MCP Tools: the bot's tools | MCP Server Trigger, bearer auth |
| `doc_ingestion.json` | Clinic Docs Ingestion: PDF to pgvector | `POST /webhook/ingest-doc` |
| `post_call_log.json` | Post-call Log: summary + `calls` row | `POST /webhook/call-log` |

## First-time import

1. Copy `credentials.example.json` somewhere outside the repo, fill in the real values and keep
   the ids unchanged (the workflows reference them by id). Never commit the filled-in file.
2. Import and publish (Git Bash users: prefix with `MSYS_NO_PATHCONV=1`):

```bash
docker cp creds.json infra-n8n-1:/tmp/creds.json
docker exec infra-n8n-1 n8n import:credentials --input=/tmp/creds.json
for w in clinic_tools doc_ingestion post_call_log; do
  docker exec infra-n8n-1 n8n import:workflow --input=/workflows/$w.json
done
for id in clinic-mcp-tools clinic-doc-ingestion clinic-call-log; do
  docker exec infra-n8n-1 n8n publish:workflow --id=$id
done
docker restart infra-n8n-1
```

The MCP endpoint is `http://localhost:5678/mcp/clinic-tools`. After a restart, give n8n about
20 seconds to register the webhooks before sending requests.

## Changing a workflow

Edit it in the n8n editor (http://localhost:5678), then export it back over the JSON file so the
repo stays the source of truth.
