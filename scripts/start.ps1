param([switch]$Configured, [switch]$Production)
$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\.."
$api = $null
$oldOffline = $env:PAPERQA_OFFLINE
try {
    if (!(Test-Path "apps\api\.venv\Scripts\python.exe") -or !(Test-Path "apps\web\node_modules\next")) {
        throw "Run scripts\setup.ps1 first"
    }
    foreach ($port in 3000,8000) {
        if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
            throw "Port $port is in use"
        }
    }
    if ($Configured) { $env:PAPERQA_OFFLINE = "0" } else { $env:PAPERQA_OFFLINE = "1" }
    $api = Start-Process -FilePath (Resolve-Path "apps\api\.venv\Scripts\python.exe").Path -WorkingDirectory (Resolve-Path "apps\api").Path -WindowStyle Hidden -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -PassThru
    $ready = $false
    for ($i = 0; $i -lt 45; $i++) {
        if ($api.HasExited) { throw "API startup failed. Run uvicorn directly for details." }
        try { $ready = (Invoke-RestMethod http://127.0.0.1:8000/health -TimeoutSec 2).status -eq 'ok' } catch {}
        if ($ready) { break }
        Start-Sleep -Seconds 1
    }
    if (!$ready) { throw "API health check timed out" }
    Write-Host "Open http://127.0.0.1:3000 - Ctrl+C to stop"
    $task = if ($Production) { "start" } else { "dev" }
    npm.cmd --prefix apps/web run $task -- --hostname 127.0.0.1 --port 3000
    if ($LASTEXITCODE) { throw "Web startup failed" }
} finally {
    if ($api -and !$api.HasExited) { if ($PSVersionTable.PSVersion.Major -ge 7) { $api.Kill($true) }
        else {
            Get-CimInstance Win32_Process -Filter "ParentProcessId=$($api.Id)" |
                Where-Object { $_.Name -eq "python.exe" } |
                ForEach-Object { Stop-Process -Id $_.ProcessId }
            if (!$api.HasExited) { $api.Kill() }
        } }
    $env:PAPERQA_OFFLINE = $oldOffline
    Pop-Location
}
