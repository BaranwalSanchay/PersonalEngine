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
$taskName = 'Engine Local'
$launcher = Join-Path $PSScriptRoot 'run_local.py'
$pythonw = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$arguments = '"' + $launcher + '" ' + $Port
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $projectRoot
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
}
Register-ScheduledTask -TaskName $taskName -Action $action -Settings $settings -Principal $principal -Force | Out-Null
$backupName = 'Engine Backup'
$backupArguments = '-NoProfile -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath ''' + $projectRoot + '''; & ''' + $python + ''' -m scripts.backup_local"'
$backupAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $backupArguments -WorkingDirectory $projectRoot
$backupTrigger = New-ScheduledTaskTrigger -Daily -At 2am
Register-ScheduledTask -TaskName $backupName -Action $backupAction -Trigger $backupTrigger -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "Installed on-demand $taskName, with a daily backup task. Use the Start shortcut to open the app."
