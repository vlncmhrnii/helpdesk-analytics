"""Migration script untuk create users table dan indexes."""

import os
import psycopg2
from psycopg2.extras import execute_values


def get_connection():
    """Helper untuk connect ke PostgreSQL."""
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5433"),
        dbname=os.getenv("DB_NAME", "helpdesk_analytics"),
        user=os.getenv("DB_USER", "helpdesk"),
        password=os.getenv("DB_PASSWORD", "helpdesk123"),
    )


def migrate():
    """Jalankan semua migration ke database."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                print("[Migration] Creating users table...")
                
                # Create users table dengan full schema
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
                
                # Create indexes untuk optimization
                cur.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON public.users(username)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON public.users(email)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_users_created_at ON public.users(created_at)")
                
                print("✓ Users table created successfully")
            
            conn.commit()
            print("[Migration] All migrations completed!")
    
    except Exception as e:
        print(f"✗ Migration failed: {e}")
        raise


if __name__ == "__main__":
    print("=" * 60)
    print("Helpdesk Analytics - Database Migration")
    print("=" * 60)
    migrate()
    print("=" * 60)
