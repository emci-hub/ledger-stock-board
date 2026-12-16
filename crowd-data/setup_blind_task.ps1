# Registers the detached "Crowd Signal blind run" task and (with -Start) starts it now. Run ONCE from PowerShell in the follow-up checkout:
#   powershell -ExecutionPolicy Bypass -File crowd-data\setup_blind_task.ps1 -Start
#   powershell -ExecutionPolicy Bypass -File crowd-data\setup_blind_task.ps1 -Uninstall
#   -NoTask  no admin needed: starts the same runner as a hidden background process of your own (blind_task.ps1 keeps Windows awake itself); it is not tied to any chat session, but it does not survive a reboot or logoff.
# No schedule: it only runs when started (here with -Start, or from Task Scheduler). Starting it again resumes from the saved sections. Needs admin PowerShell only if the plain run is refused.
param([string]$Venv = "", [switch]$Start, [switch]$RebuildTable, [switch]$Uninstall, [switch]$NoTask)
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
if ($NoTask) {
    $argList = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`"$extra"
    $p = Start-Process -FilePath "powershell.exe" -ArgumentList $argList -WorkingDirectory $repo -WindowStyle Hidden -PassThru
    Write-Host "OK  started as a hidden background process (pid $($p.Id)). Watch: <data_root>\league\blind\sections\status.json and <data_root>\logs\blind_run_<date>.log" -ForegroundColor Green
    exit 0
}
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`"$extra" -WorkingDirectory $repo
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 12) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "OK  task '$name' registered (no schedule; runs when started)." -ForegroundColor Green
if ($Start) { Start-ScheduledTask -TaskName $name; Write-Host "Started. Watch: <data_root>\league\blind\sections\status.json" -ForegroundColor Green }
