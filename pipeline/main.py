from extract.json_loader import load_json
from transform.cleaning import clean_data
from transform.metrics import add_metrics
from transform.aggregation import (
    aggregate_behavior_daily_hourly,
    aggregate_behavior_monthly_hourly,
    aggregate_behavior_weekly_hourly,
    aggregate_daily,
    aggregate_growth,
    aggregate_monthly,
    aggregate_monthly_growth,
    aggregate_productivity,
    aggregate_weekly,
    aggregate_weekly_growth,
)
from load.postgres_loader import ensure_analytics_tables, truncate_tables, write_many

import polars as pl


def print_section(title, df):
    # Cetak hasil per bagian supaya mudah dibaca saat run pipeline.
    print(f"\n{'=' * 20} {title} {'=' * 20}")
    print(df)

def run_pipeline():
    # Tahap Extract : ambil data mentah dari dua file JSON.
    tickets = load_json("data/data_tiket.json")
    users = load_json("data/user_helpdesk.json")

    # Ubah list/dict Python menjadi DataFrame Polars agar mudah diolah.
    df_ticket = pl.DataFrame(tickets)
    df_user = pl.DataFrame(users)

    # Normalisasi user_id agar join konsisten:
    # - huruf kecil semua
    # - hapus karakter '-' (contoh: usr-02 -> usr02)
    df_ticket = df_ticket.with_columns(
        pl.col("user_id")
        .cast(pl.Utf8)
        .str.to_lowercase()
        .str.replace_all("-", "")
        .alias("user_id")
    )
    df_user = df_user.with_columns(
        pl.col("user_id")
        .cast(pl.Utf8)
        .str.to_lowercase()
        .str.replace_all("-", "")
        .alias("user_id")
    )

    # Tahap Join : gabungkan data tiket dan data user berdasarkan user_id.
    # how="left" artinya semua data dari df_ticket tetap dipertahankan.
    df = df_ticket.join(df_user, on="user_id", how="left")

    # Tahap Transform : bersihkan data dan hitung metrik tambahan.
    df = clean_data(df)
    df = add_metrics(df)

    # Data khusus produktivitas dihitung dari tiket yang sudah selesai.
    df_resolved = df.filter(pl.col("resolved_at").is_not_null())

    # Tahap Aggregation sesuai output yang diminta.
    productivity = aggregate_productivity(df_resolved)
    monthly = aggregate_monthly(df)
    weekly = aggregate_weekly(df)
    daily = aggregate_daily(df)
    behavior_daily_hourly = aggregate_behavior_daily_hourly(df)
    behavior_monthly_hourly = aggregate_behavior_monthly_hourly(df)
    behavior_weekly_hourly = aggregate_behavior_weekly_hourly(df)
    growth = aggregate_growth(df)
    growth_weekly = aggregate_weekly_growth(df)
    growth_monthly = aggregate_monthly_growth(df)

    # Pastikan struktur tabel ada sebelum kita simpan hasilnya.
    ensure_analytics_tables()

    # Simpan hasil ke PostgreSQL supaya bisa dipakai DBeaver dan dashboard.
    truncate_tables([
        "analytics.productivity_summary",
        "analytics.monthly_summary",
        "analytics.weekly_summary",
        "analytics.daily_summary",
        "analytics.behavior_daily_hourly",
        "analytics.behavior_monthly_hourly",
        "analytics.behavior_weekly_hourly",
        "analytics.growth_daily",
        "analytics.growth_weekly",
        "analytics.growth_monthly",
    ])

    write_many({
        "analytics.productivity_summary": productivity.select([
            "user_id",
            "name",
            "position",
            "total_ticket",
            "response_time",
            "resolution_time",
            "sla",
            "weighted_ticket",
            "total_ticket_norm",
            "response_time_norm",
            "resolution_time_norm",
            "productivity_score",
        ]),
        "analytics.monthly_summary": monthly,
        "analytics.weekly_summary": weekly,
        "analytics.daily_summary": daily,
        "analytics.behavior_daily_hourly": behavior_daily_hourly,
        "analytics.behavior_monthly_hourly": behavior_monthly_hourly,
        "analytics.behavior_weekly_hourly": behavior_weekly_hourly,
        "analytics.growth_daily": growth,
        "analytics.growth_weekly": growth_weekly,
        "analytics.growth_monthly": growth_monthly,
    })

    # Tampilkan setiap output dengan judul terpisah agar rapi.
    print_section("PRODUCTIVITY METRICS", productivity)
    print_section("MONTHLY TICKET", monthly)
    print_section("WEEKLY TICKET", weekly)
    print_section("DAILY TICKET", daily)
    print_section("BEHAVIOR - DAILY HOUR BY USER", behavior_daily_hourly)
    print_section("BEHAVIOR - MONTHLY HOUR BY USER", behavior_monthly_hourly)
    print_section("BEHAVIOR - WEEKLY HOUR BY USER", behavior_weekly_hourly)
    print_section("DAILY GROWTH", growth)
    print_section("WEEKLY GROWTH", growth_weekly)
    print_section("MONTHLY GROWTH", growth_monthly)


if __name__ == "__main__":
    run_pipeline()