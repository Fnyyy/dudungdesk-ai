"""Chat run loop: model -> tool calls -> HITL -> MCP -> model ... (contract section 5-6)."""
from __future__ import annotations

import asyncio
import base64
import copy
import io
import logging
import time
import uuid
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, Field

from app.ai.anthropic_provider import strip_images
from app.ai.base import (
    Image, Provider, ProviderError, ProviderUnavailable, ToolResult, ToolSpec, TurnInput, safe_tool_name,
)
from app.mcp.manager import SEP, McpError

log = logging.getLogger("dudung.chat")

Emit = Callable[[dict[str, Any]], Awaitable[None]]
TEXT_CHUNK = 80

SYSTEM_PROMPT = (
    "Kamu adalah DudungDesk, asisten yang membantu pemilik mengendalikan PC Windows-nya lewat tool MCP. "
    "Jawab ringkas dalam bahasa pengguna. Gunakan tool hanya bila perlu. Tool berisiko tinggi (terminal, "
    "hapus/pindah file, ubah sistem) akan meminta persetujuan pemilik; bila ditolak, jangan coba "
    "mengakalinya dengan tool lain, jelaskan saja. Jika ada tangkapan layar terlampir, itu kondisi layar saat ini."
)


class ScreenOpts(BaseModel):
    monitor: int = Field(default=1, ge=1)
    scale: float = Field(default=0.75, ge=0.25, le=1.0)
    format: Literal["jpeg", "webp"] = "jpeg"
    quality: int = Field(default=70, ge=10, le=100)


class ChatRequest(BaseModel):
    type: Literal["chat"] = "chat"
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=8000)
    attach_screen: bool = False
    screen: ScreenOpts = Field(default_factory=ScreenOpts)
    provider: Literal["gemini", "anthropic"] | None = None
    model: str | None = Field(default=None, max_length=100)
    enabled_servers: list[str] | None = None
    system_prompt_extra: str | None = Field(default=None, max_length=4000)


def make_thumbnail(data: bytes, max_side: int = 320) -> str:
    from PIL import Image as PILImage

    im = PILImage.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=60)
    return base64.b64encode(buf.getvalue()).decode()


def default_capture(opts: ScreenOpts) -> tuple[bytes, int, int, str]:
    from app.screen import capture

    data, w, h, _ = capture.snapshot_bytes(opts.monitor, opts.format, opts.quality, opts.scale)
    return data, w, h, f"image/{opts.format}"


def _sanitize_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "image_omitted", "mime": b.get("mime")} if b.get("type") == "image" else b for b in blocks]


