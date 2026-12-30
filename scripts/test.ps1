$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\..\apps\api"
$previous = $env:PAPERQA_OFFLINE
try {
    $env:PAPERQA_OFFLINE = "1"
    & .\.venv\Scripts\python.exe -m ruff check app tests
    if ($LASTEXITCODE) { throw "Ruff failed" }
    & .\.venv\Scripts\python.exe -u -m pytest -q --tb=short
    if ($LASTEXITCODE) { throw "pytest failed" }
    & .\.venv\Scripts\python.exe -m ruff check --config pyproject.toml ..\..\evaluation\agent_eval ..\..\evaluation\scripts\run_agent.py
    if ($LASTEXITCODE) { throw "Agent evaluation lint failed" }
    & .\.venv\Scripts\python.exe ..\..\evaluation\scripts\run_agent.py --baseline ..\..\evaluation\results\agent-current\report.json --check
    if ($LASTEXITCODE) { throw "Agent evaluation regressed. See .tmp/agent-evaluation/index.html" }
    Set-Location ..\web
    foreach ($task in "lint","typecheck","build") {
        npm.cmd run $task
        if ($LASTEXITCODE) { throw "$task failed" }
    }
} finally { $env:PAPERQA_OFFLINE = $previous; Pop-Location }
