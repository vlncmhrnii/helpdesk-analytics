import polars as pl

def load_csv(path):
    # path adalah lokasi file CSV yang ingin dibaca.
    # pl.read_csv(path) membaca file CSV dan mengembalikannya sebagai DataFrame Polars.
    return pl.read_csv(path)