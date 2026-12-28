from __future__ import annotations

import asyncio
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.ai.base import ToolCall, TurnOutput
from app.security.hitl import ApprovalBroker, ApprovalError
from tests.conftest import FakeProvider, auth, login, ticket, wait_running

# =============================== broker unit tests ===============================


def mk(broker: ApprovalBroker, jti="j1", timeout=5.0, run="r1"):
    return broker.create(run_id=run, jti=jti, call_id="c", tool="s__t", server="s", arguments={"a": 1},
                         risk="high", reason="x", timeout_s=timeout)


async def test_only_matching_approve_executes():
    b = ApprovalBroker()
    a = mk(b)
    waiter = asyncio.create_task(b.wait(a))
    await asyncio.sleep(0)
    with pytest.raises(ApprovalError) as e:
        b.resolve("not-the-id", "approve", "j1")
    assert e.value.status == 404
    assert not waiter.done()
    b.resolve(a.request_id, "approve", "j1")
    assert await waiter == "approved"


async def test_deny_and_garbage_decisions():
    b = ApprovalBroker()
    a = mk(b)
    t = asyncio.create_task(b.wait(a))
    await asyncio.sleep(0)
    for bad in ("yes", "APPROVE", "", "approved", None):
        with pytest.raises(ApprovalError) as e:
            b.resolve(a.request_id, bad, "j1")  # type: ignore[arg-type]
        assert e.value.status == 400
    assert not t.done()  # garbage never approves
    b.resolve(a.request_id, "deny", "j1")
    assert await t == "denied"


async def test_timeout_auto_denies():
    b = ApprovalBroker()
    a = mk(b, timeout=0.05)
    assert await b.wait(a) == "timeout"
    assert b.pending() == []
    with pytest.raises(ApprovalError) as e:  # a late approve cannot resurrect it
        b.resolve(a.request_id, "approve", "j1")
    assert e.value.status == 409


async def test_second_answer_is_conflict():
    b = ApprovalBroker()
    a = mk(b)
    b.resolve(a.request_id, "deny", "j1")
    with pytest.raises(ApprovalError) as e:
        b.resolve(a.request_id, "approve", "j1")
    assert e.value.status == 409 and e.value.code == "approval_already_resolved"
    assert a.decision == "denied"


async def test_other_session_cannot_decide():
    b = ApprovalBroker()
    a = mk(b, jti="owner")
    with pytest.raises(ApprovalError) as e:
        b.resolve(a.request_id, "approve", "intruder")
    assert e.value.status == 403
    assert [x.request_id for x in b.pending("owner")] == [a.request_id] and b.pending("intruder") == []


async def test_cancelled_waiter_is_denied_not_approvable():
    b = ApprovalBroker()
    a = mk(b)
    t = asyncio.create_task(b.wait(a))
    await asyncio.sleep(0)
    t.cancel()
    await asyncio.gather(t, return_exceptions=True)
    assert b.pending() == []
    with pytest.raises(ApprovalError):
        b.resolve(a.request_id, "approve", "j1")


async def test_deny_all_and_deny_run():
    b = ApprovalBroker()
    a1, a2, a3 = mk(b, run="r1"), mk(b, run="r1"), mk(b, run="r2")
    assert b.deny_run("r1") == 2
    assert b.deny_all("killed") == 1
    assert (a1.decision, a2.decision, a3.decision) == ("denied", "denied", "killed")


# ===================== end-to-end through /ws/chat with a real MCP server =====================


def call(name, args, cid="c1"):
    return TurnOutput(text="", tool_calls=[ToolCall(cid, name, args)])


def ws_chat(client, token):
    return client.websocket_connect(f"/ws/chat?ticket={ticket(client, token)}")


def read_until(ws, *types, limit=60):
    seen = []
    for _ in range(limit):
        ev = ws.receive_json()
        seen.append(ev)
        if ev["type"] in types:
            return seen
    raise AssertionError(f"tidak ada {types}: {[e['type'] for e in seen]}")


def setup(client, script):
    token = login(client)
    assert wait_running(client, token)["status"] == "running"
    fake = FakeProvider(script)
    client.app.state.dudung.providers["gemini"] = fake
    return token, fake


def send_chat(ws, text="jalankan", **kw):
    ws.send_json({"type": "chat", "message": text, **kw})


def executed(client, token):
    return [e for e in client.get("/api/audit?limit=200", headers=auth(token)).json()["items"] if e["type"] == "tool_executed"]


