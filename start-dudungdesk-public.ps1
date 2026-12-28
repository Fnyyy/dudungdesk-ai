# DudungDesk AI — One-Click Production & Public HTTPS Tunnel Launcher
# Jalankan script ini untuk menyalakan Host Agent + PWA Production + Cloudflare HTTPS Tunnel.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "[1/3] Starting DudungDesk Host Agent (127.0.0.1:8765)..." -ForegroundColor Cyan
Start-Process -FilePath "$Root\agent\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765" `
    -WorkingDirectory "$Root\agent" `
    -WindowStyle Minimized

Start-Sleep -Seconds 2

Write-Host "[2/3] Starting DudungDesk PWA Production Server (127.0.0.1:5173)..." -ForegroundColor Cyan
Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "preview", "--", "--host", "--port", "5173" `
    -WorkingDirectory "$Root\web" `
    -WindowStyle Minimized

Start-Sleep -Seconds 2

Write-Host "[3/3] Opening Cloudflare HTTPS Tunnel..." -ForegroundColor Green
Write-Host "Buka URL https://*.trycloudflare.com yang muncul di bawah dari HP Anda (4G/5G/Wi-Fi lain)." -ForegroundColor Yellow
& "$Root\tools\cloudflared.exe" tunnel --url http://127.0.0.1:5173
