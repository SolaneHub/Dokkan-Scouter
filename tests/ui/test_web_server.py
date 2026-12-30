"""Fast tests for the Python-backed web server (`/api/health`, `/api/solve`)."""

from __future__ import annotations

import http.client
import json
import threading
import time
from pathlib import Path
from typing import Any, cast

import pytest
from tests.harness.fake_desktop_engine import FakeDesktopEngine
from tests.harness.live_web_server import live_web_server

from dokkan_scouter.ui.web_server import create_web_server, parse_numeric_id, warm_cache_cli

_REPO_ROOT = Path(__file__).resolve().parents[2]
_WEB_DIR = _REPO_ROOT / "web"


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
    with live_web_server(web_dir=tmp_path) as server:
        status_h, health = server.get_json("/api/health")
        assert status_h == 200
        assert health["ok"] is True
        assert health["engine"] == "python-solver"
        assert isinstance(health["version"], str)
        assert isinstance(health["core_version"], str)
        assert health["catalog_ready"] is False
        assert health["catalog_warming"] is False

        status_m, m_body = server.get_json(
            "/api/missions?eventId=ev_901&eventName=Red%20Zone&stageNum=1"
        )
        assert status_m == 200
        assert m_body["ok"] is True
        assert isinstance(m_body["missions"], list)
        assert isinstance(m_body["batches"], list)

        status_s, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_901",
                "stageId": 90101,
                "difficulty": 5,
                "stageName": "Stage 1",
                "eventName": "Red Zone Test",
                "mode": "bis",
            },
        )
        assert status_s == 200
        assert body["solver_engine"] == "python"
        assert "ok" in body


@pytest.mark.fast
@pytest.mark.parametrize("mode", ["lazy", "bis", "box"])
def test_web_server_solve_modes_with_overrides(tmp_path: Path, mode: str) -> None:
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path) as server:
        status, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_901",
                "stageId": "ev_901_s90101",
                "difficulty": 5,
                "stageName": "Stage 1",
                "eventName": "Red Zone Test",
                "mode": mode,
                "excludedIds": [1024861, "1025511"],
                "potentialMap": {"1031721": 100, "1034341": 55},
            },
        )
        assert status == 200
        assert body["solver_engine"] == "python"
        assert "ok" in body


@pytest.mark.fast
@pytest.mark.parametrize(
    "raw_body",
    [
        b"{invalid json",
        b"[]",
        b'"just a string"',
        b"123",
        b"null",
    ],
)
def test_web_server_solve_rejects_bad_json_with_400(tmp_path: Path, raw_body: bytes) -> None:
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path) as server:
        status, body = server.post_json("/api/solve", raw_body)
        assert status == 400
        assert body["ok"] is False
        assert "error" in body


@pytest.mark.fast
def test_web_server_unknown_post_route_returns_404(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path) as server:
        status, body = server.post_json("/api/unknown-route", b"{}")
        assert status == 404
        assert body["ok"] is False
        assert "error" in body


@pytest.mark.fast
def test_web_server_solve_box_mode_empty_owned_uses_local_user_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box_file = tmp_path / "user_box.json"
    box_file.write_text("[]", encoding="utf-8")
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))

    from tests.harness.fake_desktop_engine import make_test_card

    engine = FakeDesktopEngine()
    local_box_cards = [make_test_card(cid, f"Box Card {cid}") for cid in range(200, 206)]
    engine.pool = [
        *[make_test_card(cid, f"Catalog Card {cid}") for cid in range(100, 107)],
        *local_box_cards,
    ]

    def _load_box(_box_path: Path | None = None) -> list[Any]:
        return list(local_box_cards)

    monkeypatch.setattr(engine, "load_user_box", _load_box)

    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path, engine=engine) as server:
        status, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_7001",
                "stageId": 700101,
                "difficulty": 3,
                "stageName": "Stage 1",
                "eventName": "Supreme Magnificent Battle: Beast",
                "mode": "box",
                "ownedIds": [],
            },
        )
        assert status == 200
        assert body["ok"] is True
        assert body["solver_engine"] == "python"
        assert len(engine.team_builder.calls) == 1
        candidate_ids = {int(c.id) for c in engine.team_builder.calls[0]["candidate_pool"]}
        assert candidate_ids == set(range(200, 206))


