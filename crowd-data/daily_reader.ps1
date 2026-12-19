# Filings reader daily run (paper research only). Hidden scheduled task: silent when all is well, a Desktop note on error.
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_reader.ps1            (list only: free, no AI)
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_reader.ps1 -Ai        (IGNORED since 2026-12-17: $0 Anthropic API rule, the AI step never runs)
# Needs user variables CROWD_DATA_ROOT, SEC_USER_AGENT, and (for -Ai) ANTHROPIC_API_KEY. Dials in config.local.yaml:
# driver_lab.daily.enabled, driver_lab.filing_ai.enabled (+ the exam 10 reader dials), filing_text.enabled.
# SEC: shared limiter 5 requests/second (SEC allows 10) in crowd_data/sources/sec_filings.py.
param([switch]$Ai, [string]$Python = "python", [string]$AlertFile = "FILINGS READER - daily run FAILED.txt")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT", "SEC_USER_AGENT", "ANTHROPIC_API_KEY", "CROWD_SIGNAL_SYNC_TOKEN")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}
$day = Get-Date -Format "yyyy-MM-dd"
$alert = Join-Path ([Environment]::GetFolderPath("Desktop")) $AlertFile
$script:step = "setup"
$log = $null
function Step([string]$name, [string[]]$cmd) {
    $script:step = $name
    "== $(Get-Date -Format HH:mm:ss) $name" | Tee-Object -FilePath $log -Append
    $ErrorActionPreference = "Continue"
    & $cmd[0] $cmd[1..($cmd.Length - 1)] 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($code -ne 0) { throw "$name failed (exit $code)" }
}
try {
    if (-not $env:CROWD_DATA_ROOT) { throw "CROWD_DATA_ROOT is not set" }
    if (-not $env:SEC_USER_AGENT) { throw "SEC_USER_AGENT is not set" }
    # emci 2026-12-17: $0 Anthropic API. -Ai is switched off here: the paid step is skipped even if a task still passes it.
    $aiOff = $Ai.IsPresent
    $Ai = $false
    $logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $log = Join-Path $logDir "reader_$day.log"
    if ($aiOff) { '== -Ai ignored: Anthropic API is off (zero-dollar rule, 2026-12-17); free steps only' | Tee-Object -FilePath $log -Append }
    Step "filing dates (SEC, free)" @($Python, "crowd-data\fetch_filings.py")
    Step "8-K text (SEC, free, cached)" @($Python, "crowd-data\driver_lab.py", "text")
    Step "insider Form 4s (SEC, free, NVDA pilot)" @($Python, "crowd-data\fetch_insiders.py")
    Step "new 8-Ks list" @($Python, "crowd-data\driver_lab.py", "daily-list")
    if ($Ai) { Step "capped AI run" @($Python, "crowd-data\driver_lab.py", "daily-ai", "--reason", "daily run $day", "--confirm") }
    Step "reader feed" @($Python, "crowd-data\driver_lab.py", "reader-feed")
    Step "event objects (labels -> Day 0 price, free)" @($Python, "crowd-data\driver_lab.py", "event-objects")
    Step "push Event Desk" @($Python, "crowd-data\push_events.py")
    "== done $day" | Tee-Object -FilePath $log -Append
    if (Test-Path $alert) { Remove-Item $alert -Force }
    exit 0
}
catch {
    $why = "$($_.Exception.Message)"
    Set-Content -Path $alert -Value "Filings reader daily run FAILED on $day at step: $($script:step)`r`n$why`r`nLog: $log`r`nThis note disappears after the next good run." -Encoding UTF8
    if ($log) { "== FAILED at $($script:step): $why" | Out-File -FilePath $log -Append -Encoding utf8 }
    exit 1
}
