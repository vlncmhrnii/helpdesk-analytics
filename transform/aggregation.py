import polars as pl

def aggregate_productivity(df):
    # Ringkasan produktivitas per agent
    base = (
        df.group_by(["user_id", "name", "position"]).agg([
            pl.len().alias("total_ticket"),
            pl.median("response_time").alias("response_time"),
            pl.median("resolution_time").alias("resolution_time"),
            pl.mean("sla_met").alias("sla"),
            pl.sum("weighted_ticket").alias("weighted_ticket"),
        ])
    )

    # Normalisasi metrik agar bisa digabung ke productivity_score.
    scored = base.with_columns([
        (pl.col("total_ticket") / pl.col("total_ticket").max()).alias("total_ticket_norm"),
        (1 - (pl.col("response_time") / pl.col("response_time").max())).clip(0, 1).alias("response_time_norm"),
        (1 - (pl.col("resolution_time") / pl.col("resolution_time").max())).clip(0, 1).alias("resolution_time_norm"),
    ])

    # Productivity score :
    return (
        scored.with_columns([
            (
                (0.4 * pl.col("total_ticket_norm")) +
                (0.3 * pl.col("sla")) +
                (0.2 * pl.col("response_time_norm")) +
                (0.1 * pl.col("resolution_time_norm"))
            ).alias("productivity_score")
        ])
        .with_columns([
            pl.col("sla").round(4),
            pl.col("response_time").round(2),
            pl.col("resolution_time").round(2),
            pl.col("total_ticket_norm").round(4),
            pl.col("response_time_norm").round(4),
            pl.col("resolution_time_norm").round(4),
            pl.col("productivity_score").round(4),
        ])
        .sort("productivity_score", descending=True)
    )


def aggregate_monthly(df):
    # Total tiket per bulan.
    return (
        df.group_by("ticket_month")
        .agg(pl.len().alias("monthly_ticket"))
        .sort("ticket_month")
    )


def aggregate_weekly(df):
    # Total tiket per minggu.
    return (
        df.group_by("ticket_week")
        .agg(pl.len().alias("weekly_ticket"))
        .sort("ticket_week")
    )


def aggregate_daily(df):
    # Total tiket per hari.
    return (
        df.group_by("ticket_date")
        .agg(pl.len().alias("daily_ticket"))
        .sort("ticket_date")
    )


def aggregate_behavior_daily_hourly(df):
    # Pola kerja harian per jam per helpdesk.
    return (
        df.group_by(["name", "ticket_date", "ticket_hour"])
        .agg(pl.len().alias("ticket_per_hour"))
        .with_columns([
            pl.concat_str([
                pl.col("ticket_hour").cast(pl.Utf8).str.zfill(2),
                pl.lit(":00-"),
                ((pl.col("ticket_hour") + 1) % 24).cast(pl.Utf8).str.zfill(2),
                pl.lit(":00"),
            ]).alias("hour_range")
        ])
        .sort(["name", "ticket_date", "ticket_hour"])
    )


def aggregate_behavior_weekly_hourly(df):
    # Pola kerja mingguan per jam per helpdesk.
    return (
        df.group_by(["name", "ticket_week", "ticket_hour"])
        .agg(pl.len().alias("ticket_per_hour"))
        .with_columns([
            pl.concat_str([
                pl.col("ticket_hour").cast(pl.Utf8).str.zfill(2),
                pl.lit(":00-"),
                ((pl.col("ticket_hour") + 1) % 24).cast(pl.Utf8).str.zfill(2),
                pl.lit(":00"),
            ]).alias("hour_range")
        ])
        .sort(["name", "ticket_week", "ticket_hour"])
    )


def aggregate_behavior_monthly_hourly(df):
    # Pola kerja bulanan per jam per helpdesk.
    return (
        df.group_by(["name", "ticket_month", "ticket_hour"])
        .agg(pl.len().alias("ticket_per_hour"))
        .with_columns([
            pl.concat_str([
                pl.col("ticket_hour").cast(pl.Utf8).str.zfill(2),
                pl.lit(":00-"),
                ((pl.col("ticket_hour") + 1) % 24).cast(pl.Utf8).str.zfill(2),
                pl.lit(":00"),
            ]).alias("hour_range")
        ])
        .sort(["name", "ticket_month", "ticket_hour"])
    )


def aggregate_growth(df):
    # Growth harian : (hari_ini - kemarin) / kemarin.
    daily = aggregate_daily(df)

    return _growth_from_summary(daily, "ticket_date", "daily_ticket")


def aggregate_weekly_growth(df):
    # Growth mingguan : (minggu_ini - minggu_lalu) / minggu_lalu.
    weekly = aggregate_weekly(df)

    return _growth_from_summary(weekly, "ticket_week", "weekly_ticket")


def aggregate_monthly_growth(df):
    # Growth bulanan : (bulan_ini - bulan_lalu) / bulan_lalu.
    monthly = aggregate_monthly(df)

    return _growth_from_summary(monthly, "ticket_month", "monthly_ticket")


def _growth_from_summary(summary_df, period_column, count_column):
    # Helper umum supaya growth harian, mingguan, dan bulanan pakai logika yang sama.
    return (
        summary_df.with_columns([
            pl.col(count_column).shift(1).alias("prev_period_ticket")
        ])
        .with_columns([
            pl.when(pl.col("prev_period_ticket").is_null() | (pl.col("prev_period_ticket") == 0))
            .then(0.0)
            .otherwise(
                (
                    pl.col(count_column).cast(pl.Float64)
                    - pl.col("prev_period_ticket").cast(pl.Float64)
                )
                / pl.col("prev_period_ticket").cast(pl.Float64)
            )
            .alias("growth")
        ])
        .with_columns([
            pl.col("growth").round(4)
        ])
        .select([
            period_column,
            count_column,
            "prev_period_ticket",
            "growth",
        ])
    )


def aggregate_agent(df):
    # Tetap disediakan untuk kompatibilitas kode lama.
    return aggregate_productivity(df).select([
        "name",
        "total_ticket",
        "response_time",
        "resolution_time",
    ])