@pytest.mark.fast
def test_web_server_solve_box_mode_empty_owned_falls_back_when_no_local_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))

    excluded_id = 100
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path) as server:
        status, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_7001",
                "stageId": 700101,
                "difficulty": 3,
                "stageName": "Stage 1",
                "eventName": "Supreme Magnificent Battle: Beast",
                "mode": "box",
                "ownedIds": [],
                "excludedIds": [excluded_id],
            },
        )
        assert status == 200
        assert body["ok"] is True
        assert body["solver_engine"] == "python"
        slotted_ids = {
            int(slot["card_id"])
            for key in ("rot1", "rot2", "floaters")
            for slot in cast("list[dict[str, Any]]", body[key])
        }
        assert excluded_id not in slotted_ids


@pytest.mark.fast
def test_web_server_solve_box_mode_uses_owned_ids_without_user_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_box = str(tmp_path / "nonexistent_user_box.json")
    monkeypatch.setattr(
        "dokkan_scouter.core.system_tools.AppPaths.get_user_box_path",
        staticmethod(lambda: missing_box),
    )
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path) as server:
        status, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_7001",
                "stageId": 700101,
                "difficulty": 3,
                "stageName": "Stage 1",
                "eventName": "Supreme Magnificent Battle: Beast",
                "mode": "box",
                "ownedIds": [100, 101, 102, 103, 104, 105],
            },
        )
        assert status == 200
        assert body["ok"] is True
        assert body["solver_engine"] == "python"
        assert isinstance(body["bench"], list)


@pytest.mark.fast
def test_web_server_solve_bis_mode_respects_excluded_ids_and_returns_bench(
    tmp_path: Path,
) -> None:
    excluded_id = 100
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path) as server:
        status, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_7001",
                "stageId": 700101,
                "difficulty": 3,
                "stageName": "Stage 1",
                "eventName": "Supreme Magnificent Battle: Beast",
                "mode": "bis",
                "excludedIds": [excluded_id],
            },
        )
        assert status == 200
        assert body["ok"] is True
        assert isinstance(body["bench"], list)
        slotted_ids = {
            int(slot["card_id"])
            for key in ("rot1", "rot2", "floaters")
            for slot in cast("list[dict[str, Any]]", body[key])
        }
        assert excluded_id not in slotted_ids


@pytest.mark.fast
def test_web_server_prewarm_and_warm_cache_cli(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    engine = FakeDesktopEngine()
    with live_web_server(web_dir=tmp_path, engine=engine, prewarm=True) as server:
        ready = False
        for _ in range(50):
            _status, health = server.get_json("/api/health")
            if health.get("catalog_ready") is True:
                ready = True
                break
            time.sleep(0.02)
        assert ready is True

    assert warm_cache_cli(engine=FakeDesktopEngine()) == 0


@pytest.mark.fast
def test_web_server_solve_category_mission_avoids_uncached_http_burst(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from tests.harness.fake_desktop_engine import make_test_card

    engine = FakeDesktopEngine()
    engine.dokkandb.cache_dir = str(tmp_path / "empty_dokkandb_cache")
    engine.dokkandb.catalog = [
        {
            "id": 5000 + idx,
            "name": f"Uncached Pure Saiyan {idx}",
            "rarity": 5,
            "element": 10,
            "category_ids": [1],
            "category_names": ["Pure Saiyans"],
            "link_ids": [1, 3, 5],
            "leader_skill": '"Pure Saiyans" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill_description": "ATK & DEF +150%",
        }
        for idx in range(50)
    ]
    engine.pool = [make_test_card(100 + idx, f"Warm Card {idx}") for idx in range(7)]

    def _fake_missions(
        event_name: str | int,
        region: str = "glb",
        force_refresh: bool = False,
        stage_num: int | None = None,
        event_id: int | None = None,
    ) -> list[dict[str, Any]]:
        _ = (event_name, region, force_refresh, stage_num, event_id)
        return [
            {
                "id": 9901,
                "name": 'Clear Stage 1 with 6 "Pure Saiyans" Category characters',
            }
        ]

    get_card_calls: list[int] = []
    orig_get_card = engine.dokkandb.get_card

    def _spy_get_card(
        card_id: int,
        region: str = "glb",
        force_refresh: bool = False,
        cache_only: bool = False,
    ) -> dict[str, Any] | None:
        get_card_calls.append(card_id)
        return orig_get_card(
            card_id, region=region, force_refresh=force_refresh, cache_only=cache_only
        )

    monkeypatch.setattr(engine.dokkandb, "get_challenge_missions", _fake_missions)
    monkeypatch.setattr(engine.dokkandb, "get_card", _spy_get_card)

    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    with live_web_server(web_dir=tmp_path, engine=engine) as server:
        started = time.perf_counter()
        status, body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_7001",
                "stageId": 700101,
                "stageNum": 1,
                "difficulty": 3,
                "stageName": "Stage 1",
                "eventName": "Supreme Magnificent Battle: Beast",
                "mode": "bis",
                "missionIds": [9901],
            },
        )
        elapsed = time.perf_counter() - started
        assert status == 200
        assert body["ok"] is True
        assert body["solver_engine"] == "python"
        assert len(get_card_calls) == 0
        assert elapsed < 2.0


