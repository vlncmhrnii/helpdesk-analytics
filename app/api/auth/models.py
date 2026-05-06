from pydantic import BaseModel, Field, validator
from typing import Optional
from datetime import datetime


class UserRegister(BaseModel):
    """Schema untuk registrasi user baru."""
    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., pattern=r"^[\w\.-]+@[\w\.-]+\.\w+$")
    password: str = Field(..., min_length=8)
    full_name: Optional[str] = Field(None, max_length=100)

    @validator("username")
    def username_alphanumeric(cls, v):
        """Username hanya boleh huruf, angka, underscore."""
        if not v.replace("_", "").isalnum():
            raise ValueError("Username hanya boleh huruf, angka, dan underscore")
        return v

    @validator("password")
    def password_bcrypt_limit(cls, v):
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password terlalu panjang. Maksimal 72 byte untuk bcrypt.")
        return v


class UserLogin(BaseModel):
    """Schema untuk login user."""
    username: str
    password: str

    @validator("password")
    def password_bcrypt_limit(cls, v):
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password terlalu panjang. Maksimal 72 byte untuk bcrypt.")
        return v


class TokenRefreshRequest(BaseModel):
    """Schema untuk refresh access token menggunakan refresh token."""
    refresh_token: str = Field(..., description="Refresh token dari login sebelumnya")


class LogoutRequest(BaseModel):
    """Schema untuk logout dengan refresh token."""
    refresh_token: str = Field(..., description="Refresh token yang ingin dinonaktifkan")


class LogoutResponse(BaseModel):
    """Response saat logout berhasil."""
    status: str = "success"
    message: str = "Logout berhasil"


class UserResponse(BaseModel):
    """Response user (tanpa password)."""
    user_id: int
    username: str
    email: str
    full_name: Optional[str]
    created_at: datetime
    is_active: bool

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    """Response login/refresh untuk web frontend (refresh token disimpan di HttpOnly cookie)."""
    access_token: str = Field(..., description="Access token untuk autentikasi request (short-lived, ~15 min)")
    refresh_token: Optional[str] = Field(None, description="Opsional untuk kompatibilitas legacy; web frontend pakai HttpOnly cookie")
    token_type: str = Field(default="Bearer", description="JWT token type")
    expires_in: int = Field(..., description="Access token expiration time dalam seconds")
    user: UserResponse

    class Config:
        json_schema_extra = {
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "Bearer",
                "expires_in": 900,
                "user": {
                    "user_id": 1,
                    "username": "john_doe",
                    "email": "john@example.com",
                    "full_name": "John Doe",
                    "created_at": "2024-01-15T10:30:00",
                    "is_active": True
                }
            }
        }


class TokenPayload(BaseModel):
    """Payload inside JWT token - untuk access dan refresh token."""
    user_id: int
    username: str
    iat: int  # Issued at (timestamp)
    exp: int  # Expiration (timestamp)
    type: str  # Token type: "access" atau "refresh"
    jti: Optional[str] = None
