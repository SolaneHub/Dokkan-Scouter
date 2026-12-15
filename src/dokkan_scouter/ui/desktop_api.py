"""PyWebView desktop bridge exposing real DokkanDB, AI solver, and BotEngine controls."""

from __future__ import annotations

import base64
import contextlib
import os
from collections import deque
from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter import __version__
from dokkan_scouter.ai.combat.rotations import find_best_partners_for_card
from dokkan_scouter.ai.solver.mission_solver import (
    ChallengeMission,
    MissionBatch,
    MissionBundler,
    MissionParser,
)
from dokkan_scouter.core.catalogs.syncer import DokkanSyncer
from dokkan_scouter.core.storage.ownership_store import OwnershipStore
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.ui.desktop_tactical import (
    build_bench_shortlist,
    build_loadout,
    build_phase_telemetry,
    build_stage_meta,
    build_tactical_notes,
    build_unit_eval,
    extract_rich_kit_tags,
)
from dokkan_scouter.ui.wizards.common import (
    build_boss_stage,
    extract_mission_category_ids,
    extract_mission_category_names,
    extract_stage_difficulty,
)

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol

_ELEMENT_COLORS: dict[int, str] = {
    0: "#3b82f6",  # AGL
    1: "#22c55e",  # TEQ
    2: "#a855f7",  # INT
    3: "#ef4444",  # STR
    4: "#f59e0b",  # PHY
}

_ELEMENT_SHORT: dict[int, str] = {
    0: "AGL",
    1: "TEQ",
    2: "INT",
    3: "STR",
    4: "PHY",
}

_SUPABASE_THUMB_TMPL = (
    "https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets"
    "/character/thumb/card_{thumb_id}_thumb_folder/card_{thumb_id}_thumb.png"
)
_DOKKANDB_ASSET_BASE = (
    "https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets/mirror/"
)
_DIFF_LABELS: dict[int, str] = {
    0: "Normal",
    1: "Hard",
    2: "Z-Hard",
    3: "Super",
    4: "Super2",
    5: "Super3",
}


def _card_type_code(card: Any) -> str:
    elem = int(getattr(card, "element", -1) or -1)
    if elem in _ELEMENT_SHORT:
        return _ELEMENT_SHORT[elem]
    ename = str(getattr(card, "element_name", "") or "").upper()
    for code in ("AGL", "TEQ", "INT", "STR", "PHY"):
        if code in ename:
            return code
    return "STR"


def _card_type_color(card: Any) -> str:
    elem = int(getattr(card, "element", -1) or -1)
    if elem in _ELEMENT_COLORS:
        return _ELEMENT_COLORS[elem]
    code = _card_type_code(card)
    for idx, short in _ELEMENT_SHORT.items():
        if short == code:
            return _ELEMENT_COLORS[idx]
    return "#38bdf8"


def _card_rarity_label(card: Any) -> str:
    rarity = getattr(card, "rarity", None)
    if rarity == 5:
        return "LR"
    if rarity == 4:
        return "UR"
    if rarity == 3:
        return "SSR"
    return "UR"


