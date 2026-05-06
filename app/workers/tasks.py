"""Task ETL yang dijalankan Celery worker."""

import hashlib
import json
import os
from datetime import datetime
from uuid import uuid4
import psycopg2
from requests import RequestException

from etl.extract.api_loader import load_api
from etl.extract.csv_loader import load_csv
from etl.extract.json_loader import load_json
from etl.extract.sql_loader import load_sql
from etl.load.postgres_loader import (
    drop_legacy_analytics_tables,
    ensure_analytics_tables,
    insert_etl_run_history,
    get_connection,
    truncate_tables,
    write_raw_records,
    write_many,
)
from app.workers.celery_app import app
import polars as pl
from etl.transform.cleaning import clean_data
from etl.transform.metrics import add_metrics


def _is_truthy(value: str | None) -> bool:
    """Konversi env var string ke boolean sederhana."""
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


# Default: log ringkas agar output worker tidak terlalu panjang.
ETL_VERBOSE_LOGS = _is_truthy(os.getenv("ETL_VERBOSE_LOGS", "false"))
# Aktifkan penyimpanan raw untuk audit/reprocess by default.
ETL_PERSIST_RAW = _is_truthy(os.getenv("ETL_PERSIST_RAW", "true"))


def print_section(title, df):
    """Print dataframe dengan header agar log mudah dibaca."""
    if not ETL_VERBOSE_LOGS:
        return
    print(f"\n{'=' * 20} {title} {'=' * 20}")
    print(df)


def _parse_env_list(key: str, default: str = "") -> list[str]:
    """Ambil env list berbentuk CSV string, lalu pecah jadi list."""
    # Banyak source di project ini dikonfigurasi lewat environment variable
    # seperti `JSON_TICKET_PATHS=a.json,b.json`. Helper ini membuat task tetap
    # fleksibel tanpa perlu hardcode daftar source di dalam kode.
    raw = os.getenv(key, default)
    if raw is None:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _normalize_records(records) -> list[dict]:
    """Normalisasi agar loader selalu menghasilkan list of dict."""
    # Celery tidak peduli bentuk data internal kita, tetapi pipeline transform
    # di bawah akan jauh lebih sederhana bila seluruh loader menyuplai format
    # yang seragam. Fungsi ini menjadi "gerbang kontrak data" antar loader.
    if records is None:
        return []
    if isinstance(records, list):
        return [record for record in records if isinstance(record, dict)]
    if isinstance(records, dict):
        return [records]
    return []