@pytest.mark.fast
def test_web_server_handles_concurrent_get_burst(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    (tmp_path / "index.html").write_text("<h1>Dokkan</h1>", encoding="utf-8")
    server = create_web_server(
        host="127.0.0.1", port=0, web_dir=tmp_path, engine=FakeDesktopEngine()
    )
    assert server.request_queue_size >= 64
    port = int(server.server_address[1])
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()

    def _fetch(_idx: int) -> int:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("GET", "/index.html")
            resp = conn.getresponse()
            resp.read()
            return resp.status
        finally:
            conn.close()

    try:
        with ThreadPoolExecutor(max_workers=16) as pool:
            statuses = list(pool.map(_fetch, range(16)))
        assert statuses == [200] * 16
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.mark.fast
def test_live_web_server_e2e_against_real_web_dir() -> None:
    sample_box = cast(
        "dict[str, Any]",
        json.loads((_REPO_ROOT / "tests" / "fixtures" / "sample_user_box.json").read_text("utf-8")),
    )
    owned_ids = [int(card["id"]) for card in cast("list[dict[str, Any]]", sample_box["cards"])[:7]]

    started = time.perf_counter()
    with live_web_server(web_dir=_WEB_DIR, engine=FakeDesktopEngine()) as server:
        assert server.port > 0
        assert server.base_url == f"http://127.0.0.1:{server.port}"

        status_index, _ct_index, index_html = server.get_text("/")
        assert status_index == 200
        assert "js/store.js" in index_html
        assert "js/solver.js" in index_html

        status_js, ct_js, js_body = server.get_text("/js/solver_api.js")
        assert status_js == 200
        assert "javascript" in ct_js.lower()
        assert "/api/solve" in js_body

        status_health, health = server.get_json("/api/health")
        assert status_health == 200
        assert health["ok"] is True
        assert health["engine"] == "python-solver"

        status_solve, solve_body = server.post_json(
            "/api/solve",
            {
                "eventId": "ev_7001",
                "stageId": 700101,
                "stageNum": 1,
                "difficulty": 3,
                "stageName": "Stage 1",
                "eventName": "Supreme Magnificent Battle: Beast",
                "mode": "bis",
                "ownedIds": owned_ids,
                "excludedIds": [],
                "potentialMap": {str(cid): 100 for cid in owned_ids},
                "missionIds": [],
            },
        )
        assert status_solve == 200
        assert solve_body["ok"] is True
        assert solve_body["solver_engine"] == "python"
        for key in ("rot1", "rot2", "floaters", "loadout", "tactical_notes"):
            assert key in solve_body
        assert len(cast("list[Any]", solve_body["rot1"])) == 2
        assert len(cast("list[Any]", solve_body["rot2"])) == 2
        assert len(cast("list[Any]", solve_body["floaters"])) == 2

        status_bad, bad_body = server.post_json("/api/solve", "{malformed json")
        assert status_bad == 400
        assert bad_body["ok"] is False
        assert "error" in bad_body

        status_after, health_after = server.get_json("/api/health")
        assert status_after == 200
        assert health_after["ok"] is True

    assert time.perf_counter() - started < 1.0
