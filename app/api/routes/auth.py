"""Routes untuk autentikasi (register, login, refresh token, logout)."""

from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
import os
import psycopg2
from psycopg2.extras import RealDictCursor
from app.api.auth.dependencies import get_current_user, get_current_user_optional
from app.api.auth.models import (
    UserRegister,
    UserLogin,
    TokenResponse,
    UserResponse,
    LogoutResponse,
    TokenPayload,
)
from app.api.auth.utils import (
    hash_password, verify_password,
    create_access_token, create_refresh_token,
    decode_refresh_token, ACCESS_TOKEN_EXPIRATION_MINUTES,
    REFRESH_TOKEN_EXPIRATION_DAYS,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

REFRESH_COOKIE_NAME = os.getenv("REFRESH_COOKIE_NAME", "refresh_token")
COOKIE_SECURE = os.getenv("REFRESH_COOKIE_SECURE", "false").strip().lower() == "true"
COOKIE_SAMESITE = os.getenv("REFRESH_COOKIE_SAMESITE", "lax")
COOKIE_PATH = os.getenv("REFRESH_COOKIE_PATH", "/api/auth")


def set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path=COOKIE_PATH,
        max_age=REFRESH_TOKEN_EXPIRATION_DAYS * 24 * 60 * 60,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=COOKIE_PATH,
    )


def get_connection():
    """Helper koneksi database."""
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5433"),
        dbname=os.getenv("DB_NAME", "helpdesk_analytics"),
        user=os.getenv("DB_USER", "helpdesk"),
        password=os.getenv("DB_PASSWORD", "helpdesk123"),
        cursor_factory=RealDictCursor,
    )


def ensure_users_table():
    """Buat tabel users dan revoked_tokens jika belum ada."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS public.users (
                        user_id SERIAL PRIMARY KEY,
                        username VARCHAR(50) NOT NULL UNIQUE,
                        email VARCHAR(100) NOT NULL UNIQUE,
                        password_hash VARCHAR(255) NOT NULL,
                        full_name VARCHAR(100),
                        is_active BOOLEAN DEFAULT TRUE,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS public.revoked_tokens (
                        revoked_id SERIAL PRIMARY KEY,
                        jti VARCHAR(128) NOT NULL UNIQUE,
                        token_type VARCHAR(20) NOT NULL,
                        user_id INTEGER,
                        expires_at TIMESTAMP NOT NULL,
                        revoked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cur.execute("""
                    CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires_at
                    ON public.revoked_tokens(expires_at)
                """)
            conn.commit()
    except Exception as e:
        print(f"[Warn] Gagal buat/cek tabel users: {e}")


def initialize_auth_schema() -> None:
    """Inisialisasi schema auth; dipanggil saat startup aplikasi."""
    ensure_users_table()


def is_refresh_token_revoked(jti: str) -> bool:
    if not jti:
        return True

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM public.revoked_tokens WHERE jti = %s LIMIT 1", (jti,))
            return cur.fetchone() is not None


def revoke_refresh_token(jti: str, user_id: int, exp_timestamp: int) -> None:
    expires_at = datetime.utcfromtimestamp(exp_timestamp)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.revoked_tokens (jti, token_type, user_id, expires_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (jti) DO NOTHING
                """,
                (jti, "refresh", user_id, expires_at),
            )
        conn.commit()


def _authenticate_user(username: str, password: str):
    """Validasi kredensial dan kembalikan data user jika cocok."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, username, email, password_hash, full_name, created_at, is_active
                FROM public.users
                WHERE username = %s
            """, (username,))

            user = cur.fetchone()
            if not user:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Username atau password salah"
                )

            if not verify_password(password, user["password_hash"]):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Username atau password salah"
                )

            if not user["is_active"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="User tidak aktif"
                )

            return user


