# Helpdesk Analytics

Refactor struktur proyek mengikuti praktik umum Python + FastAPI + Celery.

## Struktur Utama

```text
app/
  main.py                 # FastAPI entrypoint
  api/
    auth/                 # auth model, dependency, utils, signature
    routes/               # endpoint API
  workers/
    celery_app.py         # Celery app config
    tasks.py              # task ETL utama
  migrations/
    migrate.py            # migration helper

etl/
  extract/                # data extract (json/csv/api/sql)
  transform/              # cleaning + metrics + aggregation
  load/                   # writer ke PostgreSQL

scripts/
  start-api.ps1
  start-celery-worker.ps1
  start-celery-beat.ps1
  start-redis.ps1
```

## Menjalankan API (Local)

```powershell
.\scripts\start-api.ps1 -Mode local -Port 8001 -Reload
```

## Menjalankan Celery (Local)

```powershell
.\scripts\start-redis.ps1
.\scripts\start-celery-worker.ps1
.\scripts\start-celery-beat.ps1
```

## Menjalankan dengan Docker

```powershell
.\scripts\start-api.ps1 -Mode docker -Port 8000
```

atau

```powershell
docker compose up -d
```

## Entry Points Penting

- FastAPI app: `app.main:app`
- Celery app: `app.workers.celery_app`
- Celery task utama: `app.workers.tasks.run_etl_pipeline`

## Catatan

- Inisialisasi tabel auth dijalankan saat FastAPI startup, bukan saat module import.
- Sumber data default ETL:
  - `data/log_activity_helpdesk.json`
  - `data/petugas.json`
- Untuk login dari Swagger UI `/docs`, gunakan flow OAuth2 password di endpoint `/api/auth/token`.
- Endpoint `/api/auth/login` tetap tersedia untuk login berbasis JSON body.
