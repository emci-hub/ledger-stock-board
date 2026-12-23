# Crowd Signal IV close: set up (or remove) the hidden weekday task. Run ONCE from an ADMIN PowerShell:
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_iv_close_schedule.ps1
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_iv_close_schedule.ps1 -Uninstall
# Time: 3:35 PM New York (= 1:35 PM Calgary), converted to this PC's own clock so a wrong PC time zone cannot move it. Hidden (S4U), weekdays, quiet unless a name is missing (Desktop note).
param([string]$Venv = "", [string]$TaskName = "Crowd Signal IV close", [string]$AtNewYork = "15:35", [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $PSScriptRoot "iv_close_daily.ps1"
function Say([string]$msg, [string]$color = "Gray") { Write-Host $msg -ForegroundColor $color }
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Say "Please run this from an ADMIN PowerShell." Red; exit 1 }
if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false; Say "Removed '$TaskName'. Data untouched." Green }
    else { Say "No task named '$TaskName'." Yellow }
    exit 0
}
if (-not [Environment]::GetEnvironmentVariable("CROWD_DATA_ROOT", "User")) { Say "CROWD_DATA_ROOT is not saved. Run setup_schedule.ps1 first (it saves it)." Red; exit 1 }
if (-not $Venv) { $Venv = Join-Path $repo ".venv-crowd" }
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) { Say "Python not found at $python (use -Venv)." Red; exit 1 }
# 3:35 PM New York today -> this PC's clock
$ny = [TimeZoneInfo]::FindSystemTimeZoneById("Eastern Standard Time")
$h, $m = $AtNewYork.Split(":")
$nyNow = [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $ny)
$nyAt = New-Object DateTime($nyNow.Year, $nyNow.Month, $nyNow.Day, [int]$h, [int]$m, 0)
$local = [TimeZoneInfo]::ConvertTime($nyAt, $ny, [TimeZoneInfo]::Local)
$at = $local.ToString("HH:mm")
$arg = "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`""
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $at
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Say "OK  task '$TaskName': weekdays at $at on this PC's clock (= $AtNewYork New York), hidden, quiet unless a name is missing" Green
