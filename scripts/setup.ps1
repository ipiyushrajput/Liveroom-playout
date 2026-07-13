# Liveroom Playout — one-time setup (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "== checking prerequisites"
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "python not found - install Python 3.10+ from python.org (check 'Add to PATH')"
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Error "node not found - install Node.js 18+ from nodejs.org"
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Warning "ffmpeg not on PATH. Install with:  winget install Gyan.FFmpeg   (then reopen the terminal)"
}

Write-Host "== python venv + backend deps"
python -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip -q
& ".\.venv\Scripts\pip.exe" install -r backend\requirements.txt -q

Write-Host "== frontend deps + build"
Push-Location frontend
npm install --no-fund --no-audit
npm run build
Pop-Location

Write-Host ""
Write-Host "Setup complete. Start the app with:  .\scripts\start.ps1"
