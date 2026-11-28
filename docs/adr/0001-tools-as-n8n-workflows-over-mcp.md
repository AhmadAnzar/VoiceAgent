# 1. The bot's tools are n8n workflows served over MCP

Status: accepted

## Context
The bot needs actions (find slots, book, cancel, search documents). They could be Python functions
inside the bot, or live outside it.

## Decision
Each action is a node in an n8n workflow exposed by n8n's MCP Server Trigger. The bot connects with
an MCP client and receives the tool list at startup.

## Consequences
- A clinic's logic can be changed without redeploying or restarting the bot (a new tool appears on the next call).
- The owner's other automations (Telegram alerts, document sync, nightly digest) live in the same
  place, which suits a no-code buyer.
- A tool call adds about a second to a reply (measured: 0.9 s for a plain reply, 1.8 s with a real tool answer). The bot masks this with a spoken filler.
- Tool schemas come from `$fromAI(...)` expressions, so [agent-tools.md](../agent-tools.md) is generated from the workflow file.
- n8n must be reachable at call time. If it is not, the bot starts without tools and logs it.

## Alternatives rejected
Python tools in the bot: faster, but every change needs a deploy and the owner cannot see or edit them.
