# Liveroom Playout — start the app (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Error "venv missing - run .\scripts\setup.ps1 first"
}

$port = if ($env:LIVEROOM_PORT) { $env:LIVEROOM_PORT } else { "8080" }
$hostAddr = if ($env:LIVEROOM_HOST) { $env:LIVEROOM_HOST } else { "0.0.0.0" }
Write-Host "Liveroom Playout ->  http://localhost:$port   (API docs: /docs)"
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host $hostAddr --port $port
