$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\..\apps\api"
$previous = $env:PAPERQA_OFFLINE
try {
    $env:PAPERQA_OFFLINE = "1"
    & .\.venv\Scripts\python.exe -m ruff check app tests
    if ($LASTEXITCODE) { throw "Ruff failed" }
    & .\.venv\Scripts\python.exe -u -m pytest -q --tb=short
    if ($LASTEXITCODE) { throw "pytest failed" }
    Set-Location ..\web
    foreach ($task in "lint","typecheck","build") {
        npm.cmd run $task
        if ($LASTEXITCODE) { throw "$task failed" }
    }
} finally { $env:PAPERQA_OFFLINE = $previous; Pop-Location }
