# Registers the detached "Crowd Signal blind run" task and (with -Start) starts it now. Run ONCE from PowerShell in the follow-up checkout:
#   powershell -ExecutionPolicy Bypass -File crowd-data\setup_blind_task.ps1 -Start
#   powershell -ExecutionPolicy Bypass -File crowd-data\setup_blind_task.ps1 -Uninstall
# No schedule: it only runs when started (here with -Start, or from Task Scheduler). Starting it again resumes from the saved sections. Needs admin PowerShell only if the plain run is refused.
param([string]$Venv = "", [switch]$Start, [switch]$RebuildTable, [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$name = "Crowd Signal blind run"
if ($Uninstall) { if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; Write-Host "Removed '$name'." -ForegroundColor Green }; exit 0 }
if (-not $Venv) { $Venv = Join-Path $repo ".venv-crowd" }
if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) { $alt = Join-Path (Split-Path -Parent $repo) "crowd-work\.venv-crowd"; if (Test-Path (Join-Path $alt "Scripts\python.exe")) { $Venv = $alt } }
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "Python not found at $python (use -Venv)." -ForegroundColor Red; exit 1 }
$runner = Join-Path $PSScriptRoot "blind_task.ps1"
$extra = ""; if ($RebuildTable) { $extra = " -RebuildTable" }
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`"$extra" -WorkingDirectory $repo
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 12) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "OK  task '$name' registered (no schedule; runs when started)." -ForegroundColor Green
if ($Start) { Start-ScheduledTask -TaskName $name; Write-Host "Started. Watch: <data_root>\league\blind\sections\status.json" -ForegroundColor Green }
