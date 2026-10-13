param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$envFile = Join-Path $projectRoot '.env'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create .venv and install requirements.txt first.'
}
if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) {
    throw 'Create .env from .env.example and set APP_SECRET_KEY first.'
}
$taskName = 'Personal Manager Local'
$launcher = Join-Path $PSScriptRoot 'deploy_local.ps1'
$arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $launcher + '" -Port ' + $Port
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
$backupName = 'Personal Manager Backup'
$backupArguments = '-NoProfile -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath ''' + $projectRoot + '''; & ''' + $python + ''' -m scripts.backup_local"'
$backupAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $backupArguments -WorkingDirectory $projectRoot
$backupTrigger = New-ScheduledTaskTrigger -Daily -At 2am
Register-ScheduledTask -TaskName $backupName -Action $backupAction -Trigger $backupTrigger -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Host "Installed and started $taskName, with a daily backup task. Open http://127.0.0.1:$Port/"
