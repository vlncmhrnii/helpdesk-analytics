import os
from typing import Optional

import psycopg2
from psycopg2.extras import RealDictCursor


def load_sql(query: str, dsn: Optional[str] = None):
    """Load data dari SQL query dan return list[dict]."""
    if not query or not query.strip():
        raise ValueError("SQL query tidak boleh kosong")

    source_dsn = dsn or os.getenv("SQL_SOURCE_DSN")
    if source_dsn:
        connection = psycopg2.connect(source_dsn, cursor_factory=RealDictCursor)
    else:
        connection = psycopg2.connect(
            host=os.getenv("SQL_SOURCE_HOST", os.getenv("DB_HOST", "localhost")),
            port=os.getenv("SQL_SOURCE_PORT", os.getenv("DB_PORT", "5433")),
            dbname=os.getenv("SQL_SOURCE_DB", os.getenv("DB_NAME", "helpdesk_analytics")),
            user=os.getenv("SQL_SOURCE_USER", os.getenv("DB_USER", "helpdesk")),
            password=os.getenv("SQL_SOURCE_PASSWORD", os.getenv("DB_PASSWORD", "helpdesk123")),
            cursor_factory=RealDictCursor,
        )

    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(query)
                rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()
