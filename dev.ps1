param(
    [Parameter(Mandatory)]
    [ValidateSet('api', 'web', 'check', 'clock')]
    [string] $Task
)

$ErrorActionPreference = 'Stop'
if ($Task -eq 'clock') {
    $start = [DateTimeOffset]'2026-12-26T09:09:35+08:00'
    $elapsed = [DateTimeOffset]::Now - $start
    $left = [TimeSpan]::FromHours(48) - $elapsed
    foreach ($entry in ([ordered]@{Elapsed=$elapsed; Remaining=$left}).GetEnumerator()) { $value=$entry.Value
        if ($value.TotalSeconds -lt 0) { $value = [TimeSpan]::Zero }
        "$($entry.Key) {0:00}:{1:00}:{2:00}" -f [math]::Floor($value.TotalHours),$value.Minutes,$value.Seconds
    }
    if ($left.TotalSeconds -le 0) { 'H48 reached' }
    return
}
Push-Location $PSScriptRoot
try {
    $python = '.\.venv\Scripts\python.exe'
    if ($Task -eq 'api') {
        & $python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload --reload-dir backend/app
    } elseif ($Task -eq 'web') {
        npm.cmd --prefix frontend run dev
    } else {
        & $python -m ruff check backend
        if ($LASTEXITCODE) { throw 'Ruff lint failed' }
        & $python -m ruff format --check backend
        if ($LASTEXITCODE) { throw 'Ruff format failed' }
        & $python -m pytest backend/tests -q
        if ($LASTEXITCODE) { throw 'pytest failed' }
        foreach ($script in 'lint', 'test', 'build') {
            npm.cmd --prefix frontend run $script
            if ($LASTEXITCODE) { throw "frontend $script failed" }
        }
    }
    if ($LASTEXITCODE) { throw "$Task failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}

