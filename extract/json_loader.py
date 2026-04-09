import json

def load_json(path):
    # path adalah lokasi file JSON yang ingin dibaca.
    # open(path, "r") membuka file dalam mode baca (read-only).
    with open(path, "r") as f:
        # json.load(f) membaca isi JSON dari file lalu mengubahnya menjadi objek Python.
        return json.load(f)