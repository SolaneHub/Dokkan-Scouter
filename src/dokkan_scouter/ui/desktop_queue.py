"""Pure in-memory queue pipeline, safety config, and window helpers for Desktop Studio."""

from __future__ import annotations

import contextlib
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, is_dataclass, replace
from typing import TYPE_CHECKING, Any, Literal, cast

from dokkan_scouter.ai.models.card_models import snap_potential_percentage
from dokkan_scouter.core.storage.box_store import sync_owned_cards_into_box
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.ui.desktop_serializers import serialize_card, serialize_excluded

if TYPE_CHECKING:
    from collections.abc import Callable

    from dokkan_scouter.core.storage.ownership_store import OwnershipStore

type PlatformOS = Literal["darwin", "win32", "linux"]
type RefillPolicy = Literal["meat_only", "no_refill"]

VALID_QUEUE_MODES: frozenset[str] = frozenset({"eza", "stage", "scan"})
VALID_REFILL_POLICIES: frozenset[str] = frozenset({"meat_only", "no_refill"})
_DEFAULT_MAX_RUNS = 0
_DEFAULT_WATCHDOG_TIMEOUT_S = 180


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
        "max_cards": int(cfg.get("max_cards", 0) or 0),
        "auto_swap_links": bool(cfg.get("auto_swap_links", False)),
        "auto_recover": bool(cfg.get("auto_recover", True)),
        "friend_fallback": bool(cfg.get("friend_fallback", False)),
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
    """In-memory multi-job queue pipeline and safety configuration controller."""

    def __init__(self) -> None:
        self._jobs: list[QueueJob] = []
        self._presets: list[QueuePreset] = []
        self._active_index: int | None = None
        self._running: bool = False
        self._safety = SafetyConfig()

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
        job = self._jobs[first_idx]
        kwargs = build_start_kwargs(job, self._safety)
        result = starter(**kwargs)
        ok = bool(result.get("ok"))
        if ok:
            job.status = "running"
            self._active_index = first_idx
            self._running = True
        else:
            job.status = "error"
            self._active_index = None
            self._running = False
        return {
            "ok": ok,
            "started_job": job.to_dict(),
            "bot_result": result,
            **({"error": result["error"]} if not ok and "error" in result else {}),
            **self.get_state(),
        }

    def save_preset(self, name: str) -> dict[str, Any]:
        """Save (or overwrite by name) the current queue as an in-memory preset."""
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
        """Delete a saved preset by name."""
        clean_name = str(name or "").strip()
        idx = next((i for i, p in enumerate(self._presets) if p.name == clean_name), None)
        if idx is None:
            return {"ok": False, "error": f"Preset not found: {clean_name}", **self.get_state()}
        del self._presets[idx]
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
        job = self._jobs[next_idx]
        kwargs = build_start_kwargs(job, self._safety)
        result = starter(**kwargs)
        started_ok = bool(result.get("ok"))
        if started_ok:
            job.status = "running"
            self._active_index = next_idx
            self._running = True
        else:
            job.status = "error"
            self._active_index = None
            self._running = False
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
        """Validate and apply partial updates to the safety configuration."""
        if "stone_guard" in payload:
            self._safety.stone_guard = bool(payload["stone_guard"])
        if "max_runs" in payload:
            try:
                max_runs = int(payload["max_runs"])
            except (ValueError, TypeError):
                return {"ok": False, "error": "max_runs must be an integer"}
            if max_runs < 0:
                return {"ok": False, "error": "max_runs must be >= 0"}
            self._safety.max_runs = max_runs
        if "watchdog_timeout_s" in payload:
            try:
                timeout_s = int(payload["watchdog_timeout_s"])
            except (ValueError, TypeError):
                return {"ok": False, "error": "watchdog_timeout_s must be an integer"}
            if timeout_s < 0:
                return {"ok": False, "error": "watchdog_timeout_s must be >= 0"}
            self._safety.watchdog_timeout_s = timeout_s
        if "refill_policy" in payload:
            policy = str(payload["refill_policy"] or "").strip()
            if policy not in VALID_REFILL_POLICIES:
                return {
                    "ok": False,
                    "error": f"refill_policy must be one of {sorted(VALID_REFILL_POLICIES)}",
                }
            self._safety.refill_policy = "meat_only" if policy == "meat_only" else "no_refill"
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


