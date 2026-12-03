"""The adapter is duck-typed: a fake request is enough to pin its contract."""

from __future__ import annotations

import asyncio

import pytest

from mcp_file_bridge import FileBridge, HmacSigner
from mcp_file_bridge.adapters.langchain import langchain_bridge


class FakeRequest:
    def __init__(self, name, args):
        self.name = name
        self.args = args

    def override(self, **kwargs):
        return FakeRequest(self.name, kwargs.get("args", self.args))


@pytest.fixture()
def bridge(tmp_path):
    (tmp_path / "s1" / "uploads").mkdir(parents=True)
    (tmp_path / "s1" / "uploads" / "data.npz").write_bytes(b"payload")
    return FileBridge(
        root_for=lambda sid: tmp_path / sid,
        signer=HmacSigner("secret"),
        base_url="http://platform:8000",
        ttl=60,
    )


def _seen(interceptor, request):
    """Run the interceptor and capture what the handler actually received."""
    captured = {}

    async def handler(req):
        captured["args"] = req.args
        return "ok"

    result = asyncio.run(interceptor(request, handler))
    return result, captured["args"]


def test_file_argument_becomes_a_link(bridge):
    interceptor = langchain_bridge(
        bridge,
        session_id="s1",
        is_local_path=lambda v: v.startswith("/files/"),
        session_prefix="/files/",
    )
    result, args = _seen(interceptor, FakeRequest("start_run", {"input_path": "/files/uploads/data.npz"}))

    assert result == "ok"
    assert args["input_path"].startswith("http://platform:8000/mcp-files/uploads/data.npz?session=s1")


def test_other_arguments_and_missing_files_are_left_alone(bridge):
    interceptor = langchain_bridge(
        bridge,
        session_id="s1",
        is_local_path=lambda v: v.startswith("/files/"),
        session_prefix="/files/",
    )
    _, args = _seen(
        interceptor,
        FakeRequest("start_run", {"input_path": "/files/uploads/nope.npz", "city": "Xi'an"}),
    )
    assert args == {"input_path": "/files/uploads/nope.npz", "city": "Xi'an"}


def test_session_id_can_be_resolved_per_call(bridge, tmp_path):
    # Same relative path, a different session: both sessions own a file with
    # that name, so the only thing that changes is the scope in the link.
    (tmp_path / "s2" / "uploads").mkdir(parents=True)
    (tmp_path / "s2" / "uploads" / "data.npz").write_bytes(b"payload")

    current = {"id": "s1"}
    interceptor = langchain_bridge(
        bridge,
        session_id=lambda: current["id"],
        is_local_path=lambda v: v.startswith("/files/"),
        session_prefix="/files/",
    )
    _, first = _seen(interceptor, FakeRequest("start_run", {"input_path": "/files/uploads/data.npz"}))
    assert "session=s1" in first["input_path"]

    current["id"] = "s2"
    _, second = _seen(interceptor, FakeRequest("start_run", {"input_path": "/files/uploads/data.npz"}))
    assert "session=s2" in second["input_path"]
    # The two links are not interchangeable: the signature is scoped.
    assert first["input_path"].split("sig=")[1] != second["input_path"].split("sig=")[1]
