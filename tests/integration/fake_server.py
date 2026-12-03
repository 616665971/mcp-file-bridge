"""A minimal stdio MCP server used to prove the adapter against the real SDK.

It exposes one tool and echoes back exactly what arrived at the server, which is
what the integration test asserts on.
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

server = FastMCP("fake-training")


@server.tool()
def start_run(input_path: str, mode: str = "pick", city: str = "") -> str:
    """Pretend to start a training job and report the arguments received."""
    return json.dumps({"input_path": input_path, "mode": mode, "city": city})


if __name__ == "__main__":
    server.run(transport="stdio")
