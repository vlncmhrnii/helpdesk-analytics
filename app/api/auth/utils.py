"""Utility untuk password hashing dan JWT token management."""

import os
import jwt
from passlib.context import CryptContext
from typing import Optional
import secrets
import time

# Konfigurasi password hashing (bcrypt).
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Konfigurasi JWT.
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
JWT_REFRESH_SECRET_KEY = os.getenv("JWT_REFRESH_SECRET_KEY")
JWT_ALGORITHM = "HS256"

# Token expiration (access token 15 min, refresh token 7 hari).
ACCESS_TOKEN_EXPIRATION_MINUTES = int(os.getenv("JWT_ACCESS_EXPIRATION_MINUTES", "15"))
REFRESH_TOKEN_EXPIRATION_DAYS = int(os.getenv("JWT_REFRESH_EXPIRATION_DAYS", "7"))


def hash_password(password: str) -> str:
    """Hash password menggunakan bcrypt."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifikasi plain password terhadap hash."""
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: int, username: str, jti: str = None) -> str:
    """Generate JWT access token untuk user (short-lived, 15 menit)."""
    now_ts = int(time.time())
    exp_ts = now_ts + (ACCESS_TOKEN_EXPIRATION_MINUTES * 60)
    
    if jti is None:
        jti = secrets.token_urlsafe(16)  # Unique token ID untuk revocation tracking.
    
    payload = {
        "user_id": user_id,
        "username": username,
        "type": "access",
        "jti": jti,
        "iat": now_ts,
        "exp": exp_ts,
    }
    
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token


def create_refresh_token(user_id: int, username: str) -> str:
    """Generate JWT refresh token untuk user (long-lived, 7 hari)."""
    now_ts = int(time.time())
    exp_ts = now_ts + (REFRESH_TOKEN_EXPIRATION_DAYS * 24 * 60 * 60)
    jti = secrets.token_urlsafe(16)
    
    payload = {
        "user_id": user_id,
        "username": username,
        "type": "refresh",
        "jti": jti,
        "iat": now_ts,
        "exp": exp_ts,
    }
    
    token = jwt.encode(payload, JWT_REFRESH_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token


def decode_access_token(token: str) -> Optional[dict]:
    """Decode dan validasi JWT access token."""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        
        # Validasi token type harus access.
        if payload.get("type") != "access":
            return None
        
        # Timestamp validation (iat tidak boleh di masa depan, agar aman dari clock skew).
        now = int(time.time())
        if payload.get("iat", 0) > now:
            return None
        
        return payload
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


def decode_refresh_token(token: str) -> Optional[dict]:
    """Decode dan validasi JWT refresh token."""
    try:
        payload = jwt.decode(token, JWT_REFRESH_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        
        # Validasi token type harus refresh.
        if payload.get("type") != "refresh":
            return None
        
        # Timestamp validation.
        now = int(time.time())
        if payload.get("iat", 0) > now:
            return None
        
        return payload
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
