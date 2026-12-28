from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.auth.deps import get_state, require_user
from app.auth.service import Claims
from app.errors import ApiError
from app.security.hitl import ApprovalError

router = APIRouter(prefix="/api", tags=["security"], dependencies=[Depends(require_user)])


class ApprovalBody(BaseModel):
    decision: str


@router.get("/security/policy")
async def get_policy(request: Request) -> dict[str, Any]:
    return get_state(request).policy.policy.to_json()


@router.put("/security/policy")
async def put_policy(body: dict[str, Any], request: Request) -> dict[str, Any]:
    st = get_state(request)
    try:
        new = st.policy.update(body)
    except ValueError as e:
        raise ApiError(400, "bad_request", str(e))
    st.audit.write("policy_updated", fields=sorted(body))
    return new.to_json()


@router.get("/approvals/pending")
async def pending(request: Request, claims: Claims = Depends(require_user)) -> dict:
    return {"items": [a.public() for a in get_state(request).broker.pending(claims.jti)]}


@router.post("/approvals/{request_id}")
async def decide(request_id: str, body: ApprovalBody, request: Request, claims: Claims = Depends(require_user)) -> dict:
    st = get_state(request)
    try:
        a = st.broker.resolve(request_id, body.decision, claims.jti)
    except ApprovalError as e:
        raise ApiError(e.status, e.code, e.message)
    st.audit.write(
        "approval_decision", tool=a.tool, risk=a.risk, decision=a.decision, run_id=a.run_id,
        request_id=a.request_id, via="rest",
    )
    return {"request_id": request_id, "decision": a.decision}


@router.get("/audit")
async def audit(request: Request, limit: int = Query(100, ge=1, le=1000)) -> dict:
    return {"items": get_state(request).audit.tail(limit)}
