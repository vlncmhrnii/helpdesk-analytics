from fastapi import APIRouter, HTTPException, Depends
import os
import psycopg2
from psycopg2.extras import RealDictCursor
from app.api.auth.models import TokenPayload
from app.api.auth.dependencies import get_current_user
from app.api.auth.signature import verify_hmac_signature

router = APIRouter(
    prefix="/api/system",
    tags=["system"],
    dependencies=[Depends(verify_hmac_signature)],
)


def get_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5433"),
        dbname=os.getenv("DB_NAME", "helpdesk_analytics"),
        user=os.getenv("DB_USER", "helpdesk"),
        password=os.getenv("DB_PASSWORD", "helpdesk123"),
        cursor_factory=RealDictCursor,
    )


@router.get("/etl-last-run")
def get_etl_last_run(current_user: TokenPayload = Depends(get_current_user)):
    query = """
        SELECT
            run_id,
            status,
            started_at,
            ended_at,
            duration_seconds,
            rows_ticket_raw,
            rows_user_raw,
            rows_productivity,
            rows_behavior,
            rows_growth,
            rows_summaries,
            error_message,
            created_at
        FROM analytics.etl_run_history
        ORDER BY started_at DESC
        LIMIT 1;
    """

    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(query)
                result = cursor.fetchone()
                if not result:
                    return {"status": "no-data", "message": "Belum ada riwayat ETL."}
                return result
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Gagal mengambil riwayat ETL: {error}")