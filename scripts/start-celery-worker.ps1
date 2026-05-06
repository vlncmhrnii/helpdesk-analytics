#!/usr/bin/env pwsh
# ==============================================
# Jalankan Celery Worker + Beat secara lokal
# Memerlukan Redis running di localhost:6379
# ==============================================

# Set environment variables
$env:PYTHONUNBUFFERED = "1"
$env:DB_HOST = "localhost"
$env:DB_PORT = "5433"
$env:DB_NAME = "helpdesk_analytics"
$env:DB_USER = "helpdesk"
$env:DB_PASSWORD = "helpdesk123"
$env:REDIS_URL = "redis://localhost:6379/0"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "======================================" -ForegroundColor Cyan
Write-Host "Starting Celery Worker (solo pool for Windows)" -ForegroundColor Green
Write-Host "======================================" -ForegroundColor Cyan

& .\venv\Scripts\celery.exe -A app.workers.celery_app worker --loglevel=info --pool=solo
