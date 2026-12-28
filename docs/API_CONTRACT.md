# DudungDesk AI — Host Agent API Contract

Versi kontrak: `1.0.1` · Base URL default: `http://<host>:8765` · WS: `ws://<host>:8765`
Dokumen ini adalah sumber kebenaran antara **Host Agent** (`/agent`, Python FastAPI) dan **PWA** (`/web`). Perubahan wajib menaikkan versi kontrak dan dicatat di *Changelog* (§13).

---

## 0. Konvensi Umum

| Hal | Aturan |
|---|---|
| Format | REST: `application/json; charset=utf-8`. Nama field `snake_case`. |
| Waktu | ISO-8601 UTC (`2026-12-27T10:00:00Z`). |
| Auth REST | Header `Authorization: Bearer <jwt>` di semua endpoint kecuali yang bertanda **(publik)**. |
| Auth WebSocket | Browser tidak bisa set header di WS, jadi pakai query `?ticket=<ws_ticket>` (§2.3). Fallback dev: `?token=<jwt>` hanya bila `ALLOW_WS_QUERY_TOKEN=true`. |
| CORS | Origin PWA diatur `CORS_ORIGINS` (dipisah koma). |
| ID | `request_id`, `run_id`, `conversation_id`: UUID v4. |

### 0.1 Format error REST (semua status >= 400)

```json
{ "error": { "code": "invalid_pin", "message": "PIN salah.", "details": {} } }
```

| HTTP | `code` | Arti |
|---|---|---|
| 400 | `bad_request` | Payload tidak valid |
| 401 | `unauthorized` / `token_expired` / `invalid_pin` | Token/PIN salah atau kedaluwarsa |
| 403 | `forbidden` / `kill_switch_active` | Ditolak kebijakan / agent dalam mode terkunci |
| 404 | `not_found` | Resource tidak ada |
| 409 | `conflict` | mis. approval sudah diputuskan, atau unlock saat tidak terkunci |
| 422 | `validation_error` | Validasi Pydantic; `details` berisi daftar error |
| 429 | `rate_limited` | Ada header `Retry-After` (detik) |
| 500 | `internal_error` | |
| 503 | `provider_unavailable` / `mcp_unavailable` | AI key kosong / server MCP mati |

### 0.2 Kode penutupan WebSocket

| Code | Arti | Aksi client |
|---|---|---|
| 1000 | Normal | — |
| 4401 | Ticket/token tidak valid | Login ulang |
| 4408 | Sesi kedaluwarsa | Login ulang |
| 4001 | **Kill switch** aktif | Tampilkan layar "Agent dimatikan", jangan auto-reconnect |
| 4009 | Koneksi digantikan (maks 1 koneksi per `/ws/screen` & `/ws/control`) | Jangan reconnect otomatis |
| 4429 | Terlalu banyak pesan | Kurangi laju kirim |
| 4400 | Pesan tidak valid (fatal) | Laporkan bug |

Reconnect: backoff eksponensial 0.5s sampai 8s untuk kode selain 4001/4401/4408/4009.

---

## 1. Health & Meta (publik)

### `GET /api/health` (publik)
```json
{ "status": "ok", "version": "1.0.1", "contract_version": "1.0.1",
  "locked": false, "uptime_s": 1234, "platform": "Windows-11" }
```
Saat `locked=true` (kill switch aktif), semua endpoint menjawab `403 kill_switch_active` **kecuali** `GET /api/health`, `POST /api/auth/login`, dan `POST /api/kill-switch/unlock`.

---

## 2. Autentikasi

PIN disimpan di `.env` sebagai `DUDUNG_PIN_HASH` (bcrypt, disarankan) atau `DUDUNG_PIN` (plaintext, hanya dev). JWT HS256 (library `pyjwt`) ditandatangani `JWT_SECRET`.

### 2.1 `POST /api/auth/login` (publik)
Request:
```json
{ "pin": "123456", "device_name": "Pixel 8 (opsional)" }
```
Response `200`:
```json
{ "access_token": "<jwt>", "token_type": "bearer",
  "expires_at": "2026-12-27T18:00:00Z", "expires_in": 28800 }
```
Klaim JWT: `sub="owner"`, `jti`, `iat`, `exp`, `epoch` (generasi revokasi; naik saat kill switch).
Rate limit: 5 gagal berturut-turut per IP menghasilkan `429 rate_limited` selama 60 detik (naik eksponensial).
Login tetap berfungsi saat `locked=true`, tetapi **tidak** membuka kunci (lihat §9).

