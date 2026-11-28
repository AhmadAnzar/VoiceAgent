# Starts the voice bot, shows the log live and saves it to logs/bot.log (newest run only).
# Usage (from anywhere):  .\scripts\start_bot.ps1
# Per-run overrides: set shell variables first, e.g.  $env:TTS_PROVIDER = "sarvam"
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force -Path "$root\logs" | Out-Null
$env:PYTHONUTF8 = "1"
Set-Location "$root\bot\server"
uv run bot.py 2>&1 | Tee-Object -FilePath "$root\logs\bot.log"
