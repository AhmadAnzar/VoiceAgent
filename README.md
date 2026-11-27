# Voice Receptionist

An AI voice receptionist for small clinics. A patient talks to it in the browser; it books,
checks and cancels appointments against real availability, and answers questions from the
clinic's own documents. Every tool the bot can use is an **n8n workflow exposed over MCP**, so
adding a workflow in n8n's editor gives the bot a new skill with no bot code change.

All demo data is synthetic. English only for now.

## Architecture

```
Browser (WebRTC)
   |
Pipecat bot (bot/server)
   |  speech-to-text -> emergency guardrail -> LLM (Groq) -> text-to-speech
   |
   +-- MCP over HTTP (bearer token) --> n8n "Clinic MCP Tools"
   |                                      find_slots, book_appointment,
   |                                      list_my_appointments, cancel_appointment,
   |                                      request_callback, search_clinic_docs
   |                                          |
   |                                          +--> Postgres + pgvector
   |                                          +--> Ollama (nomic-embed-text, local)
   |
   +-- call log (HTTP) --> n8n "Post-call Log" --> Groq summary --> Postgres `calls`

PDF upload --> n8n "Clinic Docs Ingestion" --> split -> embed -> pgvector
Google Docs (link-shared) --> n8n "Google Docs Sync" (every 15 min, only if changed) --> same index
DB triggers --> n8n "Clinic Alerts" --> Telegram (bookings, cancellations, callbacks, emergencies)
```

- The LLM never touches the database. It can only call the n8n tools, and the booking rules live
  in Postgres functions (`db/001_schema.sql`), including a partial unique index that makes
  double-booking impossible.
- The emergency guardrail is deterministic code that runs before the LLM. On phrases like
  "chest pain" it speaks a fixed "call 112" message and the model never answers the turn.
- Speech providers are switchable: `VOICE_PROVIDER=groq` (Whisper + Orpheus, free) or
  `sarvam` (Saaras + Bulbul, for Indian languages later).

## Run it

Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), and API keys for Groq (and
Sarvam if you use it).

```bash
# 1. Infrastructure: Postgres+pgvector (host port 5433), n8n (5678), Ollama
cp infra/.env.example infra/.env        # then fill in two random secrets
docker compose -f infra/docker-compose.yml --env-file infra/.env up -d
docker exec infra-ollama-1 ollama pull nomic-embed-text

# 2. Import the workflows and credentials into n8n (see n8n/README.md)

# 3. The bot
cd bot/server
cp .env.example .env                    # add GROQ_API_KEY, GROQ_MODEL, N8N_MCP_TOKEN, ...
uv sync
uv run bot.py                           # open http://localhost:7860/client/
```

Load the sample knowledge base with:

```bash
curl -X POST http://localhost:5678/webhook/ingest-doc \
  -H "Authorization: Bearer $N8N_MCP_TOKEN" -F "file=@docs/sample/clinic_info.pdf"
```

## Tests

| What | Command | Needs |
|---|---|---|
| Booking SQL (slots, double-booking, cancel rules) | `uv run --with pytest --with "psycopg[binary]" pytest tests` | Postgres container |
| Guardrail and call-log logic | same command | nothing |
| Behavioural evals (scripted conversations in text mode) | `cd bot/server && uv run pipecat eval run evals/receptionist.yaml -v` | bot running, n8n up, Groq key |

The evals drive the real bot, tools and database. Remove test rows afterwards with
`docker exec -i infra-postgres-1 psql -U clinic -d clinic < bot/server/evals/cleanup.sql`.

## Latency

Each call records the time from the caller finishing a sentence to the bot starting to speak
(`UserBotLatencyObserver`), and stores p50 and p95 per call:

```sql
SELECT count(*) AS calls,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms_p50) AS median_p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms_p95) AS p95_ms
FROM calls WHERE latency_ms_p50 IS NOT NULL;
```

Measured numbers will be added here once there are real calls to measure.

## Known limits

- Interrupting the bot while a booking call is in flight cancels the call on the bot side even if
  the database write already happened. The prompt tells the model to check
  `list_my_appointments` before retrying.
- Groq's free tier allows 8,000 tokens per minute per model. Each bot request carries about 870
  tokens of fixed prompt and tool text, so rapid back-to-back requests (evals, or a tool turn
  followed by a fast reply) can be held for up to ~10 seconds. A paid Groq key removes the limit.
- The owner dashboard, Hindi/Kannada and multi-clinic tenancy are not built yet.
- Health data: this is a demo with synthetic patients. Review the speech and LLM providers' data
  policies and India's DPDP Act before any real use.

See `PLAN.md` for the build plan.
