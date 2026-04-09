import polars as pl

def clean_data(df):
    # Ubah kolom-kolom tanggal/waktu dari string menjadi tipe Datetime.
    # Ini penting supaya data waktu bisa dihitung durasinya di tahap berikutnya.
    datetime_columns = ["created_at", "started_at", "resolved_at", "first_response_at"]

    expressions = []
    for col_name in datetime_columns:
        if col_name in df.columns:
            if col_name == "created_at":
                # created_at wajib valid; jika format salah akan memunculkan error.
                expressions.append(pl.col(col_name).str.strptime(pl.Datetime))
            else:
                # strict=False: jika ada format tidak valid, nilainya menjadi null (bukan error).
                expressions.append(pl.col(col_name).str.strptime(pl.Datetime, strict=False))

    return df.with_columns(expressions)