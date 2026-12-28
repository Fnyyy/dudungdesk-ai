from __future__ import annotations

import hmac
import logging
import secrets
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import bcrypt
import jwt

from app.config import Settings
from app.errors import ApiError

log = logging.getLogger("dudung.auth")

TICKET_TTL_S = 30


def iso_utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Claims:
    sub: str
    jti: str
    exp: int
    epoch: int
    device_name: str | None = None


class AuthService:
    def __init__(self, settings: Settings, get_epoch, is_revoked) -> None:
        self.s = settings
        self._get_epoch = get_epoch
        self._is_revoked = is_revoked
        self._secret = settings.jwt_secret
        if len(self._secret) < 16:
            self._secret = secrets.token_hex(32)
            log.warning("JWT_SECRET kosong/pendek: memakai secret acak (token hangus saat restart).")
        if not (settings.dudung_pin_hash or settings.dudung_pin):
            log.warning("DUDUNG_PIN_HASH/DUDUNG_PIN belum diset: login dinonaktifkan.")
        # ip -> [failures, locked_until, level]
        self._fail: dict[str, list[float]] = {}
        self._tickets: dict[str, tuple[Claims, float]] = {}  # ticket -> (claims, expires)

    # ---- PIN & rate limit -------------------------------------------------
    @property
    def configured(self) -> bool:
        return bool(self.s.dudung_pin_hash or self.s.dudung_pin)

    def _check_pin(self, pin: str) -> bool:
        if self.s.dudung_pin_hash:
            try:
                return bcrypt.checkpw(pin.encode(), self.s.dudung_pin_hash.encode())
            except ValueError:
                log.error("DUDUNG_PIN_HASH bukan hash bcrypt valid.")
                return False
        return hmac.compare_digest(pin.encode(), self.s.dudung_pin.encode())

    def verify_pin(self, pin: str, client: str) -> None:
        """Raise ApiError unless the PIN is right; applies exponential lockout per client."""
        if not self.configured:
            raise ApiError(503, "auth_not_configured", "PIN belum dikonfigurasi di .env.")
        now = time.time()
        rec = self._fail.setdefault(client, [0, 0.0, 0])
        if rec[1] > now:
            wait = int(rec[1] - now) + 1
            raise ApiError(
                429, "rate_limited", "Terlalu banyak percobaan.", {"retry_after": wait},
                {"Retry-After": str(wait)},
            )
        if self._check_pin(pin):
            self._fail.pop(client, None)
            return
        rec[0] += 1
        if rec[0] >= self.s.login_max_failures:
            rec[1] = now + self.s.login_lockout_seconds * (2 ** rec[2])
            rec[2] += 1
            rec[0] = 0
        raise ApiError(401, "invalid_pin", "PIN salah.")

    # ---- JWT --------------------------------------------------------------
    def issue_token(self, device_name: str | None = None) -> tuple[str, int, int]:
        now = int(time.time())
        exp = now + self.s.session_ttl_minutes * 60
        payload = {
            "sub": "owner", "jti": uuid.uuid4().hex, "iat": now, "exp": exp,
            "epoch": self._get_epoch(), "dev": (device_name or "")[:80],
        }
        return jwt.encode(payload, self._secret, algorithm="HS256"), exp, self.s.session_ttl_minutes * 60

    def decode(self, token: str) -> Claims:
        try:
            data = jwt.decode(token, self._secret, algorithms=["HS256"], options={"require": ["exp", "jti"]})
        except jwt.ExpiredSignatureError:
            raise ApiError(401, "token_expired", "Sesi kedaluwarsa.")
        except jwt.PyJWTError:
            raise ApiError(401, "unauthorized", "Token tidak valid.")
        if data.get("epoch") != self._get_epoch() or self._is_revoked(data["jti"]):
            raise ApiError(401, "unauthorized", "Token dicabut.")
        return Claims(data["sub"], data["jti"], int(data["exp"]), int(data["epoch"]), data.get("dev") or None)

    # ---- one-time WS tickets ---------------------------------------------
    def issue_ticket(self, claims: Claims) -> str:
        now = time.time()
        self._tickets = {t: v for t, v in self._tickets.items() if v[1] > now}
        ticket = secrets.token_urlsafe(24)
        self._tickets[ticket] = (claims, now + TICKET_TTL_S)
        return ticket

    def consume_ticket(self, ticket: str) -> Claims | None:
        """Burn the ticket; return the claims it was issued for if still valid."""
        rec = self._tickets.pop(ticket, None)
        if rec is None or rec[1] < time.time():
            return None
        c = rec[0]
        if c.epoch != self._get_epoch() or self._is_revoked(c.jti) or c.exp <= time.time():
            return None
        return c


def hash_pin(pin: str) -> str:
    return bcrypt.hashpw(pin.encode(), bcrypt.gensalt()).decode()


if __name__ == "__main__":  # python -m app.auth.service 123456
    if len(sys.argv) != 2:
        sys.exit("Pemakaian: python -m app.auth.service <PIN>")
    print(hash_pin(sys.argv[1]))

