# Crowd Signal: set up (or remove) the hidden weekday daily run. Paper only. Run ONCE from an ADMIN PowerShell
# (right-click PowerShell > Run as administrator), from anywhere:
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_schedule.ps1            (install / update)
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_schedule.ps1 -Test      (install + run once now)
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_schedule.ps1 -Uninstall (remove the task)
# Go live (paper): add -Push -OptionsCloneDir <your FULL dolt options clone> -Test (a --depth 1 clone is rebuilt daily)
# What it does: saves CROWD_DATA_ROOT and the keys as user variables (asks, hidden, only for a missing key;
# never prints one), checks the venv, and registers daily_run.ps1 as a hidden task (no window, runs whether or
# not you're logged in). It is quiet unless a run fails: then a Desktop note + a red banner on /signals.
# Re-running it is safe: it replaces the task with the same name.
param(
    [string]$DataRoot = "",
    [string]$Venv = "",
    [string]$At = "6:00PM",
    [string]$TaskName = "Crowd Signal daily",
    [switch]$Push,
    [string]$OptionsCloneDir = "",
    [switch]$Test,
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $PSScriptRoot "daily_run.ps1"

function Say([string]$msg, [string]$color = "Gray") { Write-Host $msg -ForegroundColor $color }

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Say "Please run this from an ADMIN PowerShell (right-click PowerShell > Run as administrator)." Red
    exit 1
}

if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Say "Removed the task '$TaskName'. Your saved variables and data are untouched." Green
    } else {
        Say "No task named '$TaskName' was found. Nothing to remove." Yellow
    }
    exit 0
}

# 1. Data folder: given, else already saved, else the 'data' folder beside the repo folder.
if (-not $DataRoot) { $DataRoot = [Environment]::GetEnvironmentVariable("CROWD_DATA_ROOT", "User") }
if (-not $DataRoot) { $DataRoot = Join-Path (Split-Path -Parent $repo) "data" }
if (-not (Test-Path $DataRoot)) {
    Say "Data folder not found: $DataRoot" Red
    Say "Run again with -DataRoot <your data folder>." Red
    exit 1
}
[Environment]::SetEnvironmentVariable("CROWD_DATA_ROOT", $DataRoot, "User")
Say "OK  data folder: $DataRoot" Green

# 2. Keys: saved as user variables. Asked for (hidden) only if missing; never printed.
foreach ($name in @("TWELVE_DATA_API_KEY", "FMP_API_KEY", "CROWD_SIGNAL_SYNC_TOKEN")) {
    if ([Environment]::GetEnvironmentVariable($name, "User")) { Say "OK  $name is saved" Green; continue }
    $v = [Environment]::GetEnvironmentVariable($name, "Process")
    if (-not $v) {
        $sec = Read-Host "Paste $name (hidden; press Enter to skip)" -AsSecureString
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
        try { $v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
    }
    if ($v) {
        [Environment]::SetEnvironmentVariable($name, $v.Trim(), "User")
        Say "OK  $name saved" Green
    } else {
        Say "--  $name skipped (the run still works; see README for what it's used for)" Yellow
    }
    $v = $null
}

# 3. The venv's Python.
if (-not $Venv) { $Venv = Join-Path $repo ".venv-crowd" }
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) {
    Say "Python not found at $python" Red
    Say "Run again with -Venv <your venv folder>." Red
    exit 1
}
Say "OK  python: $python" Green

# 4. The hidden weekday task.
$arg = "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`""
if ($Push) { $arg += " -Push" }
if ($OptionsCloneDir) {
    if (-not (Test-Path (Join-Path $OptionsCloneDir ".dolt"))) {
        Say "Not a dolt clone: $OptionsCloneDir" Red
        exit 1
    }
    $arg += " -OptionsCloneDir `"$OptionsCloneDir`""
}
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null
$mode = if ($Push) { "sends picks + scoreboard to /signals" } else { "dry run: nothing sent to /signals" }
if ($OptionsCloneDir) { $mode += ", updates options from the dolt clone" } else { $mode += ", NO options update (picks go stale)" }
Say "OK  task '$TaskName' set: weekdays at $At, hidden, $mode" Green

if (-not $Test) {
    Say "Done. Test it any time: run this again with -Test." Cyan
    exit 0
}

# 5. Optional: run it once now and report.
Say "Running it once now (this can take 10-20 minutes; it waits on the API rate limit)..." Cyan
Start-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 5
while ((Get-ScheduledTask -TaskName $TaskName).State -eq "Running") {
    Write-Host "." -NoNewline
    Start-Sleep -Seconds 15
}
Write-Host ""
$result = (Get-ScheduledTaskInfo -TaskName $TaskName).LastTaskResult
$log = Join-Path $DataRoot ("logs\daily_" + (Get-Date -Format "yyyy-MM-dd") + ".log")
if ($result -eq 0) { Say "Test run OK." Green } else { Say "Test run FAILED (code $result). Check the Desktop note." Red }
if (Test-Path $log) {
    Say "Last lines of $log :" Gray
    Get-Content -Path $log -Tail 15 -Encoding UTF8
}
