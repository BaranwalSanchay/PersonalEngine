$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName 'Engine Local' -ErrorAction SilentlyContinue
if ($task -and $task.State -eq 'Running') {
    Stop-ScheduledTask -TaskName 'Engine Local'
}
