# DudungDesk AI — Installer Otomatis untuk Laptop Windows Baru
# Jalankan di PowerShell: powershell -ExecutionPolicy Bypass -File .\setup-dudungdesk.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=============================================" -ForegroundColor Cyan
Write-Host "  DudungDesk AI — Setup Laptop Windows Baru  " -ForegroundColor Cyan
Write-Host "=============================================" -ForegroundColor Cyan

# 1. Cek Node.js
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host "[!] Node.js belum terpasang. Menginstal Node.js LTS via winget..." -ForegroundColor Yellow
    winget install --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
    Write-Host "Silakan tutup dan buka ulang PowerShell setelah Node.js selesai terpasang, lalu jalankan script ini lagi." -ForegroundColor Yellow
    exit 0
}

# 2. Cek uv / Python 3.11+
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uv) {
    Write-Host "[1/6] Memasang uv (manajer Python 3.11+ super cepat)..." -ForegroundColor Cyan
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "[2/6] Menyiapkan Python 3.11 virtual environment & dependensi backend..." -ForegroundColor Cyan
uv venv "$Root\agent\.venv" --python 3.11
uv pip install --python "$Root\agent\.venv\Scripts\python.exe" -r "$Root\agent\requirements.txt"

# 3. Buat agent/.env pribadi (tidak memakai kredensial laptop lain)
$envPath = "$Root\agent\.env"
if (-not (Test-Path $envPath)) {
    Write-Host "[3/6] Konfigurasi kredensial pribadi (agent/.env)..." -ForegroundColor Cyan
    $pin = Read-Host "Masukkan PIN/Password login DudungDesk (contoh: 654321)"
    if (-not $pin) { $pin = "123456" }
    $geminiKey = Read-Host "Masukkan GEMINI_API_KEY Anda (dari aistudio.google.com/apikey, boleh kosong dulu)"
    $jwtBytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($jwtBytes)
    $jwtSecret = -join ($jwtBytes | ForEach-Object { $_.ToString("x2") })

    @"
HOST=127.0.0.1
PORT=8765
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DUDUNG_PIN=$pin
DUDUNG_PIN_HASH=
JWT_SECRET=$jwtSecret
SESSION_TTL_MINUTES=480
ALLOW_WS_QUERY_TOKEN=false
DEFAULT_QUALITY=medium
KILL_HOTKEY=false
AI_PROVIDER=gemini
GEMINI_API_KEY=$geminiKey
GEMINI_MODEL=gemini-3.1-flash-lite
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-sonnet-5-5
MAX_TOOL_ROUNDS=12
APPROVAL_TIMEOUT_S=60
"@ | Set-Content -Path $envPath -Encoding UTF8
    Write-Host "  -> agent/.env berhasil dibuat." -ForegroundColor Green
} else {
    Write-Host "[3/6] agent/.env sudah ada, dilewati." -ForegroundColor Gray
}

# 4. Buat agent/mcp_config.json sesuai folder user Windows laptop ini
$mcpPath = "$Root\agent\mcp_config.json"
if (-not (Test-Path $mcpPath)) {
    Write-Host "[4/6] Membuat konfigurasi MCP (filesystem & desktop-commander)..." -ForegroundColor Cyan
    $userHomeEscaped = $env:USERPROFILE.Replace("\", "\\")
    @"
{
  "mcpServers": {
    "desktop-commander": {
      "command": "npx.cmd",
      "args": ["-y", "@wonderwhy-er/desktop-commander"]
    },
    "filesystem": {
      "command": "npx.cmd",
      "args": [
        "-y",
        "@modelcontextprotocol/server-filesystem",
        "$userHomeEscaped"
      ]
    }
  }
}
"@ | Set-Content -Path $mcpPath -Encoding UTF8
    Write-Host "  -> agent/mcp_config.json dibuat untuk $env:USERPROFILE" -ForegroundColor Green
} else {
    Write-Host "[4/6] agent/mcp_config.json sudah ada, dilewati." -ForegroundColor Gray
}

# 5. Install & Build Frontend PWA
Write-Host "[5/6] Memasang dependensi frontend & build PWA produksi..." -ForegroundColor Cyan
Push-Location "$Root\web"
npm.cmd install
npm.cmd run build
Pop-Location

# 6. Install Tailscale jika belum ada
$tsExe = "C:\Program Files\Tailscale\tailscale.exe"
if (-not (Test-Path $tsExe) -and -not (Get-Command tailscale -ErrorAction SilentlyContinue)) {
    Write-Host "[6/6] Memasang Tailscale untuk link HTTPS permanen..." -ForegroundColor Cyan
    winget install --id Tailscale.Tailscale --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "[6/6] Tailscale sudah terpasang." -ForegroundColor Green
}

Write-Host ""
Write-Host "Setup selesai! Langkah terakhir:" -ForegroundColor Green
Write-Host "1. Login aplikasi Tailscale di laptop ini DAN di HP Anda dengan akun Tailscale Anda sendiri."
Write-Host "2. Jalankan: .\start-dudungdesk-tailscale.ps1"
Write-Host "3. Buka link https://<nama-pc>.ts.net yang muncul di Safari/Chrome HP lalu Add to Home Screen."