### 2.2 `GET /api/auth/me`
`{ "sub": "owner", "expires_at": "...", "device_name": "..." }`

### 2.3 `POST /api/auth/ws-ticket`
Menerbitkan tiket sekali pakai (TTL 30 detik) agar JWT tidak muncul di URL/log tunnel.
```json
{ "ticket": "k3J...", "expires_in": 30 }
```
Pakai: `new WebSocket("wss://host/ws/screen?ticket=k3J...")`. Tiket hangus setelah handshake. Ambil tiket baru di setiap (re)connect.

### 2.4 `POST /api/auth/logout`
Mencabut `jti` token saat ini. `204`.

Sesi kedaluwarsa: `SESSION_TTL_MINUTES` (default 480). Tidak ada refresh token; client login ulang saat 401 `token_expired`.

---

## 3. Screen Streaming — `WS /ws/screen`

Koneksi: `/ws/screen?ticket=...`. Server ke client = **binary frame** (gambar) + **teks JSON** (kontrol). Client ke server = teks JSON.

### 3.1 Server ke client (teks)

Dikirim segera setelah handshake:
```json
{ "type": "hello", "monitors": [
    { "index": 1, "left": 0, "top": 0, "width": 1920, "height": 1080, "primary": true } ],
  "active_monitor": 1, "quality": "medium", "fps": 15, "format": "jpeg",
  "scale": 0.75 }
```
Setelah config diubah: `{ "type": "config_applied", "quality": "...", "fps": 10, "format": "webp", "scale": 0.5, "monitor": 1 }`.
Error non-fatal: `{ "type": "error", "code": "capture_failed", "message": "..." }`.
Keepalive: `{ "type": "ping", "t": 1735293600123 }` tiap 15 detik, dibalas `pong`.

### 3.2 Server ke client (binary frame)

Setiap pesan binary = **header 10 byte (big-endian)** + payload gambar.

| Offset | Ukuran | Field | Nilai |
|---|---|---|---|
| 0 | u8 | `version` | `1` |
| 1 | u8 | `format` | `0`=JPEG, `1`=WebP |
| 2 | u16 | `width` | lebar gambar terkirim (setelah scale) |
| 4 | u16 | `height` | tinggi gambar terkirim |
| 6 | u32 | `seq` | nomor frame naik terus (wrap di 2^32) |
| 10 | ... | `payload` | byte gambar utuh (satu file) |

Contoh JS:
```js
const dv = new DataView(buf);               // ws.binaryType = "arraybuffer"
const fmt = dv.getUint8(1), w = dv.getUint16(2), h = dv.getUint16(4), seq = dv.getUint32(6);
const blob = new Blob([buf.slice(10)], { type: fmt === 0 ? "image/jpeg" : "image/webp" });
```
Frame identik dengan sebelumnya **tidak dikirim** (dedup hash) kecuali tiap 2 detik (frame heartbeat).

### 3.3 Client ke server (teks)

```json
{ "type": "config", "quality": "low|medium|high", "fps": 12, "format": "jpeg|webp",
  "scale": 0.5, "monitor": 1 }
```
Semua field opsional; yang tidak diisi tidak berubah. `fps`/`scale`/`format` eksplisit menimpa preset.

| Preset | quality JPEG/WebP | scale | fps default |
|---|---|---|---|
| `low` | 40 | 0.5 | 8 |
| `medium` | 65 | 0.75 | 15 |
| `high` | 85 | 1.0 | 24 |

Batas: `fps` 1-30, `scale` 0.25-1.0, `monitor` indeks dari `hello.monitors`.

```json
{ "type": "ack", "seq": 1042 }     // backpressure
{ "type": "pause" }  /  { "type": "resume" }
{ "type": "pong", "t": 1735293600123 }
```
**Backpressure:** server menahan pengiriman bila `seq_terkirim - seq_ack_terakhir > 3` (frame dilewati, tidak diantre). Client **wajib** mengirim `ack` setelah menampilkan frame. Bila tidak ada `ack` selama 5 detik, server menurunkan fps otomatis.

