param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create .venv and install requirements.txt before starting the app.'
}

Push-Location -LiteralPath $projectRoot
try {
    & $python -m scripts.backup_local
    if ($LASTEXITCODE -ne 0) {
        throw 'Database backup failed; the web server was not started.'
    }
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw 'Database migration failed; the web server was not started.'
    }

    Write-Host "Engine is starting at http://127.0.0.1:$Port/"
    Write-Host 'Press Ctrl+C to stop the server.'
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) {
        throw "Web server exited with code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
