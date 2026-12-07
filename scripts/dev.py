"""One entry point for the everyday commands, so nobody has to remember folders and flags.

    python scripts/dev.py            list the commands
    python scripts/dev.py test       every test suite (bot, database + n8n + api, dashboard, widget, call page)
    python scripts/dev.py check      lint, types and tests: what CI runs

Standard library only; works on Windows, macOS and Linux.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOT = ROOT / "bot"
COMPOSE = ["docker", "compose", "-f", str(ROOT / "infra" / "docker-compose.yml"), "--env-file", str(ROOT / "infra" / ".env")]
UV_TESTS = ["uv", "run", "--with", "psycopg[binary]", "--with", "pyyaml", "pytest"]


def run(cmd: list[str], cwd: Path = ROOT) -> int:
    print(f"\n> {' '.join(cmd)}   (in {cwd.relative_to(ROOT) or '.'})", flush=True)
    return subprocess.call(cmd, cwd=cwd)


def all_ok(*codes: int) -> int:
    return 0 if not any(codes) else 1


def cmd_up(_):       return run(COMPOSE + ["up", "-d"])
def cmd_down(_):     return run(COMPOSE + ["down"])
def cmd_migrate(a):  return run([sys.executable, "db/migrate.py"] + (["--status"] if a.status else []))
def cmd_preflight(_): return run(["uv", "run", "python", "../scripts/preflight.py"], BOT)
def cmd_lint(_):     return all_ok(run(["uv", "run", "ruff", "check", "."], BOT), run(["uv", "run", "ruff", "format", "--check", "."], BOT))
def cmd_types(_):    return run(["uv", "run", "pyright"], BOT)
def cmd_backup(a):  return run([sys.executable, "scripts/backup.py"] + (["--verify"] if a.verify else []))
def cmd_docs(_):     return run([sys.executable, "n8n/generators/tools_reference.py"])


def cmd_bot(_):
    if os.name == "nt":
        return run(["powershell", "-ExecutionPolicy", "Bypass", "-File", "scripts/start_bot.ps1"])
    return run(["uv", "run", "bot.py"], BOT)


def cmd_dashboard(a):
    return run([sys.executable, "-m", "http.server", str(a.port), "-d", "dashboard"])


def cmd_test(a):
    codes = []
    if a.only in (None, "bot"):
        codes.append(run(["uv", "run", "pytest", "-q"], BOT))
    if a.only in (None, "tests"):
        codes.append(run(UV_TESTS + ["../tests", "-q"], BOT))
    if a.only in (None, "widget"):
        files = sorted(str(f.relative_to(ROOT / "widget")) for f in (ROOT / "widget" / "tests").glob("*.test.js"))
        codes.append(run(["node", "--test", *files], ROOT / "widget"))
    if a.only in (None, "dashboard"):
        files = sorted(str(f.relative_to(ROOT / "dashboard")) for f in (ROOT / "dashboard" / "tests").glob("*.test.mjs"))
        codes.append(run(["node", "--test", *files], ROOT / "dashboard"))
    if a.only in (None, "call"):
        files = sorted(str(f.relative_to(BOT / "web")) for f in (BOT / "web" / "tests").glob("*.test.mjs"))
        codes.append(run(["node", "--test", *files], BOT / "web"))
    return all_ok(*codes)


def cmd_check(a):
    return all_ok(cmd_lint(a), cmd_types(a), cmd_test(argparse.Namespace(only=None)))


def main() -> int:
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="command")
    for name, fn, help_ in [
        ("up", cmd_up, "start Postgres, n8n and Ollama"),
        ("down", cmd_down, "stop them (data is kept)"),
        ("preflight", cmd_preflight, "check every link before a call"),
        ("bot", cmd_bot, "run the voice bot"),
        ("lint", cmd_lint, "ruff check and format check"),
        ("types", cmd_types, "pyright"),
        ("check", cmd_check, "lint + types + all tests (what CI runs)"),
        ("docs", cmd_docs, "regenerate docs/agent-tools.md"),
    ]:
        sub.add_parser(name, help=help_).set_defaults(fn=fn)
    p = sub.add_parser("backup", help="dump the database to logs/backups, keep the newest 7")
    p.add_argument("--verify", action="store_true", help="also restore it into a scratch database and compare")
    p.set_defaults(fn=cmd_backup)
    p = sub.add_parser("migrate", help="apply database migrations")
    p.add_argument("--status", action="store_true", help="show applied and pending, change nothing")
    p.set_defaults(fn=cmd_migrate)
    p = sub.add_parser("test", help="run the test suites")
    p.add_argument("only", nargs="?", choices=["bot", "tests", "dashboard", "widget", "call"], help="run just one suite")
    p.set_defaults(fn=cmd_test)
    p = sub.add_parser("dashboard", help="serve the dashboard")
    p.add_argument("--port", type=int, default=8080)
    p.set_defaults(fn=cmd_dashboard)

    args = top.parse_args()
    if not args.command:
        top.print_help()
        return 0
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