def _build_token_response(user):
    access_token = create_access_token(user["user_id"], user["username"])
    refresh_token = create_refresh_token(user["user_id"], user["username"])

    user_response = UserResponse(
        user_id=user["user_id"],
        username=user["username"],
        email=user["email"],
        full_name=user["full_name"],
        created_at=user["created_at"],
        is_active=user["is_active"]
    )

    return access_token, refresh_token, user_response


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(user: UserRegister):
    """Register user baru."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                # Cek apakah username sudah ada.
                cur.execute("SELECT user_id FROM public.users WHERE username = %s", (user.username,))
                if cur.fetchone():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Username sudah dipakai"
                    )
                
                # Cek apakah email sudah ada.
                cur.execute("SELECT user_id FROM public.users WHERE email = %s", (user.email,))
                if cur.fetchone():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Email sudah dipakai"
                    )
                
                # Insert user baru dengan password terenkripsi.
                try:
                    password_hash = hash_password(user.password)
                except ValueError as error:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Password tidak valid untuk diproses: {str(error)}"
                    )
                cur.execute("""
                    INSERT INTO public.users (username, email, password_hash, full_name)
                    VALUES (%s, %s, %s, %s)
                    RETURNING user_id, username, email, full_name, created_at, is_active
                """, (user.username, user.email, password_hash, user.full_name))
                
                result = cur.fetchone()
            conn.commit()
        
        return UserResponse(**result)
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal register user: {str(e)}"
        )


@router.post("/login", response_model=TokenResponse)
def login(credentials: UserLogin, response: Response):
    """Login web frontend: return access token dan set refresh token di HttpOnly cookie."""
    try:
        user = _authenticate_user(credentials.username, credentials.password)
        access_token, refresh_token, user_response = _build_token_response(user)
        
        set_refresh_cookie(response, refresh_token)

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="Bearer",
            expires_in=ACCESS_TOKEN_EXPIRATION_MINUTES * 60,
            user=user_response
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal login: {str(e)}"
        )


@router.post("/token", response_model=TokenResponse)
def login_for_docs(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    """Login berbasis OAuth2 password flow untuk Swagger UI /docs."""
    try:
        user = _authenticate_user(form_data.username, form_data.password)
        access_token, refresh_token, user_response = _build_token_response(user)

        set_refresh_cookie(response, refresh_token)

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="Bearer",
            expires_in=ACCESS_TOKEN_EXPIRATION_MINUTES * 60,
            user=user_response
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal login docs: {str(e)}"
        )


@router.get("/me", response_model=UserResponse)
def get_my_profile(
    request: Request,
    current_user: TokenPayload | None = Depends(get_current_user_optional),
):
    """Ambil profil user login untuk kebutuhan header/welcome banner frontend.

    Prioritas auth:
    1) Access token Bearer (jika ada dan valid)
    2) Refresh token HttpOnly cookie (fallback)
    """
    try:
        resolved_user_id = None

        if current_user is not None:
            resolved_user_id = current_user.user_id
        else:
            refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
            if not refresh_token:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Not authenticated"
                )

            payload = decode_refresh_token(refresh_token)
            if payload is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Not authenticated"
                )

            jti = payload.get("jti")
            if is_refresh_token_revoked(jti):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Not authenticated"
                )

            resolved_user_id = payload.get("user_id")

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT user_id, username, email, full_name, created_at, is_active
                    FROM public.users
                    WHERE user_id = %s
                    """,
                    (resolved_user_id,),
                )
                user = cur.fetchone()

                if not user:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="User tidak ditemukan"
                    )

                if not user["is_active"]:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="User tidak aktif"
                    )

        return UserResponse(**user)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal mengambil profil user: {str(e)}"
        )


@router.post("/refresh", response_model=TokenResponse)
def refresh_access_token(request: Request, response: Response):
    """Refresh access token web frontend: baca refresh token dari HttpOnly cookie."""
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh cookie tidak ditemukan. Silakan login kembali."
        )

    # Decode dan validasi refresh token.
    payload = decode_refresh_token(refresh_token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token tidak valid atau sudah expired. Silakan login kembali."
        )
    
    try:
        user_id = payload.get("user_id")
        username = payload.get("username")
        jti = payload.get("jti")

        if is_refresh_token_revoked(jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token sudah logout/dicabut. Silakan login kembali."
            )
        
        # Query user dari database untuk ambil data terbaru (cek apakah masih aktif, etc).
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT user_id, username, email, password_hash, full_name, created_at, is_active
                    FROM public.users
                    WHERE user_id = %s
                """, (user_id,))
                
                user = cur.fetchone()
                if not user:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="User tidak ditemukan"
                    )
                
                # Cek apakah user masih aktif.
                if not user["is_active"]:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="User tidak aktif"
                    )
        
        # Refresh token rotation: revoke token lama, issue token baru.
        token_exp = payload.get("exp")
        if not token_exp:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Refresh token tidak memiliki metadata expiration yang valid."
            )

        revoke_refresh_token(jti, user_id, token_exp)

        new_access_token = create_access_token(user_id, username)
        new_refresh_token = create_refresh_token(user_id, username)
        set_refresh_cookie(response, new_refresh_token)

        user_response = UserResponse(
            user_id=user["user_id"],
            username=user["username"],
            email=user["email"],
            full_name=user["full_name"],
            created_at=user["created_at"],
            is_active=user["is_active"]
        )

        return TokenResponse(
            access_token=new_access_token,
            token_type="Bearer",
            expires_in=ACCESS_TOKEN_EXPIRATION_MINUTES * 60,
            user=user_response
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal refresh token: {str(e)}"
        )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    current_user: TokenPayload | None = Depends(get_current_user_optional),
):
    """Logout web frontend: revoke refresh cookie token lalu clear cookie.

    Endpoint tetap menerima logout berbasis cookie walau access token sudah tidak ada/expired.
    """
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh cookie tidak ditemukan."
        )

    payload = decode_refresh_token(refresh_token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token tidak valid atau sudah expired."
        )

    token_user_id = payload.get("user_id")
    token_jti = payload.get("jti")
    token_exp = payload.get("exp")

    if current_user is not None and token_user_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Refresh token bukan milik user yang sedang login."
        )

    if not token_jti or not token_exp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Refresh token tidak memiliki metadata revocation yang valid."
        )

    try:
        revoke_refresh_token(token_jti, token_user_id, token_exp)
        clear_refresh_cookie(response)
        return LogoutResponse()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal logout: {str(e)}"
        )
