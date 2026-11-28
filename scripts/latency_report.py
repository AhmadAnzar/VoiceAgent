"""Summarise voice-to-voice latency from a bot log.

The bot logs "Voice-to-voice latency: N ms" each time the caller stops speaking and the bot
starts replying. Turns are grouped by whether a tool was called in between.

    python scripts/latency_report.py logs/bot.log
"""

import re
import statistics
import sys

ANSI = re.compile(r"\x1b\[[0-9;]*m")
LAT = re.compile(r"Voice-to-voice latency: (\d+) ms")
TOOL = re.compile(r"Calling function \[(\w+):")
SESSION = re.compile(r"Detected transport|Starting bot")


def percentile(values, pct):
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[pct - 1]


def main(path):
    groups = {"no tool": [], "with tool": []}
    pending_tool = False
    for raw in open(path, encoding="utf-8", errors="replace"):
        line = ANSI.sub("", raw)
        if SESSION.search(line):
            pending_tool = False
        if TOOL.search(line):
            pending_tool = True
        m = LAT.search(line)
        if m:
            groups["with tool" if pending_tool else "no tool"].append(int(m.group(1)))
            pending_tool = False
    print(f"{'turns':<12}{'n':>4}{'median':>9}{'p95':>8}{'min':>7}{'max':>7}   (ms)")
    for name, vals in groups.items():
        if vals:
            print(
                f"{name:<12}{len(vals):>4}{statistics.median(vals):>9.0f}"
                f"{percentile(vals, 95):>8.0f}{min(vals):>7}{max(vals):>7}"
            )
        else:
            print(f"{name:<12}{0:>4}")
    allv = groups["no tool"] + groups["with tool"]
    if allv:
        print(f"{'all':<12}{len(allv):>4}{statistics.median(allv):>9.0f}{percentile(allv, 95):>8.0f}{min(allv):>7}{max(allv):>7}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "logs/bot.log")
