# 8. Personal data is deleted or anonymised on a schedule

Status: accepted. The periods are proposals for the clinic owner to decide, not legal advice.

## Context
Call transcripts and summaries contain what patients said, and appointments carry names and phone
numbers. Keeping all of it forever is a liability and a privacy risk, and nothing in the product needs it after a while.

## Decision
`purge_old_data()` (migration 014) runs weekly from the **Data Retention** workflow:
- Calls (transcript and summary): deleted after 90 days.
- Done callbacks: deleted after 90 days. Open callbacks are never deleted.
- Appointments: name and phone replaced by "(removed)" and 0000000000 after 365 days. The row stays, so statistics still add up.
- Telegram links that were stopped (30 days) or never completed (7 days), and failed code attempts (1 day): deleted.
- The audit log holds ids only, so it is kept.
Periods under one day are refused so a mistake cannot wipe everything.

## Consequences
- The dashboard's call history covers 90 days at most.
- A clinic with legal retention duties for medical records (these vary and need advice) should change the numbers or
  export before deleting; the database dump in the runbook is the way to keep a copy.
- Backups made before a purge still contain the old data, so old backups are pruned too (see `scripts/backup.py`).
