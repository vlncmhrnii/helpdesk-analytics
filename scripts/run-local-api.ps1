# Script ini untuk menjalankan FastAPI secara lokal (tanpa Docker).
# Cocok dipakai saat development agar debugging lebih cepat.
param(
    # Port lokal untuk API. Default 8001 agar tidak bentrok dengan Docker (biasanya 8000).
    [int]$Port = 8001,
    # Jika aktif, uvicorn akan reload otomatis saat file Python berubah.
    [switch]$Reload
)

# Jika ada error, langsung hentikan script agar output jelas.
$ErrorActionPreference = "Stop"

Write-Host "[INFO] Menjalankan API lokal di port $Port..."

# Cek apakah port sedang dipakai proses lain
$listen = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listen) {
    # Ambil satu proses pertama yang menempati port tersebut.
    $procId = ($listen | Select-Object -First 1).OwningProcess
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($proc) {
        Write-Host "[ERROR] Port $Port sedang dipakai oleh proses: $($proc.ProcessName) (PID: $procId)"
    } else {
        Write-Host "[ERROR] Port $Port sedang dipakai proses lain (PID: $procId)"
    }
    Write-Host "[TIP] Gunakan port lain: .\\scripts\\run-local-api.ps1 -Port 8002"
    exit 1
}

# Path interpreter Python dari virtual environment project.
$python = ".\\venv\\Scripts\\python.exe"
if (-not (Test-Path $python)) {
    # Jika venv belum ada/aktif, hentikan dengan pesan yang jelas.
    Write-Host "[ERROR] Python venv tidak ditemukan di .\\venv\\Scripts\\python.exe"
    exit 1
}

# Susun argument uvicorn sebagai array agar aman dari isu spasi/escaping.
$uvicornArgs = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port")
if ($Reload) {
    # Tambahkan hot-reload hanya saat user meminta.
    $uvicornArgs += "--reload"
}

Write-Host "[INFO] Buka docs di: http://127.0.0.1:$Port/docs"
# Jalankan server API lokal.
& $python @uvicornArgs