### 3.4 `GET /api/screen/snapshot?monitor=1&format=jpeg&quality=80&scale=1.0`
Respon `image/jpeg|webp` (binary). Header: `X-Screen-Width`, `X-Screen-Height`.

---

## 4. Input Control — `WS /ws/control`

Koneksi: `/ws/control?ticket=...`. Semua pesan teks JSON. Setiap pesan boleh membawa `"id": "<string>"` agar server membalas `ack`. Tanpa `id`, server hanya membalas bila error.

**Koordinat absolut dinormalisasi `0.0-1.0`** terhadap monitor aktif (kiri-atas = 0,0). Gerak relatif (`dx`,`dy`) dalam **piksel layar host**; client menerapkan sensitivitas sendiri. Monitor aktif untuk input mengikuti `monitor` terakhir yang diset di `/ws/screen` (default monitor 1), atau field `monitor` pada event absolut.

### 4.1 Mouse

| `type` | Field | Keterangan |
|---|---|---|
| `mouse_move` | `dx`, `dy` (number) | Trackpad relatif |
| `mouse_abs` | `x`, `y` (0-1), `monitor?` | Pindah kursor absolut |
| `mouse_tap` | `x`, `y`, `button?="left"`, `count?=1` | Pindah + klik absolut; `count=2` = double click |
| `mouse_click` | `button` (`left`/`right`/`middle`), `count?=1` | Klik di posisi kursor sekarang |
| `mouse_down` / `mouse_up` | `button` | Untuk drag |
| `scroll` | `dx?`, `dy` (number, +dy = scroll ke atas) | Satuan "notch"; pecahan diakumulasi |

### 4.2 Keyboard

| `type` | Field | Keterangan |
|---|---|---|
| `key` | `key`, `action?="press"` (`press`/`down`/`up`) | Satu tombol |
| `hotkey` | `keys` (array, berurutan) | Kombinasi, mis. `["ctrl","c"]`, `["alt","tab"]` |
| `text` | `text` (string, maks 2000) | Ketik teks Unicode |

**Aturan `text`:** karakter ASCII yang dapat diketik langsung boleh dikirim sebagai ketukan tombol. Bila server memakai **clipboard-paste** (untuk Unicode/teks panjang), server **wajib** (1) membaca dan menyimpan isi clipboard lama sebelum paste, (2) mengisi clipboard dengan teks, mengirim `Ctrl+V`, (3) menunggu paste selesai, lalu (4) **memulihkan isi clipboard lama** (termasuk bila paste gagal, via `finally`). Bila clipboard lama bukan teks dan tidak bisa dipulihkan secara aman, server memakai `SendInput` Unicode (tanpa menyentuh clipboard). Operasi `text` diserialisasi (satu per satu) agar backup/restore tidak saling menimpa.

Nama tombol (tidak peka huruf besar/kecil): `a`-`z`, `0`-`9`, `f1`-`f24`, `enter`, `esc`, `tab`, `space`, `backspace`, `delete`, `home`, `end`, `pageup`, `pagedown`, `up`, `down`, `left`, `right`, `ctrl`, `shift`, `alt`, `win`, `capslock`, `printscreen`, `insert`.

`ctrl+alt+delete` tidak didukung (error `unsupported_key`). `win+r` dan `win+x` diizinkan namun dicatat di audit log.

Contoh:
```json
{ "id": "a1", "type": "hotkey", "keys": ["alt", "tab"] }
{ "type": "mouse_move", "dx": 12, "dy": -4 }
{ "type": "mouse_tap", "x": 0.52, "y": 0.31, "button": "left", "count": 1 }
{ "type": "scroll", "dy": -2.5 }
{ "type": "text", "text": "halo dunia" }
```

### 4.3 Server ke client
```json
{ "type": "hello", "screen": { "width": 1920, "height": 1080 }, "max_rate_hz": 120 }
{ "type": "ack", "id": "a1" }
{ "type": "error", "id": "a1", "code": "unsupported_key|invalid_event|rate_limited|secure_desktop", "message": "..." }
{ "type": "ping", "t": 1735293600123 }   // dibalas {"type":"pong","t":...}
```
Batas laju: `mouse_move` digabung server (coalesce) maksimum 120 event/detik; pesan lain maksimum 60/detik. Melebihi batas menghasilkan error `rate_limited`; pelanggaran terus-menerus ditutup dengan `4429`.
Input yang gagal karena UAC/secure desktop (batasan Windows) menghasilkan `secure_desktop`; kegagalan driver lain menghasilkan `input_failed`. Pesan bukan-JSON/objek menghasilkan `invalid_event`.

