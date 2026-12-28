<#
.SYNOPSIS
  Start the DudungDesk host agent (venv, .env check, uvicorn).
.PARAMETER Tunnel
  none (default) | tailscale | cloudflare. Starts the chosen tunnel after the server is up.
.PARAMETER NoInstall
  Skip "pip install -r requirements.txt".
.NOTES
  Run as the logged-in desktop user (Task Scheduler: "At log on", "Run only when user is logged on").
  A service or a different session cannot capture the screen or send input.
#>
[CmdletBinding()]
param(
    [ValidateSet("none", "tailscale", "cloudflare")] [string]$Tunnel = "none",
    [string]$CloudflareTunnelName = "dudung",
    [switch]$NoInstall
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Fail($msg) { Write-Host "[dudung] $msg" -ForegroundColor Red; exit 1 }
function Info($msg) { Write-Host "[dudung] $msg" }

# ---- 1. Python venv ---------------------------------------------------------
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    $sysPy = Get-Command python -ErrorAction SilentlyContinue
    if (-not $sysPy) { Fail "Python tidak ditemukan. Pasang Python 3.11+ lalu jalankan ulang." }
    Info "Membuat virtualenv .venv ..."
    & $sysPy.Source -m venv .venv
    if ($LASTEXITCODE -ne 0) { Fail "Gagal membuat venv." }
    $NoInstall = $false
}
. (Join-Path $PSScriptRoot ".venv\Scripts\Activate.ps1")

if (-not $NoInstall) {
    Info "Memasang dependensi (requirements.txt) ..."
    & $venvPy -m pip install --disable-pip-version-check -q -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Fail "pip install gagal." }
}

# ---- 2. .env ----------------------------------------------------------------
$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $PSScriptRoot ".env.example") $envFile
    Write-Host ""
    Write-Host "[dudung] .env belum ada. File contoh sudah disalin ke agent\.env." -ForegroundColor Yellow
    Write-Host "         Isi dulu lalu jalankan ulang skrip ini:"
    Write-Host "           JWT_SECRET      = hasil: python -c `"import secrets; print(secrets.token_hex(32))`""
    Write-Host "           DUDUNG_PIN_HASH = hasil: python -m app.auth.service 123456   (ganti PIN)"
    Write-Host "           GEMINI_API_KEY  = kunci Gemini (opsional untuk layar & kontrol)"
    exit 1
}

$cfg = @{}
foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
        $v = $Matches[2]
        if ($v -notmatch '^["'']') { $v = ($v -replace '\s+#.*$', '') }   # strip trailing comment
        $cfg[$Matches[1].ToUpper()] = $v.Trim('"', "'")
    }
}
if (-not $cfg["JWT_SECRET"] -or $cfg["JWT_SECRET"].Length -lt 32) {
    Fail "JWT_SECRET di .env kosong atau kurang dari 32 karakter."
}
if (-not $cfg["DUDUNG_PIN_HASH"] -and -not $cfg["DUDUNG_PIN"]) {
    Fail "Isi DUDUNG_PIN_HASH (disarankan) atau DUDUNG_PIN di .env."
}
if (-not $cfg["DUDUNG_PIN_HASH"]) { Write-Host "[dudung] Peringatan: memakai DUDUNG_PIN polos (hanya untuk dev)." -ForegroundColor Yellow }

$hostAddr = if ($cfg["HOST"]) { $cfg["HOST"] } else { "127.0.0.1" }
$port     = if ($cfg["PORT"]) { $cfg["PORT"] } else { "8765" }
if ($hostAddr -eq "0.0.0.0") {
    Write-Host "[dudung] Peringatan: HOST=0.0.0.0 membuka agent ke seluruh jaringan. Pakai tunnel dan HOST=127.0.0.1." -ForegroundColor Yellow
}

# ---- 3. Port check ----------------------------------------------------------
$busy = Get-NetTCPConnection -State Listen -LocalPort ([int]$port) -ErrorAction SilentlyContinue
if ($busy) { Fail "Port $port sudah dipakai (PID $($busy[0].OwningProcess)). Ubah PORT di .env atau hentikan proses itu." }

# ---- 4. Tunnel (optional) ---------------------------------------------------
$tunnelProc = $null
function Start-DudungTunnel {
    switch ($Tunnel) {
        "tailscale" {
            if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) { Info "tailscale tidak terpasang, tunnel dilewati."; return $null }
            & tailscale serve --bg $port
            Info "Tailscale serve aktif. Cek URL: tailscale serve status"
            return $null
        }
        "cloudflare" {
            if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) { Info "cloudflared tidak terpasang, tunnel dilewati."; return $null }
            Info "Menjalankan cloudflared tunnel '$CloudflareTunnelName' ..."
            return Start-Process cloudflared -ArgumentList @("tunnel", "run", $CloudflareTunnelName) -WindowStyle Hidden -PassThru
        }
    }
    return $null
}

Write-Host ""
Info "Agent  : http://${hostAddr}:${port}   (docs: /docs)"
Write-Host @"

Akses jarak jauh (pilih satu, agent tetap di HOST=127.0.0.1):

  A) Tailscale (privat, disarankan)
       tailscale serve --bg $port
       tailscale serve status        -> URL https://<pc>.<tailnet>.ts.net
       tailscale serve --https=443 off   (untuk mematikan)
     atau jalankan skrip ini dengan:  -Tunnel tailscale

  B) Cloudflare Tunnel (wajib pasang Cloudflare Access / OTP email di depan hostname)
       cloudflared tunnel login
       cloudflared tunnel create dudung
       ingress: hostname dudung.example.com -> http://localhost:$port
       cloudflared tunnel run dudung
     atau jalankan skrip ini dengan:  -Tunnel cloudflare

Tekan Ctrl+C untuk menghentikan agent.

"@

# ---- 5. Run -----------------------------------------------------------------
try {
    $tunnelProc = Start-DudungTunnel
    & $venvPy -m uvicorn app.main:app --host $hostAddr --port $port
    $code = $LASTEXITCODE
}
finally {
    if ($tunnelProc -and -not $tunnelProc.HasExited) { Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue }
    # tailscale serve is left running on purpose (it may hold other mappings); turn it off with: tailscale serve --https=443 off
}
exit $code
