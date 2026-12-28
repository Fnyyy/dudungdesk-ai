from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.ai.anthropic_provider import AnthropicProvider, strip_images
from app.ai.base import Image, ToolCall, ToolResult, ToolSpec, TurnInput, TurnOutput, safe_tool_name
from app.ai.gemini_provider import GeminiProvider
from tests.conftest import FakeProvider, auth, login, ticket, wait_running
from tests.test_hitl import read_until, send_chat, ws_chat

# ================================ providers ====================================


def test_providers_endpoint_gemini_default_anthropic_optional(client):
    r = client.get("/api/ai/providers", headers=auth(login(client)))
    body = r.json()
    assert body["default"] == "gemini"
    by = {p["id"]: p for p in body["providers"]}
    assert by["gemini"]["default_model"] == "gemini-helium"
    assert by["gemini"]["models"] == ["gemini-helium", "gemini-3.8-flash", "gemini-4-neon", "gemini-3.5-flash-lite"]
    assert by["gemini"]["configured"] is False  # no key in test env
    assert by["anthropic"]["configured"] is False  # missing key is data, not an error
    assert "gemini-2.5-flash" not in by["gemini"]["models"]


def test_anthropic_key_flips_configured(settings, tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    s = settings.model_copy(update={"anthropic_api_key": "sk-x", "gemini_api_key": "g-x"})
    with TestClient(create_app(s)) as c:
        by = {p["id"]: p for p in c.get("/api/ai/providers", headers=auth(login(c))).json()["providers"]}
        assert by["anthropic"]["configured"] and by["gemini"]["configured"]


def test_gemini_request_shape_matches_interactions_api():
    steps = GeminiProvider.build_input(TurnInput(
        tool_results=[ToolResult("call-1", "fx__echo", [{"type": "text", "text": "echo:hi"}], is_error=False)],
    ))
    assert steps == [{"type": "function_result", "name": "fx__echo", "call_id": "call-1", "result": "echo:hi", "is_error": False}]
    steps = GeminiProvider.build_input(TurnInput(text="lihat", images=[Image("image/jpeg", "QUJD")]))
    assert steps == [{"type": "user_input", "content": [
        {"type": "image", "data": "QUJD", "mime_type": "image/jpeg"}, {"type": "text", "text": "lihat"}]}]
    tools = GeminiProvider.build_tools([ToolSpec("fx__echo", "d", {"$schema": "x", "type": "object", "additionalProperties": False,
                                                                  "properties": {"a": {"type": "string", "additionalProperties": True}}})])
    assert tools == [{"type": "function", "name": "fx__echo", "description": "d",
                      "parameters": {"type": "object", "properties": {"a": {"type": "string"}}}}]


def test_gemini_parse_output_steps():
    it = SimpleNamespace(id="i1", status="requires_action", output_text=None, usage=None, steps=[
        SimpleNamespace(type="thought"),
        SimpleNamespace(type="model_output", content=[SimpleNamespace(type="text", text="Aku cek ")]),
        SimpleNamespace(type="function_call", id="fc1", name="fx__echo", arguments={"text": "x"}),
    ])
    out = GeminiProvider.parse_output(it)
    assert out.text == "Aku cek " and out.tool_calls == [ToolCall("fc1", "fx__echo", {"text": "x"})]


class FakeInteractions:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def create(self, **kw):
        self.calls.append(kw)
        return self.replies.pop(0)


async def test_gemini_chains_previous_interaction_id_and_thinking_level():
    fake = FakeInteractions([
        SimpleNamespace(id="int-1", status="requires_action", output_text=None, usage=None, steps=[
            SimpleNamespace(type="function_call", id="fc1", name="fx__echo", arguments={"text": "x"})]),
        SimpleNamespace(id="int-2", status="completed", output_text="halo", usage=None, steps=[
            SimpleNamespace(type="model_output", content=[SimpleNamespace(type="text", text="halo")])]),
    ])
    p = GeminiProvider("k", "gemini-helium", "high", client=SimpleNamespace(interactions=fake))
    ctx: dict = {}
    spec = [ToolSpec("fx__echo", "d", {"type": "object"})]
    o1 = await p.generate(ctx, TurnInput(text="hai"), spec, "gemini-helium", "sys")
    assert o1.tool_calls[0].id == "fc1" and ctx["interaction_id"] == "int-1"
    o2 = await p.generate(ctx, TurnInput(tool_results=[ToolResult("fc1", "fx__echo", [{"type": "text", "text": "r"}])]),
                          spec, "gemini-helium", "sys")
    assert o2.text == "halo" and ctx["interaction_id"] == "int-2"
    first, second = fake.calls
    assert "previous_interaction_id" not in first and second["previous_interaction_id"] == "int-1"
    assert first["generation_config"] == {"thinking_level": "high"} and first["model"] == "gemini-helium"
    assert first["system_instruction"] == "sys" and first["tools"][0]["name"] == "fx__echo"
    assert second["input"][0]["type"] == "function_result" and second["input"][0]["call_id"] == "fc1"


async def test_gemini_upstream_error_becomes_provider_error():
    from app.ai.base import ProviderError

    class Boom:
        def create(self, **kw):
            raise RuntimeError("quota")

    p = GeminiProvider("k", "m", client=SimpleNamespace(interactions=Boom()))
    with pytest.raises(ProviderError):
        await p.generate({}, TurnInput(text="x"), [], "m", "s")


async def test_anthropic_tool_loop_state_and_strip_images():
    class Msgs:
        def __init__(self):
            self.calls = []
            self.replies = [
                SimpleNamespace(content=[SimpleNamespace(type="tool_use", id="tu1", name="fx__echo", input={"text": "x"})],
                                usage=SimpleNamespace(input_tokens=3, output_tokens=4)),
                SimpleNamespace(content=[SimpleNamespace(type="text", text="done")], usage=None),
            ]

        async def create(self, **kw):
            self.calls.append(json.loads(json.dumps(kw["messages"])))
            return self.replies.pop(0)

    m = Msgs()
    p = AnthropicProvider("k", "claude-sonnet-5-5", client=SimpleNamespace(messages=m))
    ctx: dict = {}
    o1 = await p.generate(ctx, TurnInput(text="hi", images=[Image("image/jpeg", "QUJD")]), [], "claude-sonnet-5-5", "s")
    assert o1.tool_calls[0].id == "tu1" and (o1.input_tokens, o1.output_tokens) == (3, 4)
    o2 = await p.generate(ctx, TurnInput(tool_results=[ToolResult("tu1", "fx__echo", [{"type": "text", "text": "r"}])]),
                          [], "claude-sonnet-5-5", "s")
    assert o2.text == "done"
    last = m.calls[1][-1]["content"][0]
    assert last == {"type": "tool_result", "tool_use_id": "tu1", "is_error": False, "content": "r"}
    cleaned = strip_images(ctx["messages"])
    assert "QUJD" not in json.dumps(cleaned) and "[screenshot]" in json.dumps(cleaned)


async def test_unconfigured_anthropic_raises_only_on_use():
    from app.ai.base import ProviderUnavailable

    p = AnthropicProvider("", "claude-sonnet-5-5")
    assert p.configured is False
    with pytest.raises(ProviderUnavailable):
        await p.generate({}, TurnInput(text="x"), [], "m", "s")


def test_safe_tool_name():
    assert safe_tool_name("desktop-commander__execute.command") == "desktop_commander__execute_command"
    assert len(safe_tool_name("a" * 100)) == 64


# ================================ chat flow ====================================


def test_provider_unconfigured_error_event(client):
    tok = login(client)
    with ws_chat(client, tok) as ws:
        send_chat(ws, "halo")
        ev = ws.receive_json()
    assert ev["type"] == "error" and ev["code"] == "provider_unavailable" and ev["fatal"] is True


def test_validation_errors_do_not_kill_socket(client):
    tok = login(client)
    with ws_chat(client, tok) as ws:
        ws.send_json({"type": "chat", "message": ""})
        assert ws.receive_json()["code"] == "validation_error"
        ws.send_json({"type": "chat", "message": "x", "provider": "grok"})
        assert ws.receive_json()["code"] == "validation_error"
        ws.send_json({"type": "bogus"})
        assert ws.receive_json()["code"] == "bad_request"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_text_streams_in_order_and_history_is_saved(client):
    tok = login(client)
    fake = FakeProvider([TurnOutput(text="satu dua tiga " * 10, input_tokens=5, output_tokens=7)])
    client.app.state.dudung.providers["gemini"] = fake
    with ws_chat(client, tok) as ws:
        send_chat(ws, "ceritakan sesuatu")
        evs = read_until(ws, "run_completed")
    kinds = [e["type"] for e in evs]
    assert kinds[0] == "run_started" and kinds[-1] == "run_completed" and "usage" in kinds
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))
    assert len({e["run_id"] for e in evs}) == 1
    deltas = [e["text"] for e in evs if e["type"] == "text_delta"]
    assert len(deltas) > 1 and "".join(deltas) == "satu dua tiga " * 10
    cid = evs[0]["conversation_id"]
    assert evs[0]["provider"] == "gemini" and evs[0]["model"] == "gemini-helium"

    h = auth(tok)
    lst = client.get("/api/chat/conversations", headers=h).json()
    assert lst["items"][0]["id"] == cid and lst["items"][0]["message_count"] == 2 and lst["next_cursor"] is None
    conv = client.get(f"/api/chat/conversations/{cid}", headers=h).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    assert conv["messages"][0]["content"][0]["text"] == "ceritakan sesuatu"
    assert client.delete(f"/api/chat/conversations/{cid}", headers=h).status_code == 204
    assert client.get(f"/api/chat/conversations/{cid}", headers=h).status_code == 404
    assert client.delete(f"/api/chat/conversations/{cid}", headers=h).status_code == 404


