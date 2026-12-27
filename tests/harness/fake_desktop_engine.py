"""In-memory fake BotEngine, ADB, DokkanDB, and TeamBuilder for Desktop UI tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from tests.harness.fake_adb import FakeADBClient
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.team_models import RotationPair, TeamRecommendation
from dokkan_scouter.automation.vision.game_state import GameState
from dokkan_scouter.core.bot_engine import BotEngineProtocol

if TYPE_CHECKING:
    from collections.abc import Callable


def make_test_card(cid: int, name: str, elem: int = 3) -> DokkanCard:
    """Creates a minimal DokkanCard with standard linking skills for Desktop tests."""
    return DokkanCard(
        id=cid,
        name=name,
        element=elem,
        rarity=5,
        links=["Prepared for Battle", "Fierce Battle"],
    )


class FakeDesktopADB(FakeADBClient):
    """FakeADBClient extended with wireless QR and Wi-Fi ADB methods for Desktop UI."""

    def __init__(self) -> None:
        super().__init__(serial="emulator-5554")

    def build_wireless_qr_payload(self) -> tuple[str, str, str]:
        return ("adb-qr-svc", "123456", "WIFI:T:ADB;S:adb-qr-svc;P:123456;;")

    def render_qr_terminal(self, payload: str) -> str:
        return f"[QR:{payload}]"

    def render_qr_svg_data_uri(self, payload: str) -> str:
        _ = payload
        return "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>"

    def get_device_telemetry(self) -> dict[str, Any]:
        return {
            "serial": self.serial or "",
            "connection_type": "Emulator",
            "resolution": "1080 × 2400",
            "android_os": "Android 14",
            "latency_ms": 14,
            "shell_alive": True,
        }

    def restart_server(self) -> str:
        return "ADB server restarted."

    def wake_screen(self) -> str:
        return "Wake signal sent."

    def tap_center(self) -> str:
        return "Tapped center (540, 1200)."

    def pair_wireless_qr(self, service_name: str, password: str) -> str:
        return f"QR-paired {service_name}:{password}"

    def enable_wifi_from_usb(self) -> str:
        return "192.168.1.50:5555"

    def connect_usb(self) -> str:
        return "R5CT123456A"


class FakeDesktopDokkanDB(FakeDokkanDBClient):
    """In-memory DokkanDB stub tailored for DesktopScouterApi event/stage flows."""

    def __init__(self) -> None:
        super().__init__()
        self.challenge_events: list[dict[str, Any]] = [
            {
                "id": 7001,
                "name": "Supreme Magnificent Battle: Beast",
                "listbutton_image_path": "event/7001_banner.png",
                "is_currently_open": True,
            }
        ]
        self.event_quests: list[dict[str, Any]] = [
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
        ]
        self.zbattles: list[dict[str, Any]] = [
            {"id": 9001, "name": "EZA Super Saiyan Goku", "is_currently_open": True}
        ]

    def get_challenge_events(
        self,
        region: str = "glb",
        active_only: bool = True,
        force_refresh: bool = False,
    ) -> list[dict[str, Any]]:
        _ = (region, active_only, force_refresh)
        return list(self.challenge_events)

    def get_event_details(
        self,
        event_id: int,
        region: str = "glb",
        force_refresh: bool = False,
    ) -> dict[str, Any] | None:
        _ = (region, force_refresh)
        return {"id": event_id, "quests": list(self.event_quests)}

    def get_stage_boss_info(
        self,
        event_id: int,
        stage_id: int,
        region: str = "glb",
        force_refresh: bool = False,
    ) -> dict[str, Any] | None:
        _ = (event_id, stage_id, region, force_refresh)
        return {"phases": []}

    def get_zbattles(
        self,
        region: str = "glb",
        active_only: bool = False,
        force_refresh: bool = False,
    ) -> list[dict[str, Any]]:
        _ = (region, active_only, force_refresh)
        return list(self.zbattles)


class FakeDesktopTeamBuilder:
    """In-memory TeamBuilder stub returning deterministic 6-unit rotations."""

    def __init__(self) -> None:
        self.solve_error: Exception | None = None
        self.calls: list[dict[str, Any]] = []

    def select_best_team_for_boss(
        self,
        candidate_pool: list[Any],
        boss_stage: Any,
        **kwargs: Any,
    ) -> tuple[TeamRecommendation, None]:
        self.calls.append({"candidate_pool": candidate_pool, "boss_stage": boss_stage, **kwargs})
        if self.solve_error is not None:
            raise self.solve_error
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


class FakeDesktopEngine:
    """In-memory BotEngineProtocol implementation for Desktop API and HTML flow tests."""

    def __init__(self) -> None:
        self.config: dict[str, Any] = {}
        self.dokkandb = FakeDesktopDokkanDB()
        self.team_builder = FakeDesktopTeamBuilder()
        self.adb = FakeDesktopADB()
        self.pool: list[DokkanCard] = [
            make_test_card(100, "Super Saiyan Goku"),
            make_test_card(101, "Super Saiyan Vegeta"),
            make_test_card(102, "Ultimate Gohan"),
            make_test_card(103, "Orange Piccolo"),
            make_test_card(104, "Future Trunks"),
            make_test_card(105, "Super Gogeta"),
            make_test_card(106, "Super Vegito"),
        ]
        self._running = False
        self._paused = False
        self._state = "Idle"
        self._task_type = "None"
        self._log_cb: Callable[[str], None] | None = None
        self._run_cb: Callable[[int, int], None] | None = None

    def save_config(self) -> None:
        return None

    def register_log_callback(self, cb: Callable[[str], None]) -> None:
        self._log_cb = cb

    def register_run_callback(self, cb: Callable[[int, int], None]) -> None:
        self._run_cb = cb

    def load_catalog_pool(
        self,
        dokkandb: Any | None = None,
        category_ids: list[int] | set[int] | None = None,
        required_category_names: list[str] | None = None,
        excluded_ids: set[int] | None = None,
        max_unfiltered_candidates: int = 180,
        region: str = "glb",
        *,
        strict_category_filter: bool = True,
    ) -> list[DokkanCard]:
        _ = (
            dokkandb,
            category_ids,
            required_category_names,
            excluded_ids,
            max_unfiltered_candidates,
            region,
            strict_category_filter,
        )
        return list(self.pool)

    def load_user_box(self, box_path: str | None = None) -> list[DokkanCard]:
        _ = box_path
        return list(self.pool)

    def list_devices(self) -> list[dict[str, str]]:
        return [{"serial": "emulator-5554", "status": "device", "model": "Pixel"}]

    def get_status_summary(self) -> dict[str, Any]:
        return {
            "state": self._state,
            "current_state": self._state,
            "task_type": self._task_type if self._running else "None",
            "runs_completed": 1 if self._running else 0,
        }

    def is_task_running(self) -> bool:
        return self._running

    def connect(self, serial: str | None = None) -> str:
        return serial or "emulator-5554"

    def start_eza_farm(
        self,
        target_level: int | None = None,
        *,
        auto_recover: bool = True,
        friend_fallback: bool = False,
    ) -> bool:
        _ = (target_level, auto_recover, friend_fallback)
        self._running = True
        self._paused = False
        self._state = "RUNNING"
        self._task_type = "eza"
        return True

    def start_stage_farm(
        self,
        runs: int | None = None,
        use_boost: bool | None = None,
        use_meat: bool | None = None,
        preferred_difficulty: str | None = None,
        auto_swap_links: bool = False,
        filter_ur: bool = False,
        filter_lr: bool = False,
    ) -> bool:
        _ = (runs, use_boost, use_meat, preferred_difficulty, auto_swap_links, filter_ur, filter_lr)
        self._running = True
        self._paused = False
        self._state = "RUNNING"
        self._task_type = "stage"
        return True

    def start_box_scanner(
        self,
        output_file: str | None = None,
        max_cards_to_scan: int | None = None,
        log_file: str | None = None,
        fresh_scan: bool = False,
    ) -> bool:
        _ = (output_file, max_cards_to_scan, log_file, fresh_scan)
        self._running = True
        self._paused = False
        self._state = "RUNNING"
        self._task_type = "scan"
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
        self._task_type = "None"

    def wait_for_task(self, timeout: float | None = None) -> bool:
        _ = timeout
        return True

    def start_scrcpy(self) -> bool:
        return True

    def stop_scrcpy(self) -> None:
        return None

    def diagnose_environment(self) -> dict[str, Any]:
        return {
            "python_version": "3.12.15",
            "adb": {
                "found": True,
                "path": "/opt/homebrew/bin/adb",
                "version": "Android Debug Bridge version 1.0.41",
            },
            "scrcpy": {
                "found": True,
                "path": "/opt/homebrew/bin/scrcpy",
                "version": "scrcpy 5.2 <https://github.com/Genymobile/scrcpy>",
            },
            "devices": self.list_devices(),
        }

    def inspect_current_state(self) -> GameState:
        return GameState.HOME_SCREEN

    def get_screenshot(self) -> np.ndarray:
        return np.zeros((10, 10, 3), dtype=np.uint8)

    def save_screenshot_to_file(self, output_path: str) -> str:
        Path(output_path).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return output_path


assert isinstance(FakeDesktopEngine(), BotEngineProtocol)
