# Scripts Guide

Folder ini berisi helper script untuk menjalankan service lokal dan Docker.

## API

- `start-api.ps1`
  - Entry point utama API.
  - Mode:
    - `local`: delegasi ke `run-local-api.ps1`
    - `docker`: delegasi ke `run-docker-api.ps1`
- `run-local-api.ps1`
  - Menjalankan FastAPI lokal via `uvicorn app.main:app`.
  - Cek konflik port sebelum start.
- `run-docker-api.ps1`
  - Build image dan run container API.

## Celery & Redis

- `start-redis.ps1`
  - Menjalankan Redis lokal (jika binary `redis-server` tersedia).
- `start-celery-worker.ps1`
  - Menjalankan Celery worker:
  - `celery -A app.workers.celery_app worker --pool=solo`
- `start-celery-beat.ps1`
  - Menjalankan Celery beat scheduler:
  - `celery -A app.workers.celery_app beat`

## Rekomendasi Pakai

Untuk development harian:
1. Redis (`start-redis.ps1`) atau Redis dari Docker.
2. Worker (`start-celery-worker.ps1`).
3. Beat (`start-celery-beat.ps1`) jika butuh schedule otomatis.
4. API (`start-api.ps1 -Mode local -Port 8001 -Reload`).
