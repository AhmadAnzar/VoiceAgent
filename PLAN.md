# Voice Receptionist: Weekend Build Plan (revised)

Goal: a demoable AI voice receptionist for one clinic. A browser voice call books appointments and answers questions from an uploaded PDF. Every tool is an n8n workflow exposed over MCP, so adding a workflow gives the bot a new skill.

## Decisions (confirmed)

| Area | Decision |
|---|---|
| Hosting | Everything local (Docker + `uv`), exposed through a Cloudflare/ngrok tunnel. No Azure this weekend. |
| Transport | Pipecat SmallWebRTC (the quickstart default). The tunnel handles remote access. |
| Languages | English only. Hindi/Kannada are a stretch goal. |
| UI | No custom dashboard. Use the database table view, Telegram alerts and the n8n editor. |
| Data | Postgres + pgvector (local Docker for now; Neon later is only a connection string), 768-dim embeddings from local Ollama `nomic-embed-text`. |
| Tenancy | Single hardcoded clinic. Keep a `clinic_id` column so multi-tenant is possible later. |
| Voice stack | Dev: Groq Whisper (STT), Groq LLM, Groq Orpheus (TTS), English only. Demo/Indic: Sarvam STT+TTS. Switch with `VOICE_PROVIDER=groq|sarvam` in `bot/.env`. |
| Tools | n8n MCP Server Trigger, called from Pipecat's `MCPClient` |
| Knowledge base | PDF upload webhook, plus link-shared Google Docs polled every 15 min (no OAuth). |

## Status (as built)

Built and tested without a live voice call:
- Voice bot on Groq (Whisper, LLM, Orpheus) with a Sarvam switch; emergency guardrail before the LLM.
- Six MCP tools in n8n (find slots, book, list, cancel, callback, docs search); booking rules and the double-booking guarantee live in Postgres.
- Knowledge base from PDF upload and from link-shared Google Docs (re-indexed only when changed).
- Post-call log with a Groq summary, outcome and voice-to-voice latency percentiles.
- Telegram alerts for bookings, cancellations, callbacks and emergency calls (database triggers).
- Tests: SQL logic, guardrail, call log, 10 text-mode conversation evals and audio-mode evals; CI on GitHub Actions.

Not done: a real browser voice call by a human, the Loom and n8n screenshot, dashboard, Hindi/Kannada,
deployment, multi-clinic. See README "Known limits".

## Scope

**In (weekend):**
- Live voice call in the browser with barge-in.
- `find_slots`, `book_appointment`, `cancel_appointment` (reschedule = cancel + book).
- `search_clinic_docs`, answering from an uploaded PDF and saying "I'm not sure" when the answer isn't there.
- `request_callback`.
- Deterministic emergency guardrail.
- Telegram alerts to the clinic for bookings, cancellations, callbacks and emergencies.
- Call log with per-call latency.
- Ten or so eval scenarios.
- README, latency numbers and a Loom.

**Cut for now:**
- Dashboard, Google login and multi-tenant onboarding.
- Hindi/Kannada.
- Patient Telegram reminders.
- Returning-patient lookup.
- Nightly digest and FAQ suggestions.
- Drive folder watching with OAuth (link-shared Google Docs polling is built instead).
- Azure deployment.
- Phone line.

**Stretch (only if ahead of schedule):** Hindi, then a nightly digest workflow, then a one-page read-only appointments view.

## Architecture

```
Browser (SmallWebRTC)
  -> Pipecat bot (Sarvam STT -> Groq LLM -> Sarvam TTS)
       |- Emergency keyword processor (before the LLM)
       `- MCPClient --HTTP + bearer token--> n8n MCP Server Trigger
                                             |- find_slots
                                             |- book_appointment
                                             |- cancel_appointment
                                             |- search_clinic_docs
                                             `- request_callback
                                                  -> Neon (Postgres + pgvector), Telegram
Background n8n workflows: doc ingestion (webhook), post-call log write
```

Rules:
- The LLM never touches the database directly.
- Every tool validates its input.
- `clinic_id` is a constant inside the workflows, never an LLM argument. This avoids cross-tenant leakage once there is more than one clinic.

## Data model (trimmed)

- `clinics`: one row (name, greeting, telegram_chat_id).
- `doctors`: id, name, specialty, slot_minutes.
- `schedules`: doctor_id, weekday, start_time, end_time.
- `appointments`: id, doctor_id, patient_name, phone, starts_at, status (booked/cancelled), source. **Unique constraint on `(doctor_id, starts_at)`** where status is booked, so double-booking is impossible.
- `documents`: id, filename, indexed_at.
- `doc_chunks`: id, document_id, content, embedding `vector(768)` with an HNSW index. Dimension depends on the embeddings provider (TBD: Groq has no embeddings API) so the index works.
- `calls`: id, started_at, duration_s, outcome, summary, transcript, latency_ms_p50, latency_ms_p95.
- `callbacks`: id, call_id, reason, status.

