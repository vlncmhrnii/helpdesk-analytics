# Tools untuk bantu penulisan tipe data biar lebih modern & aman
from __future__ import annotations

import os
from typing import Iterable

# library buat koneksi ke PostgreSQL
import psycopg2
# versi lebih cepat buat insert banyak data sekaligus
from psycopg2.extras import execute_values
import polars as pl


def ensure_analytics_tables() -> None:
    # Fungsi ini dipakai untuk menyiapkan struktur database (schema + tabel) dari awal.
    ddl_statements = [
        "CREATE SCHEMA IF NOT EXISTS analytics;",
        """
        CREATE TABLE IF NOT EXISTS analytics.productivity_summary (
            user_id TEXT,
            name TEXT,
            position TEXT,
            total_ticket INTEGER,
            response_time DOUBLE PRECISION,
            resolution_time DOUBLE PRECISION,
            sla DOUBLE PRECISION,
            weighted_ticket INTEGER,
            total_ticket_norm DOUBLE PRECISION,
            response_time_norm DOUBLE PRECISION,
            resolution_time_norm DOUBLE PRECISION,
            productivity_score DOUBLE PRECISION,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.daily_summary (
            ticket_date DATE,
            daily_ticket INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.weekly_summary (
            ticket_week TEXT,
            weekly_ticket INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.monthly_summary (
            ticket_month TEXT,
            monthly_ticket INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.growth_daily (
            ticket_date DATE,
            daily_ticket INTEGER,
            prev_period_ticket INTEGER,
            growth DOUBLE PRECISION,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.growth_weekly (
            ticket_week TEXT,
            weekly_ticket INTEGER,
            prev_period_ticket INTEGER,
            growth DOUBLE PRECISION,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.growth_monthly (
            ticket_month TEXT,
            monthly_ticket INTEGER,
            prev_period_ticket INTEGER,
            growth DOUBLE PRECISION,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.behavior_daily_hourly (
            name TEXT,
            ticket_date DATE,
            ticket_hour INTEGER,
            hour_range TEXT,
            ticket_per_hour INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.behavior_monthly_hourly (
            name TEXT,
            ticket_month TEXT,
            ticket_hour INTEGER,
            hour_range TEXT,
            ticket_per_hour INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS analytics.behavior_weekly_hourly (
            name TEXT,
            ticket_week TEXT,
            ticket_hour INTEGER,
            hour_range TEXT,
            ticket_per_hour INTEGER,
            processed_at TIMESTAMP DEFAULT NOW()
        );
        """,
    ]

    with get_connection() as connection:
        with connection.cursor() as cursor:
            for statement in ddl_statements:
                # Jalankan satu per satu SQL agar urutan pembuatan tabel tetap terkontrol.
                cursor.execute(statement)

            # Tambahkan kolom baru pada tabel yang sudah ada (aman jika sudah tersedia).
            cursor.execute(
                "ALTER TABLE analytics.productivity_summary ADD COLUMN IF NOT EXISTS user_id TEXT;"
            )
            cursor.execute(
                "ALTER TABLE analytics.productivity_summary ALTER COLUMN user_id TYPE TEXT USING user_id::TEXT;"
            )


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