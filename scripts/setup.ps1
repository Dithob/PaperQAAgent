$ErrorActionPreference = "Stop"
& "$PSScriptRoot\check.ps1"
Push-Location "$PSScriptRoot\.."
try {
    if (!(Test-Path ".env")) { Copy-Item .env.example .env }
    if (!(Test-Path "apps\api\.venv\Scripts\python.exe")) {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            py -3.12 -m venv apps/api/.venv
        } else { python -m venv apps/api/.venv }
        if ($LASTEXITCODE) { throw "venv failed" }
    }
    & .\apps\api\.venv\Scripts\python.exe -m pip install -e "./apps/api[dev]" -c apps/api/constraints.txt
    if ($LASTEXITCODE) { throw "API installation failed" }
    npm.cmd ci --prefix apps/web --no-audit --no-fund
    if ($LASTEXITCODE) { throw "Web installation failed" }
    Write-Host "Ready. Run .\scripts\start.ps1"
} finally { Pop-Location }
