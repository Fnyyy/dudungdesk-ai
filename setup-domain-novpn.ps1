<#
.SYNOPSIS
    Setup DudungDesk AI dengan Domain Sendiri TANPA VPN di HP (Cloudflare Named Tunnel).
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup-domain-novpn.ps1 -Hostname "desk.domainanda.my.id"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Hostname,
    [string]$TunnelName = "dudungdesk"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Cloudflared = "$Root\tools\cloudflared.exe"

if (-not (Test-Path $Cloudflared)) {
    Write-Host "[1/5] Mengunduh cloudflared..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path "$Root\tools" | Out-Null
    Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $Cloudflared
}

Write-Host "[2/5] Login ke akun Cloudflare (browser akan terbuka, pilih domain Anda)..." -ForegroundColor Cyan
& $Cloudflared tunnel login

Write-Host "[3/5] Membuat Named Tunnel '$TunnelName'..." -ForegroundColor Cyan
& $Cloudflared tunnel create $TunnelName

Write-Host "[4/5] Menghubungkan DNS $Hostname -> Tunnel '$TunnelName'..." -ForegroundColor Cyan
& $Cloudflared tunnel route dns $TunnelName $Hostname

$cfDir = "$env:USERPROFILE\.cloudflared"
$credFile = Get-ChildItem -Path $cfDir -Filter "*.json" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $credFile) {
    throw "File kredensial tunnel tidak ditemukan di $cfDir"
}
$tunnelId = $credFile.BaseName

$configPath = "$cfDir\config.yml"
@"
tunnel: $tunnelId
credentials-file: $($credFile.FullName)

ingress:
  - hostname: $Hostname
    service: http://127.0.0.1:8765
  - service: http_status:404
"@ | Set-Content -Path $configPath -Encoding UTF8

Write-Host "[5/5] Konfigurasi selesai di $configPath" -ForegroundColor Green
Write-Host ""
Write-Host "SELANJUTNYA (WAJIB UNTUK KEAMANAN):" -ForegroundColor Yellow
Write-Host "1. Buka Cloudflare Zero Trust -> Access -> Applications -> Add Self-Hosted App untuk $Hostname (aktifkan Email OTP)."
Write-Host "2. Jalankan Host Agent di 127.0.0.1:8765, lalu jalankan tunnel:"
Write-Host "   $Cloudflared tunnel run $TunnelName"
Write-Host "3. (Opsional auto-start saat Windows menyala, jalankan di PowerShell Administrator):"
Write-Host "   $Cloudflared service install"
Write-Host ""
Write-Host "Setelah aktif, HP Anda cukup buka https://$Hostname TANPA VPN!" -ForegroundColor Green
