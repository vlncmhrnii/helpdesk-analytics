import polars as pl


def _time_to_minutes(column_name: str) -> pl.Expr:
    # Konversi HH:MM atau HH:MM:SS ke menit sejak 00:00.
    # Bentuk "menit sejak tengah malam" lebih mudah dipakai untuk hitung selisih
    # waktu tanggap dibanding tetap mempertahankan string jam mentah.
    time_text = pl.col(column_name).cast(pl.Utf8, strict=False)

    return (
        time_text.str.split(":").list.get(0).cast(pl.Int64, strict=False) * 60
        + time_text.str.split(":").list.get(1).cast(pl.Int64, strict=False)
    )


def add_metrics(df):
    # Sumber utama waktu tiket dari data legacy, fallback ke kolom modern.
    # `coalesce` memilih nilai pertama yang tidak null, jadi fungsi ini aman
    # dipakai pada dataset campuran yang belum seragam skemanya.
    received_at_expr = pl.coalesce([
        pl.col("tgl_diterima"),
        pl.col("created_at"),
    ])

    resolved_at_expr = pl.coalesce([
        pl.col("tgl_selesai"),
        pl.col("resolved_at"),
    ])

    # Jam diterima dan jam tanggap diubah ke menit absolut dalam satu hari agar
    # response time dapat dihitung dengan operasi aritmetika sederhana.
    received_minutes = (
        received_at_expr.dt.hour() * 60
        + received_at_expr.dt.minute()
    )
    response_minutes = _time_to_minutes("waktu_tanggap")

    # Pada data legacy, `waktu_tanggap` sering hanya menyimpan jam tanpa tanggal.
    # Jika jam tanggap lebih kecil dari jam terima, kita asumsikan respons
    # terjadi setelah lewat tengah malam pada hari berikutnya.
    crosses_next_day_expr = response_minutes < received_minutes

    # Status "2" dan "3" diperlakukan sebagai tiket selesai/tertangani.
    # Hasilnya diubah ke 0/1 agar mudah dijumlahkan dan dipakai pada scoring.
    completion_expr = (
        pl.when(pl.col("status").cast(pl.Utf8, strict=False).is_in(["2", "3"]))
        .then(1)
        .otherwise(0)
    )

    # Bobot tiket dibuat agar tiket prioritas tinggi memberi kontribusi lebih
    # besar pada metrik performa dibanding tiket ringan. Fungsi ini mendukung
    # dua skema sekaligus: prioritas numerik legacy dan label modern.
    weighted_ticket_expr = (
        pl.when(pl.col("prioritas").cast(pl.Int64, strict=False) == 3)
        .then(3)
        .when(pl.col("prioritas").cast(pl.Int64, strict=False) == 2)
        .then(2)
        .when(pl.col("prioritas").cast(pl.Int64, strict=False).is_not_null())
        .then(1)
        .when(pl.col("priority_level") == "high")
        .then(3)
        .when(pl.col("priority_level") == "medium")
        .then(2)
        .otherwise(1)
    )

    return df.with_columns([
        # `response_time` merepresentasikan jeda dari tiket diterima sampai
        # respons pertama. Jika salah satu komponennya tidak ada, hasil dibuat
        # null agar tidak menghasilkan angka palsu.
        pl.when(received_at_expr.is_null() | pl.col("waktu_tanggap").is_null())
        .then(None)
        .otherwise(
            pl.when(crosses_next_day_expr)
            .then(response_minutes - received_minutes + 1440)
            .otherwise(response_minutes - received_minutes)
        )
        .alias("response_time"),

        # `resolution_time` dihitung dari datetime penuh, sehingga hasilnya lebih
        # akurat untuk durasi lintas hari dibanding `response_time` legacy.
        pl.when(received_at_expr.is_null() | resolved_at_expr.is_null())
        .then(None)
        .otherwise((resolved_at_expr - received_at_expr).dt.total_minutes())
        .alias("resolution_time"),

        # Kolom-kolom berikut adalah "fitur turunan" untuk analitik:
        # - is_completed / sla_met: indikator biner status selesai
        # - weighted_completed: tiket selesai yang sudah dikalikan bobot
        # - weighted_ticket: total bobot volume kerja
        completion_expr.alias("is_completed"),
        (completion_expr * weighted_ticket_expr).alias("weighted_completed"),
        completion_expr.alias("sla_met"),
        weighted_ticket_expr.alias("weighted_ticket"),

        # Dimensi waktu ini disiapkan sekali di sini agar modul agregasi tinggal
        # group_by tanpa menghitung ulang potongan tanggal/jam berulang-ulang.
        received_at_expr.dt.strftime("%Y-%m").alias("ticket_month"),
        received_at_expr.dt.strftime("%Y-W%W").alias("ticket_week"),
        received_at_expr.dt.date().alias("ticket_date"),
        received_at_expr.dt.hour().alias("ticket_hour"),

        # `behavior_date` dan `behavior_hour` dipakai untuk analisis pola kerja
        # berdasarkan waktu respons. Jika respons terjadi setelah tengah malam,
        # tanggal perilakunya digeser ke hari berikutnya agar heatmap akurat.
        pl.when(received_at_expr.is_null() | pl.col("waktu_tanggap").is_null())
        .then(None)
        .otherwise(
            pl.when(crosses_next_day_expr)
            .then(received_at_expr.dt.date() + pl.duration(days=1))
            .otherwise(received_at_expr.dt.date())
        )
        .alias("behavior_date"),
        pl.when(pl.col("waktu_tanggap").is_null())
        .then(None)
        .otherwise(response_minutes // 60)
        .alias("behavior_hour"),
    ])
