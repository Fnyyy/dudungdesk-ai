"""Human-in-the-loop approval broker (contract section 6.2)."""
from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

Decision = str  # approved | denied | timeout | killed


class ApprovalError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class Approval:
    request_id: str
    run_id: str
    jti: str
    call_id: str
    tool: str  # server__tool
    server: str
    arguments: dict[str, Any]
    risk: str
    reason: str
    timeout_s: float
    expires_at_epoch: float
    future: asyncio.Future = field(repr=False, default=None)  # type: ignore[assignment]
    decision: Decision | None = None

    @property
    def expires_at(self) -> str:
        return datetime.fromtimestamp(self.expires_at_epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def public(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id, "run_id": self.run_id, "tool": self.tool,
            "arguments": self.arguments, "risk": self.risk, "expires_at": self.expires_at,
        }


class ApprovalBroker:
    """Holds high-risk tool calls until approve/deny arrives. Anything but an explicit,
    matching `approve` from the owning session results in no execution."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._pending: dict[str, Approval] = {}
        self._resolved: dict[str, Decision] = {}  # kept so a 2nd answer is 409, not 404
        self._clock = clock

    def create(
        self, *, run_id: str, jti: str, call_id: str, tool: str, server: str,
        arguments: dict[str, Any], risk: str, reason: str, timeout_s: float,
    ) -> Approval:
        a = Approval(
            request_id=str(uuid.uuid4()), run_id=run_id, jti=jti, call_id=call_id, tool=tool,
            server=server, arguments=arguments, risk=risk, reason=reason, timeout_s=timeout_s,
            expires_at_epoch=self._clock() + timeout_s,
            future=asyncio.get_running_loop().create_future(),
        )
        self._pending[a.request_id] = a
        return a

    async def wait(self, a: Approval) -> Decision:
        """Block until resolved. Timeout auto-denies."""
        try:
            return await asyncio.wait_for(asyncio.shield(a.future), a.timeout_s)
        except asyncio.TimeoutError:
            self._finish(a, "timeout")
            return a.decision or "timeout"  # decision may have landed in the same tick
        except asyncio.CancelledError:
            self._finish(a, "denied")  # run cancelled / socket gone: never leave it approvable
            raise

    def _finish(self, a: Approval, decision: Decision) -> bool:
        if a.request_id not in self._pending:
            return False
        del self._pending[a.request_id]
        a.decision = decision
        self._resolved[a.request_id] = decision
        if len(self._resolved) > 1000:
            self._resolved.pop(next(iter(self._resolved)))
        if not a.future.done():
            a.future.set_result(decision)
        return True

    def resolve(self, request_id: str, decision: str, jti: str) -> Approval:
        """Apply the user's answer. Raises ApprovalError for bad id, wrong session, repeat answer."""
        if decision not in ("approve", "deny"):
            raise ApprovalError(400, "bad_request", "decision harus 'approve' atau 'deny'.")
        a = self._pending.get(request_id)
        if a is None:
            if request_id in self._resolved:
                raise ApprovalError(409, "approval_already_resolved", "Approval sudah diputuskan.")
            raise ApprovalError(404, "not_found", "request_id tidak dikenal.")
        if a.jti != jti:
            raise ApprovalError(403, "forbidden", "Approval milik sesi lain.")
        if self._clock() >= a.expires_at_epoch:
            self._finish(a, "timeout")
            raise ApprovalError(409, "approval_already_resolved", "Approval sudah kedaluwarsa.")
        self._finish(a, "approved" if decision == "approve" else "denied")
        return a

    def pending(self, jti: str | None = None) -> list[Approval]:
        return [a for a in self._pending.values() if jti is None or a.jti == jti]

    def deny_run(self, run_id: str) -> int:
        items = [a for a in self._pending.values() if a.run_id == run_id]
        return sum(self._finish(a, "denied") for a in items)

    def deny_all(self, decision: Decision = "killed") -> int:
        return sum(self._finish(a, decision) for a in list(self._pending.values()))
