"""In-memory fake BotEngine, ADB, DokkanDB, and TeamBuilder for Desktop UI tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from tests.harness.fake_adb import FakeADBClient
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.team_models import RotationPair, TeamRecommendation
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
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

    def __init__(self, *, adb_error: Exception | None = None) -> None:
        super().__init__(serial="emulator-5554")
        self.adb_error = adb_error

    def _check_error(self) -> None:
        if self.adb_error is not None:
            raise self.adb_error

    def build_wireless_qr_payload(self) -> tuple[str, str, str]:
        self._check_error()
        return ("adb-qr-svc", "123456", "WIFI:T:ADB;S:adb-qr-svc;P:123456;;")

    def render_qr_terminal(self, payload: str) -> str:
        self._check_error()
        return f"[QR:{payload}]"

    def render_qr_svg_data_uri(self, payload: str) -> str:
        self._check_error()
        _ = payload
        return "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>"

    def get_device_telemetry(self) -> dict[str, Any]:
        self._check_error()
        return {
            "serial": self.serial or "",
            "connection_type": "Emulator",
            "resolution": "1080 × 2400",
            "android_os": "Android 14",
            "latency_ms": 14,
            "shell_alive": True,
        }

    def restart_server(self) -> str:
        self._check_error()
        return "ADB server restarted."

    def wake_screen(self) -> str:
        self._check_error()
        return "Wake signal sent."

    def tap_center(self) -> str:
        self._check_error()
        return "Tapped center (540, 1200)."

    def pair_wireless(self, host_port: str, pairing_code: str) -> str:
        self._check_error()
        return f"Paired {host_port} ({pairing_code})"

    def pair_wireless_qr(self, service_name: str, password: str) -> str:
        self._check_error()
        return f"QR-paired {service_name}:{password}"

    def enable_wifi_from_usb(self) -> str:
        self._check_error()
        return "192.168.1.50:5555"

    def connect_usb(self) -> str:
        self._check_error()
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

    def __init__(
        self,
        *,
        dokkandb: Any | None = None,
        team_builder: Any | None = None,
        connect_error: Exception | None = None,
        load_user_box_error: Exception | None = None,
        list_devices_error: Exception | None = None,
        scrcpy_error: Exception | None = None,
        diagnose_error: Exception | None = None,
        inspect_state_error: Exception | None = None,
        screenshot_error: Exception | None = None,
    ) -> None:
        self.config: dict[str, Any] = {}
        self.dokkandb: Any = dokkandb if dokkandb is not None else FakeDesktopDokkanDB()
        self.team_builder: Any = (
            team_builder if team_builder is not None else FakeDesktopTeamBuilder()
        )
        self.adb = FakeDesktopADB()
        self.connect_error = connect_error
        self.load_user_box_error = load_user_box_error
        self.list_devices_error = list_devices_error
        self.scrcpy_error = scrcpy_error
        self.diagnose_error = diagnose_error
        self.inspect_state_error = inspect_state_error
        self.screenshot_error = screenshot_error
        self.start_eza_calls: list[dict[str, Any]] = []
        self.start_stage_calls: list[dict[str, Any]] = []
        self.start_scan_calls: list[dict[str, Any]] = []
        self.start_scrcpy_calls: list[str] = []
        self.on_start_stage: Callable[[dict[str, Any]], None] | None = None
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
        if self.load_user_box_error is not None:
            raise self.load_user_box_error
        return list(self.pool)

    def list_devices(self) -> list[dict[str, str]]:
        if self.list_devices_error is not None:
            raise self.list_devices_error
        return [{"serial": "emulator-5554", "status": "device", "model": "Pixel"}]

    def get_status_summary(self) -> dict[str, Any]:
        return {
            "device_serial": self.adb.serial,
            "task_running": self._running,
            "paused": self._paused,
            "state": self._state,
            "current_state": self._state,
            "task_type": self._task_type if self._running else "None",
            "runs_completed": 1 if self._running else 0,
            "runs_failed": 0,
            "runs_target": 0,
            "target_level": None,
            "elapsed_seconds": 0.0,
            "avg_run_seconds": None,
            "eta_seconds": None,
            "platinum_statues": 0,
            "zeni_per_hour_m": 0.0,
            "win_rate_pct": None,
            "win_streak": 0,
            "stamina_spent": 0,
            "latency_ms": 14.0,
            "auto_recover": True,
            "friend_fallback": False,
        }

    def is_task_running(self) -> bool:
        return self._running

    def connect(self, serial: str | None = None) -> str:
        if self.connect_error is not None:
            raise self.connect_error
        return serial or "emulator-5554"

    def start_eza_farm(
        self,
        target_level: int | None = None,
        *,
        auto_recover: bool = True,
        friend_fallback: bool = False,
        stone_guard: bool = True,
        watchdog_timeout_s: int = 180,
        stop_on_box_full: bool = True,
        auto_pause_on_disconnect: bool = True,
    ) -> bool:
        self.start_eza_calls.append(
            {
                "target_level": target_level,
                "auto_recover": auto_recover,
                "friend_fallback": friend_fallback,
                "stone_guard": stone_guard,
                "watchdog_timeout_s": watchdog_timeout_s,
                "stop_on_box_full": stop_on_box_full,
                "auto_pause_on_disconnect": auto_pause_on_disconnect,
            }
        )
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
        *,
        stone_guard: bool = True,
        watchdog_timeout_s: int = 180,
        stop_on_box_full: bool = True,
        auto_pause_on_disconnect: bool = True,
    ) -> bool:
        call: dict[str, Any] = {
            "runs": runs,
            "use_boost": use_boost,
            "use_meat": use_meat,
            "preferred_difficulty": preferred_difficulty,
            "auto_swap_links": auto_swap_links,
            "filter_ur": filter_ur,
            "filter_lr": filter_lr,
            "stone_guard": stone_guard,
            "watchdog_timeout_s": watchdog_timeout_s,
            "stop_on_box_full": stop_on_box_full,
            "auto_pause_on_disconnect": auto_pause_on_disconnect,
        }
        self.start_stage_calls.append(call)
        if self.on_start_stage is not None:
            self.on_start_stage(call)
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
        *,
        stone_guard: bool = True,
        watchdog_timeout_s: int = 180,
        stop_on_box_full: bool = True,
        auto_pause_on_disconnect: bool = True,
    ) -> bool:
        self.start_scan_calls.append(
            {
                "output_file": output_file,
                "max_cards_to_scan": max_cards_to_scan,
                "log_file": log_file,
                "fresh_scan": fresh_scan,
                "stone_guard": stone_guard,
                "watchdog_timeout_s": watchdog_timeout_s,
                "stop_on_box_full": stop_on_box_full,
                "auto_pause_on_disconnect": auto_pause_on_disconnect,
            }
        )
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

    def start_scrcpy(self, video_profile: str = "60fps_8m") -> bool:
        if self.scrcpy_error is not None:
            raise self.scrcpy_error
        self.start_scrcpy_calls.append(video_profile)
        return True

    def stop_scrcpy(self) -> None:
        return None

    def diagnose_environment(self) -> dict[str, Any]:
        if self.diagnose_error is not None:
            raise self.diagnose_error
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
        if self.inspect_state_error is not None:
            raise self.inspect_state_error
        return GameState.HOME_SCREEN

    def get_screenshot(self) -> np.ndarray:
        return np.zeros((10, 10, 3), dtype=np.uint8)

    def save_screenshot_to_file(self, output_path: str) -> str:
        if self.screenshot_error is not None:
            raise self.screenshot_error
        Path(output_path).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return output_path


assert isinstance(FakeDesktopEngine(), BotEngineProtocol)


class RealSolverAdapter:
    """Adapts DokkanConstraintSolver to the TeamBuilder shape used by FakeDesktopEngine."""

    def __init__(self) -> None:
        self._solver = DokkanConstraintSolver()

    def select_best_team_for_boss(
        self,
        candidate_pool: list[Any],
        boss_stage: Any,
        **kwargs: Any,
    ) -> tuple[TeamRecommendation, list[Any]]:
        res = self._solver.solve(
            candidate_pool,
            boss_stage=boss_stage,
            forced_leader=kwargs.get("forced_leader"),
            mission_batch=kwargs.get("mission_batch"),
            friend_pool=kwargs.get("friend_pool"),
        )
        cards = res.team_cards
        rec = TeamRecommendation(
            leader=res.leader,
            friend_leader=res.effective_friend_leader,
            rotation_a=RotationPair(
                slot1=cards[0],
                slot2=cards[1],
                shared_links=["Super Saiyan", "Fierce Battle"],
                shared_ki_links=["Prepared for Battle"],
                synergy_score=90.0,
            ),
            rotation_b=RotationPair(
                slot1=cards[2],
                slot2=cards[3],
                shared_links=["Fierce Battle"],
                shared_ki_links=[],
                synergy_score=82.0,
            ),
            floaters=cards[4:6],
            all_cards=cards,
            tactical_analysis="Real solver recommendation",
            boss_stage=boss_stage,
        )
        return rec, list(res.shortlist)


class ConfigurableDokkanDB(FakeDokkanDBClient):
    """FakeDokkanDBClient subclass with configurable events, boss info, and missions."""

    def __init__(
        self,
        *,
        active_events: list[dict[str, Any]] | None = None,
        all_events: list[dict[str, Any]] | None = None,
        boss_info: dict[str, Any] | None = None,
        challenge_missions: list[dict[str, Any]] | None = None,
        event_missions: list[dict[str, Any]] | None = None,
        fail_events: bool = False,
        fail_boss_info: bool = False,
        fail_missions: bool = False,
    ) -> None:
        super().__init__()
        self._active_events = active_events if active_events is not None else []
        self._all_events = all_events if all_events is not None else []
        self._boss_info = boss_info
        self._challenge_missions = challenge_missions if challenge_missions is not None else []
        self._event_missions = event_missions if event_missions is not None else []
        self._fail_events = fail_events
        self._fail_boss_info = fail_boss_info
        self._fail_missions = fail_missions

    def get_challenge_events(
        self,
        region: str = "glb",
        active_only: bool = False,
        force_refresh: bool = False,
    ) -> list[dict[str, Any]]:
        _ = (region, force_refresh)
        if self._fail_events:
            msg = "DokkanDB offline"
            raise RuntimeError(msg)
        return list(self._active_events if active_only else self._all_events)

    def get_stage_boss_info(
        self,
        event_id: int,
        stage_id: int,
        region: str = "glb",
        force_refresh: bool = False,
    ) -> dict[str, Any] | None:
        _ = (event_id, stage_id, region, force_refresh)
        if self._fail_boss_info:
            msg = "Boss info timeout"
            raise TimeoutError(msg)
        return self._boss_info

    def get_challenge_missions(
        self,
        event_name: str | int,
        region: str = "glb",
        force_refresh: bool = False,
        stage_num: int | None = None,
        event_id: int | None = None,
    ) -> list[dict[str, Any]]:
        _ = (event_name, region, force_refresh, stage_num, event_id)
        if self._fail_missions:
            msg = "Mission fetch failed"
            raise RuntimeError(msg)
        return list(self._challenge_missions)

    def get_event_missions(
        self,
        event_id: int,
        region: str = "glb",
        force_refresh: bool = False,
    ) -> list[dict[str, Any]]:
        _ = (event_id, region, force_refresh)
        if self._fail_missions:
            msg = "Event mission fetch failed"
            raise RuntimeError(msg)
        return list(self._event_missions)