class ChatService:
    def __init__(self, st: Any, capture_fn: Callable[[ScreenOpts], tuple[bytes, int, int, str]] = default_capture) -> None:
        self.st = st
        self.capture_fn = capture_fn
        self.active: dict[str, str] = {}  # conversation_id -> run_id
        self.tasks: dict[str, asyncio.Task] = {}
        self.run_owner: dict[str, str] = {}

    # ---- providers --------------------------------------------------------------
    def provider_for(self, req_provider: str | None) -> Provider | None:
        return self.st.providers.get(req_provider or self.st.settings.ai_provider)

    # ---- control ----------------------------------------------------------------
    def cancel(self, run_id: str) -> bool:
        t = self.tasks.get(run_id)
        if t and not t.done():
            t.cancel()
            return True
        return False

    def cancel_runs_of(self, run_ids: set[str]) -> None:
        for r in run_ids:
            self.cancel(r)

    def cancel_all(self) -> None:
        for r in list(self.tasks):
            self.cancel(r)

    # ---- the run ----------------------------------------------------------------
    async def run(self, req: ChatRequest, jti: str, emit: Emit, run_id: str | None = None) -> None:
        run_id = run_id or str(uuid.uuid4())
        seq = 0

        async def ev(type: str, **fields: Any) -> None:
            nonlocal seq
            seq += 1
            await emit({"type": type, "run_id": run_id, "seq": seq, **fields})

        me = asyncio.current_task()
        if me is not None:
            self.tasks[run_id] = me
        self.run_owner[run_id] = jti
        conv_id: str | None = None
        try:
            conv_id = await self._prepare(req, ev)
            if conv_id is None:
                return
            self.active[conv_id] = run_id
            await self._run_core(req, jti, run_id, conv_id, ev)
        except asyncio.CancelledError:
            self.st.broker.deny_run(run_id)
            try:
                await asyncio.shield(ev("run_completed", stop_reason="cancelled", message_id=None))
            except Exception:
                pass
        except Exception as e:  # emit failed (socket gone) or a bug
            self.st.broker.deny_run(run_id)
            log.exception("run %s gagal", run_id)
            try:
                await ev("error", code="internal_error", message=f"{type(e).__name__}: {e}"[:300], fatal=True)
            except Exception:
                pass
        finally:
            if conv_id and self.active.get(conv_id) == run_id:
                del self.active[conv_id]
            self.tasks.pop(run_id, None)
            self.run_owner.pop(run_id, None)

    async def _prepare(self, req: ChatRequest, ev) -> str | None:
        """Validate provider/conversation; returns conversation id or None after emitting an error."""
        provider = self.provider_for(req.provider)
        if provider is None or not provider.configured:
            await ev("error", code="provider_unavailable", fatal=True,
                     message=f"Provider '{req.provider or self.st.settings.ai_provider}' belum dikonfigurasi (API key kosong).")
            return None
        if req.conversation_id:
            if not await self.st.history.exists(req.conversation_id):
                await ev("error", code="not_found", message="conversation_id tidak dikenal.", fatal=True)
                return None
            if req.conversation_id in self.active:
                await ev("error", code="run_in_progress", message="Percakapan ini masih berjalan.", fatal=True)
                return None
            return req.conversation_id
        return await self.st.history.create(req.message.strip().replace("\n", " ")[:60])

    async def _run_core(self, req: ChatRequest, jti: str, run_id: str, conv_id: str, ev) -> None:
        st = self.st
        provider = self.provider_for(req.provider)
        assert provider is not None
        model = req.model or provider.default_model
        await ev("run_started", conversation_id=conv_id, provider=provider.id, model=model)

        user_blocks: list[dict[str, Any]] = [{"type": "text", "text": req.message}]
        images: list[Image] = []
        if req.attach_screen:  # grab BEFORE any model/tool call so the model sees the screen as it is now
            try:
                data, w, h, mime = await asyncio.to_thread(self.capture_fn, req.screen)
                thumb = await asyncio.to_thread(make_thumbnail, data)
                images.append(Image(mime, base64.b64encode(data).decode()))
                user_blocks.append({"type": "image", "mime": "image/jpeg", "data_b64": thumb})
                await ev("screen_attached", width=w, height=h, bytes=len(data), thumbnail_b64=thumb)
            except Exception as e:
                log.warning("screenshot gagal: %s", e)
                await ev("error", code="screen_capture_failed", message=str(e)[:200], fatal=False)

        # tool catalogue, with provider-safe names
        specs: list[ToolSpec] = []
        lookup: dict[str, tuple[str, str]] = {}
        for server, t in st.mcp.active_tools(req.enabled_servers):
            full = f"{server}{SEP}{t.name}"
            safe = safe_tool_name(full)
            n = 1
            while safe in lookup:
                n += 1
                safe = safe_tool_name(full)[:60] + f"_{n}"
            lookup[safe] = (server, t.name)
            specs.append(ToolSpec(safe, t.description or full, t.input_schema))

        all_state = await st.history.state(conv_id)
        ctx = copy.deepcopy(all_state.get(provider.id, {}))
        system = SYSTEM_PROMPT + (f"\n\n{req.system_prompt_extra}" if req.system_prompt_extra else "")
        timeout_s = st.policy.policy.approval_timeout_s

        records: list[tuple[str, list[dict[str, Any]]]] = [("user", user_blocks)]
        stop_reason = "max_tool_rounds"
        inp = TurnInput(text=req.message, images=images)
        completed = False
        try:
            for _ in range(st.settings.max_tool_rounds):
                try:
                    out = await provider.generate(ctx, inp, specs, model, system)
                except (ProviderUnavailable, ProviderError) as e:
                    await ev("error", code="provider_unavailable", message=str(e), fatal=True)
                    for role, content in records:
                        await st.history.append(conv_id, role, content)
                    return
                for i in range(0, len(out.text), TEXT_CHUNK):
                    await ev("text_delta", text=out.text[i:i + TEXT_CHUNK])
                if out.input_tokens is not None or out.output_tokens is not None:
                    await ev("usage", input_tokens=out.input_tokens, output_tokens=out.output_tokens)
                a_blocks: list[dict[str, Any]] = [{"type": "text", "text": out.text}] if out.text else []
                if not out.tool_calls:
                    records.append(("assistant", a_blocks))
                    stop_reason, completed = "end_turn", True
                    break

                results: list[ToolResult] = []
                t_blocks: list[dict[str, Any]] = []
                for call in out.tool_calls:
                    server, tool = lookup.get(call.name, ("", call.name))
                    full = f"{server}{SEP}{tool}" if server else call.name
                    a_blocks.append({"type": "tool_use", "call_id": call.id, "tool": full, "arguments": call.arguments})
                    res = await self._run_tool(
                        call, server, tool, full, jti, run_id, timeout_s, ev, known=bool(server)
                    )
                    results.append(res)
                    t_blocks.append({"type": "tool_result", "call_id": call.id, "tool": full,
                                     "is_error": res.is_error, "content": _sanitize_blocks(res.blocks)})
                records.append(("assistant", a_blocks))
                records.append(("tool", t_blocks))
                inp = TurnInput(tool_results=results)

            if completed:  # provider memory only advances over a fully-answered tool exchange
                new_state = dict(all_state)
                new_state[provider.id] = (
                    {**ctx, "messages": strip_images(ctx["messages"])} if "messages" in ctx else ctx
                )
                await st.history.set_state(conv_id, new_state)
            last_id = None
            for role, content in records:
                last_id = await st.history.append(conv_id, role, content)
            await ev("run_completed", stop_reason=stop_reason, message_id=last_id)
        except asyncio.CancelledError:
            for role, content in records:  # keep what happened, even if cancelled
                await asyncio.shield(st.history.append(conv_id, role, content))
            raise

    async def _run_tool(
        self, call, server: str, tool: str, full: str, jti: str, run_id: str, timeout_s: float, ev, known: bool
    ) -> ToolResult:
        st = self.st

        def result(text: str, error: str | None = None, blocks: list[dict[str, Any]] | None = None) -> ToolResult:
            return ToolResult(call.id, call.name, blocks or [{"type": "text", "text": text}], is_error=error is not None)

        if not known:
            await ev("tool_call", call_id=call.id, tool=full, server="", arguments=call.arguments,
                     risk="high", needs_approval=False)
            await ev("tool_result", call_id=call.id, tool=full, ok=False, error="unknown_tool",
                     content=[{"type": "text", "text": "Tool tidak dikenal."}], duration_ms=0)
            return result("Tool tidak dikenal.", "unknown_tool")

        risk, reason = st.policy.classify(server, tool, call.arguments)
        needs = risk == "high"
        await ev("tool_call", call_id=call.id, tool=full, server=server, arguments=call.arguments,
                 risk=risk, needs_approval=needs)

        if needs:
            a = st.broker.create(run_id=run_id, jti=jti, call_id=call.id, tool=full, server=server,
                                 arguments=call.arguments, risk=risk, reason=reason, timeout_s=timeout_s)
            st.audit.write("approval_requested", tool=full, risk=risk, run_id=run_id,
                           request_id=a.request_id, reason=reason, arguments=call.arguments)
            await ev("tool_approval_required", request_id=a.request_id, call_id=call.id, tool=full,
                     server=server, arguments=call.arguments, risk=risk, reason=reason,
                     expires_at=a.expires_at, timeout_s=timeout_s)
            decision = await st.broker.wait(a)
            if decision == "timeout":
                st.audit.write("approval_decision", tool=full, risk=risk, decision="timeout",
                               run_id=run_id, request_id=a.request_id)
            await ev("tool_approval_resolved", request_id=a.request_id, call_id=call.id, decision=decision,
                     decided_by="user" if decision in ("approved", "denied") else None)
            if decision != "approved":
                err = {"denied": "denied", "timeout": "approval_timeout", "killed": "killed"}.get(decision, "denied")
                msg = {"denied": "Pemilik menolak eksekusi tool ini.",
                       "approval_timeout": "Persetujuan tidak diberikan tepat waktu; tool tidak dijalankan.",
                       "killed": "Kill switch aktif; tool tidak dijalankan."}[err]
                await ev("tool_result", call_id=call.id, tool=full, ok=False, error=err,
                         content=[{"type": "text", "text": msg}], duration_ms=0)
                return result(msg, err)

        t0 = time.monotonic()
        try:
            blocks, is_err = await st.mcp.call_tool(server, tool, call.arguments)
            error = "tool_error" if is_err else None
        except McpError as e:
            blocks, is_err, error = [{"type": "text", "text": e.message}], True, e.code
        except asyncio.CancelledError:
            raise
        except Exception as e:
            blocks, is_err, error = [{"type": "text", "text": f"{type(e).__name__}: {e}"[:500]}], True, "tool_error"
        ms = int((time.monotonic() - t0) * 1000)
        if risk in ("medium", "high"):
            st.audit.write("tool_executed", tool=full, risk=risk, run_id=run_id, ok=not is_err, duration_ms=ms)
        await ev("tool_result", call_id=call.id, tool=full, ok=not is_err, content=blocks,
                 duration_ms=ms, **({"error": error} if error else {}))
        return ToolResult(call.id, call.name, blocks, is_error=is_err)
