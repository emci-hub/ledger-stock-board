# Alpaca news push stream (paper only, $0). A scheduled task starts this every few minutes as a KEEP-ALIVE: the stream process writes a heartbeat file, and if one is already running
# this start exits at once (Alpaca allows ONE connection per key). If the stream dropped or the PC restarted, this start becomes the new stream. It stops itself outside weekday stream hours (ET).
# Needs user variables CROWD_DATA_ROOT, ALPACA_KEY_ID, ALPACA_SECRET (never printed here), plus FINNHUB_API_KEY / SEC_USER_AGENT for the shared pipeline.
param([string]$Python = "python")
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT", "FINNHUB_API_KEY", "SEC_USER_AGENT", "ALPACA_KEY_ID", "ALPACA_SECRET")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}
$logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("alpaca_stream_" + (Get-Date -Format "yyyy-MM-dd") + ".log")
$alive = (& $Python crowd-data\league_run.py --task stream-alive 2>&1 | Select-Object -Last 1)
if ("$alive".Trim() -eq "alive") { exit 0 }
"--- $(Get-Date -Format s) starting stream" | Out-File -FilePath $log -Append -Encoding utf8
& $Python crowd-data\league_run.py --task alpaca-stream 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
"--- $(Get-Date -Format s) stream ended" | Out-File -FilePath $log -Append -Encoding utf8
