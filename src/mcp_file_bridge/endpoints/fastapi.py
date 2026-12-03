"""Drop-in download endpoint for FastAPI / Starlette.

    from fastapi import FastAPI
    from mcp_file_bridge.endpoints.fastapi import mount_bridge

    app = FastAPI()
    mount_bridge(app, bridge)

FastAPI is an optional dependency: the core package has none.
"""

from __future__ import annotations

import time
from typing import Any

from ..bridge import FileAccessError, FileBridge


def mount_bridge(app: Any, bridge: FileBridge) -> None:
    from fastapi.responses import FileResponse, PlainTextResponse

    pattern = bridge.route_prefix + "/{rel_path:path}"

    @app.get(pattern)
    async def _download(rel_path: str, session: str, expires: int, sig: str) -> Any:
        if not bridge.signer.verify(session, rel_path, expires, sig, now=int(time.time())):
            return PlainTextResponse("link is invalid or expired", status_code=403)
        try:
            path = bridge.resolve(session, rel_path)
        except FileAccessError:
            return PlainTextResponse("file not found", status_code=404)
        return FileResponse(path, filename=path.name)
