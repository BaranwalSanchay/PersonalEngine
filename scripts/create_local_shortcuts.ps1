$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
foreach ($entry in @(
    @{ Name = 'Start Engine'; Script = 'start_local.ps1' },
    @{ Name = 'Stop Engine'; Script = 'stop_local.ps1' }
)) {
    $shortcut = $shell.CreateShortcut((Join-Path $desktop ($entry.Name + '.lnk')))
    $shortcut.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $PSScriptRoot $entry.Script) + '"'
    $shortcut.WorkingDirectory = $projectRoot
    $shortcut.Description = $entry.Name
    $shortcut.Save()
}
Write-Host "Created Start and Stop Engine shortcuts on $desktop"