---

## 5. AI Chat

Dua transport, **skema event identik**:

* **Utama:** `WS /ws/chat?ticket=...` (dua arah; approval bisa lewat socket yang sama).
* **Fallback SSE:** `POST /api/chat` menghasilkan `text/event-stream`; approval dikirim lewat `POST /api/approvals/{request_id}`.

### 5.1 Provider

Provider default adalah **Gemini**. Anthropic bersifat **opsional**: bila `ANTHROPIC_API_KEY` kosong, backend tetap berjalan normal dan hanya menandai `configured: false` (tanpa error, tanpa exception saat startup). Memilih provider yang `configured:false` pada request menghasilkan `503 provider_unavailable`.

`GET /api/ai/providers`
```json
{ "default": "gemini",
  "providers": [
    { "id": "gemini", "configured": true, "default_model": "gemini-helium",
      "models": ["gemini-helium", "gemini-3.8-flash", "gemini-4-neon", "gemini-3.5-flash-lite"] },
    { "id": "anthropic", "configured": false, "default_model": "claude-sonnet-5-5",
      "models": ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"] } ] }
```
Konfigurasi `.env`: `AI_PROVIDER=gemini|anthropic` (default `gemini`), `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-helium`, `ANTHROPIC_API_KEY` (opsional), `ANTHROPIC_MODEL`. Provider dan model bisa dioverride per request.

**Catatan implementasi Fase 2 (`gemini_provider.py`):** memakai SDK `google-genai` dengan **Interactions API**:
* panggilan lewat `client.interactions.create(...)`;
* kelanjutan percakapan dengan `previous_interaction_id` (server menyimpan id interaksi terakhir per `conversation_id`);
* `generation_config` memuat `thinking_level`;
* hasil tool dikembalikan ke model sebagai `function_result` berisi `name` + `call_id` + `result`.

Provider Anthropic diimplementasikan di balik interface `Provider` yang sama (`base.py`) sehingga bisa diaktifkan kemudian tanpa refactor orchestrator.

### 5.2 Request chat

WS: kirim `{ "type": "chat", ...payload }`. SSE: body `POST /api/chat` = payload yang sama.
```json
{
  "type": "chat",
  "conversation_id": "uuid|null",
  "message": "Buka Chrome dan cari cuaca Jakarta",
  "attach_screen": true,
  "screen": { "monitor": 1, "scale": 0.75, "format": "jpeg", "quality": 70 },
  "provider": "gemini",
  "model": null,
  "enabled_servers": null,
  "system_prompt_extra": null
}
```
| Field | Wajib | Keterangan |
|---|---|---|
| `message` | ya | maks 8000 karakter |
| `conversation_id` | tidak | `null` membuat percakapan baru (dikembalikan di `run_started`) |
| `attach_screen` | tidak | `true` berarti server **mengambil screenshot saat ini** dan melampirkannya sebagai gambar pada giliran user sebelum model dipanggil (sebelum tool MCP apa pun) |
| `screen` | tidak | Opsi kompresi screenshot; default `{monitor:1, scale:0.75, format:"jpeg", quality:70}` |
| `provider`/`model` | tidak | Override `.env` |
| `enabled_servers` | tidak | Nama server MCP khusus giliran ini; `null` mengikuti toggle global |

Hanya **satu run aktif per conversation**; run kedua menghasilkan error `run_in_progress`.

### 5.3 Event server ke client

Semua event: `{ "type": "...", "run_id": "uuid", "seq": <int naik per run>, ... }`. Di SSE: `event: <type>` + `data: <json>`.

