import polars as pl

def add_metrics(df):
    # Gunakan first_response_at jika ada; jika kosong, fallback ke started_at.
    first_response_expr = pl.coalesce([
        pl.col("first_response_at"),
        pl.col("started_at"),
    ])

    # Tambahkan kolom metrik waktu (dalam menit) dan kolom bantu analitik.
    return df.with_columns([
        # response_time = selisih first_response_at (atau started_at) dengan created_at.
        (
            (first_response_expr - pl.col("created_at"))
            .dt.total_minutes()
        ).alias("response_time"),

        # resolution_time = selisih waktu tiket selesai dengan waktu tiket dibuat.
        (
            (pl.col("resolved_at") - pl.col("created_at"))
            .dt.total_minutes()
        ).alias("resolution_time"),

        # SLA per tiket : 1 jika response_time <= sla_target_minutes, selain itu 0.
        pl.when(
            pl.col("sla_target_minutes").is_not_null() &
            ((first_response_expr - pl.col("created_at")).dt.total_minutes() <= pl.col("sla_target_minutes"))
        )
        .then(1)
        .otherwise(0)
        .alias("sla_met"),

        # Bobot kualitas tiket: high=3, medium=2, low=1.
        pl.when(pl.col("priority_level") == "high")
        .then(3)
        .when(pl.col("priority_level") == "medium")
        .then(2)
        .otherwise(1)
        .alias("weighted_ticket"),

        # Kolom waktu bantu untuk agregasi trend.
        pl.col("created_at").dt.strftime("%Y-%m").alias("ticket_month"),
        pl.col("created_at").dt.strftime("%Y-W%W").alias("ticket_week"),
        pl.col("created_at").dt.date().alias("ticket_date"),
        pl.col("created_at").dt.hour().alias("ticket_hour"),
    ])