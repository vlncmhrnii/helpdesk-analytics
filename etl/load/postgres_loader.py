# Tools untuk bantu penulisan tipe data biar lebih modern & aman
from __future__ import annotations

import hashlib
import json
import os
from typing import Iterable

# library buat koneksi ke PostgreSQL
import psycopg2
# versi lebih cepat buat insert banyak data sekaligus
from psycopg2.extras import Json, execute_values
import polars as pl


def ensure_analytics_tables() -> None:
    # Fungsi ini dipakai untuk menyiapkan struktur database (schema + tabel) dari awal.
    ddl_statements = [
        "CREATE SCHEMA IF NOT EXISTS analytics;",
        "CREATE SCHEMA IF NOT EXISTS raw;",
        """
        CREATE TABLE IF NOT EXISTS raw.ticket_raw (
            id BIGSERIAL PRIMARY KEY,
            run_id TEXT NOT NULL,
            source_name TEXT NOT NULL,
            ticket_id TEXT,
            payload JSONB NOT NULL,
            payload_hash TEXT NOT NULL,
            ingested_at TIMESTAMP DEFAULT NOW(),
            UNIQUE (run_id, payload_hash)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS raw.petugas_raw (
            id BIGSERIAL PRIMARY KEY,
            run_id TEXT NOT NULL,
            source_name TEXT NOT NULL,
            petugas_id TEXT,
            payload JSONB NOT NULL,
            payload_hash TEXT NOT NULL,
            ingested_at TIMESTAMP DEFAULT NOW(),
            UNIQUE (run_id, payload_hash)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.productivity_daily_summary (
            user_id TEXT,
            name TEXT,
            position TEXT,
            ticket_date DATE,
            total_ticket INTEGER,
            response_time_sum DOUBLE PRECISION,
            resolution_time_sum DOUBLE PRECISION,
            sla_met_count INTEGER,
            weighted_ticket INTEGER,
            weighted_completed_sum DOUBLE PRECISION,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.behavior_hourly_summary (
            user_id TEXT,
            name TEXT,
            position TEXT,
            ticket_date DATE,
            ticket_hour INTEGER,
            ticket_per_hour INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.ticket_daily_summary (
            ticket_date DATE,
            daily_ticket INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.ticket_daily_helpdesk_summary (
            user_id TEXT,
            name TEXT,
            position TEXT,
            ticket_date DATE,
            daily_ticket INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.etl_run_history (
            run_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            started_at TIMESTAMP NOT NULL,
            ended_at TIMESTAMP,
            duration_seconds DOUBLE PRECISION,
            ticket_source_rows INTEGER,
            user_source_rows INTEGER,
            ticket_source_hash TEXT,
            user_source_hash TEXT,
            rows_ticket_raw INTEGER,
            rows_user_raw INTEGER,
            rows_productivity INTEGER,
            rows_behavior INTEGER,
            rows_growth INTEGER,
            rows_summaries INTEGER,
            error_message TEXT,
            created_at TIMESTAMP DEFAULT NOW()
        );
        """,
    ]

    with get_connection() as connection:
        with connection.cursor() as cursor:
            for statement in ddl_statements:
                # Jalankan satu per satu SQL agar urutan pembuatan tabel tetap terkontrol.
                cursor.execute(statement)

            cursor.execute(
                "ALTER TABLE analytics.productivity_daily_summary "
                "ADD COLUMN IF NOT EXISTS weighted_completed_sum DOUBLE PRECISION;"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_ticket_raw_run_ingested "
                "ON raw.ticket_raw (run_id, ingested_at DESC);"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_petugas_raw_run_ingested "
                "ON raw.petugas_raw (run_id, ingested_at DESC);"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_ticket_raw_ticket_id "
                "ON raw.ticket_raw (ticket_id);"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_petugas_raw_petugas_id "
                "ON raw.petugas_raw (petugas_id);"
            )
            cursor.execute(
                "ALTER TABLE analytics.etl_run_history "
                "ADD COLUMN IF NOT EXISTS ticket_source_rows INTEGER;"
            )
            cursor.execute(
                "ALTER TABLE analytics.etl_run_history "
                "ADD COLUMN IF NOT EXISTS user_source_rows INTEGER;"
            )
            cursor.execute(
                "ALTER TABLE analytics.etl_run_history "
                "ADD COLUMN IF NOT EXISTS ticket_source_hash TEXT;"
            )
            cursor.execute(
                "ALTER TABLE analytics.etl_run_history "
                "ADD COLUMN IF NOT EXISTS user_source_hash TEXT;"
            )