def _hash_records(records: list[dict]) -> str:
    """Hash stabil untuk mendeteksi perubahan isi source."""
    normalized_records = [record for record in records if isinstance(record, dict)]
    serialized = json.dumps(normalized_records, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _get_last_source_hashes() -> dict[str, str | None]:
    """Ambil hash source dari run terakhir agar perubahan bisa ditandai."""
    sql = """
        SELECT ticket_source_hash, user_source_hash
        FROM analytics.etl_run_history
        WHERE ticket_source_hash IS NOT NULL OR user_source_hash IS NOT NULL
        ORDER BY COALESCE(ended_at, started_at) DESC, created_at DESC
        LIMIT 1
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()

    if not row:
        return {"ticket_source_hash": None, "user_source_hash": None}

    return {"ticket_source_hash": row[0], "user_source_hash": row[1]}


def _load_sources(entity: str, defaults: dict[str, str]) -> tuple[list[dict], dict]:
    """Load data dari JSON/CSV/API/SQL untuk satu entitas (ticket/user)."""
    # `stats` dipakai bukan hanya untuk logging, tetapi juga untuk membantu
    # observability. Saat ada selisih data, kita bisa cepat tahu sumber mana
    # yang menyumbang record paling banyak atau yang gagal terambil.
    stats = {"json": 0, "csv": 0, "api": 0, "sql": 0}
    all_records: list[dict] = []

    json_paths = _parse_env_list(f"JSON_{entity}_PATHS", defaults["json"])
    for json_path in json_paths:
        try:
            # Setiap source dibungkus `try/except` sendiri agar kegagalan satu
            # endpoint/file tidak otomatis menggagalkan seluruh proses extract.
            # Ini berguna ketika sumber data bersifat opsional atau tingkat
            # availabilitasnya berbeda-beda.
            records = _normalize_records(load_json(json_path))
            all_records.extend(records)
            stats["json"] += len(records)
            print(f"[Extract][{entity.title()}][JSON] {json_path}: {len(records)} rows")
        except Exception as error:
            print(f"[Warn][{entity.title()}][JSON] {json_path} gagal dimuat: {error}")

    csv_paths = _parse_env_list(f"CSV_{entity}_PATHS", "")
    for csv_path in csv_paths:
        try:
            records = _normalize_records(load_csv(csv_path))
            all_records.extend(records)
            stats["csv"] += len(records)
            print(f"[Extract][{entity.title()}][CSV] {csv_path}: {len(records)} rows")
        except Exception as error:
            print(f"[Warn][{entity.title()}][CSV] {csv_path} gagal dimuat: {error}")

    api_urls = _parse_env_list(f"API_{entity}_URLS", "")
    for api_url in api_urls:
        try:
            timeout = int(os.getenv("API_TIMEOUT_SECONDS", "30"))
            records = _normalize_records(load_api(api_url, timeout=timeout))
            all_records.extend(records)
            stats["api"] += len(records)
            print(f"[Extract][{entity.title()}][API] {api_url}: {len(records)} rows")
        except Exception as error:
            print(f"[Warn][{entity.title()}][API] {api_url} gagal dimuat: {error}")

    sql_query = os.getenv(f"SQL_{entity}_QUERY", "").strip()
    if sql_query:
        try:
            records = _normalize_records(load_sql(sql_query))
            all_records.extend(records)
            stats["sql"] += len(records)
            print(f"[Extract][{entity.title()}][SQL] query loaded: {len(records)} rows")
        except Exception as error:
            print(f"[Warn][{entity.title()}][SQL] query gagal dijalankan: {error}")

    return all_records, stats


def _load_ticket_sources() -> tuple[list[dict], dict]:
    """Load semua source untuk data ticket."""
    return _load_sources("TICKET", {"json": "data/log_activity_helpdesk.json"})


def _load_user_sources() -> tuple[list[dict], dict]:
    """Load semua source untuk data user/helpdesk."""
    return _load_sources("USER", {"json": "data/petugas.json"})


def _prepare_ticket_dataframe(records: list[dict]) -> pl.DataFrame:
    """Validasi dan normalisasi data ticket sebelum join."""
    if not records:
        raise ValueError("Data ticket dari semua source kosong")

    # Polars DataFrame menjadi fondasi transformasi karena operasi kolomernya
    # cepat dan ekspresif untuk workload ETL seperti join, aggregate, dan cast.
    df_ticket = pl.DataFrame(records)

    if "petugas" not in df_ticket.columns and "user_id" in df_ticket.columns:
        # Sebagian source mungkin sudah memakai `user_id`, sebagian lain masih
        # memakai nama lama `petugas`. Kita samakan agar langkah berikutnya
        # cukup berasumsi satu kunci relasi yang konsisten.
        df_ticket = df_ticket.with_columns(pl.col("user_id").cast(pl.Utf8, strict=False).alias("petugas"))

    if "petugas" not in df_ticket.columns:
        raise ValueError("Kolom 'petugas' atau 'user_id' wajib ada pada data ticket")

    # Nilai join dinormalisasi ke lowercase dan dihilangkan dash-nya supaya
    # mismatch format antar source (mis. `HD-01` vs `hd01`) tidak membuat join
    # gagal diam-diam dan menghasilkan banyak baris user kosong.
    return df_ticket.with_columns(
        pl.col("petugas")
        .cast(pl.Utf8)
        .str.to_lowercase()
        .str.replace_all("-", "")
        .alias("user_id")
    )


def _prepare_user_dataframe(records: list[dict]) -> pl.DataFrame:
    """Validasi dan normalisasi data user/helpdesk sebelum join."""
    if not records:
        raise ValueError("Data user dari semua source kosong")

    df_user = pl.DataFrame(records)

    if "id_petugas" not in df_user.columns and "user_id" in df_user.columns:
        df_user = df_user.with_columns(pl.col("user_id").cast(pl.Utf8, strict=False).alias("id_petugas"))

    if "nama" not in df_user.columns and "name" in df_user.columns:
        df_user = df_user.with_columns(pl.col("name").cast(pl.Utf8, strict=False).alias("nama"))

    if "id_petugas" not in df_user.columns:
        raise ValueError("Kolom 'id_petugas' atau 'user_id' wajib ada pada data user")

    # Mirip seperti ticket, key user juga dinormalisasi agar operasi join
    # benar-benar membandingkan nilai identitas, bukan variasi formatting.
    df_user = df_user.with_columns(
        pl.col("id_petugas")
        .cast(pl.Utf8)
        .str.to_lowercase()
        .str.replace_all("-", "")
        .alias("user_id")
    )

    if "nama" in df_user.columns:
        df_user = df_user.rename({"nama": "name"})

    if "position" not in df_user.columns:
        # Kita isi default agar downstream aggregation selalu punya dimensi
        # `position`, walau source user minimalis.
        df_user = df_user.with_columns(pl.lit("helpdesk").alias("position"))

    return df_user


@app.task(
    name="app.workers.tasks.run_etl_pipeline",
    bind=True,
    # `autoretry_for` memberi tahu Celery bahwa error tertentu sebaiknya tidak
    # langsung dianggap final. Untuk ETL, gangguan jaringan/database sering
    # bersifat sementara, jadi retry otomatis jauh lebih praktis.
    autoretry_for=(psycopg2.OperationalError, RequestException, TimeoutError),
    # Backoff membuat delay retry makin panjang tiap percobaan sehingga service
    # yang sedang bermasalah punya waktu pulih dan kita tidak membanjiri sistem
    # dengan retry agresif.
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def run_etl_pipeline(_self):
    """Pipeline ETL utama: extract, transform, lalu load ke tabel analytics."""
    # `run_id` unik penting untuk korelasi log, debugging, dan pencatatan
    # histori eksekusi. Satu pemanggilan task = satu run_id.
    run_id = str(uuid4())
    start_time = datetime.now()

    try:
        # ========== LOG START ==========
        print(f"\n[{start_time.isoformat()}] ETL Pipeline START")

        # EXTRACT dari semua source yang aktif.
        ticket_records, ticket_stats = _load_ticket_sources()
        user_records, user_stats = _load_user_sources()

        # Pastikan schema history tersedia sebelum kita baca hash run terakhir.
        ensure_analytics_tables()

        ticket_source_hash = _hash_records(ticket_records)
        user_source_hash = _hash_records(user_records)
        previous_hashes = _get_last_source_hashes()
        ticket_changed = previous_hashes["ticket_source_hash"] != ticket_source_hash
        user_changed = previous_hashes["user_source_hash"] != user_source_hash

        # Tampilkan summary Extract (untuk monitoring)
        print(
            "[Extract][Ticket] total rows="
            f"{len(ticket_records)} (json={ticket_stats['json']}, csv={ticket_stats['csv']}, "
            f"api={ticket_stats['api']}, sql={ticket_stats['sql']})"
        )
        print(
            "[Extract][User] total rows="
            f"{len(user_records)} (json={user_stats['json']}, csv={user_stats['csv']}, "
            f"api={user_stats['api']}, sql={user_stats['sql']})"
        )
        print(
            f"[SourceUpdate] ticket changed={str(ticket_changed).lower()} hash={ticket_source_hash[:10]}... "
            f"user changed={str(user_changed).lower()} hash={user_source_hash[:10]}..."
        )

        if ETL_PERSIST_RAW:
            # Raw disimpan sebagai snapshot terbaru, bukan riwayat per run.
            # Jadi setiap ETL baru, tabel raw dikosongkan dulu agar jumlah
            # record tetap mengikuti source file saat ini.
            truncate_tables([
                "raw.ticket_raw",
                "raw.petugas_raw",
            ])

            saved_ticket_raw = write_raw_records(
                table_name="raw.ticket_raw",
                run_id=run_id,
                source_name="etl.ticket",
                records=ticket_records,
                key_field="id_masalah",
                key_column="ticket_id",
            )
            saved_petugas_raw = write_raw_records(
                table_name="raw.petugas_raw",
                run_id=run_id,
                source_name="etl.petugas",
                records=user_records,
                key_field="id_petugas",
                key_column="petugas_id",
            )
            print(f"[Raw] saved ticket={saved_ticket_raw} petugas={saved_petugas_raw} run_id={run_id}")

        # VALIDATE + PREP agar schema konsisten.
        df_ticket = _prepare_ticket_dataframe(ticket_records)
        df_user = _prepare_user_dataframe(user_records)

        # TRANSFORM: gabungkan ticket + user.
        # Join left dipilih karena ticket adalah fakta utama yang ingin kita
        # analisis. Jika data user ada yang hilang, kita tetap ingin ticket-nya
        # diproses, bukan ikut hilang karena inner join.
        df = df_ticket.join(df_user, on="user_id", how="left")

        # Alias kolom legacy agar kompatibel dengan modul cleaning/metrics.
        if "tgl_diterima" in df.columns and "created_at" not in df.columns:
            df = df.with_columns(pl.col("tgl_diterima").alias("created_at"))
        if "tgl_selesai" in df.columns and "resolved_at" not in df.columns:
            df = df.with_columns(pl.col("tgl_selesai").alias("resolved_at"))
        if "waktu_tanggap" in df.columns and "first_response_at" not in df.columns:
            df = df.with_columns(pl.col("tgl_diterima").alias("first_response_at"))

        # Dua fungsi ini menangani transformasi domain:
        # `clean_data`   -> membersihkan tipe/format/null/value janggal.
        # `add_metrics`  -> menurunkan kolom analitik seperti durasi response,
        #                   status SLA, dan bobot performa.
        df = clean_data(df)
        df = add_metrics(df)

        # AGGREGATE ke 4 perspektif API.
        # Kita pecah hasil akhir menjadi beberapa summary table agar API baca
        # data yang sudah siap pakai, bukan menghitung ulang agregasi berat
        # setiap request masuk.
        df_resolved = df.filter(pl.col("resolved_at").is_not_null())

        ticket_daily = (
            df.group_by(["ticket_date"])
            .agg(pl.len().alias("daily_ticket"))
            .sort("ticket_date")
        )

        ticket_daily_helpdesk = (
            df.group_by(["user_id", "name", "position", "ticket_date"])
            .agg(pl.len().alias("daily_ticket"))
            .sort(["ticket_date", "name"])
        )

        productivity_daily = (
            df_resolved.group_by(["user_id", "name", "position", "ticket_date"]).agg([
                pl.len().alias("total_ticket"),
                pl.sum("response_time").alias("response_time_sum"),
                pl.sum("resolution_time").alias("resolution_time_sum"),
                pl.sum("is_completed").alias("sla_met_count"),
                pl.sum("weighted_ticket").alias("weighted_ticket"),
                pl.sum("weighted_completed").alias("weighted_completed_sum"),
            ])
        )

        behavior_hourly = (
            df.filter(pl.col("behavior_date").is_not_null() & pl.col("behavior_hour").is_not_null())
            .group_by(["user_id", "name", "position", "behavior_date", "behavior_hour"])
            .agg(pl.len().alias("ticket_per_hour"))
            .rename({"behavior_date": "ticket_date", "behavior_hour": "ticket_hour"})
        )

        # LOAD ke tabel analytics.
        # Bagian load memakai pola "rebuild summary tables":
        # 1. pastikan skema ada,
        # 2. kosongkan tabel summary,
        # 3. tulis ulang hasil agregasi terbaru.
        #
        # Pendekatan ini cocok jika volume masih masuk akal dan kita ingin hasil
        # tabel selalu menjadi snapshot terkini yang konsisten.
        drop_legacy_analytics_tables()
        truncate_tables([
            "analytics.productivity_daily_summary",
            "analytics.behavior_hourly_summary",
            "analytics.ticket_daily_summary",
            "analytics.ticket_daily_helpdesk_summary",
        ])

        write_many({
            "analytics.productivity_daily_summary": productivity_daily.select([
                "user_id",
                "name",
                "position",
                "ticket_date",
                "total_ticket",
                "response_time_sum",
                "resolution_time_sum",
                "sla_met_count",
                "weighted_ticket",
                "weighted_completed_sum",
            ]),
            
            "analytics.behavior_hourly_summary": behavior_hourly.select([
                "user_id",
                "name",
                "position",
                "ticket_date",
                "ticket_hour",
                "ticket_per_hour",
            ]),
            
            "analytics.ticket_daily_summary": ticket_daily.select([
                "ticket_date",
                "daily_ticket",
            ]),
            
            "analytics.ticket_daily_helpdesk_summary": ticket_daily_helpdesk.select([
                "user_id",
                "name",
                "position",
                "ticket_date",
                "daily_ticket",
            ]),
        })

        # Detail DataFrame hanya ditampilkan saat mode verbose aktif.
        print_section("PRODUCTIVITY SOURCE - DAILY (FOR DATE RANGE)", productivity_daily)
        print_section("BEHAVIOR SOURCE - HOURLY", behavior_hourly)
        print_section("GROWTH SOURCE - DAILY TICKET COUNT", ticket_daily)
        print_section("SUMMARIES SOURCE - DAILY TICKET PER HELPDESK", ticket_daily_helpdesk)

        # Ringkasan run agar log tetap singkat tapi informatif.
        print(
            "[Summary] "
            f"productivity={len(productivity_daily)} behavior={len(behavior_hourly)} "
            f"growth={len(ticket_daily)} summaries={len(ticket_daily_helpdesk)}"
        )

        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        print(f"\n[{end_time.isoformat()}] ETL Pipeline SUCCESS (duration: {duration:.2f}s)\n")

        result_payload = {
            "run_id": run_id,
            "status": "success",
            "timestamp": end_time.isoformat(),
            "duration_seconds": duration,
            "rows_ticket_raw": len(ticket_records),
            "rows_user_raw": len(user_records),
            "rows_productivity": len(productivity_daily),
            "rows_behavior": len(behavior_hourly),
            "rows_growth": len(ticket_daily),
            "rows_summaries": len(ticket_daily_helpdesk),
        }

        try:
            # Menyimpan histori run penting karena status task Celery di backend
            # biasanya tidak ideal untuk analisis bisnis jangka panjang. Tabel
            # histori internal memberi audit trail yang lebih stabil.
            insert_etl_run_history(
                {
                    "run_id": run_id,
                    "status": "success",
                    "started_at": start_time,
                    "ended_at": end_time,
                    "duration_seconds": duration,
                    "ticket_source_rows": len(ticket_records),
                    "user_source_rows": len(user_records),
                    "ticket_source_hash": ticket_source_hash,
                    "user_source_hash": user_source_hash,
                    "rows_ticket_raw": len(ticket_records),
                    "rows_user_raw": len(user_records),
                    "rows_productivity": len(productivity_daily),
                    "rows_behavior": len(behavior_hourly),
                    "rows_growth": len(ticket_daily),
                    "rows_summaries": len(ticket_daily_helpdesk),
                    "error_message": None,
                }
            )
        except Exception as history_error:
            print(f"[Warn][ETL-History] gagal simpan run history: {history_error}")

        return result_payload

    except Exception as exc:
        # Error tetap di-raise ulang agar Celery menandai task sebagai FAILED
        # (atau memicu retry otomatis bila jenis error termasuk `autoretry_for`).
        # Tanpa `raise`, kegagalan bisa tampak seperti sukses di sisi Celery.
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        print(f"\n[{end_time.isoformat()}] ETL Pipeline FAILED: {str(exc)}\n")

        try:
            insert_etl_run_history(
                {
                    "run_id": run_id,
                    "status": "failed",
                    "started_at": start_time,
                    "ended_at": end_time,
                    "duration_seconds": duration,
                    "ticket_source_rows": len(ticket_records),
                    "user_source_rows": len(user_records),
                    "ticket_source_hash": ticket_source_hash,
                    "user_source_hash": user_source_hash,
                    "rows_ticket_raw": None,
                    "rows_user_raw": None,
                    "rows_productivity": None,
                    "rows_behavior": None,
                    "rows_growth": None,
                    "rows_summaries": None,
                    "error_message": str(exc),
                }
            )
        except Exception as history_error:
            print(f"[Warn][ETL-History] gagal simpan run history: {history_error}")

        raise
