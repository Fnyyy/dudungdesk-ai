from __future__ import annotations

import time

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import PIN, auth, login, ticket


def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["locked"] is False and body["contract_version"] == "1.0.1"


def test_login_wrong_pin_uses_error_format(client):
    r = client.post("/api/auth/login", json={"pin": "000000"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_pin"


def test_login_validation_error_is_422(client):
    r = client.post("/api/auth/login", json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_login_rate_limit_lockout(client):
    for _ in range(3):
        assert client.post("/api/auth/login", json={"pin": "bad"}).status_code == 401
    r = client.post("/api/auth/login", json={"pin": PIN})  # even the right PIN is refused now
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0
    assert r.json()["error"]["code"] == "rate_limited"


def test_login_shape_and_me(client):
    r = client.post("/api/auth/login", json={"pin": PIN, "device_name": "Pixel"})
    body = r.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 480 * 60
    assert body["expires_at"].endswith("Z")
    me = client.get("/api/auth/me", headers=auth(body["access_token"]))
    assert me.status_code == 200 and me.json()["device_name"] == "Pixel"


def test_protected_requires_bearer(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert client.get("/api/screen/snapshot").status_code == 401


def test_expired_token(client):
    st = client.app.state.dudung
    now = int(time.time())
    tok = jwt.encode(
        {"sub": "owner", "jti": "x", "iat": now - 100, "exp": now - 10, "epoch": st.epoch},
        st.auth._secret, algorithm="HS256",
    )
    r = client.get("/api/auth/me", headers=auth(tok))
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_expired"


def test_logout_revokes_token(client):
    tok = login(client)
    assert client.post("/api/auth/logout", headers=auth(tok)).status_code == 204
    assert client.get("/api/auth/me", headers=auth(tok)).status_code == 401


def test_ws_ticket_is_one_time(client):
    tok = login(client)
    t = ticket(client, tok)
    with client.websocket_connect(f"/ws/control?ticket={t}") as ws:
        assert ws.receive_json()["type"] == "hello"
    with pytest.raises(WebSocketDisconnect) as e:  # same ticket again
        with client.websocket_connect(f"/ws/control?ticket={t}") as ws:
            ws.receive_json()
    assert e.value.code == 4401


def test_ws_rejects_missing_and_query_token(client):
    tok = login(client)
    for url in ("/ws/control", f"/ws/control?token={tok}"):  # ALLOW_WS_QUERY_TOKEN=false
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(url) as ws:
                ws.receive_json()
        assert e.value.code == 4401


def test_ws_query_token_when_enabled(settings, tmp_path):
    from app.main import create_app
    from tests.conftest import make_dispatcher, FakeDriver

    s = settings.model_copy(update={"allow_ws_query_token": True, "data_dir": str(tmp_path / "b")})
    app = create_app(s)
    app.state.dudung.dispatcher_factory = lambda st: make_dispatcher(FakeDriver())
    with TestClient(app) as c:
        tok = login(c)
        with c.websocket_connect(f"/ws/control?token={tok}") as ws:
            assert ws.receive_json()["type"] == "hello"


def test_kill_switch_unlock_flow(client):
    old = login(client)
    t = ticket(client, old)
    ws_cm = client.websocket_connect(f"/ws/control?ticket={t}")
    ws = ws_cm.__enter__()
    assert ws.receive_json()["type"] == "hello"

    r = client.post("/api/kill-switch", headers=auth(old), json={"reason": "test"})
    assert r.status_code == 200
    assert r.json()["closed_ws"] >= 1 and r.json()["locked"] is True
    with pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    assert e.value.code == 4001
    ws_cm.__exit__(None, None, None)

    assert client.get("/api/health").json()["locked"] is True
    assert client.get("/api/auth/me", headers=auth(old)).status_code == 403  # locked gate first

    # login still works, but does NOT unlock
    new = login(client)
    r = client.get("/api/auth/me", headers=auth(new))
    assert r.status_code == 403 and r.json()["error"]["code"] == "kill_switch_active"
    assert client.get("/api/health").json()["locked"] is True

    # old (pre-kill) token cannot unlock; wrong PIN cannot unlock
    assert client.post("/api/kill-switch/unlock", headers=auth(old), json={"pin": PIN}).status_code == 401
    assert client.post("/api/kill-switch/unlock", headers=auth(new), json={"pin": "bad"}).status_code == 401
    assert client.post("/api/kill-switch/unlock", headers=auth(new)).status_code == 422

    ok = client.post("/api/kill-switch/unlock", headers=auth(new), json={"pin": PIN})
    assert ok.status_code == 200 and ok.json() == {"ok": True, "locked": False}
    assert client.get("/api/auth/me", headers=auth(new)).status_code == 200
    assert client.get("/api/auth/me", headers=auth(old)).status_code == 401  # epoch bumped
    # not locked anymore -> 409
    assert client.post("/api/kill-switch/unlock", headers=auth(new), json={"pin": PIN}).status_code == 409


def test_ws_refused_while_locked(client):
    tok = login(client)
    client.post("/api/kill-switch", headers=auth(tok))
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/control?ticket=whatever") as ws:
            ws.receive_json()
    assert e.value.code == 4001


def test_lock_state_survives_restart(settings):
    from app.state import AppState

    a = AppState(settings)
    a.locked, a.epoch = True, 3
    a._save()
    b = AppState(settings)
    assert b.locked is True and b.epoch == 3


def test_login_disabled_without_pin(tmp_path):
    from app.config import Settings
    from app.main import create_app

    s = Settings(_env_file=None, jwt_secret="x" * 40, data_dir=str(tmp_path))
    with TestClient(create_app(s)) as c:
        r = c.post("/api/auth/login", json={"pin": "1"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "auth_not_configured"


def test_bcrypt_hash_pin(tmp_path):
    from app.auth.service import hash_pin
    from app.config import Settings
    from app.main import create_app

    s = Settings(_env_file=None, dudung_pin_hash=hash_pin("9999"), jwt_secret="x" * 40, data_dir=str(tmp_path))
    with TestClient(create_app(s)) as c:
        assert c.post("/api/auth/login", json={"pin": "9999"}).status_code == 200
        assert c.post("/api/auth/login", json={"pin": "1111"}).status_code == 401
