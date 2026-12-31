"""PyWebView desktop bridge exposing real DokkanDB, AI solver, and BotEngine controls."""

from __future__ import annotations

import contextlib
import os
import threading
from collections import deque
from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter import __version__
from dokkan_scouter.ai.combat.rotations import build_dynamic_rotation_shifts
from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.solver.mission_solver import (
    ChallengeMission,
    MissionBatch,
    MissionBundler,
    MissionParser,
)
from dokkan_scouter.core.catalogs import load_catalog_pool
from dokkan_scouter.core.storage.ownership_store import OwnershipStore
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.ui.desktop_device import DesktopDeviceService
from dokkan_scouter.ui.desktop_queue import (
    QueueManager,
    apply_potential_overrides,
    detect_platform_os,
    window_control,
)
from dokkan_scouter.ui.desktop_serializers import (
    build_boss_stage,
    build_solve_error_payload,
    card_rarity_label,
    card_type_code,
    card_type_color,
    check_threat_coverage,
    collect_unconfirmed_cards,
    extract_boss_threats,
    extract_mission_category_ids,
    extract_mission_category_names,
    pack_team_slot,
    serialize_card,
    serialize_events,
    serialize_excluded,
    serialize_mission_batches,
    serialize_missions,
)
from dokkan_scouter.ui.desktop_tactical import (
    build_bench_shortlist,
    build_loadout,
    build_phase_telemetry,
    build_stage_meta,
    build_tactical_notes,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from dokkan_scouter.core.bot_engine import BotEngineProtocol


class DesktopScouterApi:
    """JS-callable API exposed inside PyWebView window."""

    def __init__(
        self,
        engine: BotEngineProtocol,
        *,
        studio_state_path: str | None = None,
        platform_provider: Callable[[], dict[str, Any]] | None = None,
        device_service: DesktopDeviceService | None = None,
    ) -> None:
        self._engine = engine
        self._catalog_cache: list[Any] | None = None
        self._category_pool_cache: dict[
            tuple[tuple[int, ...], tuple[str, ...], bool], list[Any]
        ] = {}
        self._category_hydrating: set[tuple[tuple[int, ...], tuple[str, ...], bool]] = set()
        self._extra_cards_cache: dict[int, Any] = {}
        self._catalog_warming: bool = False
        self._catalog_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._solver_lock = threading.Lock()
        self._card_name_cache: dict[int, tuple[str, str]] = {}
        self._card_meta_cache: dict[int, tuple[str, str, str, str]] = {}
        self._mission_cache: dict[tuple[int, int], list[ChallengeMission]] = {}
        self._logs: deque[str] = deque(maxlen=60)
        self._window: Any = None
        self._window_maximized: bool = False
        self._queue = QueueManager(state_path=studio_state_path)
        self._platform_provider: Callable[[], dict[str, Any]] = (
            platform_provider if platform_provider is not None else detect_platform_os
        )
        self._device = (
            device_service
            if device_service is not None
            else DesktopDeviceService(engine=engine, queue=self._queue)
        )
        with contextlib.suppress(Exception):
            self._engine.register_log_callback(self._on_log)

    def attach_window(self, window: Any) -> None:
        """Bind the active PyWebView window instance for custom frameless titlebar controls."""
        self._window = window

    def window_minimize(self) -> dict[str, Any]:
        """Minimize the native window (no-op when detached in tests)."""
        ok, self._window_maximized = window_control(
            self._window, "minimize", is_maximized=self._window_maximized
        )
        return {"ok": ok}

    def window_toggle_maximize(self) -> dict[str, Any]:
        """Toggle fullscreen/maximized state on the native window (no-op when detached)."""
        ok, self._window_maximized = window_control(
            self._window, "toggle_maximize", is_maximized=self._window_maximized
        )
        return {"ok": ok, "maximized": self._window_maximized}

    def window_close(self) -> dict[str, Any]:
        """Destroy the native window (no-op when detached in tests)."""
        ok, self._window_maximized = window_control(
            self._window, "close", is_maximized=self._window_maximized
        )
        return {"ok": ok}

    def get_platform_info(self) -> dict[str, str]:
        """Return normalized host OS identifier (`darwin`, `win32`, or `linux`)."""
        return dict(self._platform_provider())

    def get_queue_state(self) -> dict[str, Any]:
        """Return current in-memory queue jobs, active index, and saved presets."""
        return self._queue.get_state()

    def add_queue_job(
        self, mode: str, label: str, config: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Append a validated job to the in-memory Automation Studio queue."""
        return self._queue.add_job(mode, label, config)

    def remove_queue_job(self, job_id: str) -> dict[str, Any]:
        """Remove a job from the in-memory queue by job ID."""
        return self._queue.remove_job(job_id)

    def reorder_queue_jobs(self, job_ids: list[str]) -> dict[str, Any]:
        """Reorder in-memory queue jobs to match ``job_ids``."""
        return self._queue.reorder_jobs(job_ids)

    def clear_queue(self) -> dict[str, Any]:
        """Remove all jobs and reset sequential queue tracking."""
        return self._queue.clear()

    def start_queue(self) -> dict[str, Any]:
        """Start the first pending queue job via ``start_bot`` and track sequential state."""
        return self._queue.start(self.start_bot)

    def start_queue_job(self, job_id: str) -> dict[str, Any]:
        """Start a specific queued job by ID via ``start_bot``."""
        return self._queue.start_job(job_id, self.start_bot)

    def save_queue_preset(self, name: str) -> dict[str, Any]:
        """Save the current queue snapshot as a named in-memory preset."""
        return self._queue.save_preset(name)

    def load_queue_preset(self, name: str) -> dict[str, Any]:
        """Load a saved queue preset into the active queue."""
        return self._queue.load_preset(name)

    def delete_queue_preset(self, name: str) -> dict[str, Any]:
        """Delete a saved queue preset by name."""
        return self._queue.delete_preset(name)

    def advance_queue(self, success: bool = True, auto_advance: bool = True) -> dict[str, Any]:
        """Mark the active queue job finished and optionally start the next pending job."""
        return self._queue.advance(
            self.start_bot,
            success=bool(success),
            auto_advance=bool(auto_advance),
        )

    def get_safety_config(self) -> dict[str, Any]:
        """Return active safety and watchdog settings."""
        return self._queue.get_safety_config()

    def update_safety_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and apply partial updates to safety and watchdog settings."""
        return self._queue.update_safety_config(payload)

    def export_diagnostics_bundle(self) -> dict[str, Any]:
        """Return JSON-serializable bundle of environment, telemetry, and safety config."""
        return self._device.export_diagnostics_bundle()

    def _on_log(self, msg: str) -> None:
        self._logs.append(str(msg))

    def catalog_status(self) -> dict[str, bool]:
        """Return whether the in-memory solver catalog cache is ready or warming up."""
        return {
            "catalog_ready": self._catalog_cache is not None,
            "catalog_warming": self._catalog_warming,
        }

    def warm_catalog_cache(self) -> int:
        """Populate the solver catalog cache eagerly and return loaded card count."""
        return len(self._get_catalog_pool())

    def _get_catalog_pool(self) -> list[Any]:
        cached = self._catalog_cache
        if cached is not None:
            return cached
        with self._catalog_lock:
            if self._catalog_cache is None:
                self._catalog_warming = True
                try:
                    pool = self._engine.load_catalog_pool(self._engine.dokkandb, category_ids=None)
                    name_updates: dict[int, tuple[str, str]] = {}
                    meta_updates: dict[int, tuple[str, str, str, str]] = {}
                    for c in pool:
                        cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                        if cid > 0:
                            name = str(getattr(c, "name", f"Card {cid}") or f"Card {cid}").replace(
                                "\n", " "
                            )
                            color = card_type_color(c)
                            name_updates[cid] = (name, color)
                            meta_updates[cid] = (
                                name,
                                color,
                                card_type_code(c),
                                card_rarity_label(c),
                            )
                    with self._cache_lock:
                        self._card_name_cache.update(name_updates)
                        self._card_meta_cache.update(meta_updates)
                    self._catalog_cache = pool
                finally:
                    self._catalog_warming = False
            return self._catalog_cache

    def _serialize_excluded(self) -> list[dict[str, Any]]:
        store = OwnershipStore()
        return serialize_excluded(
            store.excluded_ids,
            self._card_meta_cache,
            self._card_name_cache,
        )

    @staticmethod
    def _apply_potential_overrides(pool: list[Any], potential_map: dict[int, int]) -> list[Any]:
        return apply_potential_overrides(pool, potential_map)

    def bootstrap(self) -> dict[str, Any]:
        """Returns initial events, ownership state, devices, and bot status."""
        events_raw: list[dict[str, Any]] = []
        with contextlib.suppress(Exception):
            events_raw = self._engine.dokkandb.get_challenge_events(active_only=True) or []
            if not events_raw:
                events_raw = self._engine.dokkandb.get_challenge_events(active_only=False) or []

        events = serialize_events(events_raw)

        devices: list[dict[str, Any]] = []
        with contextlib.suppress(Exception):
            devices = self._engine.list_devices()

        store = OwnershipStore()
        box_ids: set[int] = set(store.owned_ids)
        box_lr_count = 0
        box_rainbow_count = 0
        if os.path.exists(AppPaths.get_user_box_path()):
            with contextlib.suppress(Exception):
                for c in self._engine.load_user_box():
                    cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                    if cid > 0:
                        box_ids.add(cid)
                        if int(getattr(c, "rarity", 0) or 0) >= 5:
                            box_lr_count += 1
                        pot = store.get_potential(cid) or int(
                            getattr(c, "potential_percent", 55) or 55
                        )
                        if bool(getattr(c, "is_rainbow", False)) or pot >= 100:
                            box_rainbow_count += 1
        box_count = len(box_ids)
        has_box = box_count > 0

        return {
            "version": __version__,
            "has_user_box": has_box,
            "user_box_count": box_count,
            "box_lr_count": box_lr_count,
            "box_rainbow_count": box_rainbow_count,
            "dokkandb_synced": bool(events),
            "events": events,
            "excluded_cards": self._serialize_excluded(),
            "owned_count": len(store.owned_ids),
            "devices": devices,
            "bot_status": self._engine.get_status_summary(),
            "bot_running": self._engine.is_task_running(),
            "bot_logs": list(self._logs),
        }

    def get_stage_missions(
        self, event_id: int, event_name: str = "", stage_num: int = 0
    ) -> dict[str, Any]:
        """Fetches, parses, and bundles missions applicable to the selected stage."""
        ev_id = int(event_id)
        s_num = int(stage_num)
        raw_missions: list[dict[str, Any]] = []
        with contextlib.suppress(Exception):
            get_cm = getattr(self._engine.dokkandb, "get_challenge_missions", None)
            if callable(get_cm) and event_name:
                raw_missions = (
                    cast(
                        "list[dict[str, Any]]",
                        get_cm(event_name, stage_num=s_num or None, event_id=ev_id),
                    )
                    or []
                )
            if not raw_missions:
                get_em = getattr(self._engine.dokkandb, "get_event_missions", None)
                if callable(get_em):
                    raw_missions = cast("list[dict[str, Any]]", get_em(ev_id)) or []

        parsed = [MissionParser.parse(m) for m in raw_missions]
        applicable = [m for m in parsed if m.applies_to_stage(s_num or None) and m.is_restricted]
        with self._cache_lock:
            self._mission_cache[(ev_id, s_num)] = applicable

        batches_raw = MissionBundler.bundle_missions(applicable, target_stage=s_num or None)
        return {
            "event_id": ev_id,
            "stage_num": s_num,
            "missions": serialize_missions(applicable),
            "batches": serialize_mission_batches(batches_raw),
        }

    def _build_mission_batch(
        self,
        event_id: int,
        stage_num: int,
        mission_ids: list[int] | None,
        event_name: str = "",
    ) -> MissionBatch | None:
        if not mission_ids:
            return None
        ev_id = int(event_id)
        s_num = int(stage_num)
        wanted = {int(mid) for mid in mission_ids}
        with self._cache_lock:
            cached = list(self._mission_cache.get((ev_id, s_num), ()))
        selected = [m for m in cached if m.id in wanted]
        if not selected:
            # Cold cache or mismatched stage_num: fetch stage missions on demand.
            self.get_stage_missions(ev_id, event_name=event_name, stage_num=s_num)
            with self._cache_lock:
                cached = list(self._mission_cache.get((ev_id, s_num), ()))
            selected = [m for m in cached if m.id in wanted]
        if not selected and s_num != 0:
            self.get_stage_missions(ev_id, event_name=event_name, stage_num=0)
            with self._cache_lock:
                cached = list(self._mission_cache.get((ev_id, 0), ()))
            selected = [m for m in cached if m.id in wanted]
        if not selected:
            return None
        return MissionBundler.create_batch_from_selection(selected)

    def _filter_pool_by_categories(
        self,
        pool: list[Any],
        cat_ids: list[int] | None,
        cat_names: list[str] | None,
    ) -> list[Any]:
        target_ids: set[int] = {int(c) for c in (cat_ids or ())}
        if cat_names:
            resolve_fn = getattr(self._engine.dokkandb, "resolve_category_ids", None)
            if callable(resolve_fn):
                with contextlib.suppress(Exception):
                    resolved = cast("list[Any]", resolve_fn(cat_names))
                    target_ids.update(int(cid) for cid in resolved)
        target_names_lower: set[str] = {n.strip().lower() for n in (cat_names or ()) if n.strip()}
        matched: list[Any] = []
        for card in pool:
            raw_ids = getattr(card, "category_ids", None) or ()
            card_ids = {int(cid) for cid in raw_ids if str(cid).isdigit()}
            if target_ids and (card_ids & target_ids):
                matched.append(card)
                continue
            if target_names_lower:
                raw_names = (
                    getattr(card, "categories", None) or getattr(card, "category_names", None) or ()
                )
                card_names = {str(n).strip().lower() for n in raw_names if n}
                if card_names & target_names_lower:
                    matched.append(card)
        return matched

    def _merge_category_pool(
        self,
        warm_pool: list[Any],
        matched_in_mem: list[Any],
        disk_pool: list[Any],
        *,
        has_partial: bool,
    ) -> list[Any]:
        seen_ids: set[int] = set()
        merged: list[Any] = []
        base_seq = [*matched_in_mem, *disk_pool, *(warm_pool if has_partial else ())]
        for card in base_seq:
            cid = int(getattr(card, "card_id", getattr(card, "id", 0)) or 0)
            if cid > 0 and cid not in seen_ids:
                seen_ids.add(cid)
                merged.append(card)
        return merged if len(merged) >= 6 else warm_pool

    def _start_category_hydration(
        self,
        cache_key: tuple[tuple[int, ...], tuple[str, ...], bool],
        cat_ids: list[int] | None,
        cat_names: list[str] | None,
        warm_pool: list[Any],
        matched_in_mem: list[Any],
        *,
        has_partial: bool,
    ) -> None:
        with self._catalog_lock:
            if cache_key in self._category_pool_cache or cache_key in self._category_hydrating:
                return
            self._category_hydrating.add(cache_key)

        def _worker() -> None:
            try:
                disk_pool = load_catalog_pool(
                    self._engine.dokkandb,
                    category_ids=cat_ids or None,
                    required_category_names=cat_names or None,
                    strict_category_filter=not has_partial,
                    max_uncached_fetches=None,
                )
                if disk_pool:
                    merged = self._merge_category_pool(
                        warm_pool,
                        matched_in_mem,
                        disk_pool,
                        has_partial=has_partial,
                    )
                    with self._catalog_lock:
                        self._category_pool_cache[cache_key] = merged
            finally:
                with self._catalog_lock:
                    self._category_hydrating.discard(cache_key)

        threading.Thread(
            target=_worker,
            name="category-pool-hydrate",
            daemon=True,
        ).start()

    def _resolve_category_pool(
        self,
        cat_ids: list[int] | None,
        cat_names: list[str] | None,
        *,
        has_partial: bool,
    ) -> list[Any]:
        warm_pool = self._get_catalog_pool()
        matched_in_mem = self._filter_pool_by_categories(warm_pool, cat_ids, cat_names)
        cache_key = (
            tuple(sorted(int(c) for c in (cat_ids or ()))),
            tuple(sorted(str(n).strip().lower() for n in (cat_names or ()))),
            bool(has_partial),
        )
        with self._catalog_lock:
            cached_cat = self._category_pool_cache.get(cache_key)
        if cached_cat is not None:
            return cached_cat

        # Read already-cached category cards synchronously (zero network blocking).
        disk_pool = load_catalog_pool(
            self._engine.dokkandb,
            category_ids=cat_ids or None,
            required_category_names=cat_names or None,
            strict_category_filter=not has_partial,
            max_uncached_fetches=0,
        )
        result = self._merge_category_pool(
            warm_pool,
            matched_in_mem,
            disk_pool,
            has_partial=has_partial,
        )
        # Hydrate remaining uncached cards of this category in background to avoid 30s timeouts.
        self._start_category_hydration(
            cache_key,
            cat_ids,
            cat_names,
            warm_pool,
            matched_in_mem,
            has_partial=has_partial,
        )
        return result

    def _hydrate_missing_owned_cards(self, missing_ids: set[int]) -> list[Any]:
        """Hydrates specific missing owned card IDs on demand with an in-memory cache."""
        if not missing_ids:
            return []
        found: list[Any] = []
        to_fetch: list[int] = []
        with self._catalog_lock:
            for cid in sorted(missing_ids):
                if cid in self._extra_cards_cache:
                    cached_card = self._extra_cards_cache[cid]
                    if cached_card is not None:
                        found.append(cached_card)
                else:
                    to_fetch.append(cid)
        if not to_fetch:
            return found

        ddb = self._engine.dokkandb
        get_card = getattr(ddb, "get_card", None)
        if not callable(get_card):
            return found

        fetched_map: dict[int, Any] = {}
        for cid in to_fetch:
            raw: Any = None
            with contextlib.suppress(Exception):
                raw = get_card(cid, region="glb")
            if isinstance(raw, dict):
                card_obj: Any = None
                with contextlib.suppress(Exception):
                    card_obj = DokkanCard.from_dokkandb(cast("dict[str, Any]", raw))
                fetched_map[cid] = card_obj
                if card_obj is not None:
                    found.append(card_obj)
            else:
                fetched_map[cid] = None
        with self._catalog_lock:
            self._extra_cards_cache.update(fetched_map)
        return found

    def _resolve_forced_leader(self, forced_leader_id: int | None, pool: list[Any]) -> Any | None:
        if not forced_leader_id:
            return None
        fid = int(forced_leader_id)
        for card in pool:
            cid = int(getattr(card, "card_id", getattr(card, "id", 0)) or 0)
            if cid == fid:
                return card
        with contextlib.suppress(Exception):
            get_card = getattr(self._engine.dokkandb, "get_card", None)
            if callable(get_card):
                return get_card(fid)
        return None

    def solve_stage(
        self,
        event_id: int,
        stage_id: int,
        difficulty: int,
        stage_name: str,
        event_name: str,
        mode: str = "lazy",
        mission_ids: list[int] | None = None,
        forced_leader_id: int | None = None,
        stage_num: int = 0,
        owned_ids_override: set[int] | None = None,
        excluded_ids_override: set[int] | None = None,
        potential_map_override: dict[int, int] | None = None,
    ) -> dict[str, Any]:
        """Runs the real AI Team Builder solver with optional missions and forced leader."""
        boss_info: dict[str, Any] | None = None
        with contextlib.suppress(Exception):
            boss_info = self._engine.dokkandb.get_stage_boss_info(int(event_id), int(stage_id))

        stage = build_boss_stage(
            boss_info,
            stage_id=int(stage_id),
            event_id=int(event_id),
            stage_name=stage_name,
            event_name=event_name,
            difficulty=int(difficulty),
            dokkandb=self._engine.dokkandb,
        )
        threats = extract_boss_threats(stage)
        stage_meta = build_stage_meta(stage)
        phases = build_phase_telemetry(stage)
        mission_batch = self._build_mission_batch(
            int(event_id), int(stage_num), mission_ids, event_name=event_name
        )
        cat_ids = extract_mission_category_ids(mission_batch)
        cat_names = extract_mission_category_names(mission_batch)

        try:
            if mode == "scanned":
                store_scan = OwnershipStore()
                catalog_pool = self._get_catalog_pool()
                if owned_ids_override is not None:
                    scanned_pool = [
                        c
                        for c in catalog_pool
                        if int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                        in owned_ids_override
                    ]
                    seen_override = {
                        int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) for c in scanned_pool
                    }
                    missing_override = owned_ids_override - seen_override
                    if missing_override:
                        scanned_pool.extend(self._hydrate_missing_owned_cards(missing_override))
                    pot_map_scan = (
                        dict(potential_map_override) if potential_map_override is not None else {}
                    )
                else:
                    scanned_pool = []
                    if os.path.exists(AppPaths.get_user_box_path()):
                        with contextlib.suppress(FileNotFoundError, ValueError):
                            scanned_pool = list(self._engine.load_user_box())
                    seen_ids = {
                        int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) for c in scanned_pool
                    }
                    missing_owned = store_scan.owned_ids - seen_ids
                    if missing_owned:
                        for c in catalog_pool:
                            cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                            if cid in missing_owned:
                                scanned_pool.append(c)
                        still_missing = missing_owned - {
                            int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                            for c in scanned_pool
                        }
                        if still_missing:
                            scanned_pool.extend(self._hydrate_missing_owned_cards(still_missing))
                    pot_map_scan = (
                        dict(potential_map_override)
                        if potential_map_override is not None
                        else store_scan.potential_map
                    )
                excluded_scan: set[int] = (
                    set(excluded_ids_override) if excluded_ids_override is not None else set()
                )
                if excluded_scan:
                    scanned_pool = [
                        c
                        for c in scanned_pool
                        if int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) not in excluded_scan
                    ]
                if not scanned_pool:
                    return build_solve_error_payload(
                        "No scanned or owned cards found. Scan your box or confirm units as owned.",
                        threats,
                        stage_meta,
                        phases,
                        self._serialize_excluded(),
                    )
                candidate_pool = self._apply_potential_overrides(scanned_pool, pot_map_scan)
                friend_pool = catalog_pool or candidate_pool
            else:
                if cat_ids or cat_names:
                    has_partial = bool(
                        mission_batch
                        and any(cnt < 6 for cnt, _ in mission_batch.required_categories)
                    )
                    full_pool = self._resolve_category_pool(
                        cat_ids,
                        cat_names,
                        has_partial=has_partial,
                    )
                else:
                    full_pool = self._get_catalog_pool()
                if mode == "lazy":
                    store_lazy = OwnershipStore()
                    excluded: set[int] = (
                        set(excluded_ids_override)
                        if excluded_ids_override is not None
                        else store_lazy.excluded_ids
                    )
                    pot_map_mode: dict[int, int] = (
                        dict(potential_map_override)
                        if potential_map_override is not None
                        else store_lazy.potential_map
                    )
                else:
                    excluded = (
                        set(excluded_ids_override) if excluded_ids_override is not None else set()
                    )
                    pot_map_mode = (
                        dict(potential_map_override) if potential_map_override is not None else {}
                    )
                candidate_pool = (
                    [
                        c
                        for c in full_pool
                        if int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) not in excluded
                    ]
                    if excluded
                    else full_pool
                )
                if pot_map_mode:
                    candidate_pool = self._apply_potential_overrides(candidate_pool, pot_map_mode)
                friend_pool = full_pool
        except Exception as exc:
            return build_solve_error_payload(
                str(exc), threats, stage_meta, phases, self._serialize_excluded()
            )

        if len(candidate_pool) < 6:
            return build_solve_error_payload(
                "Fewer than 6 units available in the selected pool.",
                threats,
                stage_meta,
                phases,
                self._serialize_excluded(),
            )

        forced_leader = self._resolve_forced_leader(forced_leader_id, friend_pool)
        if mode == "lazy":
            effective_excluded: set[int] | None = (
                set(excluded_ids_override)
                if excluded_ids_override is not None
                else OwnershipStore().excluded_ids
            )
        else:
            effective_excluded = (
                set(excluded_ids_override) if excluded_ids_override is not None else None
            )
        try:
            with self._solver_lock:
                rec, shortlist = self._engine.team_builder.select_best_team_for_boss(
                    candidate_pool=candidate_pool,
                    boss_stage=stage,
                    forced_leader=forced_leader,
                    mission_batch=mission_batch,
                    excluded_ids=effective_excluded,
                    friend_pool=friend_pool,
                )
        except Exception as exc:
            return build_solve_error_payload(
                str(exc), threats, stage_meta, phases, self._serialize_excluded()
            )

        all_team_cards = [
            rec.rotation_a.slot1,
            rec.rotation_a.slot2,
            rec.rotation_b.slot1,
            rec.rotation_b.slot2,
            *rec.floaters,
        ]
        eff_friend = rec.friend_leader if rec.friend_leader is not None else rec.leader
        roster_7 = [*all_team_cards]
        if eff_friend is not None and eff_friend not in roster_7:
            roster_7.append(eff_friend)

        pot_map_for_mode = (
            dict(potential_map_override)
            if potential_map_override is not None
            else (OwnershipStore().potential_map if mode in ("lazy", "scanned") else {})
        )

        def _pack(card: Any, default_slot: str) -> dict[str, Any]:
            cid = int(getattr(card, "card_id", getattr(card, "id", 0)) or 0)
            return pack_team_slot(
                card,
                default_slot,
                rec,
                eff_friend,
                stage,
                all_team_cards,
                roster_7,
                potential_override=pot_map_for_mode.get(cid),
                stats_client=self._engine.dokkandb,
            )

        rot1 = [
            _pack(rec.rotation_a.slot1, "Slot 1 • Main"),
            _pack(rec.rotation_a.slot2, "Slot 2 • Partner"),
        ]
        rot2 = [
            _pack(rec.rotation_b.slot1, "Slot 1 • Tank"),
            _pack(rec.rotation_b.slot2, "Slot 2 • Partner"),
        ]
        floaters = [_pack(c, f"Floater {idx}") for idx, c in enumerate(rec.floaters, 1)]

        store = OwnershipStore()
        unconfirmed = collect_unconfirmed_cards(
            all_team_cards,
            mode=mode,
            is_owned_fn=store.is_owned,
            card_name_cache=self._card_name_cache,
        )

        return {
            "ok": True,
            "stage_name": stage_name,
            "event_name": event_name,
            "mission_summary": str(getattr(rec, "mission_summary", "") or ""),
            "stage_meta": stage_meta,
            "phases": phases,
            "threats": threats,
            "covered_threats": check_threat_coverage(threats, all_team_cards),
            "rot1": rot1,
            "rot2": rot2,
            "floaters": floaters,
            "rot1_shared_links": list(rec.rotation_a.shared_links),
            "rot1_shared_ki_links": list(rec.rotation_a.shared_ki_links),
            "rot2_shared_links": list(rec.rotation_b.shared_links),
            "rot2_shared_ki_links": list(rec.rotation_b.shared_ki_links),
            "recommended_items": list(rec.recommended_items),
            "loadout": build_loadout(roster_7, stage),
            "dynamic_rotations": build_dynamic_rotation_shifts(
                rec.rotation_a, rec.rotation_b, rec.floaters, boss_stage=stage
            ),
            "tactical_notes": build_tactical_notes(rec, stage, all_team_cards, roster_7),
            "bench": build_bench_shortlist(shortlist or [], serialize_card),
            "tactical_analysis": str(rec.tactical_analysis or ""),
            "unconfirmed_cards": unconfirmed,
            "owned_count": len(store.owned_ids),
            "excluded_cards": self._serialize_excluded(),
        }

    def start_bot(
        self,
        task_type: str,
        target: str = "",
        use_boost: bool = False,
        use_meat: bool = False,
        fresh: bool = False,
        runs: int | None = None,
        filter_ur: bool = False,
        filter_lr: bool = False,
        difficulty: str | None = None,
        max_cards: int = 0,
        auto_swap_links: bool = False,
        auto_recover: bool = True,
        friend_fallback: bool = False,
        stone_guard: bool | None = None,
        watchdog_timeout_s: int | None = None,
        stop_on_box_full: bool | None = None,
        auto_pause_on_disconnect: bool | None = None,
    ) -> dict[str, Any]:
        """Connects ADB if needed and starts EZA, Stage Farm, or Box Scanner."""
        try:
            safety_cfg = cast("dict[str, Any]", self._queue.get_safety_config()["config"])
            eff_stone_guard = (
                bool(safety_cfg.get("stone_guard", True))
                if stone_guard is None
                else bool(stone_guard)
            )
            eff_watchdog_timeout_s = (
                int(safety_cfg.get("watchdog_timeout_s", 180))
                if watchdog_timeout_s is None
                else int(watchdog_timeout_s)
            )
            eff_stop_on_box_full = (
                bool(safety_cfg.get("stop_on_box_full", True))
                if stop_on_box_full is None
                else bool(stop_on_box_full)
            )
            eff_auto_pause = (
                bool(safety_cfg.get("auto_pause_on_disconnect", True))
                if auto_pause_on_disconnect is None
                else bool(auto_pause_on_disconnect)
            )
            eff_use_meat = (
                False if safety_cfg.get("refill_policy") == "no_refill" else bool(use_meat)
            )
            max_runs_cfg = int(safety_cfg.get("max_runs", 0) or 0)
            eff_runs: int | None = (
                int(runs) if runs else (max_runs_cfg if max_runs_cfg > 0 else None)
            )

            self._engine.connect()
            if task_type == "eza":
                lvl = int(target) if str(target).isdigit() and int(target) > 0 else None
                started = self._engine.start_eza_farm(
                    target_level=lvl,
                    auto_recover=bool(auto_recover),
                    friend_fallback=bool(friend_fallback),
                    stone_guard=eff_stone_guard,
                    watchdog_timeout_s=eff_watchdog_timeout_s,
                    stop_on_box_full=eff_stop_on_box_full,
                    auto_pause_on_disconnect=eff_auto_pause,
                )
            elif task_type == "stage":
                started = self._engine.start_stage_farm(
                    runs=eff_runs,
                    use_boost=bool(use_boost),
                    use_meat=eff_use_meat,
                    preferred_difficulty=difficulty or None,
                    auto_swap_links=bool(auto_swap_links),
                    filter_ur=bool(filter_ur),
                    filter_lr=bool(filter_lr),
                    stone_guard=eff_stone_guard,
                    watchdog_timeout_s=eff_watchdog_timeout_s,
                    stop_on_box_full=eff_stop_on_box_full,
                    auto_pause_on_disconnect=eff_auto_pause,
                )
            elif task_type == "scan":
                started = self._engine.start_box_scanner(
                    max_cards_to_scan=int(max_cards) if max_cards else None,
                    fresh_scan=bool(fresh),
                    stone_guard=eff_stone_guard,
                    watchdog_timeout_s=eff_watchdog_timeout_s,
                    stop_on_box_full=eff_stop_on_box_full,
                    auto_pause_on_disconnect=eff_auto_pause,
                )
            else:
                return {"ok": False, "error": f"Unknown task type: {task_type}"}
            return {"ok": started, "status": self._engine.get_status_summary()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def pause_bot(self) -> dict[str, Any]:
        """Pauses the active automation task."""
        with contextlib.suppress(Exception):
            self._engine.pause_task()
        return {"ok": True, "status": self._engine.get_status_summary()}

    def resume_bot(self) -> dict[str, Any]:
        """Resumes a paused automation task."""
        with contextlib.suppress(Exception):
            self._engine.resume_task()
        return {"ok": True, "status": self._engine.get_status_summary()}

    def stop_bot(self) -> dict[str, Any]:
        """Stops the active automation task and awaits quick thread exit."""
        self._engine.stop_task()
        with contextlib.suppress(Exception):
            wait_fn = getattr(self._engine, "wait_for_task", None)
            if callable(wait_fn):
                wait_fn(timeout=0.35)
        return {"ok": True, "status": self._engine.get_status_summary()}

    def get_bot_status(self) -> dict[str, Any]:
        """Polls live BotEngine task state, metrics, and recent log lines."""
        return {
            "running": self._engine.is_task_running(),
            "status": self._engine.get_status_summary(),
            "logs": list(self._logs),
        }

    def connect_device(self, serial: str | None = None) -> dict[str, Any]:
        """Connects to an ADB device and returns updated device list."""
        return self._device.connect_device(serial=serial)

    def connect_usb(self) -> dict[str, Any]:
        """Connects directly to an authorized USB-attached Android device via cable."""
        return self._device.connect_usb()

    def toggle_scrcpy(
        self, enable: bool = True, video_profile: str | None = None
    ) -> dict[str, Any]:
        """Starts or stops scrcpy screen mirroring."""
        return self._device.toggle_scrcpy(enable=enable, video_profile=video_profile)

    def diagnose_environment(self) -> dict[str, Any]:
        """Runs Doctor environment diagnostics and normalizes flat UI keys."""
        return self._device.diagnose_environment()

    def inspect_screen_state(self) -> dict[str, Any]:
        """Captures one ADB frame and detects current GameState."""
        return self._device.inspect_screen_state()

    def build_wireless_qr(self) -> dict[str, Any]:
        """Generates a Wireless Debugging QR payload, vector SVG data URI, and terminal art."""
        return self._device.build_wireless_qr()

    def get_device_telemetry(self) -> dict[str, Any]:
        """Queries live Android resolution, OS version, latency, and persistent shell health."""
        return self._device.get_device_telemetry()

    def adb_quick_action(self, action: str) -> dict[str, Any]:
        """Executes a quick ADB diagnostic command: restart_adb, wake_screen, tap_center, save_snapshot."""
        return self._device.adb_quick_action(action)

    def pair_wireless(self, host_port: str, pairing_code: str) -> dict[str, Any]:
        """Pairs an Android device via Wireless Debugging host:port and 6-digit code."""
        return self._device.pair_wireless(host_port, pairing_code)

    def complete_wireless_qr(self, service_name: str, password: str) -> dict[str, Any]:
        """Waits for QR pairing confirmation and connects to the device."""
        return self._device.complete_wireless_qr(service_name, password)

    def enable_wifi_adb(self) -> dict[str, Any]:
        """Switches a USB-connected ADB device to TCP/IP Wi-Fi mode."""
        return self._device.enable_wifi_adb()

    def capture_screenshot(self) -> dict[str, Any]:
        """Captures an ADB frame via BotEngine and returns a PNG data URL."""
        return self._device.capture_screenshot()
