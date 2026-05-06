"""
=== ROUTES : PERFORMANCE ===
Module ini menangani semua endpoint yang berkaitan dengan data performa/produktivitas helpdesk.
Menggunakan APIRouter dari FastAPI untuk modularitas dan kemudahan maintenance.
"""

from fastapi import APIRouter, HTTPException, Depends
import psycopg2
from psycopg2.extras import RealDictCursor
import os
import calendar
from dotenv import load_dotenv
from typing import Optional
from pydantic import BaseModel, Field
from datetime import datetime, date
from app.api.auth.models import TokenPayload
from app.api.auth.dependencies import get_current_user
from app.api.auth.signature import verify_hmac_signature
from app.api.utils.periods import resolve_period_range        

# Load environment variables
load_dotenv()

# Buat router instance untuk performance endpoints
router = APIRouter(
    prefix="/api/performance",
    tags=["Performance"],
    dependencies=[Depends(verify_hmac_signature)],
)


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


def get_productivity_table_by_period(period: str) -> tuple[str, str]:
    # Mapping period -> label agar pesan response konsisten.
    period_map = {
        "daily": ("productivity_daily_summary", "harian (rentang tanggal)"),
        "monthly": ("productivity_daily_summary", "bulanan"),
        "weekly": ("productivity_daily_summary", "mingguan"),
    }
    return period_map.get(period, period_map["weekly"])


def normalize_optional_text(value: Optional[str]) -> Optional[str]:
    # Ubah string kosong jadi None agar dianggap "tidak diisi".
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


class ProductivitySearchBody(BaseModel):
    # Semua field optional supaya body boleh kosong.
    limit: Optional[str] = Field(default=None, description="Batas jumlah data hasil (1-100)", example="10")
    sort: Optional[str] = Field(default=None, description="Arah ranking: asc (kecil->besar) atau desc (besar->kecil)", example="desc")
    sort_by: Optional[str] = Field(
        default=None,
        description=(
            "Kolom ranking: productivity_score, total_ticket, response_time, resolution_time. "
            "Default productivity_score"
        ),
        example="productivity_score",
    )
    period: Optional[str] = Field(default=None, description="Mode periode: daily, weekly, monthly", example="monthly")
    start_date: Optional[str] = Field(default=None, description="Tanggal mulai untuk period=daily (YYYY-MM-DD)", example="2026-04-01")
    end_date: Optional[str] = Field(default=None, description="Tanggal akhir untuk period=daily (YYYY-MM-DD)", example="2026-04-14")
    year: Optional[int] = Field(default=None, description="Tahun untuk period=weekly/monthly", example=2026)
    month: Optional[int] = Field(default=None, description="Bulan 1-12 untuk period=weekly/monthly", example=4)
    week_of_month: Optional[int] = Field(default=None, description="Minggu ke-1..4 untuk period=weekly", example=2)
    helpdesk_name: Optional[str] = Field(
        default=None,
        description=(
            "Filter nama helpdesk (contains, TIDAK case-sensitive). "
            "Contoh: 'andi', 'Andi', 'ANDI' diperlakukan sama"
        ),
        example="andi",
    )
    helpdesk_id: Optional[str] = Field(
        default=None,
        description="Filter user_id helpdesk (exact match, mengabaikan dash dan huruf besar/kecil)",
        example="agent-001",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "period": "daily",
                    "start_date": "2026-04-01",
                    "end_date": "2026-04-14",
                    "sort_by": "productivity_score",
                    "sort": "desc",
                    "limit": "10",
                },
                {
                    "period": "weekly",
                    "year": 2026,
                    "month": 4,
                    "week_of_month": 2,
                    "sort_by": "response_time",
                    "sort": "asc",
                },
                {
                    "period": "monthly",
                    "year": 2026,
                    "month": 4,
                    "sort_by": "total_ticket",
                    "sort": "desc",
                    "helpdesk_name": "andi",
                },
                {
                    "period": "monthly",
                    "year": 2026,
                    "month": 4,
                    "sort_by": "total_ticket",
                    "sort": "desc",
                    "helpdesk_name": "ANDI",
                },
            ]
        }
    }


