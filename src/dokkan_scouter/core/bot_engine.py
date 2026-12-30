from __future__ import annotations

import contextlib
import copy
import logging
import os
import sys
import threading
from typing import TYPE_CHECKING, Any, Protocol, cast, runtime_checkable

import yaml

from dokkan_scouter.ai.solver.team_builder import TeamBuilder
from dokkan_scouter.automation.tasks.box_scanner import BoxScannerTask
from dokkan_scouter.automation.tasks.eza_farm import EZAFarmTask
from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask
from dokkan_scouter.automation.vision import Vision
from dokkan_scouter.automation.vision.game_state import GameState, StateDetector
from dokkan_scouter.core.system_tools import (
    ToolLocator,
    atomic_write_yaml,
    get_config_path,
    get_resource_path,
)
from dokkan_scouter.integrations.adb_client import ADBClient
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient

if TYPE_CHECKING:
    from collections.abc import Callable

    import numpy as np

    from dokkan_scouter.automation.tasks.base_task import BaseTask

logger = logging.getLogger(__name__)


_SCRCPY_VIDEO_PROFILES: dict[str, list[str]] = {
    "60fps_8m": ["--max-fps=60", "--video-bit-rate=8M"],
    "60fps_16m": ["--max-fps=60", "--video-bit-rate=16M"],
    "30fps_4m": ["--max-fps=30", "--video-bit-rate=4M"],
}


