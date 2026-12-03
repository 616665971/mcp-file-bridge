"""Signed, expiring links to files that live behind a session scope.

The pattern is the same one object storage uses for presigned URLs: the holder
of the link can fetch the bytes until it expires, and nobody else can mint one
without the secret.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass

DEFAULT_TTL_SECONDS = 1800


@dataclass(frozen=True)
class HmacSigner:
    """HMAC-SHA256 signer. ``secret`` never leaves the server."""

    secret: str

    def sign(self, session_id: str, rel_path: str, expires: int) -> str:
        payload = f"{session_id}:{rel_path}:{expires}".encode()
        return hmac.new(self.secret.encode(), payload, hashlib.sha256).hexdigest()

    def verify(
        self,
        session_id: str,
        rel_path: str,
        expires: int,
        signature: str,
        *,
        now: int | None = None,
    ) -> bool:
        if expires < (now if now is not None else int(time.time())):
            return False
        return hmac.compare_digest(self.sign(session_id, rel_path, expires), signature)


def default_expiry(ttl: int = DEFAULT_TTL_SECONDS, *, now: int | None = None) -> int:
    return (now if now is not None else int(time.time())) + ttl