class ProductivityRankRow(BaseModel):
    user_id: str = Field(description="ID helpdesk", example="agent-001")
    name: str = Field(description="Nama helpdesk", example="Andi")
    position: Optional[str] = Field(default=None, description="Posisi/jabatan helpdesk", example="Helpdesk")
    total_ticket: int = Field(description="Total tiket pada periode filter", example=128)
    response_time: float = Field(description="Rata-rata response time (jam)", example=1.75)
    resolution_time: float = Field(description="Rata-rata resolution time (jam)", example=5.3)
    completion_rate: float = Field(description="Persentase penyelesaian berbobot (0..1)", example=0.9231)
    sla: float = Field(description="Alias completion_rate untuk kompatibilitas", example=0.9231)
    weighted_ticket: int = Field(description="Akumulasi bobot tiket berdasarkan prioritas", example=156)
    volume_norm: float = Field(description="Normalisasi volume tiket (0..1)", example=0.8125)
    total_ticket_norm: float = Field(description="Alias volume_norm untuk kompatibilitas", example=0.8125)
    response_time_norm: float = Field(description="Normalisasi response time (0..1, makin besar makin baik)", example=0.7442)
    resolution_time_norm: float = Field(description="Normalisasi resolution time (0..1, makin besar makin baik)", example=0.7011)
    productivity_score: float = Field(description="Skor produktivitas akhir (0..1)", example=0.8234)


class ProductivitySearchResponse(BaseModel):
    status: str = Field(description="Status response API", example="success")
    message: str = Field(description="Pesan hasil proses", example="Berhasil mengambil data produktivitas (mingguan) sesuai filter")
    data: list[ProductivityRankRow] = Field(description="Daftar ranking produktivitas")


class ApiErrorResponse(BaseModel):
    detail: str = Field(description="Detail error", example="Nilai sort hanya boleh 'asc' atau 'desc'")


# ==================== ENDPOINTS ====================

