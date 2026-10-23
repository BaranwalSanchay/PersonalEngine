param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$taskName = 'Engine Local'
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if (-not $task) {
    throw "The app task is missing. Run scripts\install_local.ps1 first."
}
if ($task.Actions.Arguments -match '\s(\d+)\s*$') {
    $installedPort = [int]$matches[1]
    if ($PSBoundParameters.ContainsKey('Port') -and $Port -ne $installedPort) {
        throw "Engine is installed on port $installedPort. Re-run scripts\install_local.ps1 -Port $Port to change it."
    }
    $Port = $installedPort
}
$url = "http://127.0.0.1:$Port/"

function Test-EngineReady {
    try {
        $health = Invoke-WebRequest -UseBasicParsing "${url}health" -TimeoutSec 2
        if ($health.Headers['X-Engine-App'] -ne 'engine') { return $false }
        $ready = Invoke-WebRequest -UseBasicParsing "${url}ready" -TimeoutSec 2
        return ($ready.StatusCode -eq 200 -and ($ready.Content | ConvertFrom-Json).status -eq 'ready')
    } catch { return $false }
}

function Test-PortOccupied {
    $probe = New-Object Net.Sockets.TcpClient
    try {
        $connection = $probe.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $connection.AsyncWaitHandle.WaitOne(500)) { return $false }
        $probe.EndConnect($connection)
        return $true
    } catch { return $false }
    finally { $probe.Dispose() }
}

$alreadyReady = Test-EngineReady
if (-not $alreadyReady) {
    if ($task.State -ne 'Running' -and (Test-PortOccupied)) {
        throw "Port $Port is occupied by another service. Engine was not started. Choose a free port with scripts\install_local.ps1 -Port 8765, or stop that service first."
    }
    if ($task.State -ne 'Running') {
        Start-ScheduledTask -TaskName $taskName
    }
}
$telegramTask = Get-ScheduledTask -TaskName 'Engine Telegram' -ErrorAction SilentlyContinue
if ($telegramTask -and $telegramTask.State -ne 'Running') {
    Start-ScheduledTask -TaskName 'Engine Telegram'
}
for ($attempt = 0; $attempt -lt 45; $attempt++) {
    try {
        if ($alreadyReady -or (Test-EngineReady)) {
            if (-not $NoBrowser) { Start-Process $url }
            Write-Output "Engine is ready at $url"
            exit 0
        }
    } catch { }
    if ((Get-ScheduledTask -TaskName $taskName).State -ne 'Running') {
        throw 'Engine stopped during startup. Check logs\local-app.log in the project folder.'
    }
    Start-Sleep -Seconds 1
}
throw 'The app did not start. Check logs\local-app.log in the project folder.'
