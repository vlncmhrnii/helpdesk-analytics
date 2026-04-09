import requests

def load_api(url):
    # Menerima alamat API (url) sebagai input.
    # requests.get(url) mengirim permintaan HTTP GET ke API tersebut.
    # .json() mengubah respons JSON menjadi objek Python (dict/list).
    return requests.get(url).json()