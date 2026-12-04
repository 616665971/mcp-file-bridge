"""stdio proxy that rewrites file arguments on their way to an upstream MCP server.

Some clients (desktop apps, an agent platform you do not control) have nowhere to
install an interceptor. For those, run this process as the MCP server they talk to:
it speaks stdio to the client, forwards everything to the real server, and rewrites
any argument that looks like a session file before forwarding the call.

    "command": "python",
    "args": ["-m", "mcp_file_bridge.proxy",
             "--upstream-url", "http://127.0.0.1:19100/mcp",
             "--session-id", "3d49a74b",
             "--root-template", "/app/saves/threads/{session}/user-data",
             "--base-url", "http://127.0.0.1:15050",
             "--secret", "from-your-config"]

The proxy holds the signing secret, never the model, so the session scope cannot be
influenced by tool arguments. Point `--base-url` at the platform and the upstream
server gets a signed link; leave it out and the upstream gets the local path
(that only works when both processes share a filesystem).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

try:  # mcp 1.x: the helper returns a (read, write, get_session_id) triple
    from mcp.client.streamable_http import streamablehttp_client
except ImportError as exc:  # mcp 2.x renamed it and changed the yielded value
    raise RuntimeError(
        "mcp-file-bridge proxy needs the 1.x MCP SDK: "
        "pip install \"mcp-file-bridge[proxy]\" (pins mcp>=1.9,<2)"
    ) from exc

from .bridge import FileAccessError, FileBridge
from .signer import DEFAULT_TTL_SECONDS, HmacSigner

LinkFor = Callable[[str], str]
Rewriter = Callable[[dict], dict]


def make_rewriter(link_for: LinkFor, *, virtual_prefix: str) -> Rewriter:
    """Rewrite top-level string arguments that sit under ``virtual_prefix``."""
    prefix = virtual_prefix.rstrip("/") + "/"

    def rewrite(arguments: dict) -> dict:
        rewritten = dict(arguments)
        changed = False
        for key, value in arguments.items():
            if not isinstance(value, str) or not value.startswith(prefix):
                continue
            try:
                rewritten[key] = link_for(value[len(prefix) :])
            except FileAccessError:
                continue  # not a real file: let the upstream server complain
            changed = True
        return rewritten if changed else arguments

    return rewrite


@asynccontextmanager
async def _connect_upstream(args: argparse.Namespace) -> AsyncIterator[ClientSession]:
    if args.upstream_url:
        async with (
            streamablehttp_client(args.upstream_url, httpx_client_factory=_http_client_factory(args)) as (
                read,
                write,
                _,
            ),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield session
        return

    params = StdioServerParameters(
        command=args.upstream_command,
        args=args.upstream_arg,
        env={**os.environ, **dict(item.split("=", 1) for item in args.upstream_env)},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield session


def _http_client_factory(args: argparse.Namespace):
    """Upstream HTTP client; OS proxy settings are ignored unless asked for.

    Windows registry proxies apply to localhost too and some registry entries are
    malformed (``[::1]``), which makes httpx fail with a confusing 502. An MCP
    server is normally local or on the LAN, so the default is to bypass proxies.
    """

    def factory(headers=None, timeout=None, auth=None) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers=headers,
            timeout=timeout or httpx.Timeout(30.0),
            auth=auth,
            follow_redirects=True,
            trust_env=args.trust_env_proxy,
        )

    return factory


def session_id_for(args: argparse.Namespace) -> str:
    """Explicit ``--session-id``, or the working directory name.

    Hosts that mount one stdio server per conversation (DeepSeek Harness does this)
    spawn the process inside the session's workspace and pass no id anywhere. Then
    the directory name is the session, and the config needs no interpolation.
    """
    if args.session_id:
        return args.session_id
    return Path.cwd().name


def build_link_for(args: argparse.Namespace) -> LinkFor:
    """Either signed links (``--base-url``) or local paths (same filesystem)."""
    if not args.root_template:
        raise SystemExit("--root-template is required, e.g. /saves/threads/{session}/user-data")

    session_id = session_id_for(args)
    root = Path(args.root_template.format(session=session_id)).resolve()
    bridge = FileBridge(
        root_for=lambda _session_id: root,
        signer=HmacSigner(args.secret or ""),
        base_url=args.base_url,
        ttl=args.ttl,
        route_prefix=args.route_prefix,
    )
    if args.base_url:
        return lambda rel_path: bridge.link(session_id, rel_path)
    return lambda rel_path: str(bridge.resolve(session_id, rel_path))


async def serve(args: argparse.Namespace, rewrite: Rewriter) -> None:
    server = Server("mcp-file-bridge-proxy")

    async with _connect_upstream(args) as upstream, stdio_server() as (read, write):

        @server.list_tools()
        async def list_tools() -> list[types.Tool]:
            return (await upstream.list_tools()).tools

        @server.call_tool()
        async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
            return await upstream.call_tool(name, rewrite(dict(arguments or {})))

        await server.run(read, write, server.create_initialization_options())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mcp_file_bridge.proxy", description=__doc__)
    upstream = parser.add_mutually_exclusive_group(required=True)
    upstream.add_argument("--upstream-url", help="streamable HTTP endpoint of the real server")
    upstream.add_argument("--upstream-command", help="stdio command of the real server")
    parser.add_argument("--upstream-arg", action="append", default=[], help="argument for --upstream-command")
    parser.add_argument("--upstream-env", action="append", default=[], metavar="K=V")
    session = parser.add_mutually_exclusive_group(required=True)
    session.add_argument("--session-id", help="scope every link to this conversation")
    session.add_argument(
        "--session-id-from-cwd",
        action="store_true",
        help="use the working directory name as the session id (hosts that spawn one proxy per session)",
    )
    parser.add_argument("--virtual-prefix", default="/home/gem/user-data")
    parser.add_argument("--root-template", default="", help="e.g. /saves/threads/{session}/user-data")
    parser.add_argument("--base-url", default="", help="platform base URL; omit to hand out local paths")
    parser.add_argument("--route-prefix", default="/mcp-files")
    parser.add_argument("--secret", default=os.environ.get("MCP_FILE_SECRET", ""))
    parser.add_argument("--ttl", type=int, default=DEFAULT_TTL_SECONDS)
    parser.add_argument(
        "--trust-env-proxy",
        action="store_true",
        help="send upstream HTTP through HTTP(S)_PROXY / the system proxy",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    link_for = build_link_for(args)
    rewrite = make_rewriter(link_for, virtual_prefix=args.virtual_prefix)
    try:
        asyncio.run(serve(args, rewrite))
    except KeyboardInterrupt:
        sys.stderr.write("proxy stopped\n")


if __name__ == "__main__":
    main()


