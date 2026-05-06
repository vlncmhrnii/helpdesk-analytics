"""Dependency untuk melindungi endpoints dengan autentikasi."""

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.api.auth.utils import decode_access_token
from app.api.auth.models import TokenPayload

security = OAuth2PasswordBearer(tokenUrl="/api/auth/token")
optional_security = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)


async def get_current_user(token: str = Depends(security)) -> TokenPayload:
    """
    Dependency untuk extract dan validasi user dari JWT access token.
    Gunakan di endpoint sebagai: def endpoint(current_user: TokenPayload = Depends(get_current_user))
    """
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token tidak valid atau sudah expired. Silakan login kembali atau refresh token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    try:
        return TokenPayload(**payload)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token format tidak valid",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user_optional(token: Optional[str] = Depends(optional_security)) -> Optional[TokenPayload]:
    """
    Dependency optional untuk endpoints yang bisa diakses anonymous, tapi ada benefit kalau login.
    Gunakan di endpoint sebagai: def endpoint(current_user: Optional[TokenPayload] = Depends(get_current_user_optional))
    """
    if token is None:
        return None
    
    payload = decode_access_token(token)
    
    if payload is None:
        return None  # Return None tapi tetap lanjut execute endpoint
    
    try:
        return TokenPayload(**payload)
    except Exception:
        return None
