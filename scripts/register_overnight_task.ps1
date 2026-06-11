param(
    [string]$TaskName = "SalesResearchAgentOvernight",
    [string]$At = "22:00",
    [int]$TargetRecords = 100,
    [int]$RuntimeMinutes = 180,
    [int]$MaxTasks = 300,
    [int]$MaxItems = 2000,
    [int]$MaxProviderRequests = 50
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$PythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$SessionScript = Join-Path $ProjectRoot "scripts\run_overnight_session.py"

if (!(Test-Path $SessionScript)) {
    throw "Missing run_overnight_session.py at $SessionScript"
}

if (!(Test-Path $PythonPath)) {
    Write-Warning ".venv Python was not found at $PythonPath. Recreate the venv before the task runs."
}

$ArgumentParts = @(
    "`"$SessionScript`"",
    "--target-records", $TargetRecords,
    "--runtime-minutes", $RuntimeMinutes,
    "--max-tasks", $MaxTasks,
    "--max-items", $MaxItems,
    "--max-provider-requests", $MaxProviderRequests,
    "--start-time", $At
)
$TaskAction = New-ScheduledTaskAction `
    -Execute $PythonPath `
    -Argument ($ArgumentParts -join " ") `
    -WorkingDirectory $ProjectRoot
$TaskTrigger = New-ScheduledTaskTrigger -Daily -At $At
$TaskSettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes ($RuntimeMinutes + 15))

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $TaskAction `
    -Trigger $TaskTrigger `
    -Settings $TaskSettings `
    -Description "Runs one bounded Sales Research Agent scheduler session, then exits. Uses existing budgets, checkpoints, and fresh-only rules." `
    -Force | Out-Null

Write-Host "Registered Windows Task Scheduler task: $TaskName"
Write-Host "Schedule: daily at $At"
Write-Host "Project: $ProjectRoot"
Write-Host "This task launches one bounded session only. It is not a 24/7 loop and sends no outreach."
