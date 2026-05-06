# Script ini untuk build image lalu menjalankan API di Docker.
# Semua parameter diberi default supaya bisa jalan dengan command paling singkat.
param(
  # Nama image Docker hasil build.
    [string]$ImageName = "helpdesk-analytics",
  # Nama container Docker saat running.
    [string]$ContainerName = "helpdesk-analytics-container",
  # Port di host/local machine.
    [int]$HostPort = 8000,
  # Port di dalam container (sesuai uvicorn default di Dockerfile).
    [int]$ContainerPort = 8000
)

# Stop on error agar tidak lanjut ke langkah berikutnya jika ada yang gagal.
$ErrorActionPreference = "Stop"

Write-Host "[INFO] Build image Docker: $ImageName"
# Build image dari Dockerfile pada root project.
docker build -t $ImageName .

Write-Host "[INFO] Hapus container lama (jika ada): $ContainerName"
# Cek apakah container lama masih ada, jika ada akan diganti.
$existing = docker ps -a --filter "name=^$ContainerName$" --format "{{.Names}}"
if ($existing) {
  # Hapus paksa container lama agar tidak bentrok nama/port.
    docker rm -f $ContainerName | Out-Null
}

Write-Host "[INFO] Jalankan container baru di port ${HostPort}:${ContainerPort}"
# Jalankan container API dan kirim environment variable koneksi database.
docker run -d --name $ContainerName -p "${HostPort}:${ContainerPort}" `
  -e PORT=$ContainerPort `
  -e DB_HOST=host.docker.internal `
  -e DB_PORT=5433 `
  -e DB_NAME=helpdesk_analytics `
  -e DB_USER=helpdesk `
  -e DB_PASSWORD=helpdesk123 `
  $ImageName

$apiBase = "http://localhost:$HostPort"

# Verifikasi singkat status container setelah dijalankan.
$containerStatus = docker inspect -f "{{.State.Status}}" $ContainerName
Write-Host "[INFO] Container status: $containerStatus"

# Informasi endpoint docs yang bisa langsung dibuka di browser.
Write-Host "[INFO] API base URL   : $apiBase"
Write-Host "[INFO] Swagger docs   : $apiBase/docs"
Write-Host "[INFO] ReDoc          : $apiBase/redoc"
Write-Host "[INFO] OpenAPI schema : $apiBase/openapi.json"
Write-Host "[INFO] Health check   : $apiBase/"
