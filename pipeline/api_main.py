from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import os
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from pipeline.routes.performance import router as performance_router

# Ambil konfigurasi dari file .env agar nilai sensitif tidak ditulis langsung di kode.
load_dotenv()

# Inisialisasi aplikasi FastAPI beserta informasi yang tampil di Swagger docs.
app = FastAPI(
    title="Helpdesk Analytics API",
    description="API untuk analytics helpdesk dengan data ticket, summary, growth, dan performance",
    version="1.0.0"
)

# Aktifkan CORS supaya frontend (domain berbeda) tetap bisa memanggil API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Daftarkan semua routers dari modules
app.include_router(performance_router)

def get_connection():
    # Helper koneksi database PostgreSQL.
    # RealDictCursor membuat hasil query berupa dictionary (lebih JSON-friendly).
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5433"),
        dbname=os.getenv("DB_NAME", "helpdesk_analytics"),
        user=os.getenv("DB_USER", "helpdesk"),
        password=os.getenv("DB_PASSWORD", "helpdesk123"),
        cursor_factory=RealDictCursor,
    )

@app.get("/")
def root():
    # Endpoint sederhana untuk cek apakah API hidup.
    return {"message": "API jalan"}