`find_slots` is computed in SQL (`generate_series` over `schedules`, minus booked appointments), so no `slots` table is needed. `book_appointment` takes `(doctor_id, starts_at)` and relies on the unique constraint for atomicity.

## Timeline

Do not start a block until the previous gate passes. Each gate must be something you can demo.

### Friday night (1-2h): de-risk
- Scaffolded in `bot/` with `pipecat init` (since reorganised into the `voiceagent` package) (SmallWebRTC, Sarvam STT, Groq LLM, Sarvam TTS). Feed your coding agent `https://docs.pipecat.ai/llms.txt`.
- Check that Sarvam credits work (docs say 100, pricing page says 1,000) and that Groq free-tier rate limits and the chosen model are enough.
- Start n8n with Docker and open the tunnel.
- **Gate:** you can talk to the bot in the browser, and it replies in English with interruption working.

### Saturday morning: tools over MCP
- Create the Neon DB and tables. Seed one clinic, two doctors and their schedules.
- Build an n8n MCP Server Trigger workflow with `find_slots` and `book_appointment`. Protect the endpoint with a bearer token.
- Connect Pipecat's `MCPClient` and register the tools with Groq.
- Add a filler line ("one sec, checking slots") before tool calls.
- **Gate:** say "book me with Dr X tomorrow afternoon" and see the row in Neon, with the double-booking attempt rejected.

### Saturday afternoon: cancel, callback, Telegram
- Add `cancel_appointment` and `request_callback`.
- Send a Telegram message to the clinic on every booking and callback.
- Add a short consent line to the greeting.
- **Gate:** a full book/cancel call works end to end, and Telegram alerts arrive.

### Saturday evening: docs brain
- n8n ingestion workflow: file upload webhook, split, embeddings (provider TBD), PGVector store.
- `search_clinic_docs` as an MCP tool. Prompt rule: answer only from results, otherwise say you're not sure and offer a callback.
- Upload one realistic clinic PDF (hours, fees, procedures).
- **Gate:** "do you do root canals and how much?" is answered correctly from the PDF, and an out-of-document question gets "not sure", not a guess.

### Sunday morning: safety and measurement
- Emergency guardrail as a Pipecat processor before the LLM (keywords like chest pain, bleeding, can't breathe). It speaks "call 112 or go to the nearest ER", flags the call and sends a Telegram alert. The bot never gives medical advice.
- Latency: log per-stage timings and write p50/p95 into `calls` through a post-call n8n workflow, along with the summary and outcome.
- **Gate:** the emergency phrase always triggers the guardrail, and the `calls` table has real latency numbers.

### Sunday afternoon: evals and pitch kit
- 10-12 scripted scenarios: book, cancel, fully booked day, interrupt mid-sentence, emergency phrase, out-of-docs question, angry caller, wrong number, ambiguous time.
- Check each against the database state and tool calls. Run on demand, not on every PR (free-tier limits).
- pytest for the slot SQL (double-booking, timezone edges, Asia/Kolkata).
- README with the architecture diagram, p50/p95 latency and the pass rate.
- Record a 3-minute Loom (book, interrupt, PDF question, then the Neon row and Telegram message), plus a screenshot of the n8n workflows.
- **Gate:** a stranger can follow the README and the Loom shows the whole flow.

## Risks to check early

1. **Kannada/Hindi:** verify Sarvam auto-detection only after the English loop is solid.
2. **Latency:** realistic target is p50 about 1.5s on plain turns and 2-3s on tool turns. Publish measured numbers, not the 1s aspiration.
3. **Groq rate limits:** keep the system prompt short and avoid running evals in a loop.
4. **Free-tier data use:** check Groq's and Sarvam's data policies before any real patient data. Use synthetic patients only until then.
5. **Tunnel stability:** have the tunnel running before you record the Loom.
6. **n8n workflows:** export them as JSON into `n8n/` in the repo as you build, so a wiped Docker volume doesn't lose them.

## After the weekend (not part of this plan)

Hindi/Kannada, a Next.js dashboard, multi-tenant clinic setup with Google login, patient verification before sharing appointments, WhatsApp/SMS channel research, and deployment (a UDP-capable host or Daily transport).
