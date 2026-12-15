# Live news schedule, hidden. Run ONCE from an ADMIN PowerShell:
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_live_schedule.ps1 -Venv C:\Users\lil_e\Desktop\stock\crowd-work\.venv-crowd
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_live_schedule.ps1 -Uninstall
# Two tasks, both start every 5 minutes all day (each exits at once when it has nothing to do):
#   "Crowd Signal Alpaca stream"  KEEP-ALIVE only: starts the push stream if none is running (heartbeat), never polls Alpaca.
#   "Crowd Signal live news"      Finnhub + SEC backup poll (the poll itself checks weekday market hours in New York).
param([string]$Venv = "", [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$names = @("Crowd Signal Alpaca stream", "Crowd Signal live news")
if ($Uninstall) {
    foreach ($n in $names) { if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $n -Confirm:$false; Write-Host "Removed '$n'." -ForegroundColor Green } }
    exit 0
}
if (-not $Venv) { $Venv = Join-Path $repo ".venv-crowd" }
if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) { $alt = Join-Path (Split-Path -Parent $repo) "crowd-work\.venv-crowd"; if (Test-Path (Join-Path $alt "Scripts\python.exe")) { $Venv = $alt } }
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "Python not found at $python (use -Venv)." -ForegroundColor Red; exit 1 }
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
$jobs = @(
    @{n = $names[0]; script = "alpaca_stream.ps1"; limit = (New-TimeSpan -Hours 20)},
    @{n = $names[1]; script = "live_news.ps1"; limit = (New-TimeSpan -Minutes 8)}
)
foreach ($job in $jobs) {
    $runner = Join-Path $PSScriptRoot $job.script
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit $job.limit -MultipleInstances IgnoreNew
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`"" -WorkingDirectory $repo
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
    Register-ScheduledTask -TaskName $job.n -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    Write-Host "OK  task '$($job.n)': every 5 minutes, hidden." -ForegroundColor Green
}
