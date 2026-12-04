"""Serve session files straight from S3-compatible storage with a presigned URL.

The local :class:`~mcp_file_bridge.bridge.FileBridge` assumes the platform can
reach the files on its own disk and can open an endpoint. When the files already
live in S3 (or MinIO, R2, OSS, COS), there is no reason to copy the bytes through
the app: ask the store for a presigned GET URL and hand that to the MCP server.

Signing here is implemented with the standard library only 鈥?same SigV4 query
authentication every S3 client uses, so no ``boto3`` dependency is required.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote, urlencode, urlparse

from .bridge import FileAccessError
from .signer import DEFAULT_TTL_SECONDS

_ALGORITHM = "AWS4-HMAC-SHA256"
_UNRESERVED_SAFE = "-_.~"


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str) -> bytes:
    key = _hmac_sha256(f"AWS4{secret_key}".encode(), date_stamp)
    for part in (region, "s3", "aws4_request"):
        key = _hmac_sha256(key, part)
    return key


@dataclass(frozen=True)
class S3Settings:
    """Everything needed to presign a GET against an S3-compatible endpoint.

    ``endpoint_url`` is for stores that are not AWS (MinIO, R2, ...). With AWS
    itself leave it empty and use ``virtual`` addressing.
    """

    bucket: str
    access_key: str
    secret_key: str
    region: str = "us-east-1"
    endpoint_url: str = ""
    session_token: str | None = None
    addressing: str = "path"  # "path" (MinIO) or "virtual" (AWS)
    key_prefix: str = ""

    def __post_init__(self) -> None:
        if self.addressing not in {"path", "virtual"}:
            raise ValueError(f"addressing must be 'path' or 'virtual', got {self.addressing!r}")


class S3FileStore:
    """Presigns GET requests for object keys, with no SDK dependency."""

    def __init__(self, settings: S3Settings) -> None:
        self._settings = settings
        if settings.endpoint_url:
            parsed = urlparse(settings.endpoint_url)
            if not parsed.scheme or not parsed.netloc:
                raise ValueError(f"endpoint_url must include scheme and host: {settings.endpoint_url!r}")
            self._scheme = parsed.scheme
            self._host = parsed.netloc
            self._base_path = parsed.path.rstrip("/")
        else:
            self._scheme = "https"
            self._host = (
                f"{settings.bucket}.s3.{settings.region}.amazonaws.com"
                if settings.addressing == "virtual"
                else f"s3.{settings.region}.amazonaws.com"
            )
            self._base_path = ""

    @property
    def settings(self) -> S3Settings:
        return self._settings

    def object_key(self, session_id: str, rel_path: str) -> str:
        """Map a session + relative path onto an object key (session is a prefix)."""
        if not session_id or "/" in session_id or session_id in {".", ".."}:
            raise FileAccessError(f"invalid session id: {session_id!r}")
        cleaned = rel_path.strip("/")
        if not cleaned or any(part in {"", ".", ".."} for part in cleaned.split("/")):
            raise FileAccessError(f"path escapes session scope: {rel_path}")
        prefix = self._settings.key_prefix.strip("/")
        parts = [part for part in (prefix, session_id, cleaned) if part]
        return "/".join(parts)

    def presign(self, key: str, *, ttl: int = DEFAULT_TTL_SECONDS, now: datetime | None = None) -> str:
        """Return a query-signed GET URL for ``key``."""
        if ttl <= 0 or ttl > 604800:
            raise ValueError("ttl must be between 1 and 604800 seconds (S3 limit)")
        moment = now or datetime.now(timezone.utc)
        amz_date = moment.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = moment.strftime("%Y%m%d")
        scope = f"{date_stamp}/{self._settings.region}/s3/aws4_request"

        canonical_uri = self._canonical_uri(key)
        query: dict[str, str] = {
            "X-Amz-Algorithm": _ALGORITHM,
            "X-Amz-Credential": f"{self._settings.access_key}/{scope}",
            "X-Amz-Date": amz_date,
            "X-Amz-Expires": str(ttl),
            "X-Amz-SignedHeaders": "host",
        }
        if self._settings.session_token:
            query["X-Amz-Security-Token"] = self._settings.session_token

        canonical_query = urlencode(sorted(query.items()), quote_via=quote, safe=_UNRESERVED_SAFE)
        canonical_request = "\n".join(
            [
                "GET",
                canonical_uri,
                canonical_query,
                f"host:{self._host}\n",
                "host",
                "UNSIGNED-PAYLOAD",
            ]
        )
        string_to_sign = "\n".join(
            [
                _ALGORITHM,
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )

        signing_key = _signing_key(self._settings.secret_key, date_stamp, self._settings.region)
        signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{self._scheme}://{self._host}{canonical_uri}?{canonical_query}&X-Amz-Signature={signature}"

    def _canonical_uri(self, key: str) -> str:
        encoded = quote(key, safe="/" + _UNRESERVED_SAFE)
        if self._settings.addressing == "virtual":
            return f"{self._base_path}/{encoded}"
        return f"{self._base_path}/{self._settings.bucket}/{encoded}"


class S3Bridge:
    """Drop-in replacement for :class:`FileBridge` backed by object storage.

    The method an adapter needs is the same (``link(session_id, rel_path)``), so
    swapping local files for S3 does not change the MCP side or the wiring code.
    """

    def __init__(
        self,
        *,
        store: S3FileStore,
        ttl: int = DEFAULT_TTL_SECONDS,
        exists: Callable[[str, str], bool] | None = None,
    ) -> None:
        self._store = store
        self._ttl = ttl
        self._exists = exists

    def link(self, session_id: str, rel_path: str, *, ttl: int | None = None) -> str:
        """Return a presigned URL for ``rel_path`` inside ``session_id``.

        Pass ``exists`` to fail loudly on typos; without it the caller is
        responsible for having put the object there.
        """
        key = self._store.object_key(session_id, rel_path)
        if self._exists is not None and not self._exists(session_id, rel_path):
            raise FileAccessError(f"not an object: {rel_path}")
        return self._store.presign(key, ttl=self._ttl if ttl is None else ttl)
