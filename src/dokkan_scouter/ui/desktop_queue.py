"""Queue pipeline, safety config persistence, and window helpers for Desktop Studio."""

from __future__ import annotations

import contextlib
import inspect
import json
import logging
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, is_dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from dokkan_scouter.ai.models.card_models import snap_potential_percentage
from dokkan_scouter.core.system_tools import AppPaths, atomic_write_json

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

type PlatformOS = Literal["darwin", "win32", "linux"]
type RefillPolicy = Literal["meat_only", "no_refill"]
type VideoProfile = Literal["60fps_8m", "60fps_16m", "30fps_4m"]

VALID_QUEUE_MODES: frozenset[str] = frozenset({"eza", "stage", "scan"})
VALID_REFILL_POLICIES: frozenset[str] = frozenset({"meat_only", "no_refill"})
VALID_VIDEO_PROFILES: frozenset[str] = frozenset({"60fps_8m", "60fps_16m", "30fps_4m"})
_DEFAULT_MAX_RUNS = 0
_DEFAULT_WATCHDOG_TIMEOUT_S = 180
_DEFAULT_VIDEO_PROFILE: VideoProfile = "60fps_8m"


def detect_platform_os() -> dict[str, PlatformOS]:
    """Return normalized OS identifier for the desktop frameless titlebar."""
    plat = sys.platform
    if plat == "darwin":
        return {"os": "darwin"}
    if plat == "win32":
        return {"os": "win32"}
    return {"os": "linux"}


@dataclass(slots=True)
class SafetyConfig:
    """Runtime safety and watchdog settings for Automation Studio."""

    stone_guard: bool = True
    max_runs: int = _DEFAULT_MAX_RUNS
    watchdog_timeout_s: int = _DEFAULT_WATCHDOG_TIMEOUT_S
    refill_policy: RefillPolicy = "meat_only"
    stop_on_box_full: bool = True
    auto_pause_on_disconnect: bool = True
    video_profile: VideoProfile = _DEFAULT_VIDEO_PROFILE

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class QueueJob:
    """Single queued automation job entry."""

    id: str
    mode: str
    label: str
    config: dict[str, Any]
    status: str = "pending"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "mode": self.mode,
            "label": self.label,
            "config": dict(self.config),
            "status": self.status,
        }


@dataclass(slots=True)
class QueuePreset:
    """Named snapshot of queued jobs for rapid re-execution."""

    name: str
    jobs: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "jobs": [dict(j) for j in self.jobs]}


