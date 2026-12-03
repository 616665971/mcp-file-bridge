"""LangChain / langchain-mcp-adapters interceptor.

Nothing here imports LangChain: the adapter only relies on the shape every
tool interceptor already has — an object with ``name`` / ``args`` / ``override()``,
plus a handler coroutine. That keeps the dependency list empty and the adapter
usable across versions.

    from langchain_mcp_adapters.client import MultiServerMCPClient
    from mcp_file_bridge.adapters.langchain import langchain_bridge

    client = MultiServerMCPClient(
        servers,
        tool_interceptors=[langchain_bridge(bridge, session_id=runtime.thread_id)],
    )
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..bridge import FileBridge
from ..interceptors.rewrite import rewrite_local_paths

SessionId = str | Callable[[], str]


class LangChainBridgeInterceptor:
    """Rewrite session-file arguments before the MCP server sees them."""

    def __init__(
        self,
        bridge: FileBridge,
        *,
        session_id: SessionId,
        is_local_path: Callable[[str], bool],
        session_prefix: str = "/",
    ) -> None:
        self._bridge = bridge
        self._session_id = session_id
        self._is_local_path = is_local_path
        self._session_prefix = session_prefix

    def _resolve_session(self) -> str:
        return self._session_id() if callable(self._session_id) else self._session_id

    async def __call__(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        args, changed = rewrite_local_paths(
            dict(getattr(request, "args", None) or {}),
            session_id=self._resolve_session(),
            bridge=self._bridge,
            is_local_path=self._is_local_path,
            session_prefix=self._session_prefix,
        )
        if not changed:
            return await handler(request)
        return await handler(request.override(args=args))


def langchain_bridge(
    bridge: FileBridge,
    *,
    session_id: SessionId,
    is_local_path: Callable[[str], bool],
    session_prefix: str = "/",
) -> LangChainBridgeInterceptor:
    return LangChainBridgeInterceptor(
        bridge,
        session_id=session_id,
        is_local_path=is_local_path,
        session_prefix=session_prefix,
    )