def test_conversation_continues_with_provider_memory(client):
    tok = login(client)
    fake = FakeProvider([TurnOutput(text="a"), TurnOutput(text="b")])
    client.app.state.dudung.providers["gemini"] = fake
    with ws_chat(client, tok) as ws:
        send_chat(ws, "pertama")
        cid = read_until(ws, "run_completed")[0]["conversation_id"]
        send_chat(ws, "kedua", conversation_id=cid)
        read_until(ws, "run_completed")
        send_chat(ws, "ghost", conversation_id="00000000-0000-0000-0000-000000000000")
        assert ws.receive_json()["code"] == "not_found"
    assert fake.calls[0]["ctx"] == {} and fake.calls[1]["ctx"] == {"n": 1}  # state persisted between runs
    conv = client.get(f"/api/chat/conversations/{cid}", headers=auth(tok)).json()
    assert len(conv["messages"]) == 4


def test_model_and_provider_override_and_system_prompt(client):
    tok = login(client)
    fake = FakeProvider([TurnOutput(text="ok")])
    client.app.state.dudung.providers["gemini"] = fake
    with ws_chat(client, tok) as ws:
        send_chat(ws, "x", model="gemini-4-neon")
        read_until(ws, "run_completed")
    assert fake.calls[0]["model"] == "gemini-4-neon"


