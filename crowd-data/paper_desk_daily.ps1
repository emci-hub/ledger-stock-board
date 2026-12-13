# Crowd Signal paper desk daily run (paper only, never real money). Hidden weekday task; silent when all is well, a Desktop note on error.
#   powershell -ExecutionPolicy Bypass -File crowd-data\paper_desk_daily.ps1            (snapshot, export cells, trade, no push)
#   powershell -ExecutionPolicy Bypass -File crowd-data\paper_desk_daily.ps1 -Push      (also send the card + scoreboard to /signals)
# Order matters: the option snapshot goes FIRST (entry quotes are this morning's), then the day-cell export (slow, uses the
# previous evening's data), then the trade step. Needs user variables CROWD_DATA_ROOT and (for -Push) CROWD_SIGNAL_SYNC_TOKEN, and in
# config.local.yaml: driver_lab.timeline_model.cells.enabled: true (the export rides on that existing run).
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
    Step "day-cell export (existing run, no download)" @($Python, "crowd-data\driver_lab.py", "pilot")
    if ($Push) { Step "paper desk: settle, trade, govern, push" @($Python, "crowd-data\paper_desk_day.py", "--push") }
    else { Step "paper desk: settle, trade, govern" @($Python, "crowd-data\paper_desk_day.py") }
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
