from __future__ import annotations

import base64
import re
from typing import TYPE_CHECKING, Any

from tests.harness.fake_desktop_engine import FakeDesktopEngine

from dokkan_scouter.ui.desktop_api import DesktopScouterApi
from dokkan_scouter.ui.desktop_app import load_scouter_html

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _setup_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[DesktopScouterApi, FakeDesktopEngine]:
    monkeypatch.setattr(
        "dokkan_scouter.core.system_tools.AppPaths.get_base_dir",
        lambda: str(tmp_path),
    )
    fake = FakeDesktopEngine()
    return DesktopScouterApi(fake), fake


def test_load_scouter_html_assembles_all_includes_and_views() -> None:
    html = load_scouter_html()
    assert "<!-- @include" not in html
    for view_id in ("view-home", "view-ai", "view-bot", "view-box", "view-adb"):
        assert f'id="{view_id}"' in html
    for nav_id in ("nav-home", "nav-ai", "nav-bot", "nav-box", "nav-adb"):
        assert f'id="{nav_id}"' in html
    assert "function initApp()" in html
    assert "function renderSolveResult(" in html
    assert "function renderBoxView(" in html
    assert "function refreshAdbPanel(" in html


def test_all_js_pywebview_calls_and_dom_ids_match_contract() -> None:
    html = load_scouter_html()
    js_calls = set(re.findall(r"pywebview\.api\.([a-zA-Z0-9_]+)\s*\(", html))
    assert js_calls, "Expected JS pywebview.api calls in assembled HTML"
    for method_name in js_calls:
        attr = getattr(DesktopScouterApi, method_name, None)
        assert callable(attr), f"Missing DesktopScouterApi.{method_name}"

    static_dom_ids = (
        "ver-lbl",
        "adb-chip",
        "kpi-dev",
        "home-status-pills",
        "home-events-strip",
        "home-squad-preview",
        "home-doctor",
        "tile-ai-stat",
        "tile-bot-stat",
        "tile-box-stat",
        "tile-adb-stat",
        "pool-switch",
        "btn-lazy",
        "btn-bis",
        "btn-scanned",
        "excl-btn",
        "hero-banner-img",
        "hero-title",
        "event-menu",
        "event-menu-list",
        "stage-btn",
        "stage-btn-lbl",
        "stage-menu",
        "diff-select",
        "lead-lock-btn",
        "battlefield",
        "sidebar",
        "bot-opts",
        "hud-ring",
        "hud-state",
        "hud-sub",
        "kpi-task",
        "kpi-runs",
        "bot-cta",
        "bot-pause",
        "bot-err",
        "bot-logs",
        "box-title",
        "box-filter",
        "box-msg",
        "box-grid",
        "own-title",
        "own-list",
        "partner-inp",
        "partner-res",
        "adb-doctor-badges",
        "adb-dev-list",
        "adb-conn-msg",
        "qr-wrap",
        "qr-pre",
        "pair-msg",
        "screen-msg",
        "shot-img",
        "modal",
        "modal-body",
    )
    for dom_id in static_dom_ids:
        assert f'id="{dom_id}"' in html, f"Missing DOM element #{dom_id}"


def test_home_bootstrap_and_doctor_flow(monkeypatch: Any, tmp_path: Path) -> None:
    api, _ = _setup_api(monkeypatch, tmp_path)

    boot = api.bootstrap()
    assert boot["events"][0]["banner_url"].endswith("event/7001_banner.png")
    assert len(boot["devices"]) == 1
    assert boot["user_box_count"] == 0

    diag = api.diagnose_environment()
    assert diag["ok"] is True
    assert diag["report"]["adb_ok"] is True
    assert diag["report"]["scrcpy_ok"] is True


