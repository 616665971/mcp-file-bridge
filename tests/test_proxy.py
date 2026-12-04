"""Tests for the stdio proxy: argument rewriting plus one real end-to-end hop.

The integration case starts ``python -m mcp_file_bridge.proxy`` as a child process
and talks MCP to it, with ``tests/integration/fake_server.py`` as the upstream. That
is the same shape a desktop client sees, so a green run means the proxy really
forwards, really rewrites, and really shuts down.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_file_bridge.bridge import FileAccessError
from mcp_file_bridge.proxy import make_rewriter

ROOT = Path(__file__).resolve().parents[1]
FAKE_SERVER = Path(__file__).parent / "integration" / "fake_server.py"


def test_rewrite_only_touches_virtual_paths() -> None:
    def link_for(rel_path: str) -> str:
        if rel_path == "uploads/missing.npz":
            raise FileAccessError("not a file")
        return f"https://platform/mcp-files/{rel_path}?sig=x"

    rewrite = make_rewriter(link_for, virtual_prefix="/home/gem/user-data")

    changed = rewrite(
        {
            "input_path": "/home/gem/user-data/uploads/a.npz",
            "mode": "pick",
            "nested": {"path": "/home/gem/user-data/uploads/b.npz"},
        }
    )
    assert changed["input_path"] == "https://platform/mcp-files/uploads/a.npz?sig=x"
    assert changed["mode"] == "pick"
    assert changed["nested"] == {"path": "/home/gem/user-data/uploads/b.npz"}

    untouched = {"input_path": "/tmp/other.npz", "mode": "pick"}
    assert rewrite(untouched) is untouched

    missing = {"input_path": "/home/gem/user-data/uploads/missing.npz"}
    assert rewrite(missing) is missing


def test_virtual_prefix_matches_whole_segment() -> None:
    rewrite = make_rewriter(lambda rel: f"link:{rel}", virtual_prefix="/data")

    args = {"a": "/database/x.npz", "b": "/data/y.npz"}
    rewritten = rewrite(args)
    assert rewritten["a"] == "/database/x.npz"
    assert rewritten["b"] == "link:y.npz"


def test_proxy_hands_the_upstream_a_signed_link(tmp_path: Path) -> None:
    session_root = tmp_path / "s1"
    session_root.mkdir()
    (session_root / "data.npz").write_bytes(b"payload")

    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "mcp_file_bridge.proxy",
            "--upstream-command",
            sys.executable,
            "--upstream-arg",
            str(FAKE_SERVER),
            "--session-id",
            "s1",
            "--root-template",
            str(tmp_path / "{session}"),
            "--base-url",
            "http://platform:8000",
            "--secret",
            "secret",
            "--virtual-prefix",
            "/virt",
        ],
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )

    async def scenario() -> str:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert [tool.name for tool in tools.tools] == ["start_run"]
            result = await session.call_tool(
                "start_run",
                {"input_path": "/virt/data.npz", "mode": "pick", "city": "Xi'an"},
            )
            assert result.content
            return result.content[0].text

    payload = json.loads(asyncio.run(scenario()))
    assert payload["input_path"].startswith("http://platform:8000/mcp-files/data.npz?session=s1")
    assert "sig=" in payload["input_path"]
    assert payload["mode"] == "pick"
    assert payload["city"] == "Xi'an"
