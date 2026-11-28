# 5. Clinic documents sync from public-link Google Docs, with no OAuth

Status: accepted

## Context
Owners keep opening hours, fees and policies in Google Docs and want edits to reach the bot.
Google OAuth needs a verified app, consent screens and token storage: too much for the first version.

## Decision
The owner shares a Doc as "anyone with the link can view". A workflow fetches its plain-text
export every 15 minutes, re-indexes only documents whose content changed, and replaces their old
chunks. Sources are rows in `doc_sources`, restricted by a `CHECK` to `http(s)` URLs.

## Consequences
- Setup is one pasted link. No Google credentials are stored.
- A public-link document can be read by anyone with the link, so owners must not put private data
  in it. PDFs can be uploaded instead (`POST /ingest-doc`).
- Private Docs are not supported. Moving to OAuth later changes only the fetch step.