def _resolve_thumb_src(card_id: int) -> str:
    if card_id <= 0:
        return ""
    thumb_id = str(card_id)[:-1] + "0"
    local_path = os.path.join(AppPaths.get_thumbnails_cache_dir(), f"card_{thumb_id}_thumb.png")
    if os.path.isfile(local_path):
        try:
            with open(local_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
        except OSError:
            pass
        else:
            return f"data:image/png;base64,{encoded}"
    return _SUPABASE_THUMB_TMPL.format(thumb_id=thumb_id)


def _resolve_art_urls(card_id: int) -> tuple[str, str]:
    """Returns official Dokkan character full-art and card background URLs."""
    if card_id <= 0:
        return ("", "")
    art_id = str(card_id)[:-1] + "0"
    base = f"https://dokkaninfo.com/assets/global/en/character/card/{art_id}/card_{art_id}"
    return (f"{base}_character.png", f"{base}_bg.png")


def _extract_kit_tags(card: Any) -> list[str]:
    tags: list[str] = []
    base_form = getattr(card, "base_form", None)
    pt = getattr(base_form, "passive_tags", None) if base_form is not None else None
    if pt is not None:
        if getattr(pt, "has_guard", False):
            tags.append("Guard")
        if float(getattr(pt, "damage_reduction_pct", 0.0) or 0.0) > 0:
            tags.append(f"{int(float(pt.damage_reduction_pct))}% DR")
        if float(getattr(pt, "dodge_chance_pct", 0.0) or 0.0) > 0:
            tags.append(f"{int(float(pt.dodge_chance_pct))}% Dodge")
        if getattr(pt, "has_revive", False):
            tags.append("Revive")
        if getattr(pt, "has_domain", False):
            tags.append("Domain")
        if getattr(pt, "has_target_focus", False):
            tags.append("Focus")
        if getattr(pt, "changes_ki_spheres", False):
            tags.append("Orb")
        if getattr(pt, "support_atk_pct", 0) or getattr(pt, "support_def_pct", 0):
            tags.append("Support")
    if not tags:
        if getattr(card, "is_seza", False):
            tags.append("SEZA")
        elif getattr(card, "is_eza", False) or getattr(card, "has_eza", False):
            tags.append("EZA")
    return tags[:3]


def _extract_boss_threats(stage: Any) -> list[str]:
    threats: list[str] = []
    phases: list[Any] = list(getattr(stage, "phases", None) or [])
    if any(getattr(p, "locks_slots", False) for p in phases):
        threats.append("Lock")
    if any(getattr(p, "has_aoe", False) for p in phases):
        threats.append("AOE")
    if any(getattr(p, "cancels_dodge", False) for p in phases):
        threats.append("Cancel Dodge")
    if any(getattr(p, "nullifies_stun_seal", False) for p in phases):
        threats.append("No Stun/Seal")
    if any(getattr(p, "sa_seals", False) for p in phases):
        threats.append("SA Seal")
    if any(getattr(p, "is_multi_enemy", False) for p in phases):
        threats.append("Multi-Enemy")
    return threats or ["Standard Boss"]


def _check_threat_coverage(threats: list[str], cards: list[Any]) -> list[str]:
    all_tags = {tag for c in cards for tag in _extract_kit_tags(c)}
    has_guard_or_dr = any("Guard" in t or "DR" in t for t in all_tags)
    has_dodge = any("Dodge" in t for t in all_tags)
    return [
        threat
        for threat in threats
        if (
            threat in ("Lock", "AOE", "SA Seal", "Multi-Enemy", "Standard Boss") and has_guard_or_dr
        )
        or (threat == "Cancel Dodge" and has_guard_or_dr)
        or (threat == "No Stun/Seal" and (has_guard_or_dr or has_dodge))
    ]


class DesktopScouterApi:
    """JS-callable API exposed inside PyWebView window."""

    def __init__(self, engine: BotEngineProtocol) -> None:
        self._engine = engine
        self._catalog_cache: list[Any] | None = None
        self._card_name_cache: dict[int, tuple[str, str]] = {}
        self._card_meta_cache: dict[int, tuple[str, str, str, str]] = {}
        self._mission_cache: dict[tuple[int, int], list[ChallengeMission]] = {}
        self._logs: deque[str] = deque(maxlen=60)
        with contextlib.suppress(Exception):
            self._engine.register_log_callback(self._on_log)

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
                    color = _card_type_color(c)
                    self._card_name_cache[cid] = (name, color)
                    self._card_meta_cache[cid] = (
                        name,
                        color,
                        _card_type_code(c),
                        _card_rarity_label(c),
                    )
        return self._catalog_cache

    def _serialize_card(self, card: Any) -> dict[str, Any]:
        cid = int(getattr(card, "card_id", getattr(card, "id", 0)) or 0)
        name = str(getattr(card, "name", "Unknown") or "Unknown").replace("\n", " ").strip()
        sub = str(getattr(card, "subname", "") or getattr(card, "title", "") or "").strip()
        raw_links = cast("list[Any]", getattr(card, "links", None) or [])
        links = [str(lnk) for lnk in raw_links]
        leader_desc = str(
            getattr(card, "leader_skill", "") or getattr(card, "leader_skill_desc", "") or "-"
        ).strip()
        passive_desc = str(
            getattr(card, "passive_skill", "") or getattr(card, "passive_desc", "") or "-"
        ).strip()
        return {
            "card_id": cid,
            "name": name,
            "subtitle": sub,
            "card_type": _card_type_code(card),
            "color": _card_type_color(card),
            "rarity": _card_rarity_label(card),
            "is_eza": bool(getattr(card, "is_eza", False) or getattr(card, "has_eza", False)),
            "is_seza": bool(getattr(card, "is_seza", False)),
            "leader_skill": leader_desc,
            "passive_summary": passive_desc,
            "links": links,
            "kit_tags": _extract_kit_tags(card),
            "slot1_def": "-",
            "slot2_def": "-",
            "thumb_url": _resolve_thumb_src(cid),
            "art_url": _resolve_art_urls(cid)[0],
            "bg_url": _resolve_art_urls(cid)[1],
        }

    def _serialize_excluded(self) -> list[dict[str, Any]]:
        store = OwnershipStore()
        out: list[dict[str, Any]] = []
        for cid in sorted(store.excluded_ids):
            meta = self._card_meta_cache.get(cid)
            cached = self._card_name_cache.get(cid)
            name = meta[0] if meta else (cached[0] if cached else f"Card #{cid}")
            color = meta[1] if meta else (cached[1] if cached else "#94a3b8")
            out.append(
                {
                    "card_id": cid,
                    "name": name,
                    "color": color,
                    "card_type": meta[2] if meta else "",
                    "rarity": meta[3] if meta else "",
                    "thumb_url": _resolve_thumb_src(cid),
                }
            )
        return out

    def bootstrap(self) -> dict[str, Any]:
        """Returns initial events, ownership state, devices, and bot status."""
        events_raw: list[dict[str, Any]] = []
        with contextlib.suppress(Exception):
            events_raw = self._engine.dokkandb.get_challenge_events(active_only=True) or []
            if not events_raw:
                events_raw = self._engine.dokkandb.get_challenge_events(active_only=False) or []

        events: list[dict[str, Any]] = []
        for ev in events_raw[:80]:
            ev_id = int(ev.get("id") or 0)
            name = str(ev.get("name") or f"Event {ev_id}").replace("\n", " ").strip()
            short_name = name.split(": ")[-1] if ": " in name else name
            if len(short_name) > 38:
                short_name = short_name[:36] + "…"
            raw_banner = str(
                ev.get("listbutton_image_path")
                or ev.get("banner_image_path")
                or ev.get("event_image_path")
                or ""
            ).lstrip("/")
            raw_hero = str(
                ev.get("event_image_path")
                or ev.get("banner_image_path")
                or ev.get("listbutton_image_path")
                or ""
            ).lstrip("/")
            banner_url = f"{_DOKKANDB_ASSET_BASE}{raw_banner}" if raw_banner else ""
            hero_image_url = f"{_DOKKANDB_ASSET_BASE}{raw_hero}" if raw_hero else ""
            events.append(
                {
                    "id": ev_id,
                    "name": name,
                    "short_name": short_name,
                    "banner_url": banner_url,
                    "hero_image_url": hero_image_url,
                    "is_open": bool(ev.get("is_currently_open", False)),
                    "is_portal": str(ev.get("active", "")).lower() == "portal",
                }
            )

        devices: list[dict[str, Any]] = []
        with contextlib.suppress(Exception):
            devices = self._engine.list_devices()

        has_box = os.path.exists(AppPaths.get_user_box_path())
        box_count = 0
        if has_box:
            with contextlib.suppress(Exception):
                box_count = len(self._engine.load_user_box())
        store = OwnershipStore()

        return {
            "version": __version__,
            "has_user_box": has_box,
            "user_box_count": box_count,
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
        stages: list[dict[str, Any]] = []
        for idx, q in enumerate(quests, 1):
            stage_num = q.get("stage_num") or idx
            qname = (
                str(q.get("quest_name") or q.get("stage_name") or f"Stage {stage_num}")
                .replace("\n", " ")
                .strip()
            )
            sname = qname if qname.lower().startswith("stage ") else f"Stage {stage_num}: {qname}"
            diffs_raw: list[dict[str, Any]] = list(q.get("stages") or [])
            diffs: list[dict[str, Any]] = []
            for d in diffs_raw:
                sid = int(d.get("stage_id") or 0)
                diff_val = extract_stage_difficulty(d)
                diff_lbl = str(
                    d.get("difficulty_name") or _DIFF_LABELS.get(diff_val, f"Diff {diff_val}")
                ).strip()
                if sid > 0:
                    diffs.append(
                        {
                            "stage_id": sid,
                            "difficulty": diff_val,
                            "label": diff_lbl,
                            "act": int(d.get("act") or 0),
                        }
                    )
            if not diffs and q.get("stage_id"):
                diffs.append(
                    {
                        "stage_id": int(q["stage_id"]),
                        "difficulty": 1,
                        "label": "Standard",
                    }
                )
            if diffs:
                stages.append(
                    {
                        "stage_num": stage_num,
                        "stage_name": sname,
                        "difficulties": diffs,
                    }
                )
        stages.reverse()
        return {"event_id": int(event_id), "stages": stages}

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
        missions_out = [
            {
                "id": m.id,
                "name": m.name,
                "description": m.description,
                "categories": [cat for _, cat in m.categories],
                "rainbow": m.rainbow_types,
                "all_super": m.requires_all_super,
                "all_extreme": m.requires_all_extreme,
                "no_items": m.no_items,
                "max_turns": m.max_turns,
            }
            for m in applicable
        ]
        batches_out = [
            {
                "index": idx,
                "summary": b.summary or f"Batch {idx}",
                "mission_ids": [m.id for m in b.missions],
                "mission_names": [m.name for m in b.missions],
            }
            for idx, b in enumerate(batches_raw, 1)
        ]
        return {
            "event_id": ev_id,
            "stage_num": s_num,
            "missions": missions_out,
            "batches": batches_out,
        }

    def _build_mission_batch(
        self, event_id: int, stage_num: int, mission_ids: list[int] | None
    ) -> MissionBatch | None:
        if not mission_ids:
            return None
        cached = self._mission_cache.get((int(event_id), int(stage_num)), [])
        wanted = {int(mid) for mid in mission_ids}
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
        threats = _extract_boss_threats(stage)
        stage_meta = build_stage_meta(stage)
        phases = build_phase_telemetry(stage)
        mission_batch = self._build_mission_batch(int(event_id), int(stage_num), mission_ids)
        cat_ids = extract_mission_category_ids(mission_batch)
        cat_names = extract_mission_category_names(mission_batch)

        try:
            if mode == "scanned":
                candidate_pool = self._engine.load_user_box()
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
                    excluded = OwnershipStore().excluded_ids
                    candidate_pool = [
                        c
                        for c in full_pool
                        if int(getattr(c, "card_id", getattr(c, "id", 0)) or 0) not in excluded
                    ]
                else:
                    candidate_pool = full_pool
                friend_pool = full_pool
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "threats": threats,
                "covered_threats": [],
                "stage_meta": stage_meta,
                "phases": phases,
                "excluded_cards": self._serialize_excluded(),
            }

        if len(candidate_pool) < 6:
            return {
                "ok": False,
                "error": "Fewer than 6 units available in the selected pool.",
                "threats": threats,
                "covered_threats": [],
                "stage_meta": stage_meta,
                "phases": phases,
                "excluded_cards": self._serialize_excluded(),
            }

        forced_leader = self._resolve_forced_leader(forced_leader_id, friend_pool)
        try:
            rec, shortlist = self._engine.team_builder.select_best_team_for_boss(
                candidate_pool=candidate_pool,
                boss_stage=stage,
                forced_leader=forced_leader,
                mission_batch=mission_batch,
                excluded_ids=OwnershipStore().excluded_ids if mode == "lazy" else None,
                friend_pool=friend_pool,
            )
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "threats": threats,
                "covered_threats": [],
                "stage_meta": stage_meta,
                "phases": phases,
                "excluded_cards": self._serialize_excluded(),
            }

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

        def _pack_slot(card: Any, default_slot: str) -> dict[str, Any]:
            data = self._serialize_card(card)
            is_friend = bool(getattr(card, "is_friend_leader", False))
            is_lead = (
                not is_friend
                and rec.leader is not None
                and getattr(card, "id", None) == getattr(rec.leader, "id", None)
                and card is rec.leader
            )
            data["is_friend"] = is_friend
            data["slot_badge"] = (
                "Friend Lead" if is_friend else ("Leader" if is_lead else default_slot)
            )
            data["kit_tags"] = extract_rich_kit_tags(card, all_team_cards)
            data.update(build_unit_eval(card, rec.leader, eff_friend, stage, roster_7))
            return data

        rot1 = [
            _pack_slot(rec.rotation_a.slot1, "Slot 1 • Main"),
            _pack_slot(rec.rotation_a.slot2, "Slot 2 • Partner"),
        ]
        rot2 = [
            _pack_slot(rec.rotation_b.slot1, "Slot 1 • Tank"),
            _pack_slot(rec.rotation_b.slot2, "Slot 2 • Partner"),
        ]
        floaters = [_pack_slot(c, f"Floater {idx}") for idx, c in enumerate(rec.floaters, 1)]

        store = OwnershipStore()
        unconfirmed: list[dict[str, Any]] = []
        seen_unconf: set[int] = set()
        for c in all_team_cards:
            cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
            if cid > 0:
                cname = str(getattr(c, "name", f"Card {cid}") or f"Card {cid}").replace("\n", " ")
                self._card_name_cache[cid] = (cname, _card_type_color(c))
                if (
                    mode == "lazy"
                    and not getattr(c, "is_friend_leader", False)
                    and not store.is_owned(cid)
                    and cid not in seen_unconf
                ):
                    seen_unconf.add(cid)
                    unconfirmed.append(
                        {"card_id": cid, "name": cname, "color": _card_type_color(c)}
                    )

        return {
            "ok": True,
            "stage_name": stage_name,
            "event_name": event_name,
            "mission_summary": str(getattr(rec, "mission_summary", "") or ""),
            "stage_meta": stage_meta,
            "phases": phases,
            "threats": threats,
            "covered_threats": _check_threat_coverage(threats, all_team_cards),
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
            "bench": build_bench_shortlist(shortlist or [], self._serialize_card),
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
        return [self._serialize_card(c) for c in matches[: int(limit)]]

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
            item = self._serialize_card(p_card)
            item["synergy_score"] = round(float(score), 1)
            item["shared_links"] = list(shared)
            partners.append(item)
        return {"ok": True, "target": self._serialize_card(target), "partners": partners}

    def confirm_owned(self, card_ids: list[int]) -> dict[str, Any]:
        """Mark confirmed Lazy Box units as owned in OwnershipStore."""
        store = OwnershipStore()
        store.mark_owned([int(cid) for cid in card_ids])
        store.save()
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
    ) -> dict[str, Any]:
        """Connects ADB if needed and starts EZA, Stage Farm, or Box Scanner."""
        try:
            self._engine.connect()
            if task_type == "eza":
                lvl = int(target) if str(target).isdigit() and int(target) > 0 else None
                started = self._engine.start_eza_farm(target_level=lvl)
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
        """Runs Doctor environment diagnostics (ADB, scrcpy, Python, devices)."""
        try:
            return {"ok": True, "report": self._engine.diagnose_environment()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def inspect_screen_state(self) -> dict[str, Any]:
        """Captures one ADB frame and detects current GameState."""
        try:
            st = self._engine.inspect_current_state()
            return {"ok": True, "state": getattr(st, "value", str(st))}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def get_box_overview(self) -> dict[str, Any]:
        """Returns scanned user_box cards and Lazy Box ownership counts."""
        cards_out: list[dict[str, Any]] = []
        if os.path.exists(AppPaths.get_user_box_path()):
            with contextlib.suppress(Exception):
                cards_out = [self._serialize_card(c) for c in self._engine.load_user_box()]
        store = OwnershipStore()
        return {
            "user_box_count": len(cards_out),
            "scanned_cards": cards_out,
            "owned_count": len(store.owned_ids),
            "excluded_cards": self._serialize_excluded(),
        }

    def enrich_box(self, force: bool = False) -> dict[str, Any]:
        """Hydrates user_box.json card metadata via DokkanSyncer."""
        try:
            enriched = DokkanSyncer().sync_box_details(force=bool(force), save_to_file=True)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "count": len(enriched)}

    def build_wireless_qr(self) -> dict[str, Any]:
        """Generates a Wireless Debugging QR payload and terminal-art preview."""
        try:
            svc, pwd, payload = self._engine.adb.build_wireless_qr_payload()
            qr_text = self._engine.adb.render_qr_terminal(payload)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "service_name": svc, "password": pwd, "qr_text": qr_text}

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
