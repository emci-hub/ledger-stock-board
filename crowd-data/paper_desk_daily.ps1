# Crowd Signal paper desk daily run (paper only, never real money). Hidden weekday task; silent when all is well, a Desktop note on error.
#   powershell -ExecutionPolicy Bypass -File crowd-data\paper_desk_daily.ps1            (snapshot, export cells, trade, no push)
#   powershell -ExecutionPolicy Bypass -File crowd-data\paper_desk_daily.ps1 -Push      (also send the card + scoreboard to /signals)
# The day-cell table is exported by the evening filings run (driver_lab.py event-objects, in daily_reader.ps1) when
# driver_lab.timeline_model.cells.enabled is true in config.local.yaml; this task only reads it. If that file is older than
# paper_desk.day.max_cells_age_days the trade step trades nothing (stale = no trade). Order: snapshot first, then trade.
# Needs user variables CROWD_DATA_ROOT and (for -Push) CROWD_SIGNAL_SYNC_TOKEN.
param([switch]$Push, [string]$Python = "python", [string]$AlertFile = "CROWD SIGNAL - paper desk FAILED.txt")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT", "SEC_USER_AGENT", "CROWD_SIGNAL_SYNC_TOKEN")) {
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
    $logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $log = Join-Path $logDir "paperdesk_$day.log"
    Step "option chain snapshot (Yahoo, free, 2 s between stocks)" @($Python, "crowd-data\snapshot_chain.py")
    Step "paper desk: settle, trade, govern" @($Python, "crowd-data\paper_desk_day.py")
    # Paper-only CPI vs FOMC split (measurement, never on the site); a failure here must not fail the run.
    try { Step "macro split: CPI and FOMC kept apart" @($Python, "crowd-data\macro_split_run.py") }
    catch { "   macro split skipped: $($_.Exception.Message)" | Tee-Object -FilePath $log -Append }
    if ($Push) {
        # A push that fails (for example the site is not updated yet) must not fail the run: the ledger already has the day.
        try { Step "push card + scoreboard to /signals" @($Python, "crowd-data\push_paper_desk.py") }
        catch { "   push skipped: $($_.Exception.Message) (trades are safe in the ledger)" | Tee-Object -FilePath $log -Append }
    }
    "== done $day" | Tee-Object -FilePath $log -Append
    if (Test-Path $alert) { Remove-Item $alert -Force }
    exit 0
}
catch {
    $why = "$($_.Exception.Message)"
    Set-Content -Path $alert -Value "Paper desk daily run FAILED on $day at step: $($script:step)`r`n$why`r`nLog: $log`r`nThis note disappears after the next good run." -Encoding UTF8
    if ($log) { "== FAILED at $($script:step): $why" | Out-File -FilePath $log -Append -Encoding utf8 }
    exit 1
}
