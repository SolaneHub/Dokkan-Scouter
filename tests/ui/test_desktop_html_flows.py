from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any, cast

from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.team_models import RotationPair, TeamRecommendation
from dokkan_scouter.ui.desktop_api import DesktopScouterApi
from dokkan_scouter.ui.desktop_app import load_scouter_html


def _make_card(cid: int, name: str, elem: int = 3) -> DokkanCard:
    return DokkanCard(
        id=cid,
        name=name,
        element=elem,
        rarity=5,
        links=["Prepared for Battle", "Fierce Battle"],
    )


class _FakeADB:
    def build_wireless_qr_payload(self) -> tuple[str, str, str]:
        return ("adb-qr-svc", "123456", "WIFI:T:ADB;S:adb-qr-svc;P:123456;;")

    def render_qr_terminal(self, payload: str) -> str:
        return f"[QR:{payload}]"

    def pair_wireless_qr(self, service_name: str, password: str) -> str:
        return f"QR-paired {service_name}:{password}"

    def enable_wifi_from_usb(self) -> str:
        return "192.168.1.50:5555"


class _FakeTeamBuilder:
    def select_best_team_for_boss(
        self,
        candidate_pool: list[Any],
        boss_stage: Any,
        **_kwargs: Any,
    ) -> tuple[TeamRecommendation, None]:
        cards = candidate_pool[:6]
        rec = TeamRecommendation(
            leader=cards[0],
            friend_leader=cards[0],
            rotation_a=RotationPair(
                slot1=cards[0],
                slot2=cards[1],
                shared_links=["Prepared for Battle", "Fierce Battle"],
                shared_ki_links=["Prepared for Battle"],
                synergy_score=92.0,
            ),
            rotation_b=RotationPair(
                slot1=cards[2],
                slot2=cards[3],
                shared_links=["Fierce Battle"],
                shared_ki_links=[],
                synergy_score=84.0,
            ),
            floaters=[cards[4], cards[5]],
            all_cards=cards,
            tactical_analysis="Solid coverage",
            boss_stage=boss_stage,
        )
        return rec, None


class _FakeDokkanDB:
    def get_challenge_events(self, *, active_only: bool = True) -> list[dict[str, Any]]:
        _ = active_only
        return [
            {
                "id": 7001,
                "name": "Supreme Magnificent Battle: Beast",
                "listbutton_image_path": "event/7001_banner.png",
                "is_currently_open": True,
            }
        ]

    def get_event_details(self, event_id: int) -> dict[str, Any]:
        return {
            "id": event_id,
            "quests": [
                {
                    "quest_id": 1,
                    "stage_num": 1,
                    "stage_name": "Stage 1",
                    "stages": [{"stage_id": 700101, "difficulty": 3, "difficulty_name": "Super3"}],
                },
                {
                    "quest_id": 2,
                    "stage_num": 2,
                    "stage_name": "Stage 2",
                    "stages": [{"stage_id": 700102, "difficulty": 3, "difficulty_name": "Super3"}],
                },
            ],
        }

    def get_stage_boss_info(self, _event_id: int, _stage_id: int) -> dict[str, Any]:
        return {"phases": []}

    def get_zbattles(self, *, active_only: bool = False) -> list[dict[str, Any]]:
        _ = active_only
        return [{"id": 9001, "name": "EZA Super Saiyan Goku", "is_currently_open": True}]


class _FakeEngine:
    def __init__(self) -> None:
        self.config: Any = None
        self.dokkandb = _FakeDokkanDB()
        self.team_builder = _FakeTeamBuilder()
        self.adb = _FakeADB()
        self.pool = [
            _make_card(100, "Super Saiyan Goku"),
            _make_card(101, "Super Saiyan Vegeta"),
            _make_card(102, "Ultimate Gohan"),
            _make_card(103, "Orange Piccolo"),
            _make_card(104, "Future Trunks"),
            _make_card(105, "Super Gogeta"),
            _make_card(106, "Super Vegito"),
        ]
        self._running = False
        self._paused = False
        self._state = "Idle"
        self._log_cb: Any = None

    def save_config(self) -> None:
        return None

    def register_log_callback(self, cb: Any) -> None:
        self._log_cb = cb

    def register_run_callback(self, cb: Any) -> None:
        _ = cb

    def load_catalog_pool(self, *_args: Any, **_kwargs: Any) -> list[Any]:
        return list(self.pool)

    def load_user_box(self, *_args: Any, **_kwargs: Any) -> list[Any]:
        return list(self.pool)

    def list_devices(self) -> list[dict[str, str]]:
        return [{"serial": "emulator-5554", "status": "device", "model": "Pixel"}]

    def get_status_summary(self) -> dict[str, Any]:
        return {
            "state": self._state,
            "current_state": self._state,
            "task_type": "eza" if self._running else "None",
            "runs_completed": 1 if self._running else 0,
        }

    def is_task_running(self) -> bool:
        return self._running

    def connect(self, serial: str | None = None) -> str:
        return serial or "emulator-5554"

    def start_eza_farm(self, **_kwargs: Any) -> bool:
        self._running = True
        self._state = "RUNNING"
        return True

    def start_stage_farm(self, **_kwargs: Any) -> bool:
        self._running = True
        self._state = "RUNNING"
        return True

    def start_box_scanner(self, **_kwargs: Any) -> bool:
        self._running = True
        self._state = "RUNNING"
        return True

    def pause_task(self) -> None:
        self._paused = True
        self._state = "PAUSED"

    def resume_task(self) -> None:
        self._paused = False
        self._state = "RUNNING"

    def stop_task(self) -> None:
        self._running = False
        self._paused = False
        self._state = "IDLE"

    def start_scrcpy(self) -> bool:
        return True

    def stop_scrcpy(self) -> None:
        return None

    def diagnose_environment(self) -> dict[str, Any]:
        return {
            "python_version": "3.12.15",
            "adb_ok": True,
            "adb_version": "35.0.0",
            "scrcpy_ok": True,
            "scrcpy_version": "2.4",
            "devices": self.list_devices(),
        }

    def inspect_current_state(self) -> str:
        return "HOME_SCREEN"

    def get_screenshot(self) -> Any:
        return None

    def save_screenshot_to_file(self, output_path: str) -> str:
        Path(output_path).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return output_path


def _setup_api(monkeypatch: Any, tmp_path: Path) -> tuple[DesktopScouterApi, _FakeEngine]:
    monkeypatch.setattr(
        "dokkan_scouter.core.system_tools.AppPaths.get_base_dir",
        lambda: str(tmp_path),
    )
    fake = _FakeEngine()
    return DesktopScouterApi(cast("Any", fake)), fake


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