| `type` | Field tambahan | Keterangan |
|---|---|---|
| `run_started` | `conversation_id`, `provider`, `model` | Awal run |
| `screen_attached` | `width`, `height`, `bytes`, `thumbnail_b64?` (JPEG maks 320px) | Screenshot sudah dilampirkan |
| `text_delta` | `text` | Potongan teks jawaban (streaming) |
| `tool_call` | `call_id`, `tool` (`server__tool`), `server`, `arguments`, `risk` (`low`/`medium`/`high`), `needs_approval` | Model meminta tool |
| `tool_approval_required` | `request_id`, `call_id`, `tool`, `server`, `arguments`, `risk`, `reason`, `expires_at`, `timeout_s` | **Eksekusi ditahan** menunggu keputusan (§6) |
| `tool_approval_resolved` | `request_id`, `call_id`, `decision` (`approved`/`denied`/`timeout`/`killed`), `decided_by?` | Hasil keputusan |
| `tool_result` | `call_id`, `tool`, `ok`, `content` (array blok), `error?`, `duration_ms` | Hasil eksekusi (atau penolakan: `ok:false`, `error:"denied"`) |
| `usage` | `input_tokens`, `output_tokens` | Opsional |
| `run_completed` | `stop_reason` (`end_turn`/`max_tool_rounds`/`cancelled`), `message_id` | Akhir run |
| `error` | `code`, `message`, `fatal` | Kode: `provider_unavailable`, `run_in_progress`, `screen_capture_failed`, `mcp_unavailable`, `rate_limited`, `internal_error` |

Blok `content` pada `tool_result`: `{ "type":"text", "text":"..." }` atau `{ "type":"image", "mime":"image/png", "data_b64":"..." }` (teks dipotong di 20 000 karakter dengan `"truncated": true`).
Batas loop tool: `MAX_TOOL_ROUNDS` (default 12).

### 5.4 Pesan client ke server (WS)

```json
{ "type": "chat", ... }                                                  // §5.2
{ "type": "cancel", "run_id": "uuid" }                                   // hentikan run; approval pending menjadi denied
{ "type": "approval", "request_id": "uuid", "decision": "approve|deny" } // §6
{ "type": "ping" }                                                       // dibalas {"type":"pong"}
```

### 5.5 Riwayat

| Endpoint | Respon |
|---|---|
| `GET /api/chat/conversations?limit=50&cursor=` | `{ "items":[{ "id","title","updated_at","message_count" }], "next_cursor":null }` |
| `GET /api/chat/conversations/{id}` | `{ "id","title","messages":[{ "id","role":"user|assistant|tool","content":[blok],"created_at" }] }` (screenshot di riwayat disimpan sebagai thumbnail) |
| `DELETE /api/chat/conversations/{id}` | `204` |

---

## 6. Human-in-the-Loop (HITL)

### 6.1 Klasifikasi risiko

| `risk` | Perilaku | Contoh default |
|---|---|---|
| `low` | Langsung dieksekusi | read file, list dir, search, `get_*` |
| `medium` | Langsung dieksekusi, dicatat audit | write/create file di dalam allowed dir, http fetch |
| `high` | **Ditahan sampai di-approve** | eksekusi terminal/PowerShell/cmd, delete/move/overwrite file, registry, install/uninstall, kill process, ubah setting sistem, nama/argumen cocok pola berbahaya (`rm -rf`, `Remove-Item`, `format`, `shutdown`, `reg add`, `Set-ExecutionPolicy`, dll.) |

Aturan: (1) override per-tool lewat `GET/PUT /api/security/policy`; (2) tool tak dikenal menjadi `high` (fail-closed); (3) override tidak boleh menurunkan pola "hard-high" bawaan (terminal/delete) kecuali `ALLOW_POLICY_DOWNGRADE=true`.

`GET /api/security/policy`
```json
{ "approval_timeout_s": 60,
  "default_risk": "high",
  "overrides": { "filesystem__read_file": "low", "desktop-commander__execute_command": "high" },
  "high_patterns": ["(?i)remove-item", "(?i)\\brm\\s+-rf"] }
```
`PUT /api/security/policy` — body sama (field parsial boleh), respon `200` policy baru.

### 6.2 Alur

1. Model memanggil tool `high`. Server mengirim `tool_call` (`needs_approval:true`) lalu `tool_approval_required`. Eksekusi **tidak** dimulai.
2. Client menampilkan modal (tool, argumen lengkap, countdown dari `expires_at`).
3. Client menjawab **salah satu**:
   * WS: `{ "type":"approval", "request_id":"<id>", "decision":"approve" }`
   * REST: `POST /api/approvals/{request_id}` body `{ "decision": "approve" | "deny" }`
