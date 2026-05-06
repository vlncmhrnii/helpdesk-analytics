"""Validasi signature request ala legacy project (X-TIMESTAMP + X-SIGNATURE)."""

import hashlib
import hmac
import os
from datetime import datetime, timezone

from fastapi import Header, HTTPException, Request, status

# Determine at import time whether legacy HMAC signature checking is enabled.
# When disabled we still keep the dependency callable but hide header params
# from OpenAPI by setting `include_in_schema=False` on the Header defaults.
_ENABLE_HMAC_SIGNATURE = os.getenv("ENABLE_HMAC_SIGNATURE", "true").strip().lower() == "true"
_HEADER_INCLUDE = bool(_ENABLE_HMAC_SIGNATURE)
# Header default objects (used as default values in function signature).
_X_TIMESTAMP_HEADER = Header(default=None, alias="X-TIMESTAMP", include_in_schema=_HEADER_INCLUDE)
_X_SIGNATURE_HEADER = Header(default=None, alias="X-SIGNATURE", include_in_schema=_HEADER_INCLUDE)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_body(raw_body: bytes) -> str:
    if not raw_body:
        return ""
    # Samakan dengan script lama: hapus whitespace lalu lowercase.
    return "".join(raw_body.decode("utf-8", errors="ignore").split()).lower()


def _build_string_to_sign(method: str, path: str, body_hash: str, timestamp: str) -> str:
    return f"{method}:{path}:{body_hash}:{timestamp}"


async def verify_hmac_signature(
    request: Request,
    x_timestamp: str | None = _X_TIMESTAMP_HEADER,
    x_signature: str | None = _X_SIGNATURE_HEADER,
) -> None:
    """Validasi HMAC signature untuk semua endpoint API ala project lama.

    If `_ENABLE_HMAC_SIGNATURE` is False the dependency is a no-op; by
    setting `include_in_schema=False` on the Header defaults above we hide
    the `X-TIMESTAMP`/`X-SIGNATURE` parameters from the generated OpenAPI
    docs when the feature is disabled.
    """
    if not _ENABLE_HMAC_SIGNATURE:
        return

    client_secret = os.getenv("CLIENT_SECRET", "").strip()
    if not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server misconfiguration: CLIENT_SECRET belum diset.",
        )

    if not x_timestamp or not x_signature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Header X-TIMESTAMP dan X-SIGNATURE wajib diisi.",
        )

    try:
        request_time = datetime.fromisoformat(x_timestamp)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Format X-TIMESTAMP tidak valid. Gunakan ISO-8601, contoh 2026-04-16T10:20:30+07:00",
        )

    tolerance_seconds = int(os.getenv("SIGNATURE_TOLERANCE_SECONDS", "300"))
    now_utc = datetime.now(timezone.utc)
    request_utc = _to_utc(request_time)
    age_seconds = abs((now_utc - request_utc).total_seconds())

    if age_seconds > tolerance_seconds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-TIMESTAMP sudah kedaluwarsa atau beda waktu terlalu jauh.",
        )

    body_bytes = await request.body()
    normalized_body = _normalize_body(body_bytes)
    body_hash = hashlib.sha256(normalized_body.encode("utf-8")).hexdigest()

    string_to_sign = _build_string_to_sign(
        request.method.upper(),
        request.url.path,
        body_hash,
        x_timestamp,
    )

    expected_signature = hmac.new(
        client_secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha512,
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, x_signature.lower()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-SIGNATURE tidak valid.",
        )
