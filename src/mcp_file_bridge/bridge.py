"""Turn a session-relative path into a link an external tool can fetch."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from .signer import DEFAULT_TTL_SECONDS, HmacSigner, default_expiry


class FileAccessError(Exception):
    """Raised when a path is outside the session scope, or is not a file."""


class FileBridge:
    """Links files inside ``root_for(session_id)`` behind an HMAC signature.

    ``root_for`` is the only thing the library assumes about your storage: give
    it a session id, get back the directory that session is allowed to expose.
    Everything else (where files really live, how they got there) stays yours.
    """

    def __init__(
        self,
        *,
        root_for: Callable[[str], Path],
        signer: HmacSigner,
        base_url: str,
        ttl: int = DEFAULT_TTL_SECONDS,
        route_prefix: str = "/mcp-files",
    ) -> None:
        self._root_for = root_for
        self._signer = signer
        self._base_url = base_url.rstrip("/")
        self._ttl = ttl
        self._route_prefix = "/" + route_prefix.strip("/")
        self._history: list[tuple[str, str, int]] = []

    @property
    def route_prefix(self) -> str:
        return self._route_prefix

    @property
    def signer(self) -> HmacSigner:
        return self._signer

    def resolve(self, session_id: str, rel_path: str) -> Path:
        """Resolve ``rel_path`` inside the session root, refusing to escape it."""
        root = self._root_for(session_id).resolve()
        candidate = (root / rel_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise FileAccessError(f"path escapes session scope: {rel_path}") from exc
        if not candidate.is_file():
            raise FileAccessError(f"not a file: {rel_path}")
        return candidate

    def link(self, session_id: str, rel_path: str, *, ttl: int | None = None) -> str:
        """Return an expiring URL for ``rel_path`` (validated before signing)."""
        self.resolve(session_id, rel_path)
        expires = default_expiry(self._ttl if ttl is None else ttl)
        signature = self._signer.sign(session_id, rel_path, expires)
        return (
            f"{self._base_url}{self._route_prefix}/{quote(rel_path, safe='/')}"
            f"?session={quote(session_id, safe='')}&expires={expires}&sig={signature}"
        )
