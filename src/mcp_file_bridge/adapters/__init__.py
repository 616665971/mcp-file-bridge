"""Adapters are the only framework-aware code in this package.

Each adapter is a thin shell: it knows how one framework hands you a tool call,
and forwards the arguments to :func:`mcp_file_bridge.interceptors.rewrite.rewrite_local_paths`.
"""
