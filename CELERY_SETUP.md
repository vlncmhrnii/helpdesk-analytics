# Redis + Celery Beat Setup Guide

## Overview
Architecture: **Redis broker** → **Celery worker** → **ETL pipeline** (hourly)

```
┌─────────────────┐
│  Celery Beat    │ Scheduler (setiap jam 00 menit)
└────────┬────────┘
         │
         ↓
    [QUEUE]
   ┌───────────┐
   │   Redis   │ Message broker
   └───────────┘
         ↑
         │
┌────────┴────────┐
│ Celery Worker   │ Process tasks
└─────────────────┘
         │
         ↓
    [ETL Pipeline]
   Refresh all source tables
   (productivity, behavior, growth, summaries)
```

## Files Created

### Configuration
- **`app/workers/celery_app.py`** - Celery app initialization dengan Redis broker
- **`app/workers/tasks.py`** - ETL task yang dijalankan berkala
- **`docker-compose.yml`** - Full stack: API + Postgres + Redis + Worker + Beat

### Scripts
- **`scripts/start-redis.ps1`** - Jalankan Redis lokal
- **`scripts/start-celery-worker.ps1`** - Jalankan Celery worker
- **`scripts/start-celery-beat.ps1`** - Jalankan Celery Beat scheduler

### Configuration
- **`.env`** - Updated dengan `REDIS_URL=redis://localhost:6379/0`

## Setup & Run

### Option 1: Docker Compose (Recommended)
```bash
docker-compose up -d
```
Ini akan start:
- PostgreSQL (5433)
- Redis (6379)
- FastAPI (8000)
- Celery Worker
- Celery Beat

Dan setelah 1 jam pertama, Beat akan trigger ETL otomatis setiap jam (00 menit).

### Option 2: Local Development
Terminal 1 - Redis:
```bash
.\scripts\start-redis.ps1
# Kalau tidak ada redis-server lokal, gunakan Docker:
# docker run -d -p 6379:6379 redis:7-alpine
```

Terminal 2 - Celery Worker:
```bash
.\scripts\start-celery-worker.ps1
```

Terminal 3 - Celery Beat:
```bash
.\scripts\start-celery-beat.ps1
```

Terminal 4 - FastAPI:
```bash
python -m uvicorn app.main:app --reload --port 8000
```

## Schedule Configuration

Di `app/workers/celery_app.py`:
```python
beat_schedule={
    "etl-refresh-hourly": {
        "task": "app.workers.tasks.run_etl_pipeline",
        "schedule": crontab(minute=0),  # Setiap jam pada menit 00
    },
}
```

Untuk mengubah jadwal (misal setiap 30 menit), ubah:
```python
"schedule": crontab(minute="*/30"),  # Setiap 30 menit
```

Atau setiap hari jam 8 pagi:
```python
"schedule": crontab(hour=8, minute=0),  # Setiap hari jam 08:00
```

## Manual Task Trigger (Testing)

```python
from app.workers.celery_app import app
from app.workers.tasks import run_etl_pipeline

# Trigger synchronously (blocking)
result = run_etl_pipeline.apply()
print(result.get())

# Trigger asynchronously (non-blocking)
async_result = run_etl_pipeline.apply_async()
print(f"Task ID: {async_result.id}")
print(f"Status: {async_result.state}")  # PENDING, PROGRESS, SUCCESS, etc
print(f"Result: {async_result.get(timeout=300)}")  # Tunggu hasil
```

## Monitoring

### Redis
```bash
redis-cli
> PING
> KEYS *
> INFO
```

### Celery Tasks
```bash
celery -A app.workers.celery_app inspect active
celery -A app.workers.celery_app inspect scheduled
celery -A app.workers.celery_app purge  # Clear queue
```

### Logs
- Worker logs: lihat terminal di mana `start-celery-worker.ps1` jalan
- Beat logs: lihat terminal di mana `start-celery-beat.ps1` jalan
- Task output: terlihat di logs, atau di task result backend (Redis)

## Data Sources (Future Enhancement)

Task `run_etl_pipeline()` sekarang mendukung refactoring untuk berbagai sumber:
- JSON: `load_json()` (sudah implemented)
- CSV: Bisa tambah ke `etl/extract/csv_loader.py`
- API: Bisa tambah ke `etl/extract/api_loader.py`
- SQL: Bisa query langsung di task

Untuk tambah sumber baru, edit `app/workers/tasks.py` bagian `# Tahap Extract`.

## Troubleshooting

### Redis tidak konek
```
Error: ConnectionError connection refused
```
Solusi:
- Pastikan Redis jalan: `redis-cli ping` → harus return `PONG`
- Check `.env` REDIS_URL
- Kalau using Docker: `docker ps | grep redis`

### Beat tidak trigger task
```
No tasks to schedule; waiting for something to change...
```
- Normalnya, beat hanya print saat ada jadwal
- Check apakah worker jalan (terminal terpisah)
- Check `REDIS_URL` di `.env`

### Task execution error
- Check worker logs untuk error detail
- Pastikan PostgreSQL jalan
- Pastikan `data/` folder ada dengan JSON files

## Next Steps

1. Implement CSV loader di `etl/extract/csv_loader.py`
2. Implement API loader di `etl/extract/api_loader.py`
3. Add fallback data sources ke `app/workers/tasks.py`
4. Add task retry logic dan error handling
5. Setup Flower (Celery monitoring UI) untuk production
