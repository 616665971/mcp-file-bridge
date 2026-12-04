"""File transfer for MCP servers that cannot see your filesystem."""

from .bridge import FileAccessError, FileBridge
from .s3 import S3Bridge, S3FileStore, S3Settings
from .signer import DEFAULT_TTL_SECONDS, HmacSigner, default_expiry

__all__ = [
    "DEFAULT_TTL_SECONDS",
    "FileAccessError",
    "FileBridge",
    "HmacSigner",
    "S3Bridge",
    "S3FileStore",
    "S3Settings",
    "default_expiry",
]
__version__ = "0.3.0"

