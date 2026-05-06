"""
=== ROUTES : BEHAVIORS ===
Behavior (pola kerja per jam) dihitung dari satu source table:
analytics.behavior_hourly_summary.

Filter period mengikuti pola productivity:
- daily: start_date + end_date
- weekly: year + month + week_of_month
- monthly: year + month
Default period: weekly
"""

from datetime import date, datetime
import calendar
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends
import psycopg2
from app.api.auth.models import TokenPayload
from app.api.auth.dependencies import get_current_user
from app.api.auth.signature import verify_hmac_signature
from psycopg2.extras import RealDictCursor
import os
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from app.api.utils.periods import PeriodRequest, resolve_period_range

# Load environment variables dari file .env
load_dotenv()

# Prefix /api/behaviors sesuai desain endpoint
router = APIRouter(
    prefix="/api/behaviors",
    tags=["Behaviors"],
    dependencies=[Depends(verify_hmac_signature)],
)


# ==================== HELPER FUNCTIONS ====================

def get_db_connection():
    # Membuat koneksi PostgreSQL dengan cursor berbentuk dictionary.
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
        "data": data,
    }


def normalize_optional_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


class BehaviorSearchBody(PeriodRequest):
    # Additional fields beyond the shared period params
    limit: Optional[str] = Field(default=None, description="Batas jumlah data hasil (1-500)", example="50")
    sort: Optional[str] = Field(default=None, description="Urutan jam: asc (00->23) atau desc (23->00)", example="asc")
    sort_by: Optional[str] = Field(
        default=None,
        description=(
            "Mode ringkasan: all (semua helpdesk) atau helpdesk (spesifik helpdesk). "
            "Jika helpdesk, wajib isi helpdesk_id atau helpdesk_name"
        ),
        example="all",
    )
    helpdesk_name: Optional[str] = Field(
        default=None,
        description=(
            "Filter nama helpdesk (contains, TIDAK case-sensitive). "
            "Contoh: 'reski', 'Reski', 'RESKI' menghasilkan filter yang sama"
        ),
        example="reski",
    )
    helpdesk_id: Optional[str] = Field(
        default=None,
        description="Filter user_id helpdesk (exact match, mengabaikan dash dan huruf besar/kecil)",
        example="5",
    )

    class Config:
        schema_extra = {
            "examples": [
                {
                    "sort_by": "all",
                    "period": "daily",
                    "start_date": "2026-04-01",
                    "end_date": "2026-04-14",
                    "sort": "asc",
                },
                {
                    "sort_by": "helpdesk",
                    "period": "weekly",
                    "year": 2026,
                    "month": 4,
                    "week_of_month": 2,
                    "helpdesk_id": "5",
                    "sort": "asc",
                },
                {
                    "sort_by": "helpdesk",
                    "period": "monthly",
                    "year": 2026,
                    "month": 4,
                    "helpdesk_name": "reski",
                    "sort": "desc",
                },
            ]
        }


class BehaviorHourlyRow(BaseModel):
    user_id: Optional[str] = Field(default=None, description="ID helpdesk (muncul pada mode sort_by=helpdesk)", example="5")
    name: Optional[str] = Field(default=None, description="Nama helpdesk (muncul pada mode sort_by=helpdesk)", example="Reski")
    position: Optional[str] = Field(default=None, description="Posisi/jabatan helpdesk (opsional)", example="Helpdesk")
    ticket_hour: int = Field(description="Jam tiket dalam format 24 jam (0..23)", example=9)
    hour_label: str = Field(description="Label jam untuk tampilan", example="09.00")
    ticket_per_hour: int = Field(description="Jumlah tiket pada jam tersebut", example=14)


class BehaviorHourlyResponse(BaseModel):
    status: str = Field(description="Status response API", example="success")
    message: str = Field(description="Pesan hasil proses", example="Berhasil mengambil behavior agregat semua helpdesk (weekly)")
    data: list[BehaviorHourlyRow] = Field(description="Daftar data behavior per jam")


