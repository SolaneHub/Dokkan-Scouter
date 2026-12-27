"""Fast tests for the Python-backed web server (`/api/health`, `/api/solve`)."""

from __future__ import annotations

import http.client
import json
import threading
from typing import TYPE_CHECKING, Any, cast

import pytest
from tests.harness.fake_desktop_engine import FakeDesktopEngine

from dokkan_scouter.ui.web_server import create_web_server, parse_numeric_id

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.fast
def test_parse_numeric_id_extracts_slugs_and_ints() -> None:
    assert parse_numeric_id(1751) == 1751
    assert parse_numeric_id("ev_1751") == 1751
    assert parse_numeric_id("ev_1751_s17510015") == 17510015
    assert parse_numeric_id("ev_1751_m35697") == 35697
    assert parse_numeric_id(None, 99) == 99
    assert parse_numeric_id(True, 0) == 0


@pytest.mark.fast
def test_web_server_health_and_solve_endpoints(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    engine = FakeDesktopEngine()
    server = create_web_server(host="127.0.0.1", port=0, web_dir=tmp_path, engine=engine)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", "/api/health")
        resp = conn.getresponse()
        assert resp.status == 200
        health = cast("dict[str, Any]", json.loads(resp.read().decode("utf-8")))
        assert health["ok"] is True
        assert health["engine"] == "python-solver"

        conn.request("GET", "/api/missions?eventId=ev_901&eventName=Red%20Zone&stageNum=1")
        resp_m = conn.getresponse()
        assert resp_m.status == 200
        m_body = cast("dict[str, Any]", json.loads(resp_m.read().decode("utf-8")))
        assert m_body["ok"] is True
        assert isinstance(m_body["missions"], list)
        assert isinstance(m_body["batches"], list)

        payload = json.dumps(
            {
                "eventId": "ev_901",
                "stageId": 90101,
                "difficulty": 5,
                "stageName": "Stage 1",
                "eventName": "Red Zone Test",
                "mode": "bis",
            }
        ).encode("utf-8")
        conn.request(
            "POST",
            "/api/solve",
            body=payload,
            headers={"Content-Type": "application/json"},
        )
        resp2 = conn.getresponse()
        assert resp2.status == 200
        body = cast("dict[str, Any]", json.loads(resp2.read().decode("utf-8")))
        assert body["solver_engine"] == "python"
        assert "ok" in body
    finally:
        conn.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