def merge_box_catalog(
    pool_cards: list[Any],
    cards_out: list[dict[str, Any]],
    excluded: set[int],
    pot_map: dict[int, int],
    *,
    serialize_card_fn: Callable[..., dict[str, Any]],
    resolve_tier_fn: Callable[[Any], tuple[bool, str | None]],
    dokkandb: Any,
) -> list[dict[str, Any]]:
    """Filter TUR+/LR catalog entries minus excluded IDs and merge scanned cards."""
    get_card_fn = getattr(dokkandb, "get_card", None)
    catalog_cards: list[dict[str, Any]] = []
    cat_seen: set[int] = set()
    with contextlib.suppress(Exception):
        for c in pool_cards:
            cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
            if cid > 0 and cid not in excluded and cid not in cat_seen:
                keep, tier_lbl = resolve_tier_fn(c)
                if not keep:
                    continue
                cat_seen.add(cid)
                payload = serialize_card_fn(c, potential_override=pot_map.get(cid))
                if tier_lbl is not None:
                    payload["rarity"] = tier_lbl
                catalog_cards.append(payload)
    for sc in cards_out:
        scid = int(sc.get("card_id", 0) or 0)
        if scid > 0 and scid not in excluded and scid not in cat_seen:
            sc_rar = str(sc.get("rarity") or "").upper()
            if sc_rar == "SSR":
                continue
            entry = sc
            if sc_rar == "UR" and callable(get_card_fn):
                raw_sc: Any = None
                with contextlib.suppress(Exception):
                    raw_sc = get_card_fn(scid, cache_only=True)
                if isinstance(raw_sc, dict):
                    raw_dict = cast("dict[str, Any]", raw_sc)
                    lv_sc = int(raw_dict.get("lv_max") or 0)
                    if 0 < lv_sc < 120:
                        continue
                    if lv_sc >= 120:
                        entry = {**sc, "rarity": "TUR"}
            cat_seen.add(scid)
            catalog_cards.append(entry)
    catalog_cards.sort(key=lambda c: int(c.get("card_id", 0) or 0), reverse=True)
    return catalog_cards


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


def card_to_box_entry(
    cid: int,
    card: Any | None,
    pot: int,
    *,
    meta_cache: dict[int, tuple[str, str, str, str]],
    name_cache: dict[int, tuple[str, str]],
) -> dict[str, Any]:
    """Convert a card object (or cached metadata) into a user_box.json dict."""
    norm = max(55, snap_potential_percentage(pot))
    if card is not None and callable(getattr(card, "to_dict", None)):
        entry = dict(cast("dict[str, Any]", card.to_dict()))
        entry["id"] = cid
        entry["potential_percent"] = norm
        entry["is_rainbow"] = norm >= 100
        return entry
    meta = meta_cache.get(cid)
    cached = name_cache.get(cid)
    return {
        "id": cid,
        "name": meta[0] if meta else (cached[0] if cached else f"Card #{cid}"),
        "potential_percent": norm,
        "is_rainbow": norm >= 100,
    }


def sync_ids_to_box(
    card_ids: list[int],
    store: OwnershipStore,
    *,
    get_catalog_pool_fn: Callable[[], list[Any]],
    meta_cache: dict[int, tuple[str, str, str, str]],
    name_cache: dict[int, tuple[str, str]],
) -> None:
    """Persist owned card IDs into user_box.json using catalog metadata when available."""
    if not card_ids:
        return
    by_id: dict[int, Any] = {}
    with contextlib.suppress(Exception):
        for c in get_catalog_pool_fn():
            cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
            if cid > 0:
                by_id[cid] = c
    entries = [
        card_to_box_entry(
            cid,
            by_id.get(cid),
            store.get_potential(cid) or 55,
            meta_cache=meta_cache,
            name_cache=name_cache,
        )
        for cid in card_ids
        if cid > 0
    ]
    if entries:
        with contextlib.suppress(OSError, ValueError, TypeError):
            sync_owned_cards_into_box(entries, path=AppPaths.get_user_box_path())