def drop_legacy_analytics_tables() -> None:
    # Hapus tabel legacy yang tidak dipakai lagi untuk menjaga DBeaver tetap bersih.
    legacy_tables = [
        "analytics.productivity_summary",
        "analytics.productivity_weekly_summary",
        "analytics.productivity_monthly_summary",
        "analytics.productivity_rolling_3_months_summary",
        "analytics.monthly_summary",
        "analytics.weekly_summary",
        "analytics.daily_summary",
        "analytics.behavior_daily_hourly",
        "analytics.behavior_monthly_hourly",
        "analytics.behavior_weekly_hourly",
        "analytics.growth_daily",
        "analytics.growth_weekly",
        "analytics.growth_monthly",
    ]

    sql = "DROP TABLE IF EXISTS " + ", ".join(legacy_tables) + " CASCADE;"

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql)


def get_connection():
    # Membuka koneksi ke PostgreSQL.
    # os.getenv("KEY", "default") berarti:
    # - ambil nilai dari environment variable KEY jika ada,
    # - kalau tidak ada, pakai nilai default.
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5433"),
        dbname=os.getenv("DB_NAME", "helpdesk_analytics"),
        user=os.getenv("DB_USER", "helpdesk"),
        password=os.getenv("DB_PASSWORD", "helpdesk123"),
    )


def truncate_tables(table_names: Iterable[str]) -> None:
    # Mengosongkan isi tabel sebelum data baru dimasukkan.
    table_list = ", ".join(table_names)
    sql = f"TRUNCATE TABLE {table_list} RESTART IDENTITY;"

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql)


def write_dataframe(df: pl.DataFrame, table_name: str) -> None:
    # Menyimpan satu DataFrame Polars ke satu tabel PostgreSQL.
    if df.is_empty():
        # Kalau tidak ada data, langsung selesai agar tidak kirim query kosong.
        return

    # Nama kolom tabel tujuan (diambil dari kolom DataFrame saat ini).
    columns = df.columns
    # Ubah DataFrame menjadi list tuple
    rows = df.rows()
    # Contoh hasil: "col1, col2, col3"
    column_sql = ", ".join(columns)
    # Contoh hasil: "%s, %s, %s"
    placeholder_sql = ", ".join(["%s"] * len(columns))
    sql = f"INSERT INTO {table_name} ({column_sql}) VALUES %s"

    with get_connection() as connection:
        with connection.cursor() as cursor:
            # execute_values memasukkan banyak baris dalam satu query besar.
            execute_values(cursor, sql, rows, template=f"({placeholder_sql})")


def write_many(dataframes: dict[str, pl.DataFrame]) -> None:
    # Fungsi helper untuk menulis banyak DataFrame sekaligus.
    for table_name, dataframe in dataframes.items():
        write_dataframe(dataframe, table_name)


def insert_etl_run_history(run_data: dict) -> None:
    # Simpan ringkasan hasil ETL untuk monitoring operasional.
    sql = """
        INSERT INTO analytics.etl_run_history (
            run_id,
            status,
            started_at,
            ended_at,
            duration_seconds,
            ticket_source_rows,
            user_source_rows,
            ticket_source_hash,
            user_source_hash,
            rows_ticket_raw,
            rows_user_raw,
            rows_productivity,
            rows_behavior,
            rows_growth,
            rows_summaries,
            error_message
        ) VALUES (
            %(run_id)s,
            %(status)s,
            %(started_at)s,
            %(ended_at)s,
            %(duration_seconds)s,
            %(ticket_source_rows)s,
            %(user_source_rows)s,
            %(ticket_source_hash)s,
            %(user_source_hash)s,
            %(rows_ticket_raw)s,
            %(rows_user_raw)s,
            %(rows_productivity)s,
            %(rows_behavior)s,
            %(rows_growth)s,
            %(rows_summaries)s,
            %(error_message)s
        );
    """

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql, run_data)


def _payload_hash(record: dict) -> str:
    """Buat hash stabil untuk payload JSON agar deduplikasi konsisten."""
    serialized = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def write_raw_records(
    table_name: str,
    run_id: str,
    source_name: str,
    records: list[dict],
    key_field: str | None = None,
    key_column: str | None = None,
) -> int:
    """Simpan raw records ke tabel raw.* sebagai jejak audit dan reprocess."""
    if not records:
        return 0

    if key_field and key_column:
        columns = ("run_id", "source_name", key_column, "payload", "payload_hash")
        rows = [
            (
                run_id,
                source_name,
                str(record.get(key_field)) if record.get(key_field) is not None else None,
                Json(record),
                _payload_hash(record),
            )
            for record in records
            if isinstance(record, dict)
        ]
    else:
        columns = ("run_id", "source_name", "payload", "payload_hash")
        rows = [
            (
                run_id,
                source_name,
                Json(record),
                _payload_hash(record),
            )
            for record in records
            if isinstance(record, dict)
        ]

    if not rows:
        return 0

    column_sql = ", ".join(columns)
    sql = f"INSERT INTO {table_name} ({column_sql}) VALUES %s ON CONFLICT DO NOTHING"

    with get_connection() as connection:
        with connection.cursor() as cursor:
            execute_values(cursor, sql, rows)

    return len(rows)