class ApiErrorResponse(BaseModel):
    detail: str = Field(description="Detail error", example="Nilai period hanya boleh 'daily', 'weekly', atau 'monthly'")


# ==================== ENDPOINT ====================

@router.post(
    "/hourly",
    summary="Search Behavior Hourly",
    response_model=BehaviorHourlyResponse,
    response_model_exclude_none=True,
    response_description="Response behavior per jam, baik agregat semua helpdesk maupun spesifik helpdesk",
    responses={
        200: {
            "description": "Sukses mengambil data behavior",
            "content": {
                "application/json": {
                    "examples": {
                        "all_mode": {
                            "summary": "Mode all (agregat semua helpdesk)",
                            "value": {
                                "status": "success",
                                "message": "Berhasil mengambil behavior agregat semua helpdesk (weekly) rentang 2026-04-08 sampai 2026-04-14",
                                "data": [
                                    {
                                        "ticket_hour": 8,
                                        "hour_label": "08.00",
                                        "ticket_per_hour": 21,
                                    },
                                    {
                                        "ticket_hour": 9,
                                        "hour_label": "09.00",
                                        "ticket_per_hour": 27,
                                    },
                                ],
                            },
                        },
                        "helpdesk_mode": {
                            "summary": "Mode helpdesk (spesifik helpdesk)",
                            "value": {
                                "status": "success",
                                "message": "Berhasil mengambil behavior per helpdesk (monthly) rentang 2026-04-01 sampai 2026-04-30",
                                "data": [
                                    {
                                        "user_id": "5",
                                        "name": "Reski",
                                        "position": "Helpdesk",
                                        "ticket_hour": 9,
                                        "hour_label": "09.00",
                                        "ticket_per_hour": 7,
                                    },
                                    {
                                        "user_id": "5",
                                        "name": "Reski",
                                        "position": "Helpdesk",
                                        "ticket_hour": 10,
                                        "hour_label": "10.00",
                                        "ticket_per_hour": 4,
                                    },
                                ],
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
                        "invalid_scope": {
                            "summary": "sort_by tidak valid",
                            "value": {
                                "detail": "Nilai sort_by hanya boleh 'all' atau 'helpdesk'"
                            },
                        },
                        "missing_helpdesk_filter": {
                            "summary": "sort_by helpdesk tanpa filter helpdesk",
                            "value": {
                                "detail": "Jika sort_by='helpdesk', wajib isi helpdesk_id atau helpdesk_name"
                            },
                        },
                        "invalid_daily_date": {
                            "summary": "Format tanggal daily salah",
                            "value": {
                                "detail": "Format start_date/end_date harus YYYY-MM-DD"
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
        "Mengambil pola kerja helpdesk per jam dari analytics.behavior_hourly_summary. "
        "Default period = weekly.\n\n"
        "KONTRAK REQUEST BODY\n"
        "1) Mode ringkasan (sort_by)\n"
        "- all: ringkasan seluruh helpdesk (jangan kirim helpdesk_id/helpdesk_name)\n"
        "- helpdesk: ringkasan helpdesk tertentu (wajib kirim helpdesk_id atau helpdesk_name)\n\n"
        "2) Filter periode\n"
        "- daily: wajib start_date + end_date (YYYY-MM-DD)\n"
        "- weekly: year + month + week_of_month(1..4)\n"
        "- monthly: year + month\n\n"
        "3) Urutan hasil\n"
        "- sort=asc: urut jam 00->23\n"
        "- sort=desc: urut jam 23->00\n\n"
        "4) Filter helpdesk\n"
        "- helpdesk_name: contains dan TIDAK case-sensitive\n"
        "  Contoh: reski = Reski = RESKI\n"
        "- helpdesk_id: exact match, mengabaikan dash dan huruf besar/kecil\n\n"
        "5) limit opsional\n"
        "- 1 sampai 500"
    ),
)
def search_behavior_hourly(payload: BehaviorSearchBody, current_user: TokenPayload = Depends(get_current_user)):
    try:
        try:
            start_date, end_date, period_label = resolve_period_range(payload)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))

        sort_input = (normalize_optional_text(payload.sort) or "asc").lower()
        if sort_input not in ["asc", "desc"]:
            raise HTTPException(status_code=400, detail="Nilai sort hanya boleh 'asc' atau 'desc'")

        helpdesk_name = normalize_optional_text(payload.helpdesk_name)
        helpdesk_id = normalize_optional_text(payload.helpdesk_id)

        parsed_limit = None
        limit_input = normalize_optional_text(payload.limit)
        if limit_input is not None:
            if not limit_input.isdigit():
                raise HTTPException(status_code=400, detail="Nilai limit harus angka positif")
            parsed_limit = int(limit_input)
            if parsed_limit < 1 or parsed_limit > 500:
                raise HTTPException(status_code=400, detail="Nilai limit harus di antara 1 sampai 500")

        # sort_by dipakai sebagai mode ringkasan agar kontrak API sederhana untuk frontend.
        scope_input = (normalize_optional_text(payload.sort_by) or "all").lower()
        if scope_input in ["specific", "spesifik"]:
            scope_input = "helpdesk"

        if scope_input not in ["all", "helpdesk"]:
            raise HTTPException(
                status_code=400,
                detail="Nilai sort_by hanya boleh 'all' atau 'helpdesk'"
            )

        if scope_input == "helpdesk" and not (helpdesk_name or helpdesk_id):
            raise HTTPException(
                status_code=400,
                detail="Jika sort_by='helpdesk', wajib isi helpdesk_id atau helpdesk_name"
            )

        if scope_input == "all" and (helpdesk_name or helpdesk_id):
            raise HTTPException(
                status_code=400,
                detail="Jika sort_by='all', jangan isi helpdesk_id/helpdesk_name"
            )

        connection = get_db_connection()
        cursor = connection.cursor()

        where_clauses = ["ticket_date >= %s", "ticket_date <= %s"]
        params: list[object] = [start_date, end_date]

        if scope_input == "helpdesk":
            if helpdesk_name:
                where_clauses.append("LOWER(name) LIKE LOWER(%s)")
                params.append(f"%{helpdesk_name}%")

            if helpdesk_id:
                where_clauses.append("REPLACE(LOWER(user_id), '-', '') = REPLACE(LOWER(%s), '-', '')")
                params.append(helpdesk_id)

            query = f"""
                SELECT
                    user_id,
                    name,
                    position,
                    ticket_hour,
                    LPAD(ticket_hour::TEXT, 2, '0') || '.00' AS hour_label,
                    SUM(ticket_per_hour) AS ticket_per_hour
                FROM analytics.behavior_hourly_summary
                WHERE {' AND '.join(where_clauses)}
                GROUP BY user_id, name, position, ticket_hour
                ORDER BY ticket_hour {sort_input.upper()}, name ASC
            """
        else:
            query = f"""
                SELECT
                    ticket_hour,
                    LPAD(ticket_hour::TEXT, 2, '0') || '.00' AS hour_label,
                    SUM(ticket_per_hour) AS ticket_per_hour
                FROM analytics.behavior_hourly_summary
                WHERE {' AND '.join(where_clauses)}
                GROUP BY ticket_hour
                ORDER BY ticket_hour {sort_input.upper()}
            """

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
                message=f"Tidak ada data behavior ({period_label}) untuk filter yang diberikan",
                data=[]
            )

        scope_label = "per helpdesk" if scope_input == "helpdesk" else "agregat semua helpdesk"
        return format_response(
            status="success",
            message=(
                f"Berhasil mengambil behavior {scope_label} ({period_label}) "
                f"rentang {start_date} sampai {end_date}"
            ),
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

