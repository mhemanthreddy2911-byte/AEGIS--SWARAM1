# AEGIS-SWARM one-command local startup (Windows PowerShell) — SQLite fallback, no Docker needed
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path backend\aegis.db)) { Write-Host "First run: seeding database on backend start..." }
Start-Process powershell -ArgumentList "-NoExit","-Command","cd backend; pip install -r requirements.txt; uvicorn app.main:app --reload --port 8000" -WindowStyle Normal
Start-Sleep -Seconds 3
if (Test-Path frontend\node_modules) { Start-Process powershell -ArgumentList "-NoExit","-Command","cd frontend; npm run dev" }
else { Write-Host "WARNING: frontend\node_modules missing (Node.js required). Run: cd frontend; npm install; npm run dev" }
Write-Host "Backend: http://localhost:8000/docs   Frontend: http://localhost:3000"
