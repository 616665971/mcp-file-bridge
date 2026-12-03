"""End-to-end proof against the real LangChain client and a real MCP server.

The unit tests use a fake request object. This one spawns an actual stdio MCP
server through ``langchain-mcp-adapters`` and checks what arrives on the wire:
the server must receive a URL, not the local path.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("langchain_mcp_adapters")
pytest.importorskip("mcp")

from langchain_mcp_adapters.client import MultiServerMCPClient

from mcp_file_bridge import FileBridge, HmacSigner
from mcp_file_bridge.adapters.langchain import langchain_bridge

SERVER = Path(__file__).with_name("fake_server.py")


@pytest.fixture()
def bridge(tmp_path):
    uploads = tmp_path / "s1" / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "data.npz").write_bytes(b"payload")
    return FileBridge(
        root_for=lambda sid: tmp_path / sid,
        signer=HmacSigner("secret"),
        base_url="http://platform:8000",
        ttl=60,
    ), tmp_path


def _payload(result) -> dict:
    text = result if isinstance(result, str) else result[0]["text"]
    return json.loads(text)


@pytest.mark.integration
def test_server_receives_a_link_not_a_path(bridge):
    file_bridge, _ = bridge
    client = MultiServerMCPClient(
        {
            "fake": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(SERVER)],
            }
        },
        tool_interceptors=[
            langchain_bridge(
                file_bridge,
                session_id="s1",
                is_local_path=lambda v: v.startswith("/files/"),
                session_prefix="/files/",
            )
        ],
    )

    tools = asyncio.run(client.get_tools())
    tool = next(t for t in tools if t.name == "start_run")
    received = _payload(asyncio.run(tool.ainvoke({"input_path": "/files/uploads/data.npz", "city": "Xi'an"})))

    assert received["input_path"].startswith("http://platform:8000/mcp-files/uploads/data.npz?session=s1")
    assert "/files/uploads/data.npz" not in received["input_path"]
    # Non-file arguments survive untouched.
    assert received["city"] == "Xi'an"
