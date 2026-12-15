# Morning read + grading (paper only, $0, display only). Two modes, both started by a scheduled task:
#   -Mode read   weekdays before the bell: refresh headlines (live poll, forced out of hours), pillar weights, then write the morning read + log (before_bell recorded).
#   -Mode grade  weekdays after the close and after the daily price run: score every logged flag whose session has closed (reads made after the bell are DRY RUN, never counted).
# Needs user variables CROWD_DATA_ROOT, FINNHUB_API_KEY. Dials live in config.local.yaml (this script never changes them).
param([string]$Python = "python", [ValidateSet("read", "grade")][string]$Mode = "read")
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT", "FINNHUB_API_KEY", "SEC_USER_AGENT", "TWELVE_DATA_API_KEY", "FMP_API_KEY")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}
$logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("morning_read_" + (Get-Date -Format "yyyy-MM-dd") + ".log")
function Step($t) { "--- $(Get-Date -Format s) $t" | Out-File -FilePath $log -Append -Encoding utf8; & $Python crowd-data\league_run.py --task $t 2>&1 | Out-File -FilePath $log -Append -Encoding utf8 }
if ($Mode -eq "read") {
    "--- $(Get-Date -Format s) live-poll (forced)" | Out-File -FilePath $log -Append -Encoding utf8
    & $Python crowd-data\league_run.py --task live-poll --force 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    "--- $(Get-Date -Format s) stock prices (newest bars, incl. every league name)" | Out-File -FilePath $log -Append -Encoding utf8
    & $Python crowd-data\fetch.py stocks 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    "--- $(Get-Date -Format s) rebuild the day table (so the guesses use the last closed session)" | Out-File -FilePath $log -Append -Encoding utf8
    & $Python crowd-data\driver_lab.py event-objects 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    Step "prop"
    Step "guess-record"
    Step "morning"
} else {
    Step "grade"
    Step "guess-grade"
}
