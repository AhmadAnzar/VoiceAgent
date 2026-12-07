# Voice Receptionist

[![CI](https://github.com/AhmadAnzar/VoiceAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/AhmadAnzar/VoiceAgent/actions/workflows/ci.yml)

An AI voice receptionist for small clinics. A patient talks to it in the browser; it books,
reschedules and cancels appointments against real availability, answers questions from the clinic's
own documents, raises an alarm for emergencies, and gives the owner a dashboard and Telegram alerts.

**Status:** working prototype, built over a weekend and still in progress. It runs locally and is not
deployed. All demo data is synthetic. See [Known limits](#known-limits) for what has and has not been
tried on a live call.

## What it does

- **Takes calls in the browser** (WebRTC) with speech in and speech out. On the fastest stack a plain reply
  starts in about 0.9 s and a reply that needs a tool in about 1.8 s ([measurements](#latency)).
- **Books, moves and cancels appointments.** The bot never touches the database. It calls tools, and the
  rules (is the slot free, does the phone number match the booking) are enforced in Postgres.
- **Answers from the clinic's own documents**: PDF upload, or a link-shared Google Doc that is re-indexed when it changes.
- **Handles emergencies deterministically.** A phrase like "chest pain" never reaches the model: the bot
  speaks a fixed "call 112" message and the owner is alerted.
- **Tells the owner what happened**: a dashboard (today, calls, callbacks, unanswered questions, with actions
  to book, cancel, block time and answer questions), Telegram alerts, and a nightly digest.
- **Experimental extras**: Hindi and Kannada switching mid-call, and opt-in Telegram appointment reminders.

### The call page

Patients land on a purpose-built call screen, not a developer tool: one button to start, an orb that shows
whether the assistant is listening, thinking or speaking, live captions, mute and end buttons, and plain
messages when something goes wrong (microphone blocked, daily call limit reached, connection lost). The
emergency number, "this is an AI" and "calls may be recorded" notes are always on screen. It works from a
phone to the narrow panel the website widget opens, in light or dark, and respects reduced-motion settings.

![The call page on a phone, before a call and during one: an orb showing the assistant speaking, live captions, mute and end buttons, and the emergency and AI notices at the bottom](docs/img/call-page.png)

It is static files in [`bot/web/call/`](bot/web/call/) with no build step, no libraries and a strict Content
Security Policy, talking to the bot over WebRTC with the same endpoint Pipecat's own client uses (which stays
available at `/client/` for debugging). Everything a caller says or hears is shown as plain text, never HTML.

## How it works

```mermaid
flowchart LR
    caller([Caller<br/>browser WebRTC]) <--> bot

    subgraph bot[Bot · bot/ · Pipecat]
        direction TB
        stt[Speech to text] --> guard[Emergency guardrail]
        guard --> llm[LLM]
        llm --> tts[Text to speech]
    end

    llm -- MCP over HTTP<br/>bearer key --> n8n
    bot -- call log --> n8n

    subgraph n8n[n8n · n8n/workflows]
        direction TB
        tools[Clinic MCP Tools]
        api[Dashboard API + actions]
        jobs[Doc sync · digest · alerts · reminders]
    end

    n8n <--> db[(Postgres + pgvector<br/>db/migrations)]
    jobs --> tg([Telegram])
    n8n -. embeddings .-> ollama[Ollama]
    dash[Owner dashboard<br/>dashboard/] -- bearer key --> api
```

The bot's tools are a single n8n workflow with an MCP server node. Each tool is a node wired into it, so
adding a skill means adding a node:

![The Clinic MCP Tools workflow in n8n: one MCP server node connected to nine tools, including find_slots, book_appointment, search_clinic_docs and get_reminder_code](docs/img/n8n-clinic-mcp-tools.png)

Design choices worth knowing (each has a short decision record in [`docs/adr/`](docs/adr/)):

- **Tools are n8n workflows exposed over MCP.** Adding a workflow in n8n's editor gives the bot a new skill
  with no bot code change. The bot currently has 9 tools ([reference](docs/agent-tools.md)).
- **Business rules live in Postgres, not the prompt.** A partial unique index makes double-booking
  impossible, however the model behaves (`db/migrations/001_schema.sql`).
- **The emergency guardrail is code that runs before the LLM**, so it cannot be talked out of its script.
- **The caller's identity is a phone number**, and no names or appointment details are shared until one is given.
- **Speech and LLM providers are switchable** (Groq, Sarvam, local Kokoro) because free-tier limits and
  latency differ a lot between them.
- **The dashboard is static ES modules with no build step and a strict Content Security Policy**, and
  caller text is only ever inserted as plain text.

## Quick start

Prerequisites: Docker Desktop, [uv](https://docs.astral.sh/uv/), a Groq API key (plus a Sarvam key if you
want the faster stack).

```bash
# 1. Infrastructure: Postgres+pgvector (host port 5433), n8n (5678), Ollama
cp infra/.env.example infra/.env        # then fill in two random secrets
docker compose -f infra/docker-compose.yml --env-file infra/.env up -d
docker exec infra-ollama-1 ollama pull nomic-embed-text
python db/migrate.py                    # builds the schema; the database starts empty

# 2. Import the workflows and credentials into n8n (see n8n/README.md)

# 3. The bot
cd bot
cp .env.example .env                    # add GROQ_API_KEY, GROQ_MODEL, N8N_MCP_TOKEN, ...
uv sync
uv run bot.py                           # open http://localhost:7860/ (the call page)
```

Load the sample knowledge base:

```bash
curl -X POST http://localhost:5678/webhook/ingest-doc \
  -H "Authorization: Bearer $N8N_MCP_TOKEN" -F "file=@docs/sample/clinic_info.pdf"
```

Before a call, run the preflight. It checks n8n, webhook security, the tools, the database, the embedding
model, the Groq key and quota, and Telegram, tells you what to fix, and never prints a secret:

```bash
python scripts/dev.py preflight
```

`python scripts/dev.py` lists every everyday command (`up`, `migrate`, `bot`, `test`, `check`, `backup`, ...).
`python scripts/dev.py check` runs what CI runs.

## Tests

About 500 automated tests (`python scripts/dev.py check`) run in CI against a real Postgres: database rules (booking, admin actions, input
validation, migrations, retention, reminders), n8n workflow invariants (every workflow is well formed,
authenticated and free of secrets), the OpenAPI spec and tool reference (checked for drift), the emergency
guardrail, call logging, the dashboard and the widget.

| What | Command | Needs |
|---|---|---|
| Everything below except the evals | `python scripts/dev.py test` | Postgres container |
| Database rules, workflows, API spec | `python scripts/dev.py test tests` | Postgres container |
| Guardrail and call-log logic | `python scripts/dev.py test bot` | nothing |
| Dashboard helpers, structure and policy | `python scripts/dev.py test dashboard` | Node 22+ |
| Website widget | `python scripts/dev.py test widget` | Node 22+ |
| Patient call page (message parsing, captions, error texts) | `python scripts/dev.py test call` | Node 22+ |
| Behavioural evals (scripted conversations in text mode) | `cd bot && uv run pipecat eval run evals/receptionist.yaml -v --logs-dir ../logs/evals` | bot running, n8n up, Groq key |

The evals drive the real bot, tools and database; remove their test rows afterwards with
`docker exec -i infra-postgres-1 psql -U clinic -d clinic < bot/evals/cleanup.sql`. There are also headless
**audio** evals (`bot/evals/voice_*.yaml`) where a synthetic caller speaks to the real speech path. One of
them caught a real bug: the model resolved "Monday" to a Sunday, which is why the prompt now carries a calendar.

## Latency

Each call records the time from the caller finishing a sentence to the bot starting to speak and stores p50
and p95 per call; `scripts/latency_report.py logs/bot.log` summarises any bot log. The bot also logs a
per-turn breakdown (endpointing, transcription, LLM, tool, speech synthesis).

Measured with the headless audio evals (`evals/voice_latency.yaml`): a synthetic caller (local Kokoro voice)
speaks to the real bot over the real speech path, on a laptop, in Bengaluru. Samples are small (n shown), so
treat these as indicative, not benchmarks. A human call over a real browser and network will differ.

| Voice stack (LLM) | Plain reply | Tool turn: first audio | Tool turn: real answer |
|---|---|---|---|
| Groq Whisper + Groq Orpheus (gpt-oss-120b) | 1.6 s median, 1.7 s p95 (n=4) | n/a | 2.6 s median, 3.1 s p95 (n=8) |
| Groq Whisper + local Kokoro (gpt-oss-120b) | about 3.1 s (n=3) | n/a | about 3.1 s (n=2) |
| Sarvam streaming STT + TTS (gpt-oss-20b) | 0.9 s median, 1.0 s p95 (n=2); 1.3 s in a third sample | 1.0 s median, 1.1 s p95 (n=4) | 1.8 s median, 1.9 s p95 (n=5) |

What the breakdown showed:
- Speech synthesis was the largest cost with Groq Orpheus (0.7 to 2.5 s per sentence, growing with
  sentence length) because it returns a whole sentence at once. Sarvam streams the audio and starts
  in 0.2 to 0.5 s.
- n8n is not the bottleneck: tool handlers took 0.05 to 0.12 s.
- Each tool turn needs two LLM calls (decide, then answer), 0.3 to 0.5 s each.
- Tool turns start with a short spoken filler line ("One moment."), sent as soon as the tool call
  starts. That brings first audio to about 1 s, but the real answer still follows about 0.8 s later.
  Set `TOOL_FILLER=off` to measure the true answer latency.

Switch stacks in `bot/.env`, or for one run with shell variables (shell variables win over `.env`):
`VOICE_PROVIDER=groq|sarvam`, or per stage `STT_PROVIDER` and `TTS_PROVIDER` (`groq`, `sarvam`; TTS also
`kokoro`), and `GROQ_MODEL`.

## Known limits

- **Not deployed.** It runs on a laptop. The widget and the access code exist for a future public demo, but
  nothing is hosted, and browsers only allow the microphone on https (or localhost).
- **Hindi and Kannada are experimental.** With Sarvam for both speech stages the bot switches language
  mid-call when the caller speaks or asks for it (`set_language` tool, `CALL_LANGUAGE` sets the start,
  `LANGUAGE_SWITCHING=off` disables it). The translated lines and emergency warnings in
  `bot/src/voiceagent/languages.py` were written without a native speaker and have not been tried with a
  live voice call; they need a native speaker's review before real use.
- **Telegram reminders and the dashboard's owner actions** passed API and database tests, but the reminders
  have not been tried with a real phone and the dashboard UI has only been exercised against a mock backend.
- **One clinic only.** Multi-clinic setup, patient verification beyond the phone number, and WhatsApp/SMS are not built.
- Interrupting the bot while a booking call is in flight cancels the call on the bot side even if the
  database write already happened. The prompt tells the model to check `list_my_appointments` before retrying.
- Groq's free tier has hard limits that heavy testing reaches quickly (measured on this account):
  - LLM `gpt-oss-120b` / `gpt-oss-20b`: 8,000 tokens per minute, 1,000 requests per day and
    200,000 tokens per day, per model. One full text eval run costs roughly 60,000 tokens.
    Each bot request carries about 870 tokens of fixed prompt and tool text.
  - Text-to-speech `orpheus-v1-english`: only 100 requests and 3,600 tokens per day, so a handful
    of short calls. Use Sarvam (or a paid Groq key) for demos and the recording.

  When a limit is hit the bot goes quiet or stalls for seconds; the logs show `429` errors.
- **Health data:** this is a demo with synthetic patients. Review the speech and LLM providers' data
  policies and India's DPDP Act before any real use.

## Project structure

```
bot/         the voice bot: src/voiceagent/ (session, providers, tools, guardrails, call log), web/call/ (the patient call page), tests/, evals/
n8n/         workflows/ (importable), generators/ (scripts that write workflows and docs), credentials template
db/          migrations/ (ordered, checksummed), demo/ (optional sample data), migrate.py
dashboard/   static owner page: index.html, css/, js/ modules, tests/
widget/      "Talk to us" button for a clinic website: widget.js, demo.html, tests/
infra/       docker-compose for Postgres, n8n and Ollama
tests/       database, n8n and API tests that read across folders
scripts/     preflight, start_bot, latency_report, backup, telegram_poller, dev.py (task runner)
docs/        architecture, decision records (adr/), API reference (api/), tool reference, runbook
```

More: [architecture](docs/architecture.md) · [decisions](docs/adr/) · [runbook](docs/runbook.md) ·
[agent tools](docs/agent-tools.md) · API reference (`python -m http.server 8081 -d docs/api`, open
http://localhost:8081, or read [`docs/api/openapi.yaml`](docs/api/openapi.yaml)) · [`PLAN.md`](PLAN.md) for the build plan.

## License

[MIT](LICENSE). The sample clinic, doctors and patients are fictional.

## Feature details

<details>
<summary><strong>Starting the bot and where logs go</strong></summary>

```powershell
.\scripts\start_bot.ps1        # runs the bot, shows the log live and saves it to logs/bot.log
```

Everything the bot, the evals and the tests write belongs in `logs/`, which git ignores. Nothing
is written to the project root or to `bot/`. Delete `logs/` any time to reclaim space.

</details>

<details>
<summary><strong>Owner dashboard</strong></summary>

A page for the clinic, in light or dark: six key numbers for the last 7 days, calls per
day (with hover and keyboard tooltips and a table view), how calls ended, today's schedule with an
"up next" marker, the next 7 days, open callback requests, and recent calls whose transcripts open
as a conversation. The owner can also book an appointment for a walk-in, cancel one, block time off
(refused if patients are already booked in it), mark a callback done, and answer a question the
assistant could not (the answer goes into the knowledge base, so it can answer next time).

```bash
python -m http.server 8080 -d dashboard      # then open http://localhost:8080
```

On first load it asks for the API address (`http://localhost:5678/webhook/dashboard-data`) and the
access key (`DASHBOARD_KEY` in `bot/.env`, a separate secret from the bot's key). Both are
kept only in the browser. Open `http://localhost:8080/?demo=1` to see it with built-in sample data
and no backend at all.

The data comes from the n8n "Dashboard API" workflow, which returns one JSON snapshot built by the
tested `dashboard_snapshot()` SQL function. The page is static ES modules with no build step and no
libraries, so it can be hosted anywhere (it must be served over http, not opened from disk); it holds no
data and no secrets, and its Content Security Policy forbids inline code.

Built to fail safely: all patient and caller text is inserted as plain text, never HTML, so a
hostile caller cannot inject anything; each card renders independently, so one malformed record
cannot blank the page; and it shows clear states for a wrong key, an unreachable server and a
slow one. `db/demo/demo_data.sql` loads clearly fake rows into the database if you need them for a
screenshot (`db/demo/demo_data_remove.sql` removes them); keep them out when measuring real calls.

</details>

<details>
<summary><strong>Patient reminders on Telegram</strong></summary>

After a booking the bot offers Telegram reminders. If the caller says yes it reads out a 6 digit code
(valid 30 minutes) and tells them to send it to the clinic's Telegram bot; being on the call proves the
number is theirs. They then get a reminder in the 24 hours before each appointment, and can reply
`CANCEL` to cancel the next one or `STOP` to stop. The rules live in `db/migrations/012_reminders.sql`; the
**Patient Reminders** workflow sends the messages, hourly.

Telegram can only push messages to a public address, which a laptop does not have, so run the poller
alongside the bot to carry patients' messages to n8n:

```bash
cd bot && uv run python ../scripts/telegram_poller.py
```

It uses the same Telegram bot as the owner alerts; the owner's own chat is never answered as a patient.
Wrong codes lock a chat out for ten minutes. Not yet tried with a real phone.

</details>

<details>
<summary><strong>Making the bot reachable from outside (access code and call cap)</strong></summary>

Locally the bot needs no protection and is never affected by it. If it is ever put behind a tunnel or
proxy, set `ACCESS_CODE` (8+ characters) in `bot/.env`. Visitors then need the link
`https://your-host/enter?code=YOUR_CODE` once, which gives their browser a cookie (a keyed hash, never
the code); everyone else gets a "private" page. `DAILY_CALL_CAP` (default 50) limits new calls per India-time
day for those visitors, and survives restarts. A tunnel connects from the same machine, so the gate
recognises tunnelled traffic by its proxy headers rather than its address. Twenty wrong codes in ten minutes
pause code entry. This keeps casual strangers from spending your credits; it is not strong security (anyone
with the link and code is in), and the cookie is only sent to the bot's own site, so a website that embeds the
widget must share its registrable domain (for example `www.x.me` and `voice.x.me`).

</details>

<details>
<summary><strong>Website widget</strong></summary>

`widget/widget.js` adds a "Talk to us" button to any web page and opens the bot in a panel on that
page. Add one line to the site, pointing at wherever the bot runs:

```html
<script src="https://your-host/widget.js" data-bot-url="https://your-bot-host" defer></script>
```

Try it locally: start the bot, run `python -m http.server 8082 -d widget` and open
http://localhost:8082/demo.html. Limits to know about: browsers only allow the microphone on https
(or localhost), so a real site needs the bot behind https, which is not set up here. The panel shows the
bot's patient [call page](#the-call-page), which is built to fit it. The widget holds no keys or data.

</details>

<details>
<summary><strong>Querying latency from the call log</strong></summary>

```sql
SELECT count(*) AS calls,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms_p50) AS median_p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms_p95) AS p95_ms
FROM calls WHERE latency_ms_p50 IS NOT NULL;
```

</details>