def _call_starter(
    starter: Callable[..., dict[str, Any]],
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    """Invoke ``starter`` with full kwargs when it accepts ``**kwargs``, else declared keys."""
    sig = inspect.signature(starter)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return starter(**kwargs)
    accepted = {k: v for k, v in kwargs.items() if k in sig.parameters}
    return starter(**accepted)


def _parse_video_profile(raw: Any) -> VideoProfile | None:
    profile = str(raw or "").strip()
    if profile == "60fps_8m":
        return "60fps_8m"
    if profile == "60fps_16m":
        return "60fps_16m"
    if profile == "30fps_4m":
        return "30fps_4m"
    return None


def _parse_refill_policy(raw: Any) -> RefillPolicy | None:
    policy = str(raw or "").strip()
    if policy == "meat_only":
        return "meat_only"
    if policy == "no_refill":
        return "no_refill"
    return None


def build_start_kwargs(job: QueueJob, safety: SafetyConfig) -> dict[str, Any]:
    """Translate a queued job plus active safety policy into ``start_bot`` kwargs."""
    cfg = job.config
    runs_raw = cfg.get("runs")
    runs_val: int | None = int(runs_raw) if runs_raw not in (None, "", 0) else None
    if runs_val is None and safety.max_runs > 0:
        runs_val = safety.max_runs
    use_meat = bool(cfg.get("use_meat", False))
    if safety.refill_policy == "no_refill":
        use_meat = False
    stop_condition = str(cfg.get("stop_condition", "") or "").strip().lower()
    auto_recover = bool(cfg.get("auto_recover", True))
    max_cards = int(cfg.get("max_cards", 0) or 0)
    if stop_condition == "defeat":
        auto_recover = False
    elif stop_condition == "end_of_box":
        max_cards = 0
    return {
        "task_type": job.mode,
        "target": str(cfg.get("target", "")),
        "use_boost": bool(cfg.get("use_boost", False)),
        "use_meat": use_meat,
        "fresh": bool(cfg.get("fresh", False)),
        "runs": runs_val,
        "filter_ur": bool(cfg.get("filter_ur", False)),
        "filter_lr": bool(cfg.get("filter_lr", False)),
        "difficulty": str(cfg["difficulty"]) if cfg.get("difficulty") else None,
        "max_cards": max_cards,
        "auto_swap_links": bool(cfg.get("auto_swap_links", False)),
        "auto_recover": auto_recover,
        "friend_fallback": bool(cfg.get("friend_fallback", False)),
        "stone_guard": safety.stone_guard,
        "watchdog_timeout_s": safety.watchdog_timeout_s,
        "stop_on_box_full": safety.stop_on_box_full,
        "auto_pause_on_disconnect": safety.auto_pause_on_disconnect,
    }


def window_control(window: Any, action: str, *, is_maximized: bool = False) -> tuple[bool, bool]:
    """Execute a safe frameless window control; no-op when ``window`` is None.

    Returns ``(ok, next_is_maximized)``.
    """
    if window is None:
        return True, is_maximized
    if action == "minimize":
        fn = getattr(window, "minimize", None)
        if callable(fn):
            fn()
        return True, False
    if action == "toggle_maximize":
        fn = getattr(window, "toggle_fullscreen", None)
        if callable(fn):
            fn()
        return True, not is_maximized
    if action == "close":
        fn = getattr(window, "destroy", None)
        if callable(fn):
            fn()
        return True, is_maximized
    return False, is_maximized


class QueueManager:
    """Multi-job queue pipeline and atomically persisted safety/preset controller."""

    def __init__(self, state_path: str | None = None) -> None:
        self._state_path: str = (
            state_path if state_path is not None else AppPaths.get_studio_state_path()
        )
        self._jobs: list[QueueJob] = []
        self._presets: list[QueuePreset] = []
        self._active_index: int | None = None
        self._running: bool = False
        self._safety = SafetyConfig()
        self._load_state()

    def _load_state(self) -> None:
        """Load persisted safety config and presets, tolerating missing or corrupt files."""
        path = Path(self._state_path)
        if not path.is_file():
            return
        try:
            raw: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.debug("Ignoring unreadable studio_state.json at %s: %s", path, exc)
            return
        if not isinstance(raw, dict):
            logger.debug("Ignoring non-object studio_state.json at %s", path)
            return
        raw_dict = cast("dict[str, Any]", raw)
        raw_safety = raw_dict.get("safety")
        if isinstance(raw_safety, dict):
            self._apply_safety_fields_best_effort(cast("dict[str, Any]", raw_safety))
        raw_presets = raw_dict.get("presets")
        if isinstance(raw_presets, list):
            loaded_presets: list[QueuePreset] = []
            for entry in cast("list[Any]", raw_presets):
                if not isinstance(entry, dict):
                    continue
                entry_dict = cast("dict[str, Any]", entry)
                name = str(entry_dict.get("name", "") or "").strip()
                jobs_raw = entry_dict.get("jobs")
                if not name or not isinstance(jobs_raw, list):
                    continue
                clean_jobs = [
                    dict(cast("dict[str, Any]", j))
                    for j in cast("list[Any]", jobs_raw)
                    if isinstance(j, dict)
                ]
                loaded_presets.append(QueuePreset(name=name, jobs=clean_jobs))
            self._presets = loaded_presets

    def _apply_safety_fields_best_effort(self, payload: dict[str, Any]) -> None:
        """Apply only valid safety fields when hydrating from disk."""
        if "stone_guard" in payload:
            self._safety.stone_guard = bool(payload["stone_guard"])
        if "stop_on_box_full" in payload:
            self._safety.stop_on_box_full = bool(payload["stop_on_box_full"])
        if "auto_pause_on_disconnect" in payload:
            self._safety.auto_pause_on_disconnect = bool(payload["auto_pause_on_disconnect"])
        if "max_runs" in payload:
            try:
                max_runs = int(payload["max_runs"])
            except (ValueError, TypeError):
                max_runs = -1
            if max_runs >= 0:
                self._safety.max_runs = max_runs
        if "watchdog_timeout_s" in payload:
            try:
                timeout_s = int(payload["watchdog_timeout_s"])
            except (ValueError, TypeError):
                timeout_s = -1
            if timeout_s >= 0:
                self._safety.watchdog_timeout_s = timeout_s
        if "refill_policy" in payload:
            parsed_policy = _parse_refill_policy(payload["refill_policy"])
            if parsed_policy is not None:
                self._safety.refill_policy = parsed_policy
        if "video_profile" in payload:
            parsed_profile = _parse_video_profile(payload["video_profile"])
            if parsed_profile is not None:
                self._safety.video_profile = parsed_profile

    def _save_state(self) -> None:
        """Atomically persist safety config and presets to ``studio_state.json``."""
        payload = {
            "safety": self._safety.to_dict(),
            "presets": [preset.to_dict() for preset in self._presets],
        }
        try:
            atomic_write_json(self._state_path, payload)
        except OSError as exc:
            logger.debug("Failed to persist studio_state.json to %s: %s", self._state_path, exc)

    def _launch_job(
        self, idx: int, starter: Callable[..., dict[str, Any]]
    ) -> tuple[bool, QueueJob, dict[str, Any]]:
        job = self._jobs[idx]
        kwargs = build_start_kwargs(job, self._safety)
        result = _call_starter(starter, kwargs)
        ok = bool(result.get("ok"))
        if ok:
            job.status = "running"
            self._active_index = idx
            self._running = True
        else:
            job.status = "error"
            self._active_index = None
            self._running = False
        return ok, job, result

    def get_state(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of queue state and saved presets."""
        active_job_id: str | None = None
        if self._active_index is not None and 0 <= self._active_index < len(self._jobs):
            active_job_id = self._jobs[self._active_index].id
        return {
            "jobs": [job.to_dict() for job in self._jobs],
            "active_index": self._active_index,
            "active_job_id": active_job_id,
            "running": self._running,
            "presets": [preset.to_dict() for preset in self._presets],
        }

    def add_job(
        self, mode: str, label: str, config: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Append a validated job to the queue."""
        norm_mode = str(mode or "").strip().lower()
        if norm_mode not in VALID_QUEUE_MODES:
            return {"ok": False, "error": f"Unsupported queue mode: {mode}", **self.get_state()}
        clean_label = str(label or norm_mode.upper()).strip() or norm_mode.upper()
        job = QueueJob(
            id=uuid.uuid4().hex[:8],
            mode=norm_mode,
            label=clean_label,
            config=dict(config) if isinstance(config, dict) else {},
        )
        self._jobs.append(job)
        return {"ok": True, "job": job.to_dict(), **self.get_state()}

    def remove_job(self, job_id: str) -> dict[str, Any]:
        """Remove a job by ID and adjust active index safely."""
        target_id = str(job_id or "")
        idx = next((i for i, j in enumerate(self._jobs) if j.id == target_id), None)
        if idx is None:
            return {"ok": False, "error": f"Queue job not found: {target_id}", **self.get_state()}
        del self._jobs[idx]
        if self._active_index is not None:
            if not self._jobs:
                self._active_index = None
                self._running = False
            elif idx < self._active_index:
                self._active_index -= 1
            elif idx == self._active_index:
                self._active_index = None
                self._running = False
        return {"ok": True, **self.get_state()}

    def reorder_jobs(self, job_ids: list[str]) -> dict[str, Any]:
        """Reorder queued jobs to match ``job_ids``; unknown IDs are ignored."""
        by_id = {j.id: j for j in self._jobs}
        reordered: list[QueueJob] = []
        seen: set[str] = set()
        for raw_id in job_ids:
            jid = str(raw_id)
            if jid in by_id and jid not in seen:
                reordered.append(by_id[jid])
                seen.add(jid)
        reordered.extend(j for j in self._jobs if j.id not in seen)
        active_id = (
            self._jobs[self._active_index].id
            if self._active_index is not None and 0 <= self._active_index < len(self._jobs)
            else None
        )
        self._jobs = reordered
        if active_id is not None:
            self._active_index = next(
                (i for i, j in enumerate(self._jobs) if j.id == active_id), None
            )
        return {"ok": True, **self.get_state()}

    def clear(self) -> dict[str, Any]:
        """Clear all queued jobs and reset sequential execution tracking."""
        self._jobs.clear()
        self._active_index = None
        self._running = False
        return {"ok": True, **self.get_state()}

    def start(self, starter: Callable[..., dict[str, Any]]) -> dict[str, Any]:
        """Start the first pending job sequentially via ``starter``."""
        if not self._jobs:
            return {"ok": False, "error": "Queue is empty", **self.get_state()}
        first_idx = next((i for i, j in enumerate(self._jobs) if j.status != "done"), 0)
        ok, job, result = self._launch_job(first_idx, starter)
        return {
            "ok": ok,
            "started_job": job.to_dict(),
            "bot_result": result,
            **({"error": result["error"]} if not ok and "error" in result else {}),
            **self.get_state(),
        }

    def start_job(self, job_id: str, starter: Callable[..., dict[str, Any]]) -> dict[str, Any]:
        """Start a specific queued job by ID via ``starter``."""
        target_id = str(job_id or "")
        idx = next((i for i, j in enumerate(self._jobs) if j.id == target_id), None)
        if idx is None:
            return {"ok": False, "error": f"Queue job not found: {target_id}", **self.get_state()}
        ok, job, result = self._launch_job(idx, starter)
        return {
            "ok": ok,
            "started_job": job.to_dict(),
            "bot_result": result,
            **({"error": result["error"]} if not ok and "error" in result else {}),
            **self.get_state(),
        }

    def save_preset(self, name: str) -> dict[str, Any]:
        """Save (or overwrite by name) the current queue as a persisted preset."""
        clean_name = str(name or "").strip()
        if not clean_name:
            return {"ok": False, "error": "Preset name is required", **self.get_state()}
        snapshot = [j.to_dict() for j in self._jobs]
        existing = next((p for p in self._presets if p.name == clean_name), None)
        if existing is not None:
            existing.jobs = snapshot
            preset = existing
        else:
            preset = QueuePreset(name=clean_name, jobs=snapshot)
            self._presets.append(preset)
        self._save_state()
        return {"ok": True, "preset": preset.to_dict(), **self.get_state()}

    def load_preset(self, name: str) -> dict[str, Any]:
        """Replace the current queue with jobs cloned from a saved preset."""
        clean_name = str(name or "").strip()
        preset = next((p for p in self._presets if p.name == clean_name), None)
        if preset is None:
            return {"ok": False, "error": f"Preset not found: {clean_name}", **self.get_state()}
        self._jobs = [
            QueueJob(
                id=uuid.uuid4().hex[:8],
                mode=str(j.get("mode", "stage")),
                label=str(j.get("label", "Job")),
                config=dict(j.get("config") or {}),
                status="pending",
            )
            for j in preset.jobs
            if str(j.get("mode", "")).lower() in VALID_QUEUE_MODES
        ]
        self._active_index = None
        self._running = False
        return {"ok": True, "loaded_preset": clean_name, **self.get_state()}

    def delete_preset(self, name: str) -> dict[str, Any]:
        """Delete a saved preset by name and persist updated state."""
        clean_name = str(name or "").strip()
        idx = next((i for i, p in enumerate(self._presets) if p.name == clean_name), None)
        if idx is None:
            return {"ok": False, "error": f"Preset not found: {clean_name}", **self.get_state()}
        del self._presets[idx]
        self._save_state()
        return {"ok": True, **self.get_state()}

    def advance(
        self,
        starter: Callable[..., dict[str, Any]],
        *,
        success: bool = True,
        auto_advance: bool = True,
    ) -> dict[str, Any]:
        """Mark the active job finished and optionally start the next pending job."""
        if self._active_index is not None and 0 <= self._active_index < len(self._jobs):
            self._jobs[self._active_index].status = "done" if success else "error"
        self._running = False
        if not auto_advance or not success:
            self._active_index = None
            return {"ok": True, "advanced": False, **self.get_state()}
        next_idx = next(
            (i for i, j in enumerate(self._jobs) if j.status == "pending"),
            None,
        )
        if next_idx is None:
            self._active_index = None
            return {"ok": True, "advanced": False, **self.get_state()}
        started_ok, job, result = self._launch_job(next_idx, starter)
        return {
            "ok": started_ok,
            "advanced": started_ok,
            "started_job": job.to_dict(),
            "bot_result": result,
            **({"error": result["error"]} if not started_ok and "error" in result else {}),
            **self.get_state(),
        }

    def get_safety_config(self) -> dict[str, Any]:
        """Return a copy of the active safety and telemetry configuration."""
        return {"ok": True, "config": self._safety.to_dict()}

    def update_safety_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate, apply, and persist partial updates to the safety configuration."""
        next_cfg = replace(self._safety)
        if "stone_guard" in payload:
            next_cfg.stone_guard = bool(payload["stone_guard"])
        if "stop_on_box_full" in payload:
            next_cfg.stop_on_box_full = bool(payload["stop_on_box_full"])
        if "auto_pause_on_disconnect" in payload:
            next_cfg.auto_pause_on_disconnect = bool(payload["auto_pause_on_disconnect"])
        if "max_runs" in payload:
            try:
                max_runs = int(payload["max_runs"])
            except (ValueError, TypeError):
                return {"ok": False, "error": "max_runs must be an integer"}
            if max_runs < 0:
                return {"ok": False, "error": "max_runs must be >= 0"}
            next_cfg.max_runs = max_runs
        if "watchdog_timeout_s" in payload:
            try:
                timeout_s = int(payload["watchdog_timeout_s"])
            except (ValueError, TypeError):
                return {"ok": False, "error": "watchdog_timeout_s must be an integer"}
            if timeout_s < 0:
                return {"ok": False, "error": "watchdog_timeout_s must be >= 0"}
            next_cfg.watchdog_timeout_s = timeout_s
        if "refill_policy" in payload:
            parsed_policy = _parse_refill_policy(payload["refill_policy"])
            if parsed_policy is None:
                return {
                    "ok": False,
                    "error": f"refill_policy must be one of {sorted(VALID_REFILL_POLICIES)}",
                }
            next_cfg.refill_policy = parsed_policy
        if "video_profile" in payload:
            parsed_profile = _parse_video_profile(payload["video_profile"])
            if parsed_profile is None:
                return {
                    "ok": False,
                    "error": f"video_profile must be one of {sorted(VALID_VIDEO_PROFILES)}",
                }
            next_cfg.video_profile = parsed_profile
        self._safety = next_cfg
        self._save_state()
        return {"ok": True, "config": self._safety.to_dict()}

    def build_diagnostics_bundle(
        self,
        *,
        version: str,
        environment: dict[str, Any],
        telemetry: dict[str, Any],
    ) -> dict[str, Any]:
        """Assemble a JSON-serializable diagnostics bundle."""
        platform_info = detect_platform_os()
        with contextlib.suppress(Exception):
            return {
                "ok": True,
                "version": version,
                "platform": platform_info,
                "environment": environment,
                "telemetry": telemetry,
                "safety": self._safety.to_dict(),
                "queue": self.get_state(),
            }
        return {"ok": False, "error": "Failed to build diagnostics bundle"}


def normalize_doctor_report(raw_report: dict[str, Any]) -> dict[str, Any]:
    """Attach flat ``adb_ok``/``adb_version``/``scrcpy_ok``/``scrcpy_version`` keys."""
    report = dict(raw_report)

    def _short_ver(raw: Any) -> str:
        text = str(raw or "").strip()
        m = re.search(r"\d+(?:\.\d+)+", text)
        return m.group(0) if m else text

    for prefix in ("adb", "scrcpy"):
        info = report.get(prefix)
        if isinstance(info, dict):
            info_dict = cast("dict[str, Any]", info)
            found = bool(info_dict.get("found"))
            report[f"{prefix}_ok"] = found
            report[f"{prefix}_version"] = _short_ver(info_dict.get("version")) if found else ""
    return report


def run_adb_quick_action(
    action: str, adb: Any, base_dir: str, save_shot_fn: Callable[[str], Any]
) -> dict[str, Any]:
    """Dispatch quick ADB diagnostic actions."""
    try:
        if action == "restart_adb":
            msg = str(adb.restart_server())
        elif action == "wake_screen":
            msg = str(adb.wake_screen())
        elif action == "tap_center":
            msg = str(adb.tap_center())
        elif action == "save_snapshot":
            out_dir = os.path.join(base_dir, "snapshots")
            os.makedirs(out_dir, exist_ok=True)
            out_path = os.path.join(out_dir, f"dokkan_snap_{int(time.time())}.png")
            save_shot_fn(out_path)
            msg = f"Saved snapshot: {out_path}"
        else:
            return {"ok": False, "error": f"Unknown ADB action: {action}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    else:
        return {"ok": True, "message": msg}


def apply_potential_overrides(pool: list[Any], potential_map: dict[int, int]) -> list[Any]:
    """Apply Hidden Potential overrides onto dataclass card entries."""
    if not potential_map:
        return pool
    updated: list[Any] = []
    for c in pool:
        cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
        override = potential_map.get(cid)
        if override is not None and is_dataclass(c) and not isinstance(c, type):
            snapped = max(55, snap_potential_percentage(override))
            updated.append(
                replace(cast("Any", c), potential_percent=snapped, is_rainbow=snapped >= 100)
            )
        else:
            updated.append(c)
    return updated
