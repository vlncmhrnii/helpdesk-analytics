"""
=== ROUTES : PERFORMANCE ===
Module ini menangani semua endpoint yang berkaitan dengan data performa/produktivitas helpdesk.
Menggunakan APIRouter dari FastAPI untuk modularitas dan kemudahan maintenance.
"""

from fastapi import APIRouter, HTTPException, Query
import psycopg2
from psycopg2.extras import RealDictCursor
import os
from dotenv import load_dotenv
from typing import Optional

# Load environment variables
load_dotenv()

# Buat router instance untuk performance endpoints
router = APIRouter(prefix="/api/performance", tags=["Performance"])


# ==================== HELPER FUNCTIONS ====================

def get_db_connection():
    # Connect ke PostgreSQL menggunakan psycopg2 dengan parameter dari environment variables.
    try:
        connection = psycopg2.connect(
            host=os.getenv("DB_HOST", "localhost"),
            port=os.getenv("DB_PORT", "5433"),
            database=os.getenv("DB_NAME", "helpdesk_analytics"),
            user=os.getenv("DB_USER", "helpdesk"),
            password=os.getenv("DB_PASSWORD", "helpdesk123"),
            cursor_factory=RealDictCursor,
        )
        return connection
    except psycopg2.Error as e:
        raise HTTPException(
            status_code=500,
            detail=f"Gagal terhubung ke database: {str(e)}"
        )


def format_response(status: str, message: str, data=None):
    return {
        "status": status,
        "message": message,
        "data": data
    }


# ==================== ENDPOINTS ====================

@router.get("/productivity")
def get_productivity(
    limit: Optional[int] = Query(
        None,
        ge=1,
        le=100,
        description="Jumlah data yang diambil (1-100). Default: semua"
    ),
    sort: Optional[str] = Query(
        "desc",
        pattern="^(asc|desc)$",
        description="Urutan sorting: desc (tertinggi) atau asc (terendah)"
    )
):
    """
    Ambil data produktivitas semua helpdesk.
    
    **Query Parameters :**
    - limit: Jumlah data (1-100) atau kosong untuk semua
    - sort: asc (terendah) atau desc (tertinggi), default: desc
    
    **Success Response (200):** {status, message, data: []}
    
    **Error Response (400/500):** {status: error, message, data: null}
    """
    
    try:
        # Validasi parameter sort
        if sort not in ["asc", "desc"]:
            raise HTTPException(
                status_code=400,
                detail="Parameter 'sort' hanya boleh 'asc' atau 'desc'"
            )
        
        # Terhubung ke database
        connection = get_db_connection()
        cursor = connection.cursor()
        
        # Build query dinamis
        query = "SELECT * FROM analytics.productivity_summary ORDER BY productivity_score " + sort.upper()
        if limit:
            query += f" LIMIT {limit}"
        
        # Execute dan fetch hasil
        cursor.execute(query)
        results = cursor.fetchall()
        
        # Tutup koneksi
        cursor.close()
        connection.close()
        
        # Cek apakah ada data
        if not results:
            return format_response(
                status="success",
                message="Tidak ada data produktivitas yang tersedia",
                data=[]
            )
        
        # Return success response
        return format_response(
            status="success",
            message=f"Berhasil mengambil data produktivitas helpdesk",
            data=list(results)
        )
    
    except HTTPException:
        raise
    except psycopg2.Error as db_error:
        raise HTTPException(
            status_code=500,
            detail=f"Kesalahan database: {str(db_error)}"
        )
    except Exception as general_error:
        raise HTTPException(
            status_code=500,
            detail=f"Kesalahan internal server: {str(general_error)}"
        )


@router.get("/productivity/{helpdesk_name}")
def get_productivity_by_helpdesk(helpdesk_name: str):
    """
    Ambil data produktivitas helpdesk tertentu berdasarkan nama.
    
    **Path Parameters :**
    - helpdesk_name: Nama helpdesk (case-insensitive)
    
    **Success Response (200):** {status, message, data: {}}
    
    **Error Response (404/500):** {status: error, message, data: null}
    """
    
    try:
        # Validasi input
        if not helpdesk_name or not helpdesk_name.strip():
            raise HTTPException(
                status_code=400,
                detail="Nama helpdesk tidak boleh kosong"
            )
        
        # Terhubung ke database
        connection = get_db_connection()
        cursor = connection.cursor()
        
        # Query case-insensitive
        query = "SELECT * FROM analytics.productivity_summary WHERE LOWER(name) = LOWER(%s)"
        cursor.execute(query, (helpdesk_name.strip(),))
        result = cursor.fetchone()
        
        # Tutup koneksi
        cursor.close()
        connection.close()
        
        # Cek apakah helpdesk ditemukan
        if not result:
            raise HTTPException(
                status_code=404,
                detail=f"Helpdesk dengan nama '{helpdesk_name}' tidak ditemukan"
            )
        
        # Return success response
        return format_response(
            status="success",
            message=f"Ditemukan data produktivitas untuk helpdesk '{helpdesk_name}'",
            data=dict(result)
        )
    
    except HTTPException:
        raise
    except psycopg2.Error as db_error:
        raise HTTPException(
            status_code=500,
            detail=f"Kesalahan database: {str(db_error)}"
        )
    except Exception as general_error:
        raise HTTPException(
            status_code=500,
            detail=f"Kesalahan internal server: {str(general_error)}"
        )


@router.get("/productivity/id/{helpdesk_id}")
def get_productivity_by_id(helpdesk_id: str):
    """
        Ambil data produktivitas helpdesk berdasarkan user_id asli.

    Catatan:
            Endpoint ini mencari langsung ke kolom `user_id` pada tabel
            `analytics.productivity_summary`.

    **Path Parameters :**     
            helpdesk_id: user_id helpdesk (contoh: USR01, usr-04)

    **Success Response (200):** {status, message, data: {}}

    **Error Response (400/404/500):** {status: error, message, data: null}
    """

    try:
        if not helpdesk_id or not helpdesk_id.strip():
            raise HTTPException(
                status_code=400,
                detail="user_id helpdesk tidak boleh kosong"
            )

        connection = get_db_connection()
        cursor = connection.cursor()

        query = """
        SELECT *
        FROM analytics.productivity_summary
        WHERE REPLACE(LOWER(user_id), '-', '') = REPLACE(LOWER(%s), '-', '')
        """
        cursor.execute(query, (helpdesk_id.strip(),))
        result = cursor.fetchone()

        cursor.close()
        connection.close()

        if not result:
            raise HTTPException(
                status_code=404,
                detail=f"Data helpdesk dengan user_id '{helpdesk_id}' tidak ditemukan"
            )

        return format_response(
            status="success",
            message=f"Ditemukan data produktivitas untuk user_id '{helpdesk_id}'",
            data=dict(result)
        )

    except HTTPException:
        raise
    except psycopg2.Error as db_error:
        raise HTTPException(
            status_code=500,
            detail=f"Kesalahan database: {str(db_error)}"
        )
    except Exception as general_error:
        raise HTTPException(
            status_code=500,
            detail=f"Kesalahan internal server: {str(general_error)}"
        )