def test_team_ai_events_stages_search_partners_and_solve_flow(
    monkeypatch: Any, tmp_path: Path
) -> None:
    api, _ = _setup_api(monkeypatch, tmp_path)

    stages = api.get_event_stages(7001)["stages"]
    assert [s["stage_num"] for s in stages] == [2, 1]

    missions = api.get_stage_missions(7001, "Supreme Magnificent Battle: Beast", 2)
    assert "missions" in missions
    assert "batches" in missions

    assert api.search_cards("") == []
    goku_hits = api.search_cards("goku", limit=5)
    assert len(goku_hits) == 1
    assert goku_hits[0]["name"] == "Super Saiyan Goku"

    partners = api.find_partners(100, limit=3)
    assert partners["ok"] is True
    assert len(partners["partners"]) >= 1

    missing_partners = api.find_partners(999999)
    assert missing_partners["ok"] is False

    solved = api.solve_stage(
        7001,
        700102,
        3,
        "Stage 2",
        "Supreme Magnificent Battle: Beast",
        mode="lazy",
        forced_leader_id=100,
        stage_num=2,
    )
    assert solved["ok"] is True
    assert len(solved["rot1"]) == 2
    assert len(solved["rot2"]) == 2
    assert len(solved["floaters"]) == 2


def test_box_ownership_and_enrich_flow(monkeypatch: Any, tmp_path: Path) -> None:
    api, fake = _setup_api(monkeypatch, tmp_path)

    excluded = api.exclude_card(100)
    assert any(c["card_id"] == 100 for c in excluded)

    confirmed = api.confirm_owned([101, 102])
    assert confirmed["owned_count"] == 2

    overview = api.get_box_overview()
    assert overview["owned_count"] == 2
    assert len(overview["excluded_cards"]) == 1

    restored = api.restore_card(100)
    assert restored == []

    api.exclude_card(103)
    assert api.reset_ownership("missing") == []
    assert api.reset_ownership("all") == []

    class _FakeSyncer:
        def sync_box_details(self, *, force: bool = False, save_to_file: bool = True) -> list[Any]:
            _ = (force, save_to_file)
            return fake.pool

    monkeypatch.setattr("dokkan_scouter.ui.desktop_api.DokkanSyncer", _FakeSyncer)
    res_soft = api.enrich_box(False)
    res_force = api.enrich_box(True)
    assert res_soft == {"ok": True, "count": len(fake.pool)}
    assert res_force == {"ok": True, "count": len(fake.pool)}


def test_auto_bot_presets_and_lifecycle_flow(monkeypatch: Any, tmp_path: Path) -> None:
    api, _ = _setup_api(monkeypatch, tmp_path)

    presets = api.get_bot_presets()
    assert "link_stages" in presets

    started = api.start_bot("eza", target="")
    assert started["ok"] is True
    assert api.get_bot_status()["running"] is True

    paused = api.pause_bot()
    assert paused["status"]["state"] == "PAUSED"

    resumed = api.resume_bot()
    assert resumed["status"]["state"] == "RUNNING"

    stopped = api.stop_bot()
    assert stopped["status"]["state"] == "IDLE"
    assert api.get_bot_status()["running"] is False

    assert api.start_bot("stage", runs=5, auto_swap_links=True, filter_ur=True)["ok"] is True
    assert api.start_bot("scan", fresh=True)["ok"] is True


def test_adb_connect_wireless_qr_scrcpy_inspect_and_screenshot_flow(
    monkeypatch: Any, tmp_path: Path
) -> None:
    api, _ = _setup_api(monkeypatch, tmp_path)

    conn = api.connect_device("emulator-5554")
    assert conn["ok"] is True
    assert conn["serial"] == "emulator-5554"

    wifi = api.enable_wifi_adb()
    assert wifi["ok"] is True
    assert wifi["serial"] == "192.168.1.50:5555"

    qr = api.build_wireless_qr()
    assert qr["ok"] is True
    assert qr["qr_text"].startswith("[QR:")

    qr_done = api.complete_wireless_qr(qr["service_name"], qr["password"])
    assert qr_done["ok"] is True

    assert api.toggle_scrcpy(True)["ok"] is True
    assert api.toggle_scrcpy(False)["ok"] is True

    inspected = api.inspect_screen_state()
    assert inspected == {"ok": True, "state": "HOME_SCREEN"}

    shot = api.capture_screenshot()
    assert shot["ok"] is True
    prefix = "data:image/png;base64,"
    assert shot["data_url"].startswith(prefix)
    assert base64.b64decode(shot["data_url"][len(prefix) :]).startswith(b"\x89PNG")