def _deep_merge_dicts(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merges ``override`` onto a copy of ``base``."""
    merged: dict[str, Any] = copy.deepcopy(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge_dicts(
                cast("dict[str, Any]", merged[key]),
                cast("dict[str, Any]", value),
            )
        else:
            merged[key] = copy.deepcopy(value)
    return merged


@runtime_checkable
class BotEngineProtocol(Protocol):
    """Structural protocol for BotEngine consumed by CLI, wizards, and test fakes."""

    config: dict[str, Any]
    adb: Any
    dokkandb: Any
    team_builder: Any

    def save_config(self) -> None: ...

    def register_log_callback(self, cb: Callable[[str], None]) -> None: ...

    def register_run_callback(self, cb: Callable[[int, int], None]) -> None: ...

    def connect(self, serial: str | None = None) -> str: ...

    def list_devices(self) -> list[dict[str, Any]]: ...

    def diagnose_environment(self) -> dict[str, Any]: ...

    def start_scrcpy(self, video_profile: str = "60fps_8m") -> bool: ...

    def stop_scrcpy(self) -> None: ...

    def get_screenshot(self) -> np.ndarray: ...

    def save_screenshot_to_file(self, output_path: str) -> str: ...

    def inspect_current_state(self) -> GameState: ...

    def is_task_running(self) -> bool: ...

    def get_status_summary(self) -> dict[str, Any]: ...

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
    ) -> bool: ...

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
    ) -> bool: ...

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
    ) -> bool: ...

    def load_user_box(self, box_path: str | None = None) -> list[Any]: ...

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
    ) -> list[Any]: ...

    def stop_task(self) -> None: ...

    def pause_task(self) -> None: ...

    def resume_task(self) -> None: ...


class BotEngine:
    """Central coordinator for Dokkan Battle automation."""

    def __init__(self, config_path: str = "config/settings.yaml") -> None:
        self.config_path = get_config_path(config_path)
        self.config = self.load_config()

        self.adb = ADBClient(
            serial=self.config.get("device", {}).get("serial") or None,
            adb_path=self.config.get("device", {}).get("adb_path", "adb"),
        )
        self.vision = Vision(
            template_dir=self.config.get("vision", {}).get("template_dir", "templates/glb"),
            default_threshold=self.config.get("vision", {}).get("confidence_threshold", 0.78),
        )
        self.detector = StateDetector(self.vision)
        self.dokkandb = DokkanDBClient()

        # Initialize deterministic TeamBuilder
        self.team_builder = TeamBuilder(dokkandb=self.dokkandb)

        self.current_task: BaseTask | None = None
        self._task_thread: threading.Thread | None = None

        self.log_callbacks: list[Callable[[str], None]] = []
        self.run_callbacks: list[Callable[[int, int], None]] = []

    def load_config(self) -> dict[str, Any]:
        """Loads configuration from YAML, deep-merging onto packaged defaults."""
        defaults: dict[str, Any] = {}
        default_path = get_resource_path("config/settings.yaml")
        if os.path.exists(default_path):
            try:
                with open(default_path, encoding="utf-8") as f:
                    loaded_defaults = yaml.safe_load(f)
                if isinstance(loaded_defaults, dict):
                    defaults = cast("dict[str, Any]", loaded_defaults)
            except (yaml.YAMLError, OSError) as exc:
                logger.warning("Failed to load default settings from %s: %s", default_path, exc)

        user_cfg: dict[str, Any] = {}
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, encoding="utf-8") as f:
                    loaded_user = yaml.safe_load(f)
                if isinstance(loaded_user, dict):
                    user_cfg = cast("dict[str, Any]", loaded_user)
                elif loaded_user is not None:
                    logger.warning(
                        "Invalid config format in %s (expected mapping); backing up and using defaults.",
                        self.config_path,
                    )
                    with contextlib.suppress(OSError):
                        os.replace(self.config_path, f"{self.config_path}.bak")
            except (yaml.YAMLError, OSError) as exc:
                logger.warning(
                    "Failed to parse config %s (%s); backing up and falling back to defaults.",
                    self.config_path,
                    exc,
                )
                with contextlib.suppress(OSError):
                    os.replace(self.config_path, f"{self.config_path}.bak")

        return _deep_merge_dicts(defaults, user_cfg)

    def save_config(self) -> None:
        """Saves current configuration to YAML file atomically."""
        target_path = self.config_path
        meipass = getattr(sys, "_MEIPASS", None)
        if getattr(sys, "frozen", False) and meipass and str(meipass) in target_path:
            exe_dir = os.path.dirname(sys.executable)
            target_path = os.path.join(exe_dir, "config", "settings.yaml")
            self.config_path = target_path

        atomic_write_yaml(target_path, self.config)

    def register_log_callback(self, cb: Callable[[str], None]) -> None:
        """Registers a callback for text log messages."""
        self.log_callbacks.append(cb)

    def register_run_callback(self, cb: Callable[[int, int], None]) -> None:
        """Registers a callback for run completion counters."""
        self.run_callbacks.append(cb)

    def emit_log(self, msg: str) -> None:
        """Dispatches log message to all registered listeners."""
        for cb in self.log_callbacks:
            with contextlib.suppress(Exception):
                cb(msg)

    def emit_run(self, curr: int, tot: int) -> None:
        """Dispatches run progress to all registered listeners."""
        for cb in self.run_callbacks:
            with contextlib.suppress(Exception):
                cb(curr, tot)

    def connect(self, serial: str | None = None) -> str:
        """Connects to a specific Android device or auto-detects first available."""
        active_serial = self.adb.connect_device(serial) if serial else self.adb.auto_connect()
        self.emit_log(
            f"Device connected: {active_serial} (Resolution: {self.adb.get_screen_size()})"
        )
        return active_serial

    def list_devices(self) -> list[dict[str, Any]]:
        """Queries ADB for connected devices (auto-discovering Wi-Fi devices on the same LAN)."""
        return self.adb.list_devices(discover_wireless=True)

    def diagnose_environment(self) -> dict[str, Any]:
        """Runs complete system check for Python, ADB, scrcpy, and connected devices."""
        configured_adb = self.config.get("device", {}).get("adb_path")
        configured_scrcpy = self.config.get("device", {}).get("scrcpy_path")
        report = ToolLocator.diagnose_system(
            configured_adb=configured_adb, configured_scrcpy=configured_scrcpy
        )
        try:
            report["devices"] = self.list_devices()
        except Exception as e:
            report["devices"] = []
            report["device_error"] = str(e)
        return report

    def start_scrcpy(self, video_profile: str = "60fps_8m") -> bool:
        """Launches scrcpy mirror window with the requested video profile."""
        scrcpy_path = self.config.get("device", {}).get("scrcpy_path", "scrcpy")
        extra_args = list(
            _SCRCPY_VIDEO_PROFILES.get(video_profile, _SCRCPY_VIDEO_PROFILES["60fps_8m"])
        )
        ok = self.adb.start_scrcpy(scrcpy_path=scrcpy_path, extra_args=extra_args)
        if ok:
            self.emit_log("scrcpy screen mirror started successfully.")
        else:
            self.emit_log("Failed to start scrcpy. Verify that it is installed.")
        return ok

    def stop_scrcpy(self) -> None:
        """Terminates scrcpy mirror process."""
        self.adb.stop_scrcpy()
        self.emit_log("scrcpy window closed.")

    def get_screenshot(self) -> np.ndarray:
        """Captures screen as OpenCV BGR image."""
        return self.adb.screencap()

    def save_screenshot_to_file(self, output_path: str) -> str:
        """Saves current screenshot to specified file path."""
        img = self.get_screenshot()
        return self.vision.save_frame(img, output_path)

    def inspect_current_state(self) -> GameState:
        """Takes screenshot and identifies current GameState."""
        screen = self.get_screenshot()
        state, _ = self.detector.detect(screen)
        return state

    @staticmethod
    def _apply_safety_policies(
        task: BaseTask,
        *,
        stone_guard: bool,
        watchdog_timeout_s: int,
        stop_on_box_full: bool,
        auto_pause_on_disconnect: bool,
    ) -> None:
        task.stone_guard = bool(stone_guard)
        task.watchdog_timeout_s = max(0, int(watchdog_timeout_s))
        task.stop_on_box_full = bool(stop_on_box_full)
        task.auto_pause_on_disconnect = bool(auto_pause_on_disconnect)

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
        """Starts EZA repeated clearing task on the currently open EZA."""
        if self.is_task_running():
            self.emit_log("A task is already running! Stop the current task first.")
            return False

        task = EZAFarmTask(
            self.adb,
            self.vision,
            self.config,
            target_level=target_level,
            on_status=self.emit_log,
            on_run_complete=self.emit_run,
        )
        task.auto_recover = bool(auto_recover)
        task.friend_fallback = bool(friend_fallback)
        self._apply_safety_policies(
            task,
            stone_guard=stone_guard,
            watchdog_timeout_s=watchdog_timeout_s,
            stop_on_box_full=stop_on_box_full,
            auto_pause_on_disconnect=auto_pause_on_disconnect,
        )
        self.current_task = task
        self._start_task_thread()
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
        """Starts repeated clearing of currently selected stage until stamina runs out."""
        if self.is_task_running():
            self.emit_log("A task is already running! Stop the current task first.")
            return False

        task = StageFarmTask(
            self.adb,
            self.vision,
            self.config,
            runs=runs,
            use_boost=use_boost,
            use_meat=use_meat,
            preferred_difficulty=preferred_difficulty,
            auto_swap_links=auto_swap_links,
            filter_ur=filter_ur,
            filter_lr=filter_lr,
            on_status=self.emit_log,
            on_run_complete=self.emit_run,
        )
        self._apply_safety_policies(
            task,
            stone_guard=stone_guard,
            watchdog_timeout_s=watchdog_timeout_s,
            stop_on_box_full=stop_on_box_full,
            auto_pause_on_disconnect=auto_pause_on_disconnect,
        )
        self.current_task = task
        self._start_task_thread()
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
        """Starts autonomous Character Box scanner with DokkanDB enrichment and debug logging."""
        if self.is_task_running():
            self.emit_log("A task is already running! Stop the current task first.")
            return False

        from dokkan_scouter.core.catalogs.syncer import DokkanSyncer, enrich_box_cards
        from dokkan_scouter.core.storage.box_store import load_existing_box, save_box
        from dokkan_scouter.core.system_tools import AppPaths

        target_out = output_file if output_file is not None else AppPaths.get_user_box_path()
        target_log = log_file if log_file is not None else AppPaths.get_box_scan_log_path()
        db_cache = getattr(self.dokkandb, "cache_dir", None)
        syncer_cache = db_cache if isinstance(db_cache, str) else None
        task = BoxScannerTask(
            self.adb,
            self.vision,
            self.config,
            dokkandb=self.dokkandb,
            syncer=DokkanSyncer(cache_dir=syncer_cache),
            enrich_fn=enrich_box_cards,
            load_box_fn=load_existing_box,
            save_box_fn=save_box,
            output_file=target_out,
            max_cards_to_scan=max_cards_to_scan,
            log_file=target_log,
            fresh_scan=fresh_scan,
            on_status=self.emit_log,
            on_run_complete=self.emit_run,
        )
        self._apply_safety_policies(
            task,
            stone_guard=stone_guard,
            watchdog_timeout_s=watchdog_timeout_s,
            stop_on_box_full=stop_on_box_full,
            auto_pause_on_disconnect=auto_pause_on_disconnect,
        )
        self.current_task = task
        self._start_task_thread()
        return True

    def load_user_box(self, box_path: str | None = None) -> list[Any]:
        """Loads and parses `user_box.json` via `core.storage`."""
        from dokkan_scouter.core.storage import load_user_box

        return load_user_box(box_path=box_path)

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
    ) -> list[Any]:
        """Pre-filters and hydrates DokkanDB catalog candidates via `core.catalogs`."""
        from dokkan_scouter.core.catalogs import load_catalog_pool

        return load_catalog_pool(
            dokkandb or self.dokkandb,
            category_ids=category_ids,
            required_category_names=required_category_names,
            excluded_ids=excluded_ids,
            max_unfiltered_candidates=max_unfiltered_candidates,
            region=region,
            strict_category_filter=strict_category_filter,
        )

    def stop_task(self) -> None:
        """Stops active automation task."""
        if self.current_task:
            self.current_task.stop()
            self.current_task.is_running = False
            self.emit_log("Stopping current task...")
        else:
            self.emit_log("No task is currently running.")

    def wait_for_task(self, timeout: float = 5.0) -> bool:
        """Waits for the background task thread to finish, returning True if stopped."""
        thread = self._task_thread
        if thread is None:
            return True
        thread.join(timeout=timeout)
        return not thread.is_alive()

    def pause_task(self) -> None:
        """Pauses active automation task."""
        if self.current_task and self.current_task.is_running:
            self.current_task.pause()
            self.emit_log("Task paused.")

    def resume_task(self) -> None:
        """Resumes paused automation task."""
        if self.current_task and self.current_task.is_running:
            self.current_task.resume()
            self.emit_log("Task resumed.")

    def is_task_running(self) -> bool:
        """Returns True if a task is currently executing."""
        return bool(self.current_task is not None and self.current_task.is_running)

    def get_status_summary(self) -> dict[str, Any]:
        """Provides status dictionary for UI and telemetry reporting."""
        import time

        running = self.is_task_running()
        task = self.current_task
        runs = int(task.runs_completed) if task else 0
        failed = int(getattr(task, "runs_failed", 0) or 0) if task else 0
        started = getattr(task, "started_at", None) if task else None
        elapsed = max(0.0, time.monotonic() - started) if isinstance(started, (int, float)) else 0.0
        statues = int(getattr(task, "platinum_statues_earned", 0) or 0) if task else 0
        total_attempts = runs + failed
        runs_target = getattr(task, "runs_target", None) if task else 0
        target_level = getattr(task, "target_level", None) if task else None
        avg_run = round(elapsed / runs, 1) if runs > 0 and elapsed > 0 else None
        effective_target = (
            runs_target
            if isinstance(runs_target, int) and runs_target > 0
            else target_level
            if isinstance(target_level, int) and target_level > 0
            else None
        )
        eta_seconds: float | None = (
            round(avg_run * (effective_target - runs), 1)
            if avg_run is not None and effective_target is not None and effective_target > runs
            else None
        )
        is_paused_fn = getattr(task, "is_paused", None) if task else None
        paused = bool(is_paused_fn()) if callable(is_paused_fn) else False
        win_streak = int(getattr(task, "win_streak", 0) or 0) if task else 0
        stamina_spent = int(getattr(task, "stamina_spent", 0) or 0) if task else 0
        raw_latency = getattr(
            self.adb, "last_latency_ms", getattr(self.adb, "_last_latency_ms", None)
        )
        latency_ms = float(raw_latency) if isinstance(raw_latency, (int, float)) else None
        raw_last_error = getattr(task, "last_error", None) if task else None
        last_error: str | None = str(raw_last_error) if raw_last_error else None
        current_state = (
            "ERROR"
            if not running and last_error
            else (task.current_state.value if task else "IDLE")
        )
        return {
            "device_serial": self.adb.serial,
            "task_running": running,
            "paused": paused,
            "task_type": type(task).__name__ if running and task else "None",
            "runs_completed": runs,
            "runs_failed": failed,
            "runs_target": runs_target,
            "target_level": target_level,
            "current_state": current_state,
            "last_error": last_error,
            "elapsed_seconds": round(elapsed, 1),
            "avg_run_seconds": avg_run,
            "eta_seconds": eta_seconds,
            "platinum_statues": statues,
            "zeni_per_hour_m": round((statues * 1.5) / (elapsed / 3600.0), 1)
            if statues > 0 and elapsed >= 1.0
            else 0.0,
            "win_rate_pct": round(100.0 * runs / total_attempts, 1) if total_attempts > 0 else None,
            "win_streak": win_streak,
            "stamina_spent": stamina_spent,
            "latency_ms": latency_ms,
            "auto_recover": bool(getattr(task, "auto_recover", True)) if task else True,
            "friend_fallback": bool(getattr(task, "friend_fallback", False)) if task else False,
        }

    def _start_task_thread(self) -> None:
        """Spawns daemon thread for running task loop."""
        import time

        if self.current_task is not None:
            self.current_task.started_at = time.monotonic()
            self.current_task.is_running = True
            self._task_thread = threading.Thread(target=self.current_task.run, daemon=True)
            self._task_thread.start()
