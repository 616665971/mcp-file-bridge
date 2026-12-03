"""Rewrite tool arguments before they reach an external MCP server.

Design notes:
- only values that look like session files are touched; plain strings (a city
  name, an id) are passed through untouched
- ``thread_id`` / ``session_id`` is taken from the agent runtime, never from the
  model, so a model cannot widen its own scope
- on stdio servers the file is already on the same filesystem: hand over the
  real path instead of a URL
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from ..bridge import FileBridge

logger = logging.getLogger(__name__)


def rewrite_local_paths(
    args: dict[str, Any],
    *,
    session_id: str,
    bridge: FileBridge,
    is_local_path: Callable[[str], bool],
    session_prefix: str = "/",
) -> tuple[dict[str, Any], list[str]]:
    """Return ``(new_args, changed_keys)``; unknown/invalid paths stay as they are."""
    changed: list[str] = []
    result = dict(args)
    for key, value in args.items():
        if not isinstance(value, str) or not is_local_path(value):
            continue
        rel_path = value.removeprefix(session_prefix).lstrip("/")
        try:
            result[key] = bridge.link(session_id, rel_path)
        except Exception as exc:  # noqa: BLE001 - a bad path must not break the tool call
            logger.debug("left %r untouched: %s", rel_path, exc)
            continue
        changed.append(key)
    return result, changed
