<#
.SYNOPSIS
  Register Personal AI Evolution background tasks for Windows Task Scheduler.
.EXAMPLE
  # Install CLI first:  python -m pip install -e <repo>
  # Edit <vault>\config.json runner.argv first.
  .\Register-PaeWorker.ps1 -Workspace "D:\my-project" -Vault "$env:USERPROFILE\.pae" -Pae "C:\Python\Scripts\pae.exe"
.NOTES
  Registers two current-user scheduled tasks:
    - PaeWorker  : every N minutes, `pae worker --once` (stops when the queue is empty)
    - PaePatrol  : every 60 minutes, `pae patrol`
  Do not run this script until the runner command in config.json works interactively.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$Pae = "pae",
    [string]$Vault = (Join-Path $env:USERPROFILE ".pae"),
    [string]$Workspace = (Get-Location).Path,
    [string]$TaskName = "PaeWorker",
    [int]$IntervalMinutes = 15
)
$ErrorActionPreference = "Stop"
if ($IntervalMinutes -lt 5) { throw "IntervalMinutes must be >= 5." }
if (-not (Test-Path -LiteralPath $Workspace)) { throw "Workspace not found: $Workspace" }
if (-not (Test-Path -LiteralPath (Join-Path $Vault "config.json"))) {
    throw "Vault config not found: $Vault. Run 'pae --home <vault> init' first."
}
$workerArgs = "--home `"$Vault`" worker --once"
$patrolArgs = "--home `"$Vault`" patrol"
$workerAction = New-ScheduledTaskAction -Execute $Pae -Argument $workerArgs -WorkingDirectory $Workspace
$patrolAction = New-ScheduledTaskAction -Execute $Pae -Argument $patrolArgs -WorkingDirectory $Workspace
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopOnIdleEnd -ExecutionTimeLimit (New-TimeSpan -Minutes 45) -MultipleInstances IgnoreNew
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
$patrolTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 60)
if ($PSCmdlet.ShouldProcess($TaskName, "Register scheduled task using $Pae")) {
    Register-ScheduledTask -TaskName $TaskName -Action $workerAction -Trigger $trigger -Settings $settings -Description "Personal AI Evolution: run at most one due job per trigger." -Force | Out-Null
    Register-ScheduledTask -TaskName "$TaskName-Patrol" -Action $patrolAction -Trigger $patrolTrigger -Settings $settings -Description "Personal AI Evolution: promote qualified skills and report stale runs." -Force | Out-Null
    Write-Host "Registered '$TaskName' every $IntervalMinutes min and '$TaskName-Patrol' hourly for the current user."
    Write-Host "Test now: Start-ScheduledTask -TaskName '$TaskName'; then: pae --home `"$Vault`" queue list"
}
