# 2. Business rules live in Postgres, not in the prompt or the workflows

Status: accepted

## Context
Two callers can ask for the same slot at once; a model can misread a phone number; an owner can
block time that already has patients in it. Rules written in a prompt or spread over workflow
nodes are easy to bypass and hard to test.

## Decision
Rules are SQL functions and constraints: `find_slots`, `book_appointment`, `cancel_appointment`,
`reschedule_appointment`, `block_time`, plus a unique index against double-booking and `CHECK`
constraints on every table. Workflows call one function each and add no logic of their own. The
dashboard actions go through `admin_api()`, which parses its input strictly and returns
`{ok, data | error}` so the exact message survives n8n.

## Consequences
- The rules are tested against a real database, each test rolled back (`tests/db/`).
- Any new front end (a website widget, a patient app) inherits the same rules for free.
- Changing a rule is a migration, applied in order and recorded with a checksum.
- SQL is a less familiar place to put logic for some contributors. The trade is worth it for correctness.

## Alternatives rejected
Logic in the prompt (unreliable), or in n8n Code nodes (untestable, duplicated between tools and dashboard).
