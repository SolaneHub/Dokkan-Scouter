"""PyWebView desktop bridge exposing real DokkanDB, AI solver, and BotEngine controls."""

from __future__ import annotations

import base64
import contextlib
import os
from collections import deque
from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter import __version__
from dokkan_scouter.ai.combat.rotations import find_best_partners_for_card
from dokkan_scouter.ai.models.card_models import snap_potential_percentage
from dokkan_scouter.ai.solver.mission_solver import (
    ChallengeMission,
    MissionBatch,
    MissionBundler,
    MissionParser,
)
from dokkan_scouter.core.catalogs.syncer import DokkanSyncer
from dokkan_scouter.core.storage.box_store import update_card_potential
from dokkan_scouter.core.storage.ownership_store import OwnershipStore
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.ui.desktop_queue import (
    QueueManager,
    apply_potential_overrides,
    build_box_overview,
    detect_platform_os,
    normalize_doctor_report,
    resolve_box_card_tier,
    run_adb_quick_action,
    serialize_owned_cards,
    sync_ids_to_box,
    window_control,
)
from dokkan_scouter.ui.desktop_serializers import (
    build_solve_error_payload,
    card_rarity_label,
    card_type_code,
    card_type_color,
    check_threat_coverage,
    collect_unconfirmed_cards,
    extract_boss_threats,
    pack_team_slot,
    serialize_card,
    serialize_event_stages,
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
from dokkan_scouter.ui.wizards.common import (
    build_boss_stage,
    extract_mission_category_ids,
    extract_mission_category_names,
)

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol


class DesktopScouterApi:
    """JS-callable API exposed inside PyWebView window."""

    def __init__(self, engine: BotEngineProtocol) -> None:
        self._engine = engine
        self._catalog_cache: list[Any] | None = None
        self._card_name_cache: dict[int, tuple[str, str]] = {}
        self._card_meta_cache: dict[int, tuple[str, str, str, str]] = {}
        self._mission_cache: dict[tuple[int, int], list[ChallengeMission]] = {}
        self._logs: deque[str] = deque(maxlen=60)
        self._window: Any = None
        self._window_maximized: bool = False
        self._queue = QueueManager()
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
        return dict(detect_platform_os())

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
        return self._queue.build_diagnostics_bundle(
            version=__version__,
            environment=self.diagnose_environment(),
            telemetry=self.get_device_telemetry(),
        )

    def _on_log(self, msg: str) -> None:
        self._logs.append(str(msg))

    def _get_catalog_pool(self) -> list[Any]:
        if self._catalog_cache is None:
            pool = self._engine.load_catalog_pool(self._engine.dokkandb, category_ids=None)
            self._catalog_cache = pool
            for c in pool:
                cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                if cid > 0:
                    name = str(getattr(c, "name", f"Card {cid}") or f"Card {cid}").replace(
                        "\n", " "
                    )
                    color = card_type_color(c)
                    self._card_name_cache[cid] = (name, color)
                    self._card_meta_cache[cid] = (
                        name,
                        color,
                        card_type_code(c),
                        card_rarity_label(c),
                    )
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

    def _sync_ids_to_box(self, card_ids: list[int], store: OwnershipStore) -> None:
        sync_ids_to_box(
            card_ids,
            store,
            get_catalog_pool_fn=self._get_catalog_pool,
            meta_cache=self._card_meta_cache,
            name_cache=self._card_name_cache,
        )

    def _serialize_owned_cards(self, store: OwnershipStore) -> list[dict[str, Any]]:
        return serialize_owned_cards(
            store,
            get_catalog_pool_fn=self._get_catalog_pool,
            meta_cache=self._card_meta_cache,
            name_cache=self._card_name_cache,
        )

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

    def get_event_stages(self, event_id: int) -> dict[str, Any]:
        """Fetches stages and difficulties for a specific Challenge event."""
        details: dict[str, Any] | None = None
        with contextlib.suppress(Exception):
            details = self._engine.dokkandb.get_event_details(int(event_id))
        quests: list[dict[str, Any]] = (
            sorted(details.get("quests", []), key=lambda q: int(q.get("quest_id", 0)))
            if isinstance(details, dict)
            else []
        )
        return {"event_id": int(event_id), "stages": serialize_event_stages(quests)}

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
        cached = self._mission_cache.get((ev_id, s_num), [])
        selected = [m for m in cached if m.id in wanted]
        if not selected:
            # Cold cache or mismatched stage_num: fetch stage missions on demand.
            self.get_stage_missions(ev_id, event_name=event_name, stage_num=s_num)
            cached = self._mission_cache.get((ev_id, s_num), [])
            selected = [m for m in cached if m.id in wanted]
        if not selected and s_num != 0:
            self.get_stage_missions(ev_id, event_name=event_name, stage_num=0)
            cached = self._mission_cache.get((ev_id, 0), [])
            selected = [m for m in cached if m.id in wanted]
        if not selected:
            return None
        return MissionBundler.create_batch_from_selection(selected)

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
                scanned_pool: list[Any] = []
                if os.path.exists(AppPaths.get_user_box_path()):
                    with contextlib.suppress(FileNotFoundError, ValueError):
                        scanned_pool = list(self._engine.load_user_box())
                seen_ids = {
                    int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) for c in scanned_pool
                }
                missing_owned = store_scan.owned_ids - seen_ids
                if missing_owned:
                    with contextlib.suppress(Exception):
                        for c in self._get_catalog_pool():
                            cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
                            if cid in missing_owned:
                                scanned_pool.append(c)
                if not scanned_pool:
                    return build_solve_error_payload(
                        "No scanned or owned cards found. Scan your box or confirm units as owned.",
                        threats,
                        stage_meta,
                        phases,
                        self._serialize_excluded(),
                    )
                candidate_pool = self._apply_potential_overrides(
                    scanned_pool, store_scan.potential_map
                )
                friend_pool = self._get_catalog_pool() or candidate_pool
            else:
                if cat_ids or cat_names:
                    has_partial = bool(
                        mission_batch
                        and any(cnt < 6 for cnt, _ in mission_batch.required_categories)
                    )
                    full_pool = self._engine.load_catalog_pool(
                        self._engine.dokkandb,
                        category_ids=cat_ids or None,
                        required_category_names=cat_names or None,
                        strict_category_filter=not has_partial,
                    )
                    if len(full_pool) < 6:
                        full_pool = self._get_catalog_pool()
                else:
                    full_pool = self._get_catalog_pool()
                if mode == "lazy":
                    store_lazy = OwnershipStore()
                    excluded = (
                        set(excluded_ids_override)
                        if excluded_ids_override is not None
                        else store_lazy.excluded_ids
                    )
                    pot_map_lazy = (
                        dict(potential_map_override)
                        if potential_map_override is not None
                        else store_lazy.potential_map
                    )
                    candidate_pool = [
                        c
                        for c in full_pool
                        if int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) not in excluded
                    ]
                    candidate_pool = self._apply_potential_overrides(candidate_pool, pot_map_lazy)
                else:
                    candidate_pool = full_pool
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
        effective_excluded = (
            set(excluded_ids_override)
            if (mode == "lazy" and excluded_ids_override is not None)
            else (OwnershipStore().excluded_ids if mode == "lazy" else None)
        )
        try:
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
            if (mode == "lazy" and potential_map_override is not None)
            else (OwnershipStore().potential_map if mode == "lazy" else {})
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
            "loadout": build_loadout(all_team_cards, stage),
            "tactical_notes": build_tactical_notes(rec, stage, all_team_cards, roster_7),
            "bench": build_bench_shortlist(shortlist or [], serialize_card),
            "tactical_analysis": str(rec.tactical_analysis or ""),
            "unconfirmed_cards": unconfirmed,
            "owned_count": len(store.owned_ids),
            "excluded_cards": self._serialize_excluded(),
        }

    def search_cards(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        """Search playable DokkanDB cards by name for Forced Leader or Partner Finder."""
        q = str(query or "").strip().lower()
        if not q:
            return []
        pool = self._get_catalog_pool()
        matches = [
            c
            for c in pool
            if q in str(getattr(c, "name", "") or "").lower()
            or q in str(getattr(c, "subtitle", "") or "").lower()
        ]
        matches.sort(
            key=lambda c: int(getattr(c, "card_id", getattr(c, "id", 0)) or 0),
            reverse=True,
        )
        return [serialize_card(c) for c in matches[: int(limit)]]

    def find_partners(self, card_id: int, limit: int = 7) -> dict[str, Any]:
        """Find best linking partners for a given card ID."""
        cid = int(card_id)
        pool = self._get_catalog_pool()
        target: Any = next(
            (c for c in pool if int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) == cid),
            None,
        )
        if target is None:
            with contextlib.suppress(Exception):
                get_card = getattr(self._engine.dokkandb, "get_card", None)
                if callable(get_card):
                    target = get_card(cid)
        if target is None:
            return {"ok": False, "error": f"Card #{cid} not found", "partners": []}
        partners_raw = find_best_partners_for_card(target, pool[:300], top_k=int(limit))
        partners: list[dict[str, Any]] = []
        for p_card, score, shared in partners_raw:
            item = serialize_card(p_card)
            item["synergy_score"] = round(float(score), 1)
            item["shared_links"] = list(shared)
            partners.append(item)
        return {"ok": True, "target": serialize_card(target), "partners": partners}

    def confirm_owned(self, card_ids: list[int]) -> dict[str, Any]:
        """Mark confirmed Lazy Box units as owned and mirror them into ``user_box.json``."""
        ids = [int(cid) for cid in card_ids if int(cid) > 0]
        store = OwnershipStore()
        store.mark_owned(ids)
        store.save()
        self._sync_ids_to_box(ids, store)
        return {"owned_count": len(store.owned_ids), "excluded_cards": self._serialize_excluded()}

    def exclude_card(self, card_id: int) -> list[dict[str, Any]]:
        """Persists a missing unit in OwnershipStore."""
        store = OwnershipStore()
        store.mark_missing([int(card_id)])
        store.save()
        return self._serialize_excluded()

    def restore_card(self, card_id: int) -> list[dict[str, Any]]:
        """Removes a card from missing units in OwnershipStore."""
        store = OwnershipStore()
        cid = int(card_id)
        remaining = [x for x in store.excluded_ids if x != cid]
        store.reset_missing()
        if remaining:
            store.mark_missing(remaining)
        store.save()
        return self._serialize_excluded()

    def reset_ownership(self, scope: str = "missing") -> list[dict[str, Any]]:
        """Clears excluded (or all) units in OwnershipStore."""
        store = OwnershipStore()
        if scope == "all":
            store.reset_all()
        else:
            store.reset_missing()
        store.save()
        return self._serialize_excluded()

    def set_card_potential(self, card_id: int, potential_percent: int) -> dict[str, Any]:
        """Updates Hidden Potential (55/69/79/90/100) for an owned card."""
        try:
            cid = int(card_id)
            if cid <= 0:
                return {"ok": False, "error": f"Invalid card ID: {card_id}"}
            snapped = max(55, snap_potential_percentage(potential_percent))
        except (ValueError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}

        store = OwnershipStore()
        store.set_potential(cid, snapped)
        store.save()

        updated_box = False
        box_path = AppPaths.get_user_box_path()
        if os.path.exists(box_path):
            try:
                update_card_potential(cid, snapped, path=box_path)
                updated_box = True
            except KeyError:
                updated_box = False
            except (OSError, ValueError, TypeError) as exc:
                return {"ok": False, "error": str(exc)}
        if not updated_box and store.is_owned(cid):
            self._sync_ids_to_box([cid], store)
            updated_box = os.path.exists(box_path)

        return {
            "ok": True,
            "card_id": cid,
            "potential_percent": snapped,
            "is_rainbow": snapped >= 100,
            "updated_box": updated_box,
            "owned_count": len(store.owned_ids),
            "potential_map": {str(k): v for k, v in store.potential_map.items()},
        }

    def get_bot_presets(self) -> dict[str, Any]:
        """Returns bot preset metadata."""
        return {"link_stages": []}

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
    ) -> dict[str, Any]:
        """Connects ADB if needed and starts EZA, Stage Farm, or Box Scanner."""
        try:
            self._engine.connect()
            if task_type == "eza":
                lvl = int(target) if str(target).isdigit() and int(target) > 0 else None
                started = self._engine.start_eza_farm(
                    target_level=lvl,
                    auto_recover=bool(auto_recover),
                    friend_fallback=bool(friend_fallback),
                )
            elif task_type == "stage":
                started = self._engine.start_stage_farm(
                    runs=int(runs) if runs else None,
                    use_boost=bool(use_boost),
                    use_meat=bool(use_meat),
                    preferred_difficulty=difficulty or None,
                    auto_swap_links=bool(auto_swap_links),
                    filter_ur=bool(filter_ur),
                    filter_lr=bool(filter_lr),
                )
            elif task_type == "scan":
                started = self._engine.start_box_scanner(
                    max_cards_to_scan=int(max_cards) if max_cards else None,
                    fresh_scan=bool(fresh),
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
        try:
            connected = self._engine.connect(serial=serial or None)
            return {"ok": True, "serial": connected, "devices": self._engine.list_devices()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": []}

    def connect_usb(self) -> dict[str, Any]:
        """Connects directly to an authorized USB-attached Android device via cable."""
        try:
            connected = self._engine.adb.connect_usb()
            return {"ok": True, "serial": connected, "devices": self._engine.list_devices()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": []}

    def toggle_scrcpy(self, enable: bool = True) -> dict[str, Any]:
        """Starts or stops scrcpy screen mirroring."""
        try:
            if enable:
                ok = self._engine.start_scrcpy()
            else:
                self._engine.stop_scrcpy()
                ok = True
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": ok}

    def diagnose_environment(self) -> dict[str, Any]:
        """Runs Doctor environment diagnostics and normalizes flat UI keys."""
        try:
            raw_report = normalize_doctor_report(dict(self._engine.diagnose_environment() or {}))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "report": raw_report}

    def inspect_screen_state(self) -> dict[str, Any]:
        """Captures one ADB frame and detects current GameState."""
        try:
            st = self._engine.inspect_current_state()
            return {"ok": True, "state": getattr(st, "value", str(st))}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _resolve_box_card_tier(self, card: Any) -> tuple[bool, str | None]:
        """Returns `(is_tur_or_above, rarity_label_override)` using cached DokkanDB `lv_max`."""
        return resolve_box_card_tier(card, self._engine.dokkandb)

    def get_box_overview(self) -> dict[str, Any]:
        """Returns scanned/owned box cards, TUR+ catalog minus excluded, and ownership counts."""
        return build_box_overview(
            store=OwnershipStore(),
            load_user_box_fn=self._engine.load_user_box,
            get_catalog_pool_fn=self._get_catalog_pool,
            serialize_owned_fn=self._serialize_owned_cards,
            serialize_excluded_fn=self._serialize_excluded,
            dokkandb=self._engine.dokkandb,
        )

    def enrich_box(self, force: bool = False) -> dict[str, Any]:
        """Hydrates user_box.json card metadata via DokkanSyncer."""
        try:
            enriched = DokkanSyncer().sync_box_details(force=bool(force), save_to_file=True)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "count": len(enriched)}

    def build_wireless_qr(self) -> dict[str, Any]:
        """Generates a Wireless Debugging QR payload, vector SVG data URI, and terminal art."""
        try:
            svc, pwd, payload = self._engine.adb.build_wireless_qr_payload()
            qr_text = self._engine.adb.render_qr_terminal(payload)
            qr_svg_fn = getattr(self._engine.adb, "render_qr_svg_data_uri", None)
            qr_svg = str(qr_svg_fn(payload)) if callable(qr_svg_fn) else ""
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {
                "ok": True,
                "service_name": svc,
                "password": pwd,
                "qr_text": qr_text,
                "qr_svg": qr_svg,
            }

    def get_device_telemetry(self) -> dict[str, Any]:
        """Queries live Android resolution, OS version, latency, and persistent shell health."""
        try:
            fn = getattr(self._engine.adb, "get_device_telemetry", None)
            data = cast("dict[str, Any]", fn()) if callable(fn) else {}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "telemetry": {}}
        else:
            return {"ok": True, "telemetry": data}

    def adb_quick_action(self, action: str) -> dict[str, Any]:
        """Executes a quick ADB diagnostic command: restart_adb, wake_screen, tap_center, save_snapshot."""
        return run_adb_quick_action(
            action,
            self._engine.adb,
            AppPaths.get_base_dir(),
            self._engine.save_screenshot_to_file,
        )

    def complete_wireless_qr(self, service_name: str, password: str) -> dict[str, Any]:
        """Waits for QR pairing confirmation and connects to the device."""
        try:
            msg = self._engine.adb.pair_wireless_qr(service_name, password)
            serial = self._engine.connect()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {
                "ok": True,
                "message": str(msg),
                "serial": serial,
                "devices": self._engine.list_devices(),
            }

    def enable_wifi_adb(self) -> dict[str, Any]:
        """Switches a USB-connected ADB device to TCP/IP Wi-Fi mode."""
        try:
            serial = self._engine.adb.enable_wifi_from_usb()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "serial": serial, "devices": self._engine.list_devices()}

    def capture_screenshot(self) -> dict[str, Any]:
        """Captures an ADB frame via BotEngine and returns a PNG data URL."""
        shot_path = os.path.join(AppPaths.get_base_dir(), "_desktop_shot.png")
        try:
            self._engine.save_screenshot_to_file(shot_path)
            with open(shot_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "data_url": f"data:image/png;base64,{encoded}"}
        finally:
            if os.path.exists(shot_path):
                with contextlib.suppress(OSError):
                    os.unlink(shot_path)
