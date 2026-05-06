import polars as pl


def aggregate_productivity(df: pl.DataFrame) -> pl.DataFrame:
    # Ringkasan produktivitas per helpdesk.
    # Agregasi dasar ini mengumpulkan volume, kecepatan, dan penyelesaian kerja
    # per agen. Nilai median dipilih untuk waktu respons/resolusi agar lebih
    # tahan terhadap outlier daripada rata-rata biasa.
    base = df.group_by(["user_id", "name", "position"]).agg([
        pl.len().alias("total_ticket"),
        pl.median("response_time").alias("response_time"),
        pl.median("resolution_time").alias("resolution_time"),
        pl.sum("weighted_ticket").alias("weighted_ticket"),
        pl.sum("weighted_completed").alias("weighted_completed"),
    ])

    # Sebelum digabung jadi satu skor, tiap komponen dinormalisasi lebih dulu
    # agar skala metrik yang berbeda (jumlah tiket vs menit) bisa diperbandingkan.
    scored = base.with_columns([
        pl.when(pl.col("weighted_ticket") > 0)
        .then(pl.col("weighted_completed") / pl.col("weighted_ticket"))
        .otherwise(0.0)
        .alias("weighted_completion_rate"),
        (pl.col("weighted_ticket") / pl.col("weighted_ticket").max()).alias("volume_norm"),
        (1 - (pl.col("response_time") / pl.col("response_time").max())).clip(0, 1).alias("response_time_norm"),
        (1 - (pl.col("resolution_time") / pl.col("resolution_time").max())).clip(0, 1).alias("resolution_time_norm"),
    ])

    return (
        scored.with_columns([
            # Formula ini adalah scoring bisnis: volume dan completion diberi
            # bobot paling besar, sementara kecepatan respons dan resolusi
            # menjadi faktor penyeimbang tambahan.
            (
                (0.35 * pl.col("volume_norm"))
                + (0.35 * pl.col("weighted_completion_rate"))
                + (0.15 * pl.col("response_time_norm"))
                + (0.15 * pl.col("resolution_time_norm"))
            ).alias("productivity_score")
        ])
        .with_columns([
            pl.col("weighted_completion_rate").round(4).alias("completion_rate"),
            pl.col("weighted_completion_rate").round(4).alias("sla"),
            pl.col("response_time").round(2),
            pl.col("resolution_time").round(2),
            pl.col("volume_norm").round(4),
            pl.col("volume_norm").round(4).alias("total_ticket_norm"),
            pl.col("response_time_norm").round(4),
            pl.col("resolution_time_norm").round(4),
            pl.col("productivity_score").round(4),
        ])
        .sort("productivity_score", descending=True)
    )


def aggregate_monthly(df: pl.DataFrame) -> pl.DataFrame:
    # Ringkasan volume bulanan untuk trend jangka panjang.
    return df.group_by("ticket_month").agg(pl.len().alias("monthly_ticket")).sort("ticket_month")


def aggregate_weekly(df: pl.DataFrame) -> pl.DataFrame:
    # Ringkasan mingguan berguna untuk melihat ritme operasional yang lebih
    # halus daripada bulanan, tetapi tidak se-noisy data harian.
    return df.group_by("ticket_week").agg(pl.len().alias("weekly_ticket")).sort("ticket_week")


def aggregate_daily(df: pl.DataFrame) -> pl.DataFrame:
    # Ringkasan harian biasanya dipakai untuk grafik utama traffic tiket.
    return df.group_by("ticket_date").agg(pl.len().alias("daily_ticket")).sort("ticket_date")