4. Server memvalidasi: `request_id` cocok, masih pending, dan milik sesi JWT yang sama. Hanya `decision == "approve"` yang mengeksekusi.
5. Timeout (`approval_timeout_s`, default 60) otomatis **denied** (`decision:"timeout"`); `tool_result{ ok:false, error:"approval_timeout" }` dikembalikan ke model.
6. Keputusan sekali pakai: jawaban kedua menghasilkan `409 conflict` (REST) / `error code:"approval_already_resolved"` (WS).

`GET /api/approvals/pending` menghasilkan `{ "items":[{ "request_id","run_id","tool","arguments","risk","expires_at" }] }` (untuk sinkron setelah reconnect).
`POST /api/approvals/{request_id}` menghasilkan `{ "request_id":"...", "decision":"approved|denied" }`.
Setiap keputusan dicatat di audit log (`GET /api/audit?limit=100` menghasilkan `{ "items":[{ "at","type","tool","risk","decision","run_id" }] }`).

---

## 7. MCP Bridge

Konfigurasi: `agent/mcp_config.json` (format standar Claude Desktop/Antigravity):
```json
{ "mcpServers": {
    "filesystem": { "command": "npx", "args": ["-y","@modelcontextprotocol/server-filesystem","D:\\Work"], "env": {} },
    "remote-x":   { "url": "https://example.com/mcp", "headers": { "Authorization": "Bearer ..." } } } }
```
Dukungan: `command/args/env` (stdio) dan `url` (streamable HTTP). Server dengan `"disabled": true` tidak dijalankan. Toggle runtime disimpan di `agent/data/mcp_state.json` (file config user **tidak** ditimpa). Nama tool ke model: `<server>__<tool>`.

| Method & Path | Fungsi |
|---|---|
| `GET /api/mcp/servers` | Daftar server + status |
| `POST /api/mcp/servers/{name}/toggle` body `{ "enabled": true }` | Start/stop server |
| `GET /api/mcp/servers/{name}/tools` | Daftar tool server |
| `POST /api/mcp/servers/{name}/tools/{tool}/toggle` body `{ "enabled": false }` | Aktif/nonaktif satu tool |
| `POST /api/mcp/reload` | Baca ulang `mcp_config.json` |

`GET /api/mcp/servers`
```json
{ "servers": [
  { "name":"filesystem", "enabled":true, "status":"running|stopped|starting|error",
    "transport":"stdio|http", "pid":12345, "tool_count":11, "error":null,
    "started_at":"2026-12-27T10:00:00Z" } ] }
```
`GET .../tools`
```json
{ "server":"filesystem", "tools":[
  { "name":"read_file", "full_name":"filesystem__read_file", "description":"...",
    "enabled":true, "risk":"low", "input_schema":{ "type":"object" } } ] }
```
Server tak ada menghasilkan `404`. Gagal start menghasilkan `200` dengan `status:"error"` + `error` (bukan 5xx).

---

## 8. System

| Endpoint | Respon / Body |
|---|---|
| `GET /api/system/stats` | lihat bawah |
| `GET /api/system/volume` | `{ "level": 0.45, "muted": false }` |
| `POST /api/system/volume` | body salah satu: `{ "level": 0.5 }`, `{ "delta": -0.1 }`, `{ "muted": true }`; respon seperti GET |
| `POST /api/system/lock` | Kunci workstation (`LockWorkStation`). `{ "ok": true }` |
| `GET /api/system/processes?limit=15` | `{ "items":[{ "pid","name","cpu_percent","memory_mb" }] }` |
| `POST /api/kill-switch` | §9 |
| `POST /api/kill-switch/unlock` | §9 |

`GET /api/system/stats`
```json
{ "at":"2026-12-27T10:00:00Z", "hostname":"DUDUNG-PC",
  "cpu": { "percent": 23.5, "cores": 12, "freq_mhz": 3600 },
  "memory": { "total_mb": 16384, "used_mb": 9120, "percent": 55.7 },
  "disk": [ { "mount":"C:\\", "total_gb":476, "used_gb":301, "percent":63.2 } ],
  "battery": { "present": true, "percent": 82, "plugged": true, "secs_left": null },
  "network": { "sent_bytes": 123456, "recv_bytes": 987654, "up_kbps": 12.3, "down_kbps": 450.1,
               "interfaces": [ { "name":"Wi-Fi", "ipv4":"192.168.1.20" } ] } }
```
`battery.present=false` untuk desktop (field lain `null`). Kontrol volume memakai `pycaw`.

