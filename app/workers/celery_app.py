"""Konfigurasi Celery app, broker Redis, dan jadwal Celery Beat."""

import os

from celery import Celery
from celery.schedules import crontab
from dotenv import load_dotenv

# Memuat variabel environment dari file .env lebih awal agar saat objek Celery
# dibuat, seluruh konfigurasi seperti URL Redis sudah tersedia. Ini penting
# karena Celery akan langsung memakai nilai broker/backend ketika app
# diinisialisasi.
load_dotenv()

# Celery convention: gunakan variabel standar bila tersedia, lalu fallback ke
# REDIS_URL agar tetap kompatibel dengan konfigurasi lama.
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", os.getenv("REDIS_URL", "redis://localhost:6379/0"))
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)

# Objek `app` adalah pusat dari seluruh ekosistem Celery di project ini.
# Semua worker, beat scheduler, dan decorator `@app.task` akan mengacu ke objek
# ini. Nama "helpdesk_analytics" berfungsi sebagai identitas logis aplikasi
# Celery, bukan nama file Python.
app = Celery(
    "helpdesk_analytics",
    broker=CELERY_BROKER_URL,
    backend=CELERY_RESULT_BACKEND,
)

# Result backend expiration (prevent indefinite growth in Redis)
RESULT_EXPIRES = int(os.getenv("CELERY_RESULT_EXPIRES", "3600"))

app.conf.update(
    # Timezone menentukan bagaimana Celery membaca jadwal periodik dan
    # timestamp internal. Karena ETL bisnis ini mengikuti waktu Indonesia
    # Barat, kita pakai Asia/Jakarta agar `crontab(minute=0)` benar-benar
    # dieksekusi pada awal jam lokal, bukan UTC.
    timezone="Asia/Jakarta",
    # Gunakan JSON agar payload task aman dan mudah dilacak.
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    # Saat worker start dan Redis belum siap, Celery akan mencoba koneksi ulang
    # alih-alih langsung crash. Ini berguna pada environment Docker/compose
    # saat service startup order belum stabil.
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    # `prefetch=1` membuat tiap worker process mengambil satu task dulu,
    # mengerjakannya, baru meminta task berikutnya. Ini membantu fairness dan
    # mencegah satu worker "menimbun" banyak task ETL yang durasinya panjang.
    worker_prefetch_multiplier=1,
    # `acks_late=True` berarti acknowledgement ke broker dikirim SETELAH task
    # selesai. Jadi jika worker mati di tengah jalan, task dianggap belum
    # selesai dan dapat dikirim ulang. Ini lebih aman untuk job ETL penting.
    task_acks_late=True,
    # Jika process worker hilang secara tidak normal, task yang sedang dikerjakan
    # akan ditolak dan dikembalikan ke antrean, bukan dianggap sukses diam-diam.
    task_reject_on_worker_lost=True,
    # Soft time limit memberi sinyal bahwa task sebaiknya segera berhenti,
    # sedangkan hard time limit memaksa Celery menghentikan task bila melewati
    # batas mutlak. Pola ini membantu kita punya ruang cleanup sebelum kill.
    task_time_limit=60 * 15,
    task_soft_time_limit=60 * 14,
    # Nilai retry default di level app akan dipakai bila task tidak override.
    # Di file tasks.py ada konfigurasi retry spesifik pada task ETL, tetapi
    # default global ini tetap berguna sebagai baseline untuk task lain.
    task_default_retry_delay=60,
    task_max_retries=3,
    result_expires=RESULT_EXPIRES,
    beat_schedule={
        "etl-refresh-every-minute": {
            "task": "app.workers.tasks.run_etl_pipeline",
            # Celery Beat bertindak sebagai "penjadwal". Beat tidak menjalankan
            # task sendiri; ia hanya mengirim pesan ke broker pada jadwal yang
            # cocok. Worker-lah yang nanti benar-benar mengeksekusi task.
            #
            # `crontab(minute="*")` artinya setiap 1 menit.
            # Ini cocok untuk mode uji coba agar perubahan data cepat terlihat.
            "schedule": crontab(minute="*/5"),
        },
    },
)

# Autodiscover akan mencari modul `tasks.py` di package `app.workers`, lalu
# mendaftarkan semua task yang didekorasi `@app.task`. Dengan ini kita tidak
# perlu import task satu per satu secara manual di file konfigurasi.
app.autodiscover_tasks(["app.workers"])

if __name__ == "__main__":
    # Memungkinkan file ini dijalankan langsung sebagai entrypoint Celery,
    # walau pada praktiknya biasanya worker dijalankan lewat CLI:
    # `celery -A app.workers.celery_app worker -B --loglevel=info`
    app.start()
