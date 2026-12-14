# Live news poll (paper only, $0, keyword rules): one cycle. A scheduled task starts this every few minutes; the poll itself checks market hours (ET) and the dial
# league.anchor.live.enabled, so a cycle outside hours or with the dial off does nothing. Needs user variables CROWD_DATA_ROOT and FINNHUB_API_KEY.
param([string]$Python = "python", [switch]$Force)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT", "FINNHUB_API_KEY", "SEC_USER_AGENT")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}
$arg = @("crowd-data\league_run.py", "--task", "live-poll")
if ($Force) { $arg += "--force" }
$logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
& $Python $arg 2>&1 | Out-File -FilePath (Join-Path $logDir ("live_news_" + (Get-Date -Format "yyyy-MM-dd") + ".log")) -Append -Encoding utf8
