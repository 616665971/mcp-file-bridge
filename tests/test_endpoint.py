"""The download endpoint: the one piece a real MCP server actually talks to."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mcp_file_bridge import FileBridge, HmacSigner, default_expiry
from mcp_file_bridge.endpoints.fastapi import mount_bridge


@pytest.fixture()
def client(tmp_path):
    uploads = tmp_path / "s1" / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "a.pdf").write_bytes(b"%PDF" + b"x" * 100)
    bridge = FileBridge(
        root_for=lambda sid: tmp_path / sid,
        signer=HmacSigner("secret"),
        base_url="http://testserver",
        ttl=60,
    )
    app = FastAPI()
    mount_bridge(app, bridge)
    return TestClient(app), bridge


def _path(url: str) -> str:
    return url.replace("http://testserver", "")


def test_download_serves_the_bytes(client):
    http, bridge = client
    response = http.get(_path(bridge.link("s1", "uploads/a.pdf")))

    assert response.status_code == 200
    assert response.content == b"%PDF" + b"x" * 100
    assert response.headers["content-type"] == "application/pdf"


def test_tampered_signature_is_rejected(client):
    http, bridge = client
    url = bridge.link("s1", "uploads/a.pdf")
    tampered = url[:-1] + ("0" if url[-1] != "0" else "1")

    assert http.get(_path(tampered)).status_code == 403


def test_expired_link_is_rejected(client):
    http, bridge = client
    expires = default_expiry(-1)
    sig = bridge.signer.sign("s1", "uploads/a.pdf", expires)

    response = http.get(f"/mcp-files/uploads/a.pdf?session=s1&expires={expires}&sig={sig}")
    assert response.status_code == 403


def test_unknown_file_is_404_even_with_a_valid_signature(client):
    http, bridge = client
    expires = default_expiry(60)
    sig = bridge.signer.sign("s1", "uploads/gone.pdf", expires)

    response = http.get(f"/mcp-files/uploads/gone.pdf?session=s1&expires={expires}&sig={sig}")
    assert response.status_code == 404
