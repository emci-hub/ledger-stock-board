# Live news poll schedule: weekdays, every 5 minutes through the market window, hidden. Run ONCE from a PowerShell (admin if the plain run is refused):
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_live_news_schedule.ps1            (install / update)
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_live_news_schedule.ps1 -Uninstall
# Times are PC local time (Calgary): the poll starts 07:25 and repeats every 5 minutes for 7 hours; the poll itself only works 09:25-16:30 New York time.
# Does nothing until league.anchor.live.enabled is true in config.local.yaml. Finnhub use: about 95 calls per cycle at 30 a minute (free limit is 60).
param([string]$Venv = "", [string]$Start = "07:25AM", [int]$Minutes = 5, [string]$TaskName = "Crowd Signal live news", [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false; Write-Host "Removed '$TaskName'." -ForegroundColor Green }
    else { Write-Host "No task named '$TaskName'." -ForegroundColor Yellow }
    exit 0
}
if (-not $Venv) { $Venv = Join-Path $repo ".venv-crowd" }
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "Python not found at $python (use -Venv)." -ForegroundColor Red; exit 1 }
$runner = Join-Path $PSScriptRoot "live_news.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`"" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $Start
$rep = (New-ScheduledTaskTrigger -Once -At $Start -RepetitionInterval (New-TimeSpan -Minutes $Minutes) -RepetitionDuration (New-TimeSpan -Hours 7)).Repetition
$trigger.Repetition = $rep
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 8) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "OK  task '$TaskName': weekdays from $Start every $Minutes minutes for 7 hours, hidden." -ForegroundColor Green
