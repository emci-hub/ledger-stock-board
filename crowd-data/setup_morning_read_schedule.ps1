# Morning read + grade schedule, weekdays, hidden. Run ONCE from PowerShell (admin only if the plain run is refused):
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_morning_read_schedule.ps1            (install / update)
#   powershell -ExecutionPolicy Bypass -File <repo>\crowd-data\setup_morning_read_schedule.ps1 -Uninstall
# Times are PC local. This PC runs UTC-6 and New York is UTC-5 in winter, so read at 07:15 = 08:15 ET (75 minutes before the 9:30 bell); grade at 18:30 = 19:30 ET, after the 18:00 daily price run.
# The read task has a 60-minute limit: the price download alone takes ~15 minutes and a 20-minute limit killed the run (exit 267014) before the guesses on Dec 16-18.
# -WakeToRun wakes the PC from sleep for the 07:15 read (Dec 21: the PC slept, the read ran at 08:35 after the bell and every guess was a dry run); -StartWhenAvailable still catches a missed start.
# Needs admin PowerShell on this PC. Pass -Venv <folder of the venv that has the packages> (the crowd-work .venv-crowd on this PC).
param([string]$Venv = "", [string]$ReadAt = "07:15AM", [string]$GradeAt = "06:30PM", [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$names = @("Crowd Signal morning read", "Crowd Signal read grade")
if ($Uninstall) {
    foreach ($n in $names) { if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $n -Confirm:$false; Write-Host "Removed '$n'." -ForegroundColor Green } }
    exit 0
}
if (-not $Venv) { $Venv = Join-Path $repo ".venv-crowd" }
if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) { $alt = Join-Path (Split-Path -Parent $repo) "crowd-work\.venv-crowd"; if (Test-Path (Join-Path $alt "Scripts\python.exe")) { $Venv = $alt } }
$python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "Python not found at $python (use -Venv)." -ForegroundColor Red; exit 1 }
$runner = Join-Path $PSScriptRoot "morning_read.ps1"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 60) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
foreach ($job in @(@{n = $names[0]; at = $ReadAt; mode = "read"}, @{n = $names[1]; at = $GradeAt; mode = "grade"})) {
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runner`" -Python `"$python`" -Mode $($job.mode)" -WorkingDirectory $repo
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $job.at
    Register-ScheduledTask -TaskName $job.n -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    Write-Host "OK  task '$($job.n)': weekdays at $($job.at) ($($job.mode)), hidden." -ForegroundColor Green
}
