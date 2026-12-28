from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.auth.deps import get_state, require_user
from app.errors import ApiError
from app.mcp.manager import McpError

router = APIRouter(prefix="/api/mcp", tags=["mcp"], dependencies=[Depends(require_user)])


class Toggle(BaseModel):
    enabled: bool


def _err(e: McpError) -> ApiError:
    return ApiError(e.status, e.code, e.message)


@router.get("/servers")
async def servers(request: Request) -> dict[str, Any]:
    m = get_state(request).mcp
    out: dict[str, Any] = {"servers": m.list_servers()}
    if m.config_error:
        out["config_error"] = m.config_error
    return out


@router.post("/servers/{name}/toggle")
async def toggle_server(name: str, body: Toggle, request: Request) -> dict[str, Any]:
    st = get_state(request)
    try:
        res = await st.mcp.toggle_server(name, body.enabled)
    except McpError as e:
        raise _err(e)
    st.audit.write("mcp_server_toggle", server=name, enabled=body.enabled, status=res["status"])
    return res


@router.get("/servers/{name}/tools")
async def tools(name: str, request: Request) -> dict[str, Any]:
    st = get_state(request)
    try:
        return st.mcp.list_tools(name, st.policy)
    except McpError as e:
        raise _err(e)


@router.post("/servers/{name}/tools/{tool}/toggle")
async def toggle_tool(name: str, tool: str, body: Toggle, request: Request) -> dict[str, Any]:
    st = get_state(request)
    try:
        res = st.mcp.toggle_tool(name, tool, body.enabled)
    except McpError as e:
        raise _err(e)
    st.audit.write("mcp_tool_toggle", tool=f"{name}__{tool}", enabled=body.enabled)
    return res


@router.post("/reload")
async def reload(request: Request) -> dict[str, Any]:
    m = get_state(request).mcp
    await m.reload()
    return {"servers": m.list_servers()}
