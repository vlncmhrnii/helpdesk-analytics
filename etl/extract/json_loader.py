import json


def _normalize_payload(payload):
    # Beberapa source JSON dibungkus dengan key seperti "data" atau "items".
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            return payload["data"]
        if isinstance(payload.get("items"), list):
            return payload["items"]
    raise ValueError("Format JSON tidak didukung. Harus list atau dict dengan key 'data'/'items'.")


def load_json(path):
    # path adalah lokasi file JSON yang ingin dibaca.
    with open(path, "r", encoding="utf-8") as file:
        payload = json.load(file)
    return _normalize_payload(payload)