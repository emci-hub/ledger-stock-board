# Crowd Signal daily run (paper only). Task Scheduler setup: README "Daily run".
# Run by hand from the repo root, with the venv active:
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1            (fetch + signals, no push)
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1 -Push      (also send to /signals)
#   powershell -ExecutionPolicy Bypass -File crowd-data\daily_run.ps1 -OptionsCloneDir C:\dolt\options
# Each step's output goes to <data_root>\logs\daily_<date>.log. A failed step stops the run (no push on bad data).
# On a failure it is loud only then: a note file on the Desktop, plus a red "daily run failed" banner on /signals
# (needs CROWD_SIGNAL_SYNC_TOKEN). The next good run deletes the Desktop note. Silent when all is well.
param(
    [switch]$Push,
    [string]$OptionsCloneDir = "",
    [string]$OptionsRepo = "post-no-preference/options",
    [string]$Python = "python",
    [string]$AlertFile = "CROWD SIGNAL - daily run FAILED.txt"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

# A hidden scheduled task may not get the user's saved variables in its environment: read them from the
# user's settings (never printed, never written anywhere).
foreach ($name in @("CROWD_DATA_ROOT", "TWELVE_DATA_API_KEY", "FMP_API_KEY", "ALPHA_VANTAGE_API_KEY",
                    "CROWD_SIGNAL_SYNC_TOKEN")) {
    if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
        $v = [Environment]::GetEnvironmentVariable($name, "User")
        if ($v) { [Environment]::SetEnvironmentVariable($name, $v, "Process") }
    }
}

$day = Get-Date -Format "yyyy-MM-dd"
$alert = Join-Path ([Environment]::GetFolderPath("Desktop")) $AlertFile
$script:step = "setup"
$log = $null

function Step([string]$name, [string[]]$cmd, [string]$where = ".") {
    $script:step = $name
    "== $(Get-Date -Format HH:mm:ss) $name" | Tee-Object -FilePath $log -Append
    Push-Location $where
    $ErrorActionPreference = "Continue"        # Python warnings on stderr must not stop the run; exit code decides
    & $cmd[0] $cmd[1..($cmd.Length - 1)] 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    Pop-Location
    if ($code -ne 0) { throw "$name failed (exit $code)" }
}

try {
    if (-not $env:CROWD_DATA_ROOT) { throw "CROWD_DATA_ROOT is not set (save it as a user variable)" }
    $logDir = Join-Path $env:CROWD_DATA_ROOT "logs"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $log = Join-Path $logDir "daily_$day.log"

    # Library tickers fetch only their newest days (1 credit each); FMP takes over if Twelve Data's slice runs out.
    Step "stock prices" @($Python, "crowd-data\fetch.py", "stocks")
    # The provider can post the day's close late (Dec 21: no 12-21 close at 6 PM for any ticker). Check, and if names are missing wait 10 minutes and fetch again, up to 3 times.
    # Never fails the run: after the last try it logs what is still missing and carries on (the 7:15 AM read fetches again).
    for ($try = 1; $try -le 3; $try++) {
        $ErrorActionPreference = "Continue"
        $msg = (& $Python "crowd-data\check_close.py" 2>&1 | ForEach-Object { "$_" }) -join " "
        $ok = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = "Stop"
        "== $(Get-Date -Format HH:mm:ss) close check $try/3: $msg" | Tee-Object -FilePath $log -Append
        if ($ok -or $try -eq 3) { break }
        Start-Sleep -Seconds 600
        Step "stock prices (retry $try)" @($Python, "crowd-data\fetch.py", "stocks")
    }
    if ($OptionsCloneDir) {
        # A full clone pulls only the new days (fast). A --depth 1 clone can't pull ("Ghost commit"), so if
        # the pull fails the clone is rebuilt shallow beside the old one and swapped in (~10 GB, ~30 min).
        try {
            Step "options clone update" @("dolt", "pull") $OptionsCloneDir
        } catch {
            "   pull failed: re-cloning $OptionsRepo (shallow). Make a full clone once to skip this: README" |
                Tee-Object -FilePath $log -Append
            $parent = Split-Path -Parent $OptionsCloneDir
            $leaf = Split-Path -Leaf $OptionsCloneDir
            $fresh = Join-Path $parent "$leaf.new"
            $old = Join-Path $parent "$leaf.old"
            foreach ($d in @($fresh, $old)) { if (Test-Path $d) { Remove-Item $d -Recurse -Force } }
            Step "options re-clone" @("dolt", "clone", "--depth", "1", $OptionsRepo, "$leaf.new") $parent
            Rename-Item $OptionsCloneDir "$leaf.old"
            Rename-Item $fresh $leaf
            Remove-Item $old -Recurse -Force
        }
        Step "options" @($Python, "crowd-data\fetch.py", "options", "--clone-dir", $OptionsCloneDir)
    }
    # Signals on the newest day that has option quotes (DoltHub posts a day's chains after that day).
    Step "signals" @($Python, "crowd-data\signal_run.py", "--date", "latest")
    if ($Push) {
        Step "push to /signals" @($Python, "crowd-data\push_signals.py", "--date", "latest")
        if (Test-Path (Join-Path $env:CROWD_DATA_ROOT "reports\scoreboard.json")) {
            Step "push scoreboard" @($Python, "crowd-data\push_signals.py", "--scoreboard")
        }
    } else {
        Step "push dry run" @($Python, "crowd-data\push_signals.py", "--date", "latest", "--dry-run")
    }
    "== done $day" | Tee-Object -FilePath $log -Append
    if (Test-Path $alert) { Remove-Item $alert -Force }
    # Em Station status file (read-only summary, written last; a writer error never fails the run)
    try { & $Python "crowd-data\em_status.py" 2>&1 | Out-Null } catch { }
    exit 0
}
catch {
    $why = "$($_.Exception.Message)"
    $where = if ($log) { $log } else { "(no log: data folder unknown)" }
    $text = "Crowd Signal daily run FAILED on $day at step: $($script:step)`r`n$why`r`n`r`nLog: $where`r`n" +
            "This note disappears after the next good run."
    Set-Content -Path $alert -Value $text -Encoding UTF8
    if ($log) { "== FAILED at $($script:step): $why" | Out-File -FilePath $log -Append -Encoding utf8 }
    if ($env:CROWD_SIGNAL_SYNC_TOKEN) {
        try {
            & $Python "crowd-data\push_signals.py" --date $day --failed $script:step --reason $why 2>&1 |
                ForEach-Object { "$_" } | Out-File -FilePath $(if ($log) { $log } else { "$alert.push.txt" }) -Append -Encoding utf8
        } catch { }
    }
    try { & $Python "crowd-data\em_status.py" --failed 2>&1 | Out-Null } catch { }
    exit 1
}
