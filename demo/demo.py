"""End-to-end demo: mint a link, then fetch it the way an MCP server would.

    pip install -e ".[fastapi]"
    python demo/demo.py
"""

from __future__ import annotations

import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from mcp_file_bridge import FileBridge, HmacSigner
from mcp_file_bridge.endpoints.fastapi import mount_bridge

PORT = 8765
BASE_URL = f"http://127.0.0.1:{PORT}"


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        session_id = "demo-session"
        session_dir = Path(tmp) / session_id / "uploads"
        session_dir.mkdir(parents=True)
        (session_dir / "report.pdf").write_bytes(b"%PDF-1.4 demo payload" * 100)

        bridge = FileBridge(
            root_for=lambda sid: Path(tmp) / sid,
            signer=HmacSigner("demo-secret"),
            base_url=BASE_URL,
            ttl=60,
        )
        app = FastAPI()
        mount_bridge(app, bridge)

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
        threading.Thread(target=server.run, daemon=True).start()
        time.sleep(1.5)

        url = bridge.link(session_id, "uploads/report.pdf")
        print(f"link: {url[:96]}…")

        with urllib.request.urlopen(url) as response:
            body = response.read()
            print(f"fetch: {response.status} {len(body)} bytes {response.headers.get('content-type')}")

        tampered = url[:-1] + ("0" if url[-1] != "0" else "1")
        try:
            urllib.request.urlopen(tampered)
        except urllib.error.HTTPError as exc:
            print(f"tampered link: {exc.code} (expected 403)")

        server.should_exit = True


if __name__ == "__main__":
    main()
