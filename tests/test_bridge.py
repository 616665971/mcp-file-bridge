"""Core invariants: signature binds session + path + expiry, and paths cannot escape."""

from __future__ import annotations

import time

import pytest

from mcp_file_bridge import FileAccessError, FileBridge, HmacSigner, default_expiry


@pytest.fixture()
def bridge(tmp_path):
    (tmp_path / "session-a").mkdir()
    (tmp_path / "session-a" / "data.npz").write_bytes(b"payload")
    return FileBridge(
        root_for=lambda session_id: tmp_path / session_id,
        signer=HmacSigner("test-secret"),
        base_url="http://127.0.0.1:8000",
        ttl=60,
    )


def test_link_contains_scope_and_signature(bridge):
    url = bridge.link("session-a", "data.npz")
    assert url.startswith("http://127.0.0.1:8000/mcp-files/data.npz?session=session-a")
    assert "expires=" in url and "sig=" in url


def test_signature_is_bound_to_session_and_path():
    signer = HmacSigner("secret")
    expires = default_expiry(60)
    signature = signer.sign("session-a", "data.npz", expires)

    assert signer.verify("session-a", "data.npz", expires, signature, now=int(time.time()))
    assert not signer.verify("session-b", "data.npz", expires, signature, now=int(time.time()))
    assert not signer.verify("session-a", "other.npz", expires, signature, now=int(time.time()))


def test_expired_link_is_rejected():
    signer = HmacSigner("secret")
    expires = int(time.time()) - 1
    signature = signer.sign("s", "f", expires)
    assert not signer.verify("s", "f", expires, signature)


def test_bridge_refuses_to_escape_session_root(bridge, tmp_path):
    (tmp_path / "secret.txt").write_text("nope")
    with pytest.raises(FileAccessError):
        bridge.link("session-a", "../secret.txt")


def test_bridge_refuses_missing_file(bridge):
    with pytest.raises(FileAccessError):
        bridge.link("session-a", "missing.npz")


def test_rewrite_only_touches_session_files(bridge):
    from mcp_file_bridge.interceptors.rewrite import rewrite_local_paths

    args = {"input_path": "/files/data.npz", "city": "Xi'an", "note": "/files/missing.npz"}
    rewritten, changed = rewrite_local_paths(
        args,
        session_id="session-a",
        bridge=bridge,
        is_local_path=lambda value: value.startswith("/files/"),
        session_prefix="/files/",
    )

    assert changed == ["input_path"]
    assert rewritten["city"] == "Xi'an"
    assert rewritten["note"] == "/files/missing.npz"  # untouched: not a real file
    assert rewritten["input_path"].startswith("http://127.0.0.1:8000/mcp-files/data.npz?")