---

## 9. Kill Switch

### `POST /api/kill-switch`
Body (opsional): `{ "reason": "string", "lock_screen": false }`. Respon `200`:
```json
{ "ok": true, "closed_ws": 4, "mcp_processes_killed": 3, "pending_approvals_denied": 1, "locked": true }
```
Efek, berurutan: (1) set `locked=true` (semua request baru mendapat `403 kill_switch_active`); (2) deny semua approval pending; (3) tutup semua WebSocket dengan kode `4001`; (4) kill seluruh proses anak MCP beserta pohon prosesnya; (5) naikkan `epoch` JWT sehingga **semua token lama tidak valid**; (6) opsional lock screen.

### `POST /api/kill-switch/unlock`
Satu-satunya cara keluar dari `locked`. **Login ulang saja tidak membuka kunci.**
* Header `Authorization: Bearer <jwt>` wajib berupa JWT **baru** hasil `POST /api/auth/login` yang dilakukan **setelah** kill switch (epoch JWT harus sama dengan epoch saat ini). Token lama otomatis ditolak (401).
* Body: `{ "pin": "123456" }`. PIN diverifikasi ulang (konfirmasi eksplisit), dengan rate limit yang sama dengan login.
* Respon `200`: `{ "ok": true, "locked": false }`. Bila agent tidak terkunci: `409 conflict`.
* Setelah unlock, server MCP tidak otomatis jalan; client memanggil `POST /api/mcp/reload` bila perlu.

Alternatif darurat fisik: hotkey `Ctrl+Alt+Shift+K` di host (opsional, `KILL_HOTKEY=true`).

---

## 10. Konfigurasi `.env`

```ini
# --- Server ---
HOST=127.0.0.1                 # 0.0.0.0 hanya jika tanpa tunnel & di LAN tepercaya
PORT=8765
CORS_ORIGINS=http://localhost:5173,https://dudung.example.com
# --- Auth ---
DUDUNG_PIN_HASH=               # bcrypt; atau DUDUNG_PIN=... (dev saja)
JWT_SECRET=ganti-dengan-random-64-hex
SESSION_TTL_MINUTES=480
ALLOW_WS_QUERY_TOKEN=false
# --- AI (Gemini-first) ---
AI_PROVIDER=gemini             # gemini | anthropic
GEMINI_API_KEY=
GEMINI_MODEL=gemini-helium
ANTHROPIC_API_KEY=             # opsional; kosong = configured:false
ANTHROPIC_MODEL=claude-sonnet-5-5
MAX_TOOL_ROUNDS=12
# --- Keamanan ---
APPROVAL_TIMEOUT_S=60
ALLOW_POLICY_DOWNGRADE=false
KILL_HOTKEY=false
# --- Screen ---
DEFAULT_QUALITY=medium
```

---

## 11. Struktur Folder `/agent`

```
agent/
├─ .env.example
├─ requirements.txt
├─ mcp_config.json              # daftar server MCP (format Claude/Antigravity)
├─ start_dudung.ps1             # startup: venv, deps, uvicorn, (opsional) tunnel
├─ start_dudung.bat
├─ data/                        # runtime: mcp_state.json, audit.log, chat.db
├─ app/
│  ├─ main.py                   # FastAPI app, router, lifespan, CORS, error handler
│  ├─ config.py                 # Pydantic Settings (.env)
│  ├─ errors.py                 # ApiError + handler format §0.1
│  ├─ state.py                  # locked flag, epoch JWT, registry koneksi WS
│  ├─ auth/        service.py, deps.py, router.py
│  ├─ screen/      capture.py, protocol.py (header), ws.py, router.py
│  ├─ control/     keymap.py, input_driver.py, clipboard.py, ws.py
│  ├─ ai/          base.py, gemini_provider.py, anthropic_provider.py, orchestrator.py, history.py, ws.py, router.py   (Fase 2)
│  ├─ mcp/         manager.py, router.py                                                                               (Fase 2)
│  ├─ security/    risk.py, hitl.py, audit.py, router.py                                                              (Fase 2)
│  └─ system/      monitor.py, windows.py, killswitch.py, router.py                                                    (Fase 3)
└─ tests/          test_auth.py, test_screen_header.py, test_control_events.py, (Fase 2/3: test_risk, test_hitl, ...)
```

