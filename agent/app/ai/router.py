from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from sse_starlette.sse import EventSourceResponse

from app.ai.orchestrator import ChatRequest
from app.auth.deps import get_state, require_user
from app.auth.service import Claims
from app.errors import ApiError

router = APIRouter(prefix="/api", tags=["ai"], dependencies=[Depends(require_user)])


@router.get("/ai/providers")
async def providers(request: Request) -> dict[str, Any]:
    st = get_state(request)
    default = st.settings.ai_provider if st.settings.ai_provider in st.providers else "gemini"
    return {"default": default, "providers": [p.info() for p in st.providers.values()]}


@router.post("/chat")
async def chat_sse(request: Request, claims: Claims = Depends(require_user)):
    """SSE fallback. Same events as /ws/chat; approvals go to POST /api/approvals/{request_id}."""
    st = get_state(request)
    try:
        req = ChatRequest.model_validate(await request.json())
    except (ValidationError, ValueError) as e:
        raise ApiError(422, "validation_error", "Payload tidak valid.", {"errors": str(e)[:500]})
    provider = st.chat.provider_for(req.provider)
    if provider is None or not provider.configured:
        raise ApiError(503, "provider_unavailable", "Provider belum dikonfigurasi (API key kosong).")
    if req.conversation_id and req.conversation_id in st.chat.active:
        raise ApiError(409, "run_in_progress", "Percakapan ini masih berjalan.")

    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def emit(e: dict[str, Any]) -> None:
        await queue.put(e)

    async def runner() -> None:
        try:
            await st.chat.run(req, claims.jti, emit)
        finally:
            await queue.put(None)

    task = asyncio.create_task(runner())

    async def gen():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), 1.0)
                except asyncio.TimeoutError:
                    continue
                if item is None:
                    break
                yield {"event": item["type"], "data": json.dumps(item, ensure_ascii=False)}
        finally:
            if not task.done():
                task.cancel()  # client went away: run is cancelled, pending approvals denied
                await asyncio.gather(task, return_exceptions=True)

    return EventSourceResponse(gen())


@router.get("/chat/conversations")
async def conversations(request: Request, limit: int = Query(50, ge=1, le=200), cursor: str | None = None) -> dict:
    offset = int(cursor) if cursor and cursor.isdigit() else 0
    items = await get_state(request).history.list(limit + 1, offset)
    more = len(items) > limit
    return {"items": items[:limit], "next_cursor": str(offset + limit) if more else None}


@router.get("/chat/conversations/{cid}")
async def conversation(cid: str, request: Request) -> dict:
    c = await get_state(request).history.get(cid)
    if c is None:
        raise ApiError(404, "not_found", "Percakapan tidak ada.")
    return c


@router.delete("/chat/conversations/{cid}", status_code=204)
async def delete_conversation(cid: str, request: Request) -> Response:
    st = get_state(request)
    if cid in st.chat.active:
        raise ApiError(409, "run_in_progress", "Percakapan ini masih berjalan.")
    if not await st.history.delete(cid):
        raise ApiError(404, "not_found", "Percakapan tidak ada.")
    return Response(status_code=204)
