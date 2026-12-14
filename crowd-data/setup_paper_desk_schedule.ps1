# Crowd Signal paper desk: set up (or remove) the hidden weekday task. Paper only. Run ONCE from an ADMIN PowerShell:
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_paper_desk_schedule.ps1            (install / update)
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_paper_desk_schedule.ps1 -Push      (also send to /signals)
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_paper_desk_schedule.ps1 -Uninstall
# Time and name come from config.yaml paper_desk.schedule (12:30 PM PC time, weekdays; moved from 8:15 AM on 2026-12-14). Hidden (S4U), runs whether or not you are logged in,
# quiet unless a run fails (Desktop note). Re-running replaces the task.
param([string]$Venv = "", [string]$At = "12:30PM", [string]$TaskName = "Crowd Signal paper desk", [switch]$Push, [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $PSScriptRoot "paper_desk_daily.ps1"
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
$arg = "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`""
if ($Push) { $arg += " -Push" }
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Say "OK  task '$TaskName': weekdays at $At, hidden, $(if ($Push) { 'sends to /signals' } else { 'no push' })" Green
