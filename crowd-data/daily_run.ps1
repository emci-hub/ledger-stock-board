# Crowd Signal daily run (paper only). Built, NOT scheduled: registering it in Task Scheduler needs emci's yes.
# Run by hand from the repo root, with the venv active and CROWD_DATA_ROOT set:
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1            (fetch + signals, no push)
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1 -Push      (also send to /signals)
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1 -OptionsCloneDir C:\dolt\options
# Each step's output goes to <data_root>\logs\daily_<date>.log. A failed step stops the run (no push on bad data).
param(
    [switch]$Push,
    [string]$OptionsCloneDir = "",
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not $env:CROWD_DATA_ROOT) { throw "set CROWD_DATA_ROOT first (your data folder outside the repo)" }
$day = Get-Date -Format "yyyy-MM-dd"
$logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "daily_$day.log"

function Step([string]$name, [string[]]$cmd, [string]$where = ".") {
    "== $(Get-Date -Format HH:mm:ss) $name" | Tee-Object -FilePath $log -Append
    Push-Location $where
    $ErrorActionPreference = "Continue"        # Python warnings on stderr must not stop the run; exit code decides
    & $cmd[0] $cmd[1..($cmd.Length - 1)] 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    Pop-Location
    if ($code -ne 0) { throw "$name failed (exit $code): see $log" }
}

# --force: today's bar is needed, and the fresh_days skip would keep yesterday's. Costs 3 credits per ticker.
Step "stock prices" @($Python, "crowd-data\fetch.py", "stocks", "--force")
if ($OptionsCloneDir) {
    Step "options clone update" @("dolt", "pull") $OptionsCloneDir
    Step "options" @($Python, "crowd-data\fetch.py", "options", "--clone-dir", $OptionsCloneDir)
}
Step "signals" @($Python, "crowd-data\signal_run.py", "--date", $day)
if ($Push) {
    Step "push to /signals" @($Python, "crowd-data\push_signals.py", "--date", $day)
} else {
    Step "push dry run" @($Python, "crowd-data\push_signals.py", "--date", $day, "--dry-run")
}
"== done $day" | Tee-Object -FilePath $log -Append
