from __future__ import annotations

import hashlib
import os
import secrets
import threading
import time
from base64 import b64decode, b64encode
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL

_TTL = 86400          # 24 hours
_MAX_FAILURES = 5
_LOCKOUT_SECS = 300   # 5 minutes
_TOOL_ID = "web_server"


class RateLimitError(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(f"rate limited for {retry_after}s")
        self.retry_after = retry_after


class AuthManager:
    def __init__(self, hal: "FlintHAL") -> None:
        self._hal = hal
        self._lock = threading.Lock()
        self._sessions: dict[str, float] = {}
        self._rate: dict[str, tuple[int, float]] = {}
        self._username: str | None = None
        self._credential: str | None = None
        self.reload()

    # ── Credential persistence ──────────────────────────────────────────────

    def reload(self) -> None:
        """Re-read username + credential hash from HAL storage."""
        with self._lock:
            self._username = self._hal.storage_get(None, _TOOL_ID, "username")
            self._credential = self._hal.storage_get(None, _TOOL_ID, "credential")

    def is_configured(self) -> bool:
        with self._lock:
            return self._credential is not None

    @property
    def username(self) -> str | None:
        with self._lock:
            return self._username

    def set_credential(self, username: str, password: str) -> None:
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
        stored = f"pbkdf2${b64encode(salt).decode()}${b64encode(dk).decode()}"
        self._hal.storage_set(None, _TOOL_ID, "username", username)
        self._hal.storage_set(None, _TOOL_ID, "credential", stored)
        with self._lock:
            self._username = username
            self._credential = stored

    # ── Authentication ───────────────────────────────────────────────────────

    def verify_credential(self, ip: str, username: str, password: str) -> str | None:
        """Return session token on success, None on failure. Raise RateLimitError when locked."""
        with self._lock:
            self._check_rate(ip)
            if self._username is None or self._credential is None:
                return None
            if username != self._username:
                self._record_failure(ip)
                return None
            try:
                _, salt_b64, hash_b64 = self._credential.split("$")
                salt = b64decode(salt_b64)
                expected = b64decode(hash_b64)
            except Exception:
                return None
            actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
            if not secrets.compare_digest(actual, expected):
                self._record_failure(ip)
                return None
            self._rate.pop(ip, None)
            token = secrets.token_hex(32)
            self._sessions[token] = time.time() + _TTL
            return token

    def verify_token(self, token: str) -> bool:
        now = time.time()
        with self._lock:
            self._sweep_expired_sessions(now)
            expires = self._sessions.get(token)
            if expires is None:
                return False
            if now > expires:
                del self._sessions[token]
                return False
            return True

    def _sweep_expired_sessions(self, now: float) -> None:
        """Must be called with self._lock held.

        #152 (secondary): a client that authenticates once and never
        reconnects left its token in `_sessions` forever -- the old code
        only pruned a token when that exact token was re-verified. Sweep
        every expired entry on each `verify_token` call instead, so a
        24h-old session can't outlive its TTL indefinitely.
        """
        expired = [tok for tok, expires in self._sessions.items() if now > expires]
        for tok in expired:
            del self._sessions[tok]

    def revoke_token(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)

    # ── Internal rate limiting ───────────────────────────────────────────────

    def _check_rate(self, ip: str) -> None:
        """Must be called with self._lock held."""
        entry = self._rate.get(ip)
        if entry is None:
            return
        count, lockout_until = entry
        if count >= _MAX_FAILURES:
            remaining = int(lockout_until - time.time())
            if remaining > 0:
                raise RateLimitError(remaining)
            else:
                del self._rate[ip]

    def _record_failure(self, ip: str) -> None:
        """Must be called with self._lock held. Raises RateLimitError when threshold is hit."""
        entry = self._rate.get(ip)
        count = 1 if entry is None else entry[0] + 1
        lockout_until = time.time() + _LOCKOUT_SECS
        self._rate[ip] = (count, lockout_until)
        if count >= _MAX_FAILURES:
            raise RateLimitError(int(lockout_until - time.time()))
