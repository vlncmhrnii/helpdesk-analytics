import polars as pl

# Daftar placeholder yang sering muncul pada data mentah untuk mewakili
# "tidak ada nilai". Kita samakan semuanya menjadi `None` supaya proses parsing,
# filter, dan agregasi sesudahnya tidak perlu menangani banyak variasi string.
MISSING_STRING_VALUES = {
    "",
    "-",
    "na",
    "n/a",
    "null",
    "none",
    "0000-00-00",
    "0000-00-00 00:00:00",
    "00:00:00",
}

# Kolom-kolom ini dipetakan berdasarkan makna bisnisnya, bukan sekadar nama.
# Tujuannya agar pipeline tahu kolom mana yang harus diparsing sebagai waktu,
# tanggal, atau datetime meskipun source datanya campuran modern dan legacy.
DATETIME_COLUMNS = ["created_at", "started_at", "resolved_at", "first_response_at"]
LEGACY_DATETIME_COLUMNS = ["tgl_diterima", "tgl_selesai"]
DATE_COLUMNS = ["target", "tgl_esk", "ticket_date"]
TIME_COLUMNS = ["waktu_kejadian", "waktu_tanggap", "waktu_penyelesaian"]
TEMPORAL_COLUMNS = set(DATETIME_COLUMNS + LEGACY_DATETIME_COLUMNS + DATE_COLUMNS + TIME_COLUMNS)


def _normalize_string_column(column_name: str) -> pl.Expr:
    # Semua kolom string biasa dibersihkan dari spasi liar di kiri/kanan, lalu
    # dicek apakah nilainya sebenarnya hanya placeholder kosong. Dengan begitu,
    # downstream logic cukup berurusan dengan string valid atau `None`.
    cleaned = pl.col(column_name).cast(pl.Utf8, strict=False).str.strip_chars()
    lowered = cleaned.str.to_lowercase()

    return (
        pl.when(cleaned.is_null() | lowered.is_in(list(MISSING_STRING_VALUES)))
        .then(None)
        .otherwise(cleaned)
        .alias(column_name)
    )


def _parse_temporal_column(column_name: str) -> pl.Expr:
    # Parsing kolom temporal dibuat terpisah karena data waktu biasanya paling
    # rentan inkonsistensi format. Satu source bisa kirim "2025-01-01 10:00",
    # source lain "2025-01-01 10:00:00", dan source legacy bisa bercampur lagi.
    lowered_name = column_name.lower()
    cleaned = pl.col(column_name).cast(pl.Utf8, strict=False).str.strip_chars()
    lowered = cleaned.str.to_lowercase()

    normalized = pl.when(cleaned.is_null() | lowered.is_in(list(MISSING_STRING_VALUES))).then(None).otherwise(cleaned)

    if column_name in DATETIME_COLUMNS or column_name in LEGACY_DATETIME_COLUMNS:
        # `coalesce` dipakai agar kita bisa mencoba beberapa format parse secara
        # berurutan. Begitu ada format yang cocok, hasil itulah yang dipakai.
        return (
            pl.coalesce([
                normalized.str.strptime(pl.Datetime, strict=False),
                normalized.str.strptime(pl.Datetime, "%Y-%m-%d %H:%M", strict=False),
                normalized.str.strptime(pl.Datetime, "%Y-%m-%d %H:%M:%S", strict=False),
            ])
            .alias(column_name)
        )

    if column_name in DATE_COLUMNS or lowered_name.startswith("tgl_") or lowered_name.endswith("_date"):
        # Aturan nama seperti `tgl_*` dan `*_date` membantu menangkap kolom baru
        # yang masih semakna walau belum eksplisit didaftarkan di konstanta.
        return normalized.str.strptime(pl.Date, strict=False).alias(column_name)

    if column_name in TIME_COLUMNS or "waktu" in lowered_name or lowered_name.endswith("_time"):
        return normalized.str.strptime(pl.Time, strict=False).alias(column_name)

    return pl.col(column_name)


def clean_data(df):
    # Normalisasi placeholder kosong sebelum parsing tipe waktu.
    # Hanya kolom string non-temporal yang masuk ke helper ini. Kolom temporal
    # diproses terpisah karena butuh parse ke tipe Date/Time/Datetime.
    string_columns = [name for name, dtype in df.schema.items() if dtype == pl.Utf8 and name not in TEMPORAL_COLUMNS]

    expressions = []
    for col_name in string_columns:
        expressions.append(_normalize_string_column(col_name))

    for col_name in df.columns:
        if col_name in TEMPORAL_COLUMNS:
            expressions.append(_parse_temporal_column(col_name))

    # Kompatibilitas source legacy.
    # Bagian ini penting karena modul lain di project cenderung mengonsumsi nama
    # kolom modern (`created_at`, `resolved_at`, dst). Jadi data legacy perlu
    # diberi alias agar lapisan berikutnya tidak penuh percabangan.
    if "created_at" not in df.columns and "tgl_diterima" in df.columns:
        expressions.append(pl.col("tgl_diterima").alias("created_at"))

    if "resolved_at" not in df.columns and "tgl_selesai" in df.columns:
        expressions.append(pl.col("tgl_selesai").alias("resolved_at"))

    if "first_response_at" not in df.columns and "created_at" not in df.columns and "tgl_diterima" in df.columns:
        expressions.append(pl.col("tgl_diterima").alias("first_response_at"))

    if "priority_level" not in df.columns and "prioritas" in df.columns:
        # Mapping prioritas numerik legacy ke label modern menjaga kompatibilitas
        # dua arah: modul baru bisa membaca `priority_level`, tetapi source lama
        # yang masih memakai angka tetap diterima.
        expressions.append(
            pl.when(pl.col("prioritas").cast(pl.Int64, strict=False) <= 1)
            .then(pl.lit("high"))
            .when(pl.col("prioritas").cast(pl.Int64, strict=False) == 2)
            .then(pl.lit("medium"))
            .otherwise(pl.lit("low"))
            .alias("priority_level")
        )

    if "sla_target_minutes" not in df.columns:
        # Placeholder ini disediakan agar schema stabil, walau saat ini source
        # belum selalu menyuplai target SLA eksplisit.
        expressions.append(pl.lit(None, dtype=pl.Int64).alias("sla_target_minutes"))

    if "user_id" not in df.columns and "petugas" in df.columns:
        expressions.append(pl.col("petugas").cast(pl.Utf8, strict=False).alias("user_id"))

    # `with_columns` akan menerapkan seluruh ekspresi dalam satu transformasi
    # DataFrame, yang lebih rapi dan efisien dibanding mutasi bertahap.
    return df.with_columns(expressions)