def serialize_owned_cards(
    store: OwnershipStore,
    *,
    get_catalog_pool_fn: Callable[[], list[Any]],
    meta_cache: dict[int, tuple[str, str, str, str]],
    name_cache: dict[int, tuple[str, str]],
) -> list[dict[str, Any]]:
    """Serialize owned card IDs enriched with catalog stats and potential overrides."""
    if not store.owned_ids:
        return []
    by_id: dict[int, Any] = {}
    with contextlib.suppress(Exception):
        for c in get_catalog_pool_fn():
            cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
            if cid > 0:
                by_id[cid] = c
    pot_map = store.potential_map
    out: list[dict[str, Any]] = []
    for cid in sorted(store.owned_ids, reverse=True):
        override = pot_map.get(cid)
        card = by_id.get(cid)
        if card is not None:
            applied = apply_potential_overrides([card], pot_map)[0]
            out.append(serialize_card(applied, potential_override=override))
        else:
            meta = meta_cache.get(cid)
            cached = name_cache.get(cid)
            pct = override if override is not None else 55
            fallback = serialize_excluded([cid], meta_cache, name_cache)[0]
            fallback.update(
                {
                    "name": meta[0] if meta else (cached[0] if cached else f"Card #{cid}"),
                    "subtitle": "",
                    "is_rainbow": pct >= 100,
                    "potential_percent": pct,
                    "leader_skill": "-",
                    "passive_summary": "-",
                    "links": [],
                    "kit_tags": [],
                }
            )
            out.append(fallback)
    return out


def resolve_box_card_tier(card: Any, dokkandb: Any) -> tuple[bool, str | None]:
    """Return `(is_tur_or_above, rarity_label_override)` using cached DokkanDB `lv_max`."""
    rar = int(getattr(card, "rarity", 0) or 0)
    if rar >= 5:
        return True, "LR"
    if 0 < rar < 4:
        return False, None
    cid = int(getattr(card, "card_id", getattr(card, "id", 0)) or 0)
    raw: dict[str, Any] | None = None
    if cid > 0 and hasattr(dokkandb, "get_card"):
        with contextlib.suppress(Exception):
            raw = dokkandb.get_card(cid, cache_only=True)
    if isinstance(raw, dict):
        lv_max = int(raw.get("lv_max") or 0)
        if 0 < lv_max < 120:
            return False, None
        if lv_max >= 120:
            return True, "TUR"
    return True, None


def build_box_overview(
    *,
    store: OwnershipStore,
    load_user_box_fn: Callable[[], list[Any]],
    get_catalog_pool_fn: Callable[[], list[Any]],
    serialize_owned_fn: Callable[[OwnershipStore], list[dict[str, Any]]],
    serialize_excluded_fn: Callable[[], list[dict[str, Any]]],
    dokkandb: Any,
) -> dict[str, Any]:
    """Build the full box overview payload for Desktop Studio."""
    pot_map = store.potential_map
    excluded = store.excluded_ids
    cards_out: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    if os.path.exists(AppPaths.get_user_box_path()):
        with contextlib.suppress(Exception):
            for c in load_user_box_fn():
                cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                if cid > 0 and cid not in seen_ids:
                    seen_ids.add(cid)
                    cards_out.append(serialize_card(c, potential_override=pot_map.get(cid)))
    owned_cards = serialize_owned_fn(store)
    for oc in owned_cards:
        ocid = int(oc.get("card_id", 0) or 0)
        if ocid > 0 and ocid not in seen_ids:
            seen_ids.add(ocid)
            cards_out.append(oc)
    cards_out.sort(key=lambda c: int(c.get("card_id", 0) or 0), reverse=True)

    pool_cards: list[Any] = []
    with contextlib.suppress(Exception):
        pool_cards = get_catalog_pool_fn()
    catalog_cards = merge_box_catalog(
        pool_cards,
        cards_out,
        excluded,
        pot_map,
        serialize_card_fn=serialize_card,
        resolve_tier_fn=lambda card: resolve_box_card_tier(card, dokkandb),
        dokkandb=dokkandb,
    )

    lr_count = sum(1 for c in catalog_cards if str(c.get("rarity") or "").upper() == "LR")
    rbw_count = sum(
        1
        for c in catalog_cards
        if bool(c.get("is_rainbow")) or int(c.get("potential_percent") or 0) >= 100
    )
    return {
        "user_box_count": len(cards_out),
        "scanned_cards": cards_out,
        "catalog_count": len(catalog_cards),
        "catalog_cards": catalog_cards,
        "lr_count": lr_count,
        "ur_count": max(0, len(catalog_cards) - lr_count),
        "rainbow_count": rbw_count,
        "owned_count": len(store.owned_ids),
        "owned_cards": owned_cards,
        "potential_map": {str(k): v for k, v in pot_map.items()},
        "excluded_cards": serialize_excluded_fn(),
    }