@router.post(
    "/productivity",
    summary="Search Productivity Rank",
    response_model=ProductivitySearchResponse,
    response_description="Response ranking produktivitas sesuai filter period, sort, dan helpdesk",
    responses={
        200: {
            "description": "Sukses mengambil data produktivitas",
            "content": {
                "application/json": {
                    "examples": {
                        "success_with_data": {
                            "summary": "Response berhasil dengan data",
                            "value": {
                                "status": "success",
                                "message": "Berhasil mengambil data produktivitas (mingguan) sesuai filter",
                                "data": [
                                    {
                                        "user_id": "agent-001",
                                        "name": "Andi",
                                        "position": "Helpdesk",
                                        "total_ticket": 128,
                                        "response_time": 1.75,
                                        "resolution_time": 5.3,
                                        "completion_rate": 0.9231,
                                        "sla": 0.9231,
                                        "weighted_ticket": 156,
                                        "volume_norm": 0.8125,
                                        "total_ticket_norm": 0.8125,
                                        "response_time_norm": 0.7442,
                                        "resolution_time_norm": 0.7011,
                                        "productivity_score": 0.8234,
                                    }
                                ],
                            },
                        },
                        "success_no_data": {
                            "summary": "Response berhasil tanpa data",
                            "value": {
                                "status": "success",
                                "message": "Tidak ada data produktivitas untuk filter yang diberikan (harian (rentang tanggal))",
                                "data": [],
                            },
                        },
                    }
                }
            },
        },
        400: {
            "model": ApiErrorResponse,
            "description": "Validasi request gagal",
            "content": {
                "application/json": {
                    "examples": {
                        "invalid_sort": {
                            "summary": "sort tidak valid",
                            "value": {
                                "detail": "Nilai sort hanya boleh 'asc' atau 'desc'"
                            },
                        },
                        "invalid_period": {
                            "summary": "period tidak valid",
                            "value": {
                                "detail": "Nilai period hanya boleh 'daily', 'weekly', atau 'monthly'"
                            },
                        },
                        "missing_weekly_field": {
                            "summary": "weekly tanpa week_of_month",
                            "value": {
                                "detail": "Field 'week_of_month' wajib diisi untuk period weekly"
                            },
                        },
                    }
                }
            },
        },
        500: {
            "model": ApiErrorResponse,
            "description": "Kesalahan internal server/database",
            "content": {
                "application/json": {
                    "examples": {
                        "database_error": {
                            "summary": "Database error",
                            "value": {
                                "detail": "Kesalahan database: connection refused"
                            },
                        }
                    }
                }
            },
        }
    },
    description=(
        "Mengambil ranking produktivitas helpdesk dari source harian (analytics.productivity_daily_summary) "
        "dengan satu endpoint filter.\n\n"
        "KONTRAK REQUEST BODY\n"
        "1) Filter periode (period)\n"
        "- daily: wajib start_date + end_date (YYYY-MM-DD)\n"
        "- weekly: wajib year + month + week_of_month (1..4)\n"
        "- monthly: wajib year + month\n"
        "- default period: weekly\n\n"
        "2) Ranking dan urutan\n"
        "- sort_by: productivity_score | total_ticket | response_time | resolution_time\n"
        "- default sort_by: productivity_score\n"
        "- sort: asc | desc\n"
        "- default sort: desc\n\n"
        "3) Filter helpdesk (opsional)\n"
        "- helpdesk_name: contains dan TIDAK case-sensitive\n"
        "  Contoh: andi = Andi = ANDI\n"
        "- helpdesk_id: exact match, mengabaikan dash dan huruf besar/kecil\n\n"
        "4) limit opsional\n"
        "- 1 sampai 100"
    ),
)
def search_productivity(payload: ProductivitySearchBody):
    """
    Search productivity rank dengan request body fleksibel (single endpoint).

    Mode filter:
    - daily: period=daily, start_date, end_date
    - weekly: period=weekly, year, month, week_of_month
    - monthly: period=monthly, year, month

    Default jika period tidak dikirim: weekly.

    Semua field bersifat opsional, contoh body:
    {
        "limit": "",
        "sort": "",
        "sort_by": "",
        "period": "",
        "start_date": "",
        "end_date": "",
        "year": null,
        "month": null,
        "week_of_month": null,
        "helpdesk_name": "",
        "helpdesk_id": ""
    }

    Default jika kosong:
    - period: weekly
    - sort: desc
    - sort_by: productivity_score
    - limit: tanpa limit
    """

    try:
        # Resolve period range using shared utility; convert its errors into HTTP errors.
        try:
            parsed_start_date, parsed_end_date, period_input = resolve_period_range(payload)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))

        # Normalisasi input lain
        sort_input = (normalize_optional_text(payload.sort) or "desc").lower()
        sort_by_input = (normalize_optional_text(payload.sort_by) or "productivity_score").lower()
        helpdesk_name = normalize_optional_text(payload.helpdesk_name)
        helpdesk_id = normalize_optional_text(payload.helpdesk_id)
        limit_input = normalize_optional_text(payload.limit)

        if sort_input not in ["asc", "desc"]:
            raise HTTPException(
                status_code=400,
                detail="Nilai sort hanya boleh 'asc' atau 'desc'"
            )

        sort_by_map = {
            "productivity_score": "productivity_score",
            "total_ticket": "total_ticket",
            "response_time": "response_time",
            "resolution_time": "resolution_time",
        }
        sort_by_column = sort_by_map.get(sort_by_input)
        if sort_by_column is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Nilai sort_by hanya boleh 'productivity_score', 'total_ticket', "
                    "'response_time', atau 'resolution_time'"
                )
            )

        table_name, period_label = get_productivity_table_by_period(period_input)

        # Validasi limit jika diisi.
        parsed_limit = None
        if limit_input is not None:
            if not limit_input.isdigit():
                raise HTTPException(
                    status_code=400,
                    detail="Nilai limit harus angka positif"
                )
            parsed_limit = int(limit_input)
            if parsed_limit < 1 or parsed_limit > 100:
                raise HTTPException(
                    status_code=400,
                    detail="Nilai limit harus di antara 1 sampai 100"
                )

        connection = get_db_connection()
        cursor = connection.cursor()

        aggregated_where_clauses = []
        aggregated_params = [parsed_start_date, parsed_end_date]

        if helpdesk_name:
            aggregated_where_clauses.append("LOWER(name) LIKE LOWER(%s)")
            aggregated_params.append(f"%{helpdesk_name}%")

        if helpdesk_id:
            aggregated_where_clauses.append("REPLACE(LOWER(user_id), '-', '') = REPLACE(LOWER(%s), '-', '')")
            aggregated_params.append(helpdesk_id)

        aggregated_filter_sql = ""
        if aggregated_where_clauses:
            aggregated_filter_sql = " AND " + " AND ".join(aggregated_where_clauses)

        query = f"""
            WITH aggregated AS (
                SELECT
                    user_id,
                    name,
                    position,
                    SUM(total_ticket) AS total_ticket,
                    COALESCE(SUM(response_time_sum) / NULLIF(SUM(total_ticket)::DOUBLE PRECISION, 0), 0) AS response_time,
                    COALESCE(SUM(resolution_time_sum) / NULLIF(SUM(total_ticket)::DOUBLE PRECISION, 0), 0) AS resolution_time,
                    SUM(weighted_ticket) AS weighted_ticket,
                    COALESCE(SUM(weighted_completed_sum), 0) AS weighted_completed
                FROM analytics.productivity_daily_summary
                WHERE ticket_date >= %s AND ticket_date <= %s{aggregated_filter_sql}
                GROUP BY user_id, name, position
            ),
            normalized AS (
                SELECT
                    user_id,
                    name,
                    position,
                    total_ticket,
                    response_time,
                    resolution_time,
                    weighted_ticket,
                    COALESCE(weighted_completed / NULLIF(weighted_ticket::DOUBLE PRECISION, 0), 0) AS weighted_completion_rate,
                    COALESCE(weighted_ticket::DOUBLE PRECISION / NULLIF(MAX(weighted_ticket) OVER (), 0), 0) AS volume_norm,
                    GREATEST(0, LEAST(1, 1 - COALESCE(response_time / NULLIF(MAX(response_time) OVER (), 0), 0))) AS response_time_norm,
                    GREATEST(0, LEAST(1, 1 - COALESCE(resolution_time / NULLIF(MAX(resolution_time) OVER (), 0), 0))) AS resolution_time_norm
                FROM aggregated
            )
            SELECT
                user_id,
                name,
                position,
                total_ticket,
                ROUND(response_time::NUMERIC, 2) AS response_time,
                ROUND(resolution_time::NUMERIC, 2) AS resolution_time,
                ROUND(weighted_completion_rate::NUMERIC, 4) AS completion_rate,
                ROUND(weighted_completion_rate::NUMERIC, 4) AS sla,
                weighted_ticket,
                ROUND(volume_norm::NUMERIC, 4) AS volume_norm,
                ROUND(volume_norm::NUMERIC, 4) AS total_ticket_norm,
                ROUND(response_time_norm::NUMERIC, 4) AS response_time_norm,
                ROUND(resolution_time_norm::NUMERIC, 4) AS resolution_time_norm,
                ROUND((
                    (0.35 * volume_norm)
                    + (0.35 * weighted_completion_rate)
                    + (0.15 * response_time_norm)
                    + (0.15 * resolution_time_norm)
                )::NUMERIC, 4) AS productivity_score
            FROM normalized
        """

        params = aggregated_params

        query += f" ORDER BY {sort_by_column} {sort_input.upper()}"

        if parsed_limit is not None:
            query += " LIMIT %s"
            params.append(parsed_limit)

        cursor.execute(query, tuple(params))
        results = cursor.fetchall()

        cursor.close()
        connection.close()

        if not results:
            return format_response(
                status="success",
                message=f"Tidak ada data produktivitas untuk filter yang diberikan ({period_label})",
                data=[]
            )

        return format_response(
            status="success",
            message=f"Berhasil mengambil data produktivitas ({period_label}) sesuai filter",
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