def test_attach_screen_is_captured_before_any_tool_call(mcp_client, monkeypatch):
    tok = login(mcp_client)
    wait_running(mcp_client, tok)
    order: list[str] = []
    st = mcp_client.app.state.dudung

    from PIL import Image as PILImage
    import io

    def fake_capture(opts):
        order.append("capture")
        buf = io.BytesIO()
        PILImage.new("RGB", (640, 360), (200, 30, 30)).save(buf, "JPEG")
        return buf.getvalue(), 640, 360, "image/jpeg"

    st.chat.capture_fn = fake_capture
    orig = st.mcp.call_tool

    async def spy(*a, **k):
        order.append("tool")
        return await orig(*a, **k)

    monkeypatch.setattr(st.mcp, "call_tool", spy)
    fake = FakeProvider([TurnOutput(tool_calls=[ToolCall("c1", "fx__read_note", {"name": "n"})]), TurnOutput(text="lihat merah")])
    st.providers["gemini"] = fake
    with ws_chat(mcp_client, tok) as ws:
        send_chat(ws, "apa di layar?", attach_screen=True, screen={"monitor": 1, "scale": 0.5})
        evs = read_until(ws, "run_completed")
    assert order == ["capture", "tool"]
    kinds = [e["type"] for e in evs]
    assert kinds.index("screen_attached") < kinds.index("tool_call")
    sa = next(e for e in evs if e["type"] == "screen_attached")
    assert (sa["width"], sa["height"]) == (640, 360) and sa["bytes"] > 100 and sa["thumbnail_b64"]
    first = fake.calls[0]["inp"]
    assert first.text == "apa di layar?" and len(first.images) == 1 and first.images[0].mime == "image/jpeg"
    assert fake.calls[1]["inp"].images == []  # screenshot only rides on the user turn
    conv = mcp_client.get(f"/api/chat/conversations/{evs[0]['conversation_id']}", headers=auth(tok)).json()
    img = next(b for b in conv["messages"][0]["content"] if b["type"] == "image")
    assert img["data_b64"] == sa["thumbnail_b64"]  # history keeps only the thumbnail


def test_attach_screen_failure_is_nonfatal(client):
    tok = login(client)
    st = client.app.state.dudung
    st.providers["gemini"] = FakeProvider([TurnOutput(text="tanpa gambar")])

    def boom(opts):
        raise RuntimeError("no display")

    st.chat.capture_fn = boom
    with ws_chat(client, tok) as ws:
        send_chat(ws, "x", attach_screen=True)
        evs = read_until(ws, "run_completed")
    err = next(e for e in evs if e["type"] == "error")
    assert err["code"] == "screen_capture_failed" and err["fatal"] is False
    assert st.providers["gemini"].calls[0]["inp"].images == []


