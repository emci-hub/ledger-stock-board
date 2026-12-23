# Crowd Signal IV close: the daily near-the-close iv30 pull for all 42 names (39 AI + SPY, QQQ, IWM). $0, hidden weekday task, silent when all is well.
#   powershell -ExecutionPolicy Bypass -File crowd-data\iv_close_daily.ps1
# Step 1 pulls Yahoo (3:35 PM New York = 1:35 PM Calgary), retries failures 3 times 5 minutes apart, writes <data_root>\reports\iv30_health.json.
# If ANY of the 42 names is missing or blank, a Desktop note names them ("CROWD SIGNAL - IV close MISSING.txt"); the next clean run removes it.
param([string]$Python = "python", [string]$AlertFile = "CROWD SIGNAL - IV close MISSING.txt")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
foreach ($name in @("CROWD_DATA_ROOT")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}
$day = Get-Date -Format "yyyy-MM-dd"
$alert = Join-Path ([Environment]::GetFolderPath("Desktop")) $AlertFile
try {
    if (-not $env:CROWD_DATA_ROOT) { throw "CROWD_DATA_ROOT is not set" }
    $logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $log = Join-Path $logDir "ivclose_$day.log"
    "== $(Get-Date -Format HH:mm:ss) iv30 close pull" | Tee-Object -FilePath $log -Append
    $ErrorActionPreference = "Continue"
    $out = & $Python "crowd-data\iv_close.py" 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    $out | Tee-Object -FilePath $log -Append
    # Step 2: Past Results receipts (stock move receipts + the options paper log). Runs even when some names were missing, never fails the IV close; a failure is only logged and retried on the next run.
    $ErrorActionPreference = "Continue"
    "== $(Get-Date -Format HH:mm:ss) receipts push" | Tee-Object -FilePath $log -Append
    & $Python "crowd-data\receipts_run.py" 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
    $ErrorActionPreference = "Stop"
    if ($code -ne 0) {
        $lines = ($out | Where-Object { $_ -match "MISSING|BLANK" }) -join "`r`n"
        if (-not $lines) { $lines = ($out | Select-Object -Last 8) -join "`r`n" }
        Set-Content -Path $alert -Value "IV close pull on $day did not get every name:`r`n$lines`r`n`r`nLog: $log`r`nThis note disappears after the next clean run." -Encoding UTF8
        exit 1
    }
    if (Test-Path $alert) { Remove-Item $alert -Force }
    "== done $day" | Tee-Object -FilePath $log -Append
    exit 0
}
catch {
    Set-Content -Path $alert -Value "IV close FAILED on $day`r`n$($_.Exception.Message)`r`nThis note disappears after the next clean run." -Encoding UTF8
    exit 1
}
