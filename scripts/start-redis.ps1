#!/usr/bin/env pwsh
# ==============================================
# Jalankan Redis Server secara lokal
# Diperlukan untuk menjadi Celery broker
# ==============================================

Write-Host "======================================" -ForegroundColor Cyan
Write-Host "Checking Redis Installation" -ForegroundColor Green
Write-Host "======================================" -ForegroundColor Cyan

# Cek apakah redis-server ada di PATH
$redisCmd = Get-Command redis-server -ErrorAction SilentlyContinue
if (-not $redisCmd) {
    Write-Host "ERROR: redis-server tidak ditemukan di PATH" -ForegroundColor Red
    Write-Host "Tolong install Redis dari: https://github.com/microsoftarchive/redis/releases" -ForegroundColor Yellow
    Write-Host "Atau gunakan Docker:" -ForegroundColor Yellow
    Write-Host "  docker run -d -p 6379:6379 redis:7-alpine" -ForegroundColor Yellow
    exit 1
}

Write-Host "Redis found: $($redisCmd.Source)" -ForegroundColor Green
Write-Host ""
Write-Host "Starting Redis Server on localhost:6379" -ForegroundColor Cyan
Write-Host "======================================" -ForegroundColor Cyan

& redis-server --port 6379 --appendonly yes
