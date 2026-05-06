[Diagnostics.CodeAnalysis.SuppressMessageAttribute(
    'PSAvoidAssignmentToAutomaticVariable',
    '',
    Justification = 'False positive: script ini tidak melakukan assignment ke $args.'
)]
# Script pintu masuk utama untuk menjalankan API.
# Mode tersedia:
# - local  : menjalankan API langsung dari Python/uvicorn
# - docker : build + run API di Docker
param(
    # Pilihan mode eksekusi script.
    [ValidateSet("local", "docker")]
    [string]$Mode = "local",
    # Port target. Default 8001 (aman untuk local dev).
    [int]$Port = 8001,
    # Khusus mode local: aktifkan hot-reload uvicorn.
    [switch]$Reload
)

# Jika ada error, script langsung berhenti agar debugging lebih jelas.
$ErrorActionPreference = "Stop"

Write-Host "[INFO] Mode: $Mode"

if ($Mode -eq "local") {
    Write-Host "[INFO] Menjalankan API lokal..."
    if ($Reload) {
        # Delegasi ke script run-local dengan opsi reload aktif.
        & ".\scripts\run-local-api.ps1" -Port $Port -Reload
    } else {
        # Delegasi ke script run-local tanpa reload.
        & ".\scripts\run-local-api.ps1" -Port $Port
    }
    exit $LASTEXITCODE
}

if ($Mode -eq "docker") {
    Write-Host "[INFO] Menjalankan API via Docker..."
    # Delegasi ke script run-docker. Parameter Port dipakai sebagai HostPort.
    & ".\scripts\run-docker-api.ps1" -HostPort $Port
    exit $LASTEXITCODE
}
