param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('wager-game', 'quiz', 'wind-blade-designer')]
    [string] $App
)

$ErrorActionPreference = 'Stop'
$appDirectory = Join-Path (Join-Path $PSScriptRoot '..\apps') $App
Push-Location $appDirectory
try {
    $python = Join-Path $appDirectory '.venv\Scripts\python.exe'
    if (-not (Test-Path $python)) {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
    }
    if ($App -eq 'wager-game') {
        & $python -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    }
    $entrypoint = if ($App -eq 'quiz') { 'app.py' } else { 'main.py' }
    & $python $entrypoint
    if ($LASTEXITCODE -ne 0) { throw "The app exited with code $LASTEXITCODE." }
}
finally {
    Pop-Location
}
