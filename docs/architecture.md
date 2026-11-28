# Architecture

A voice receptionist for small clinics. A caller talks to a bot; the bot can look up answers,
check and book appointments, and raise an alarm for emergencies. The clinic owner sees everything
on a dashboard and gets Telegram alerts.

## The parts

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
        jobs[Doc sync · digest · alerts]
    end

    n8n <--> db[(Postgres + pgvector<br/>db/migrations)]
    jobs --> tg([Telegram])
    n8n -. embeddings .-> ollama[Ollama]
    dash[Owner dashboard<br/>dashboard/] -- bearer key --> api
```

| Part | Where | Job |
|---|---|---|
| Bot | `bot/src/voiceagent/` | The live call: speech in, speech out, tool calls, emergency guardrail, call log |
| Tools and jobs | `n8n/workflows/` | Everything the bot can *do*, as MCP tools, plus the dashboard API and background jobs |
| Database | `db/migrations/` | The data **and the rules**: slot search, booking, cancelling, who may do what |
| Dashboard | `dashboard/` | Static page for the owner: today, calls, callbacks, unanswered questions, actions |
| Alerts | `n8n/workflows/clinic_alerts.json` | Database triggers publish events; n8n turns them into Telegram messages |

## What happens during a call

1. The browser connects to the bot over WebRTC. The bot greets the caller.
2. Speech is transcribed. Before the text reaches the model, an **emergency guardrail** matches
   it against known phrases (English, Hindi, Kannada). On a match the bot tells the caller to call
   112 itself, in a fixed script, and raises a Telegram alert. The model is not involved.
3. The model answers or calls a tool. While a tool runs, the bot says a short filler so the line
   is not silent. Tools are listed in [agent-tools.md](agent-tools.md).
4. A tool call is an MCP request to n8n, which runs one SQL function. The function decides
   whether the action is allowed (slot free? phone matches the booking?) and the model reads the
   result aloud.
5. When the call ends, the bot posts the transcript and timings to n8n, which summarizes and stores
   them. The dashboard shows the call a few seconds later.

## Where each rule lives

The model is persuasive but not trustworthy with rules, so the important ones are not in the prompt:

| Rule | Enforced by |
|---|---|
| A slot cannot be booked twice | A unique index on `(doctor_id, starts_at)` for booked rows |
| Only free, in-hours, unblocked times are offered | `find_slots()` in SQL |
| A booking can be cancelled only with its phone number | `cancel_appointment()` |
| Rescheduling never leaves two bookings or none | `reschedule_appointment()`, one transaction |
| Blocking time off must not strand booked patients | `block_time()` refuses on conflict |
| Inputs are well formed | `api_int`, `api_date`, `api_timestamptz`, `CHECK` constraints |
| Every owner action is recorded | `admin_actions` audit log |
| Emergencies are never left to the model | `guardrails.py`, before the LLM |

## Security model

- Two bearer keys: the **bot key** (bot and operators) and the **dashboard key** (owner). Every
  webhook rejects a missing or wrong key with 403. The keys live in `.env` files and n8n credentials, never in git.
- The dashboard renders all server text with `textContent`, never `innerHTML`, and ships a strict
  Content Security Policy (no inline script or style). A test fails if either is broken.
- Phone numbers are masked in logged unanswered questions. The prompt asks callers only for a name and a
  10 digit mobile number.
- The services in `infra/` publish their ports on localhost only.

## Failure behaviour

| What fails | What the caller experiences |
|---|---|
| The tools cannot be loaded within 10 s at startup | The call still starts, but the bot has no tools: it can talk, not book. The error is logged |
| The model or speech service fails mid-call | The bot says one fixed apology (try again, or call the clinic directly), at most once every 20 s |
| The speech service errors | The apology is skipped if speech itself is what is failing |
| The dashboard cannot reach the API | A banner explains whether it is the key, the network or the server; each card fails alone |
| The call log cannot be sent | The call itself is unaffected; the error is logged |

## Testing

| Layer | Tests | How |
|---|---|---|
| Bot logic | `bot/tests/` | pytest: guardrail phrases, call-log parsing, config, wiring |
| Database rules | `tests/db/` | pytest against a real Postgres, each test rolled back |
| Workflows and API | `tests/n8n/`, `tests/api/` | Workflow invariants, spec and tool-reference drift |
| Dashboard | `dashboard/tests/` | `node --test`: pure helpers, structure and policy guards |
| Whole conversation | `bot/evals/` | Scripted callers against the real tools |

CI runs all of it on every push, including applying the migrations twice to prove they are repeatable.

## Decisions

The reasoning behind the larger choices is in [`docs/adr/`](adr/). Day-to-day operation is in the
[runbook](runbook.md).
