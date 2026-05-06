import requests


def _normalize_payload(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            return payload["data"]
        if isinstance(payload.get("items"), list):
            return payload["items"]
    raise ValueError("Format response API tidak didukung. Harus list atau dict dengan key 'data'/'items'.")


def load_api(url, timeout=30):
    # Menerima alamat API (url) sebagai input.
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    return _normalize_payload(response.json())