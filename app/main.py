from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import os
import uvicorn
from dotenv import load_dotenv

# Load env file early so modules that read os.getenv at import-time
# observe values from .env (e.g. ENABLE_HMAC_SIGNATURE).
load_dotenv()

from app.api.routes.performance import router as performance_router
from app.api.routes.summaries import router as summaries_router
from app.api.routes.behaviors import router as behaviors_router
from app.api.routes.growth import router as growth_router
from app.api.routes.system import router as system_router
from app.api.routes.auth import router as auth_router
from app.api.routes.auth import initialize_auth_schema


def _parse_cors_origins() -> list[str]:
    """Ambil daftar origin frontend dari env CORS_ALLOW_ORIGINS (pisah koma)."""
    raw = os.getenv("CORS_ALLOW_ORIGINS", "*")
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["*"]

# Inisialisasi aplikasi FastAPI beserta informasi yang tampil di Swagger docs.
app = FastAPI(
    # docs_url=None,
    title="Helpdesk Analytics API",
    description=(
        "API untuk analytics helpdesk dengan data ticket, summary, growth, dan performance.\n\n"
        "Panduan singkat productivity rank:\n"
        "- Default period: weekly\n"
        "- daily: period=daily, wajib start_date dan end_date\n"
        "- weekly: period=weekly, wajib year, month, week_of_month\n"
        "- monthly: period=monthly, wajib year dan month\n"
        "- sort_by tersedia: productivity_score, total_ticket, response_time, resolution_time\n\n"
        "Panduan singkat behavior hourly:\n"
        "- sort_by=all: ringkasan semua helpdesk\n"
        "- sort_by=helpdesk: wajib helpdesk_id atau helpdesk_name\n"
        "- helpdesk_name bersifat contains dan tidak case-sensitive\n"
        "- period default: weekly\n\n"
        "Panduan singkat growth trend:\n"
        "- weekly: 7 hari dalam week_of_month\n"
        "- monthly: seluruh hari dalam bulan terpilih\n"
        "- satu endpoint mengembalikan data untuk chart trend dan growth rate sekaligus\n\n"
        "Panduan singkat summaries trend:\n"
        "- endpoint: POST /api/summaries/trend\n"
        "- period: weekly atau monthly\n"
        "- sort_by=all untuk semua helpdesk\n"
        "- sort_by=helpdesk untuk helpdesk spesifik (helpdesk_id/helpdesk_name)\n\n"
        "Security signature (legacy-compatible):\n"
        "- Header wajib: X-TIMESTAMP dan X-SIGNATURE\n"
        "- StringToSign: METHOD:PATH:SHA256(minified_body):X-TIMESTAMP\n"
        "- Signature: HMAC-SHA512 hex dengan CLIENT_SECRET\n\n"
        "Dokumentasi interaktif tersedia di /docs dan /redoc."
    ),
    version="1.1.0"
)

cors_origins = _parse_cors_origins()
# Dengan sistem login JWT, selalu set credentials=True untuk token bearer.
allow_credentials = True

# Aktifkan CORS supaya frontend (domain berbeda) tetap bisa memanggil API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Auth route sengaja tidak dipaksa HMAC supaya flow browser tetap sederhana.
app.include_router(auth_router)

# Router analytics/system yang masih legacy-compatible tetap dilindungi HMAC di level router.
app.include_router(performance_router)
app.include_router(summaries_router)
app.include_router(behaviors_router)
app.include_router(growth_router)
app.include_router(system_router)


@app.on_event("startup")
def startup_init() -> None:
    """Inisialisasi resource yang membutuhkan koneksi eksternal saat app start."""
    initialize_auth_schema()

@app.get("/")
def root():
    # Endpoint sederhana untuk cek apakah API hidup.
    return {"message": "API jalan"}


if __name__ == "__main__":
    # Listener bawaan saat file ini dijalankan langsung.
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8001")),
        reload=False,
    )