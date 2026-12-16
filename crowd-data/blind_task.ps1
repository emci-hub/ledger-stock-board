# Blind walk-forward run as a DETACHED scheduled task (not tied to any chat session). It keeps Windows awake while it runs, saves every finished 5-session section to disk,
# and picks up where it stopped if it is started again (same settings + same table). Paper only, $0, no network.
#   -RebuildTable  also runs driver_lab.py event-objects first (writes the as-of day table); done automatically when the as-of table file is missing.
# Progress: <data_root>\league\blind\sections\status.json (stage, section N of M).  Log: <data_root>\logs\blind_run_<date>.log.  Done marker: <data_root>\league\blind\blind_done.json
param([string]$Python = "python", [switch]$RebuildTable)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT", "FINNHUB_API_KEY", "SEC_USER_AGENT", "TWELVE_DATA_API_KEY", "FMP_API_KEY")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}
Add-Type -Namespace Win -Name Power -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
[void][Win.Power]::SetThreadExecutionState(0x80000001)      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: the PC may not idle-sleep while this process lives
$logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("blind_run_" + (Get-Date -Format "yyyy-MM-dd") + ".log")
function Say($t) { "--- $(Get-Date -Format s) $t" | Out-File -FilePath $log -Append -Encoding utf8 }
$asof = Join-Path $env:CROWD_DATA_ROOT "paper\day_cells_table_asof.parquet"
if ($RebuildTable -or -not (Test-Path $asof)) {
    Say "event-objects (writes the as-of table)"
    & $Python crowd-data\driver_lab.py event-objects 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
}
Say "league_run --task blind (resumes from saved sections)"
& $Python crowd-data\league_run.py --task blind 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
$code = $LASTEXITCODE
Say "blind exit code $code"
if ($code -eq 0) {
    Say "league_run --task doors"
    & $Python crowd-data\league_run.py --task doors 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    $doorsCode = $LASTEXITCODE
    $outDir = Join-Path $env:CROWD_DATA_ROOT "league\blind"
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    (@{ finished = (Get-Date -Format s); blind_exit = $code; doors_exit = $doorsCode } | ConvertTo-Json) | Out-File -FilePath (Join-Path $outDir "blind_done.json") -Encoding utf8
}
[void][Win.Power]::SetThreadExecutionState(0x80000000)      # ES_CONTINUOUS alone: normal sleep rules again
Say "finished"
