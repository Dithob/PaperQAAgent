$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\.."
try {
    if (Test-Path "apps\api\.venv\Scripts\python.exe") {
        & .\apps\api\.venv\Scripts\python.exe -c "import sys; print(sys.version); assert sys.version_info >= (3,11)"
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        py -3.12 -c "import sys; print(sys.version)"
    } else {
        python -c "import sys; print(sys.version); assert sys.version_info >= (3,11)"
    }
    if ($LASTEXITCODE) { throw "Install Python 3.12 or create apps/api/.venv with Python 3.11+" }
    node -e "const [a,b]=process.versions.node.split('.').map(Number);console.log(process.version);if(a<22||(a===22&&b<13))process.exit(1)"
    if ($LASTEXITCODE) { throw "Node 22.13+ required" }
    npm.cmd --version
    if ($LASTEXITCODE) { throw "npm required" }
} finally { Pop-Location }
