import polars as pl


def load_csv(path):
    # path adalah lokasi file CSV yang ingin dibaca.
    # Return berupa list[dict] agar seragam dengan loader JSON/API/SQL.
    dataframe = pl.read_csv(path)
    return dataframe.to_dicts()