def aggregate_behavior_daily_hourly(df: pl.DataFrame) -> pl.DataFrame:
    return (
        # Tujuan agregasi perilaku adalah memetakan kapan agen paling aktif,
        # sehingga dimensi utamanya adalah agen + periode + jam.
        df.group_by(["user_id", "name", "ticket_date", "ticket_hour"])
        .agg(pl.len().alias("ticket_per_hour"))
        .with_columns([
            # `hour_range` dibuat sebagai label siap tampil di UI, misalnya
            # "08:00-09:00", supaya frontend tidak perlu membentuk string lagi.
            pl.concat_str([
                pl.col("ticket_hour").cast(pl.Utf8).str.zfill(2),
                pl.lit(":00-"),
                ((pl.col("ticket_hour") + 1) % 24).cast(pl.Utf8).str.zfill(2),
                pl.lit(":00"),
            ]).alias("hour_range")
        ])
        .sort(["ticket_date", "ticket_hour", "name"])
    )


def aggregate_behavior_weekly_hourly(df: pl.DataFrame) -> pl.DataFrame:
    return (
        df.group_by(["user_id", "name", "ticket_week", "ticket_hour"])
        .agg(pl.len().alias("ticket_per_hour"))
        .with_columns([
            pl.concat_str([
                pl.col("ticket_hour").cast(pl.Utf8).str.zfill(2),
                pl.lit(":00-"),
                ((pl.col("ticket_hour") + 1) % 24).cast(pl.Utf8).str.zfill(2),
                pl.lit(":00"),
            ]).alias("hour_range")
        ])
        .sort(["ticket_week", "ticket_hour", "name"])
    )


def aggregate_behavior_monthly_hourly(df: pl.DataFrame) -> pl.DataFrame:
    return (
        df.group_by(["user_id", "name", "ticket_month", "ticket_hour"])
        .agg(pl.len().alias("ticket_per_hour"))
        .with_columns([
            pl.concat_str([
                pl.col("ticket_hour").cast(pl.Utf8).str.zfill(2),
                pl.lit(":00-"),
                ((pl.col("ticket_hour") + 1) % 24).cast(pl.Utf8).str.zfill(2),
                pl.lit(":00"),
            ]).alias("hour_range")
        ])
        .sort(["ticket_month", "ticket_hour", "name"])
    )


def aggregate_growth(df: pl.DataFrame) -> pl.DataFrame:
    # Growth harian diturunkan dari summary harian, bukan langsung dari data
    # mentah, agar logikanya konsisten dengan endpoint summary lainnya.
    return _growth_from_summary(aggregate_daily(df), "ticket_date", "daily_ticket")


def aggregate_weekly_growth(df: pl.DataFrame) -> pl.DataFrame:
    return _growth_from_summary(aggregate_weekly(df), "ticket_week", "weekly_ticket")


def aggregate_monthly_growth(df: pl.DataFrame) -> pl.DataFrame:
    return _growth_from_summary(aggregate_monthly(df), "ticket_month", "monthly_ticket")


def _growth_from_summary(summary_df: pl.DataFrame, period_column: str, count_column: str) -> pl.DataFrame:
    return (
        # `shift(1)` mengambil nilai periode sebelumnya untuk dibandingkan dengan
        # periode sekarang. Ini pola umum menghitung growth period-over-period.
        summary_df.with_columns(pl.col(count_column).shift(1).alias("prev_period_ticket"))
        .with_columns([
            pl.when(pl.col("prev_period_ticket").is_null() | (pl.col("prev_period_ticket") == 0))
            .then(0.0)
            .otherwise(
                # Rumus growth:
                # (nilai_sekarang - nilai_sebelumnya) / nilai_sebelumnya
                # Hasil positif = naik, negatif = turun.
                (
                    pl.col(count_column).cast(pl.Float64)
                    - pl.col("prev_period_ticket").cast(pl.Float64)
                )
                / pl.col("prev_period_ticket").cast(pl.Float64)
            )
            .alias("growth")
        ])
        .with_columns(pl.col("growth").round(4))
        .select([period_column, count_column, "prev_period_ticket", "growth"])
    )


def aggregate_agent(df: pl.DataFrame) -> pl.DataFrame:
    # Kompatibilitas untuk pemanggilan legacy.
    # Fungsi ini menjadi adapter tipis untuk kode lama yang masih mengharapkan
    # struktur output sederhana berbasis agen.
    return aggregate_productivity(df).select([
        "name",
        "total_ticket",
        "response_time",
        "resolution_time",
    ])
