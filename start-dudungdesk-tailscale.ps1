# DudungDesk AI — Direct Production Launcher via Tailscale Serve
# FastAPI (port 8765) melayani langsung PWA (/web/dist) + REST + WebSocket tanpa proxy perantara.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "[1/2] Starting DudungDesk Host Agent + PWA on 127.0.0.1:8765..." -ForegroundColor Cyan
Start-Process -FilePath "$Root\agent\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765" `
    -WorkingDirectory "$Root\agent" `
    -WindowStyle Minimized

Start-Sleep -Seconds 2

$ts = Get-Command tailscale -ErrorAction SilentlyContinue
$tsPath = if ($ts) { $ts.Source } else { "C:\Program Files\Tailscale\tailscale.exe" }

Write-Host "[2/2] Pointing Tailscale Serve directly to 127.0.0.1:8765 (anti-reconnect)..." -ForegroundColor Green
& $tsPath serve --bg 8765
& $tsPath serve status