def test_low_risk_tool_runs_without_approval(mcp_client):
    token, fake = setup(mcp_client, [call("fx__read_note", {"name": "a"}), TurnOutput(text="selesai")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        evs = read_until(ws, "run_completed")
    kinds = [e["type"] for e in evs]
    assert "tool_approval_required" not in kinds
    res = next(e for e in evs if e["type"] == "tool_result")
    assert res["ok"] and res["content"][0]["text"] == "note:a"
    assert evs[-1]["stop_reason"] == "end_turn"
    assert fake.calls[1]["inp"].tool_results[0].as_text() == "note:a"  # result went back to the model


def test_high_risk_tool_is_held_then_approved(mcp_client):
    token, fake = setup(mcp_client, [call("fx__run_command", {"command": "dir"}), TurnOutput(text="ok")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        evs = read_until(ws, "tool_approval_required")
        req = evs[-1]
        assert req["tool"] == "fx__run_command" and req["risk"] == "high" and req["arguments"] == {"command": "dir"}
        assert req["timeout_s"] == 5 and req["expires_at"].endswith("Z")
        tc = next(e for e in evs if e["type"] == "tool_call")
        assert tc["needs_approval"] is True
        assert not any(e["type"] == "tool_result" for e in evs)  # nothing ran yet
        assert executed(mcp_client, token) == []
        # still pending, visible to REST
        pend = mcp_client.get("/api/approvals/pending", headers=auth(token)).json()["items"]
        assert [p["request_id"] for p in pend] == [req["request_id"]]

        ws.send_json({"type": "approval", "request_id": req["request_id"], "decision": "approve"})
        evs = read_until(ws, "run_completed")
    resolved = next(e for e in evs if e["type"] == "tool_approval_resolved")
    assert resolved["decision"] == "approved"
    res = next(e for e in evs if e["type"] == "tool_result")
    assert res["ok"] and res["content"][0]["text"] == "ran:dir"
    assert len(executed(mcp_client, token)) == 1
    items = mcp_client.get("/api/audit", headers=auth(token)).json()["items"]
    types = [i["type"] for i in items]
    assert {"approval_requested", "approval_decision", "tool_executed"} <= set(types)
    assert next(i for i in items if i["type"] == "approval_decision")["decision"] == "approved"


def test_deny_blocks_execution(mcp_client):
    token, fake = setup(mcp_client, [call("fx__run_command", {"command": "del *"}), TurnOutput(text="dibatalkan")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        req = read_until(ws, "tool_approval_required")[-1]
        ws.send_json({"type": "approval", "request_id": req["request_id"], "decision": "deny"})
        evs = read_until(ws, "run_completed")
    res = next(e for e in evs if e["type"] == "tool_result")
    assert res["ok"] is False and res["error"] == "denied"
    assert next(e for e in evs if e["type"] == "tool_approval_resolved")["decision"] == "denied"
    assert executed(mcp_client, token) == []
    assert fake.calls[1]["inp"].tool_results[0].is_error  # the model is told it was refused


def test_wrong_request_id_does_not_execute(mcp_client):
    token, _ = setup(mcp_client, [call("fx__run_command", {"command": "x"}), TurnOutput(text="ok")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        req = read_until(ws, "tool_approval_required")[-1]
        ws.send_json({"type": "approval", "request_id": "00000000-0000-0000-0000-000000000000", "decision": "approve"})
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "not_found"
        assert executed(mcp_client, token) == []
        ws.send_json({"type": "approval", "request_id": req["request_id"], "decision": "banana"})
        assert ws.receive_json()["code"] == "bad_request"
        ws.send_json({"type": "approval", "request_id": req["request_id"], "decision": "deny"})
        read_until(ws, "run_completed")
    assert executed(mcp_client, token) == []


def test_timeout_auto_denies_in_a_real_run(mcp_client):
    token, fake = setup(mcp_client, [call("fx__run_command", {"command": "x"}), TurnOutput(text="ok")])
    assert mcp_client.put("/api/security/policy", headers=auth(token), json={"approval_timeout_s": 1}).status_code == 200
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        t0 = time.time()
        evs = read_until(ws, "run_completed")
    assert 0.8 < time.time() - t0 < 10
    assert next(e for e in evs if e["type"] == "tool_approval_resolved")["decision"] == "timeout"
    assert next(e for e in evs if e["type"] == "tool_result")["error"] == "approval_timeout"
    assert executed(mcp_client, token) == []
    assert mcp_client.get("/api/approvals/pending", headers=auth(token)).json()["items"] == []
    audit = mcp_client.get("/api/audit", headers=auth(token)).json()["items"]
    assert any(i["type"] == "approval_decision" and i["decision"] == "timeout" for i in audit)


def test_rest_approval_and_conflict_on_second_answer(mcp_client):
    token, _ = setup(mcp_client, [call("fx__run_command", {"command": "echo hi"}), TurnOutput(text="ok")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        req = read_until(ws, "tool_approval_required")[-1]
        url = f"/api/approvals/{req['request_id']}"
        r = mcp_client.post(url, headers=auth(token), json={"decision": "approve"})
        assert r.status_code == 200 and r.json() == {"request_id": req["request_id"], "decision": "approved"}
        evs = read_until(ws, "run_completed")
        again = mcp_client.post(url, headers=auth(token), json={"decision": "approve"})
        assert again.status_code == 409 and again.json()["error"]["code"] == "approval_already_resolved"
    assert next(e for e in evs if e["type"] == "tool_result")["content"][0]["text"] == "ran:echo hi"
    assert mcp_client.post("/api/approvals/nope", headers=auth(token), json={"decision": "approve"}).status_code == 404
    assert mcp_client.post(url, headers=auth(token), json={}).status_code == 422


def test_other_session_cannot_approve(mcp_client):
    token, _ = setup(mcp_client, [call("fx__run_command", {"command": "x"}), TurnOutput(text="ok")])
    other = login(mcp_client)  # a second device with its own jti
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        req = read_until(ws, "tool_approval_required")[-1]
        r = mcp_client.post(f"/api/approvals/{req['request_id']}", headers=auth(other), json={"decision": "approve"})
        assert r.status_code == 403
        assert mcp_client.get("/api/approvals/pending", headers=auth(other)).json()["items"] == []
        assert executed(mcp_client, token) == []
        ws.send_json({"type": "approval", "request_id": req["request_id"], "decision": "deny"})
        read_until(ws, "run_completed")


def test_cancel_while_pending_denies(mcp_client):
    token, _ = setup(mcp_client, [call("fx__run_command", {"command": "x"}), TurnOutput(text="never")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        evs = read_until(ws, "tool_approval_required")
        ws.send_json({"type": "cancel", "run_id": evs[-1]["run_id"]})
        done = read_until(ws, "run_completed")[-1]
    assert done["stop_reason"] == "cancelled"
    assert mcp_client.get("/api/approvals/pending", headers=auth(token)).json()["items"] == []
    assert executed(mcp_client, token) == []


def test_disconnect_while_pending_denies(mcp_client):
    token, _ = setup(mcp_client, [call("fx__run_command", {"command": "x"}), TurnOutput(text="never")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        read_until(ws, "tool_approval_required")
    deadline = time.time() + 5
    while time.time() < deadline:
        if not mcp_client.get("/api/approvals/pending", headers=auth(token)).json()["items"]:
            break
        time.sleep(0.05)
    assert mcp_client.get("/api/approvals/pending", headers=auth(token)).json()["items"] == []
    assert executed(mcp_client, token) == []


def test_kill_switch_denies_pending_and_closes_socket(mcp_client):
    token, _ = setup(mcp_client, [call("fx__run_command", {"command": "x"}), TurnOutput(text="never")])
    ws_cm = ws_chat(mcp_client, token)
    ws = ws_cm.__enter__()
    send_chat(ws)
    read_until(ws, "tool_approval_required")
    r = mcp_client.post("/api/kill-switch", headers=auth(token))
    assert r.json()["pending_approvals_denied"] == 1 and r.json()["mcp_processes_killed"] >= 1
    with pytest.raises(WebSocketDisconnect) as e:
        for _ in range(10):
            ws.receive_json()
    assert e.value.code == 4001
    ws_cm.__exit__(None, None, None)
    st = mcp_client.app.state.dudung
    assert st.broker.pending() == []
    assert [s["status"] for s in st.mcp.list_servers()] == ["stopped"]


def test_dangerous_arguments_on_a_low_tool_need_approval(mcp_client):
    token, _ = setup(mcp_client, [call("fx__read_note", {"name": "Remove-Item C:/x"}), TurnOutput(text="ok")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        req = read_until(ws, "tool_approval_required")[-1]
        assert "pola berbahaya" in req["reason"]
        ws.send_json({"type": "approval", "request_id": req["request_id"], "decision": "deny"})
        read_until(ws, "run_completed")


def test_unknown_tool_from_model_is_refused(mcp_client):
    token, fake = setup(mcp_client, [call("fx__nonexistent", {}), TurnOutput(text="ok")])
    with ws_chat(mcp_client, token) as ws:
        send_chat(ws)
        evs = read_until(ws, "run_completed")
    res = next(e for e in evs if e["type"] == "tool_result")
    assert res["ok"] is False and res["error"] == "unknown_tool"
    assert executed(mcp_client, token) == []