Dependensi utama: `fastapi`, `uvicorn[standard]`, `pydantic-settings`, **`pyjwt`** (tanpa `python-jose`), `bcrypt`, `mss`, `Pillow`, `pyautogui`, `pynput`, `pyperclip`, `mcp`, `google-genai`, `anthropic` (opsional), `psutil`, `pycaw`, `comtypes`, `sse-starlette`, `aiosqlite`; dev: `pytest`, `pytest-asyncio`, `httpx`.

---

## 12. Akses Jarak Jauh & Startup (ringkas)

**Startup:** `start_dudung.bat` (klik ganda atau Task Scheduler "At log on", *Run only when user is logged on*, wajib agar bisa menangkap layar & input) memanggil `start_dudung.ps1`: buat venv, `pip install -r requirements.txt`, cek `.env`, jalankan `uvicorn app.main:app --host $HOST --port $PORT`, opsional start tunnel.

**Opsi A, Tailscale (disarankan, privat):** pasang Tailscale di PC & HP dengan akun sama. Akses `http://<nama-pc>.<tailnet>.ts.net:8765` (HTTPS: `tailscale serve --bg 8765`). Tidak ada port publik.

**Opsi B, Cloudflare Tunnel:** `cloudflared tunnel login`, `cloudflared tunnel create dudung`, ingress `hostname: dudung.example.com -> http://localhost:8765`, `cloudflared tunnel run dudung`. **Wajib** pasang Cloudflare Access (OTP email) di depan hostname. Pertahankan `HOST=127.0.0.1`.

PWA wajib memakai `wss://` bila halaman `https://`.

---

## 13. Changelog

* `1.0.1` (catatan implementasi Fase 3, kompatibel)
  * Kode error `system_unavailable` (503): fitur host tidak tersedia, mis. tidak ada perangkat audio. `POST /api/system/volume` menolak body yang tidak berisi tepat satu dari `level`/`delta`/`muted` (422); `delta` hasil akhir dijepit ke 0..1. `GET /api/system/processes`: `limit` 1-100, `cpu_percent` dinormalisasi 0-100 seluruh mesin (panggilan pertama bernilai 0), proses Idle disembunyikan.
  * `POST /api/kill-switch`: kegagalan `lock_screen` tidak membatalkan kill switch (dicatat di audit `lock_screen_failed`). Audit `kill_switch` memuat `source` (`api`|`hotkey`) dan `reason`; unlock dan perubahan volume/lock juga diaudit.
  * `KILL_HOTKEY=true` mengaktifkan `Ctrl+Alt+Shift+K` (pynput GlobalHotKeys); bila listener gagal start, agent tetap jalan dengan peringatan di log.
  * `start_dudung.ps1` menerima `-Tunnel none|tailscale|cloudflare`, `-NoInstall`; `tailscale serve` tidak di-reset saat agent berhenti.
* `1.0.1` (catatan implementasi Fase 2, kompatibel)
  * `GET /api/mcp/servers` boleh memuat `config_error` (string) bila `mcp_config.json` tidak valid; server yang gagal start tetap 200 dengan `status:error`.
  * Event `error` tambahan di chat: `not_found` (conversation_id tidak dikenal) dan `validation_error`/`bad_request` (non-fatal, socket tetap hidup). Kegagalan API provider di tengah run dilaporkan sebagai `provider_unavailable` (fatal).
  * Teks model dikirim sebagai potongan `text_delta` (80 karakter) setelah giliran model selesai (panggilan provider tidak streaming). Memori provider (`interaction_id` / pesan) hanya maju bila run berakhir `end_turn`.
  * Default AI provider menjadi `gemini` (§5.1, §10); Anthropic opsional (`configured:false` tanpa error bila key kosong).
  * Daftar model Gemini diganti: default `gemini-helium`; `gemini-2.5-flash` dihapus. Catatan implementasi Fase 2 memakai Interactions API `google-genai`.
  * §4.2: clipboard-paste untuk teks Unicode wajib backup + restore clipboard lama.
  * §9: unlock dipisah ke `POST /api/kill-switch/unlock` (JWT baru + PIN); login ulang tidak lagi membuka `locked`.
  * Dependensi: `pyjwt` saja (tanpa `python-jose`).
* `1.0.0` — Draf awal.

