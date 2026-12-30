"""Reusable live local HTTP harness for testing `dokkan_scouter.ui.web_server`."""

from __future__ import annotations

import http.client
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from tests.harness.fake_desktop_engine import FakeDesktopEngine

from dokkan_scouter.ui.web_server import create_web_server

if TYPE_CHECKING:
    from collections.abc import Generator

    from dokkan_scouter.core.bot_engine import BotEngineProtocol

_DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "web"


@dataclass(slots=True)
class LiveWebServer:
    """Handle to a running ephemeral `create_web_server` instance on loopback."""

    port: int
    base_url: str
    timeout: float = 10.0

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, str, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            content_type = resp.getheader("Content-Type") or ""
            return resp.status, content_type, raw
        finally:
            conn.close()

    def get_text(self, path: str) -> tuple[int, str, str]:
        """Performs a GET request and returns `(status, content_type, body_text)`."""
        status, content_type, raw = self._request("GET", path)
        return status, content_type, raw.decode("utf-8")

    def get_json(self, path: str) -> tuple[int, dict[str, Any]]:
        """Performs a GET request and returns `(status, parsed_json_object)`."""
        status, _content_type, raw = self._request("GET", path)
        return status, cast("dict[str, Any]", json.loads(raw.decode("utf-8")))

    def post_json(self, path: str, payload: Any) -> tuple[int, dict[str, Any]]:
        """Performs a POST request with JSON (or raw bytes/str) and parses the JSON response."""
        if isinstance(payload, bytes):
            body = payload
        elif isinstance(payload, str):
            body = payload.encode("utf-8")
        else:
            body = json.dumps(payload).encode("utf-8")
        status, _content_type, raw = self._request(
            "POST",
            path,
            body=body,
            headers={"Content-Type": "application/json"},
        )
        return status, cast("dict[str, Any]", json.loads(raw.decode("utf-8")))


@contextmanager
def live_web_server(
    web_dir: Path | None = None,
    engine: BotEngineProtocol | None = None,
    *,
    prewarm: bool = False,
    timeout: float = 10.0,
) -> Generator[LiveWebServer]:
    """Starts `create_web_server` on `127.0.0.1:0` in a daemon thread with clean shutdown."""
    resolved_dir = (web_dir if web_dir is not None else _DEFAULT_WEB_DIR).resolve()
    active_engine = engine if engine is not None else FakeDesktopEngine()
    server = create_web_server(
        host="127.0.0.1",
        port=0,
        web_dir=resolved_dir,
        engine=active_engine,
        prewarm=prewarm,
    )
    port = int(server.server_address[1])
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.01},
        daemon=True,
    )
    thread.start()
    handle = LiveWebServer(port=port, base_url=f"http://127.0.0.1:{port}", timeout=timeout)
    try:
        yield handle
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
