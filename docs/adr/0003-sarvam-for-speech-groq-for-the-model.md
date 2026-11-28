# 3. Sarvam for speech, Groq for the language model

Status: accepted, revisit when free quotas run out

## Context
The product is judged on how fast a call feels, for Indian callers. Free tiers matter for a weekend build.

## Decision
- Speech to text and text to speech: **Sarvam** (streaming, strong on Indian accents and languages).
- Language model: **Groq** (`gpt-oss-20b` by default, `gpt-oss-120b` selectable).
- Each stage is chosen by an environment variable (`STT_PROVIDER`, `TTS_PROVIDER`, `VOICE_PROVIDER`), so a stage can be swapped without code changes.

## Consequences
- Measured on a synthetic caller: about 0.9 s to the first audio on plain replies and about 1.8 s
  for a real tool answer. A Groq-only stack measured 1.6 s and 2.6 s; local Kokoro speech about 3.1 s.
- Both are free-tier limited (Sarvam credits; Groq tokens and requests per day, Orpheus speech only
  100 requests a day). Fine for demos, not for a real clinic. The limits are in the README.
- Two vendors means two keys and two failure modes. The bot speaks one apology and logs either way.

## Alternatives rejected
All-Groq (slower, and its speech quota is tiny). Local Kokoro (no quota, but too slow for conversation).