def test_real_screen_capture_attaches_jpeg(client):
    tok = login(client)
    st = client.app.state.dudung
    fake = FakeProvider([TurnOutput(text="ok")])
    st.providers["gemini"] = fake
    with ws_chat(client, tok) as ws:
        send_chat(ws, "x", attach_screen=True, screen={"scale": 0.25, "quality": 40})
        evs = read_until(ws, "run_completed")
    if any(e["type"] == "error" and e["code"] == "screen_capture_failed" for e in evs):
        pytest.skip("tidak ada layar")
    assert fake.calls[0]["inp"].images[0].mime == "image/jpeg"


def test_max_tool_rounds_stops_loop(mcp_client):
    tok = login(mcp_client)
    wait_running(mcp_client, tok)
    st = mcp_client.app.state.dudung
    st.settings.max_tool_rounds = 3
    st.providers["gemini"] = FakeProvider([TurnOutput(tool_calls=[ToolCall(f"c{i}", "fx__read_note", {"name": "n"})]) for i in range(5)])
    with ws_chat(mcp_client, tok) as ws:
        send_chat(ws, "loop")
        evs = read_until(ws, "run_completed")
    assert evs[-1]["stop_reason"] == "max_tool_rounds"
    assert sum(e["type"] == "tool_result" for e in evs) == 3


def test_provider_failure_mid_run_reports_fatal_error(client):
    from app.ai.base import Provider, ProviderError

    class Failing(FakeProvider):
        async def generate(self, *a, **k):
            raise ProviderError("quota habis")

    tok = login(client)
    client.app.state.dudung.providers["gemini"] = Failing([])
    with ws_chat(client, tok) as ws:
        send_chat(ws, "x")
        evs = read_until(ws, "error")
    assert evs[-1]["code"] == "provider_unavailable" and "quota" in evs[-1]["message"] and evs[-1]["fatal"]
    assert isinstance(client.app.state.dudung.providers["gemini"], Provider)


# ================================ SSE fallback ====================================


def sse_events(resp) -> list[dict]:
    out, ev = [], None
    for line in resp.iter_lines():
        if line.startswith("event:"):
            ev = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and ev:
            out.append({"event": ev, **json.loads(line.split(":", 1)[1])})
            ev = None
    return out


def test_sse_chat_stream(client):
    tok = login(client)
    client.app.state.dudung.providers["gemini"] = FakeProvider([TurnOutput(text="halo sse")])
    with client.stream("POST", "/api/chat", headers=auth(tok), json={"message": "hai"}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        evs = sse_events(r)
    assert [e["event"] for e in evs] == ["run_started", "text_delta", "run_completed"]
    assert all(e["event"] == e["type"] for e in evs)
    assert evs[1]["text"] == "halo sse"


def test_sse_provider_unconfigured_is_503_and_validation_422(client):
    h = auth(login(client))
    r = client.post("/api/chat", headers=h, json={"message": "hai"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "provider_unavailable"
    client.app.state.dudung.providers["gemini"] = FakeProvider([])
    assert client.post("/api/chat", headers=h, json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "x"}).status_code == 401


def test_sse_hitl_approval_via_rest(mcp_client):
    from tests.test_hitl import call

    tok = login(mcp_client)
    wait_running(mcp_client, tok)
    mcp_client.app.state.dudung.providers["gemini"] = FakeProvider([call("fx__run_command", {"command": "hi"}), TurnOutput(text="ok")])
    import threading

    def approve():
        import time

        for _ in range(100):
            items = mcp_client.get("/api/approvals/pending", headers=auth(tok)).json()["items"]
            if items:
                mcp_client.post(f"/api/approvals/{items[0]['request_id']}", headers=auth(tok), json={"decision": "approve"})
                return
            time.sleep(0.05)

    th = threading.Thread(target=approve)
    th.start()
    with mcp_client.stream("POST", "/api/chat", headers=auth(tok), json={"message": "jalankan"}) as r:
        evs = sse_events(r)
    th.join()
    kinds = [e["event"] for e in evs]
    assert "tool_approval_required" in kinds and kinds.index("tool_approval_required") < kinds.index("tool_result")
    assert next(e for e in evs if e["event"] == "tool_result")["content"][0]["text"] == "ran:hi"
