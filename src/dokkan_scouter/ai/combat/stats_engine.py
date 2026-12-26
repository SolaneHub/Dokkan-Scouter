"""Deterministic 55% Hidden Potential / Link Lv.10 defense & survival stats engine."""

from __future__ import annotations

import contextlib
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Protocol, cast
from weakref import WeakKeyDictionary

from dokkan_scouter.ai.combat.stats_formulas import (
    INT_ELEMENTS,
    PHASE_1_TIMINGS,
    PHASE_2_TIMINGS,
    DefenseAccum,
    accumulate_passive_rows,
    compute_base_def_for_potential,
    extract_active_passive_text,
    extract_sa_def_raise_pct,
    is_phase2_attack_eligible,
    is_slot1_position_row,
    is_slot23_position_row,
    is_unconditional_or_entrance,
    select_active_variant,
    sum_link_def_and_survival,
)
from dokkan_scouter.ai.models._coerce import safe_int
from dokkan_scouter.ai.models.card_models import snap_potential_percentage
from dokkan_scouter.ai.parsers.card_mechanics_parser import (
    ParsedActiveSkill,
    ParsedDomain,
    ParsedExSuperAttack,
    ParsedStandby,
    ParsedUnitSuperAttack,
    parse_active_skill_structured,
    parse_domain_structured,
    parse_standby_structured,
    partition_super_attacks,
)
from dokkan_scouter.ai.parsers.passive_text_rules import BEFORE_RECEIVING_PATTERNS
from dokkan_scouter.ai.parsers.skill_parser import parse_passive_snapshot

__all__ = [
    "INT_ELEMENTS",
    "PHASE_1_TIMINGS",
    "PHASE_2_TIMINGS",
    "DokkanDBStatsProtocol",
    "StructuredCardMechanics",
    "StructuredDefenseProfile",
    "clear_profile_mem_cache",
    "compute_card_mechanics",
    "compute_defense_profile",
    "compute_multi_form_profiles",
    "hydrate_defense_profiles",
    "is_phase2_attack_eligible",
    "is_slot1_position_row",
    "is_slot23_position_row",
    "is_unconditional_or_entrance",
    "select_active_variant",
    "sum_link_def_and_survival",
]


class DokkanDBStatsProtocol(Protocol):
    """Minimal protocol for fetching structured card stats, passives, and links."""

    def get_card(
        self,
        card_id: int,
        region: str = "glb",
        force_refresh: bool = False,
        cache_only: bool = False,
    ) -> dict[str, Any] | None: ...

    def get_card_stats_with_hp(
        self,
        card_id: int,
        region: str = "glb",
        force_refresh: bool = False,
        cache_only: bool = False,
    ) -> dict[str, Any] | None: ...

    def get_card_calculator_passive(
        self,
        card_id: int,
        region: str = "glb",
        force_refresh: bool = False,
        cache_only: bool = False,
    ) -> dict[str, Any] | None: ...

    def get_link_skills_lv10(
        self,
        link_ids: list[int],
        region: str = "glb",
        force_refresh: bool = False,
        cache_only: bool = False,
    ) -> dict[int, dict[str, Any]]: ...


@dataclass(frozen=True, slots=True)
class StructuredDefenseProfile:
    """Computed 55% HiPo / Link Lv.10 / 0 Skill Orb defense & survival profile."""

    base_def_55: int
    pre_attack_def: float
    post_attack_def: float
    pre_hit_dr: float
    post_attack_dr: float
    pre_hit_guard: bool
    post_attack_guard: bool
    dodge_chance: float
    int_free_dodge: float
    link_def_pct: float
    temp_guard_turns: int
    temp_dr_turns: int
    sa_def_raise_pct: float = 0.0
    temp_pre_hit_dr: float = 0.0
    temp_pre_hit_guard: bool = False
    slot1_def_pct: float = 0.0
    slot1_dr: float = 0.0
    slot1_guard: bool = False
    slot1_dodge: float = 0.0
    per_attack_dr_step: float = 0.0
    per_attack_dr_cap: float = 0.0
    temp_dodge_turns: int = 0
    temp_dodge_chance: float = 0.0
    incoming_support_def_pct: float = 0.0
    orb_def_per_sphere: float = 0.0
    orb_dr_per_sphere: float = 0.0
    orb_dodge_per_sphere: float = 0.0
    hp_cond_def_pct: float = 0.0
    hp_cond_dr: float = 0.0
    hp_cond_guard: bool = False
    prob_dodge_chance: float = 0.0
    prob_dr: float = 0.0
    prob_dr_chance: float = 0.0
    has_survive_ko: bool = False


_MAX_MEM_CACHE_ENTRIES = 2048
type _ProfileCacheKey = tuple[int, float, tuple[int, ...], str, bool, float, int]
type _MechanicsCacheKey = tuple[int, str]
_PROFILE_MEM_CACHES: WeakKeyDictionary[
    object, OrderedDict[_ProfileCacheKey, StructuredDefenseProfile]
] = WeakKeyDictionary()
_MECHANICS_MEM_CACHES: WeakKeyDictionary[
    object, OrderedDict[_MechanicsCacheKey, StructuredCardMechanics | None]
] = WeakKeyDictionary()


def _get_client_cache[K, V](
    store: WeakKeyDictionary[object, OrderedDict[K, V]],
    client: object,
) -> OrderedDict[K, V] | None:
    try:
        cache = store.get(client)
        if cache is None:
            new_cache: OrderedDict[K, V] = OrderedDict()
            store[client] = new_cache
            return new_cache
    except TypeError:
        return None
    return cache


def _lru_get[K, V](cache: OrderedDict[K, V], key: K) -> tuple[bool, V | None]:
    if key in cache:
        cache.move_to_end(key)
        return True, cache[key]
    return False, None


def _lru_set[K, V](cache: OrderedDict[K, V], key: K, value: V) -> None:
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > _MAX_MEM_CACHE_ENTRIES:
        cache.popitem(last=False)


@dataclass(frozen=True, slots=True)
class StructuredCardMechanics:
    """Cached structured Active Skill, Domain, Standby/Finish, Unit SA, EX SA, and Transform IDs."""

    active: ParsedActiveSkill | None = None
    domain: ParsedDomain | None = None
    standby: ParsedStandby | None = None
    unit_super_attacks: tuple[ParsedUnitSuperAttack, ...] = ()
    ex_super_attack: ParsedExSuperAttack | None = None
    transformation_ids: tuple[int, ...] = ()


def _empty_defense_profile() -> StructuredDefenseProfile:
    return StructuredDefenseProfile(
        base_def_55=0,
        pre_attack_def=0.0,
        post_attack_def=0.0,
        pre_hit_dr=0.0,
        post_attack_dr=0.0,
        pre_hit_guard=False,
        post_attack_guard=False,
        dodge_chance=0.0,
        int_free_dodge=0.0,
        link_def_pct=0.0,
        temp_guard_turns=0,
        temp_dr_turns=0,
        sa_def_raise_pct=0.0,
    )


def compute_defense_profile(
    card_id: int,
    lead_pct: float,
    shared_link_ids: list[int] | None = None,
    client: DokkanDBStatsProtocol | None = None,
    region: str = "glb",
    cache_only: bool = False,
    fallback_base_def_55: int = 0,
    *,
    entrance_active: bool = True,
    ally_support_def_pct: float = 0.0,
    potential_percent: int = 55,
) -> StructuredDefenseProfile:
    """Compute HiPo-aware / Link Lv.10 / 0 Skill Orb defense & survival profile for a card."""
    if client is None:
        return _empty_defense_profile()

    snapped_pot = snap_potential_percentage(potential_percent)
    eff_pot = 100 if snapped_pot >= 100 else max(55, snapped_pot)
    link_ids = [int(x) for x in (shared_link_ids or []) if int(x) > 0]
    cache_key: _ProfileCacheKey = (
        int(card_id),
        float(lead_pct),
        tuple(link_ids),
        region.lower(),
        bool(entrance_active),
        float(ally_support_def_pct),
        eff_pot,
    )
    profile_cache = (
        _get_client_cache(_PROFILE_MEM_CACHES, client)
        if (cache_only and fallback_base_def_55 <= 0)
        else None
    )
    if profile_cache is not None:
        hit, cached_prof = _lru_get(profile_cache, cache_key)
        if hit and cached_prof is not None:
            return cached_prof

    if cache_only:
        card = (
            client.get_card(card_id, region=region, cache_only=True)
            if hasattr(client, "get_card")
            else None
        ) or {}
        stats = (
            client.get_card_stats_with_hp(card_id, region=region, cache_only=True) or {}
            if card
            else {}
        )
        passive_data = (
            client.get_card_calculator_passive(card_id, region=region, cache_only=True) or {}
            if card and (stats or fallback_base_def_55 > 0)
            else {}
        )
        if not card or (not stats and fallback_base_def_55 <= 0) or not passive_data:
            empty_prof = StructuredDefenseProfile(
                base_def_55=0,
                pre_attack_def=0.0,
                post_attack_def=0.0,
                pre_hit_dr=0.0,
                post_attack_dr=0.0,
                pre_hit_guard=False,
                post_attack_guard=False,
                dodge_chance=0.0,
                int_free_dodge=0.0,
                link_def_pct=0.0,
                temp_guard_turns=0,
                temp_dr_turns=0,
                sa_def_raise_pct=0.0,
            )
            if profile_cache is not None:
                _lru_set(profile_cache, cache_key, empty_prof)
            return empty_prof
    else:
        card = client.get_card(card_id, region=region) or {}
        stats = client.get_card_stats_with_hp(card_id, region=region) or {}
        passive_data = client.get_card_calculator_passive(card_id, region=region) or {}

    base_def_55 = compute_base_def_for_potential(card, stats, potential_percent=eff_pot) or int(
        fallback_base_def_55
    )
    if base_def_55 <= 0:
        return StructuredDefenseProfile(
            base_def_55=0,
            pre_attack_def=0.0,
            post_attack_def=0.0,
            pre_hit_dr=0.0,
            post_attack_dr=0.0,
            pre_hit_guard=False,
            post_attack_guard=False,
            dodge_chance=0.0,
            int_free_dodge=0.0,
            link_def_pct=0.0,
            temp_guard_turns=0,
            temp_dr_turns=0,
            sa_def_raise_pct=0.0,
        )
    element = safe_int(card.get("element"), -1)
    int_free_dodge = 5.0 if element in INT_ELEMENTS else 0.0

    if link_ids:
        link_map = (
            client.get_link_skills_lv10(link_ids, region=region, cache_only=True)
            if cache_only
            else client.get_link_skills_lv10(link_ids, region=region)
        )
    else:
        link_map = {}
    link_def_pct, link_dr_pct, link_dodge_pct = sum_link_def_and_survival(link_map, link_ids)

    variants: list[dict[str, Any]] = cast(
        "list[dict[str, Any]]", passive_data.get("variants") or []
    )
    active_variant = select_active_variant(variants) if variants else {}
    rows: list[dict[str, Any]] = active_variant.get("rows", []) if active_variant else []
    if not rows:
        empty_prof = StructuredDefenseProfile(
            base_def_55=0,
            pre_attack_def=0.0,
            post_attack_def=0.0,
            pre_hit_dr=0.0,
            post_attack_dr=0.0,
            pre_hit_guard=False,
            post_attack_guard=False,
            dodge_chance=0.0,
            int_free_dodge=0.0,
            link_def_pct=0.0,
            temp_guard_turns=0,
            temp_dr_turns=0,
        )
        if profile_cache is not None:
            _lru_set(profile_cache, cache_key, empty_prof)
        return empty_prof

    acc = DefenseAccum(
        phase1_def_pct=float(ally_support_def_pct),
        pre_hit_dr=link_dr_pct,
        dodge_chance=int_free_dodge + link_dodge_pct,
    )
    accumulate_passive_rows(rows, acc, entrance_active=entrance_active)

    sa_def_raise_pct = extract_sa_def_raise_pct(card)
    lead_mult = 1.0 + (2.0 * lead_pct / 100.0)
    pre_attack_def = (
        base_def_55 * lead_mult * (1.0 + acc.phase1_def_pct / 100.0) * (1.0 + link_def_pct / 100.0)
    )
    post_attack_def = (
        pre_attack_def * (1.0 + acc.phase2_def_pct / 100.0) * (1.0 + sa_def_raise_pct / 100.0)
    )

    post_attack_dr_base = acc.pre_hit_dr
    passive_text = extract_active_passive_text(card)
    if passive_text and acc.pre_hit_dr > link_dr_pct:
        passive_low = passive_text.lower()
        has_before_recv = any(p in passive_low for p in BEFORE_RECEIVING_PATTERNS)
        if has_before_recv or (not acc.pre_hit_guard and acc.post_attack_guard):
            snap = parse_passive_snapshot(passive_text)
            if (has_before_recv and snap.is_once_only_dr) or (
                (snap.is_once_only_dr or snap.has_pre_attack_only_dr)
                and (snap.has_on_hit_guard or (not acc.pre_hit_guard and acc.post_attack_guard))
            ):
                post_attack_dr_base = min(acc.pre_hit_dr, float(snap.permanent_dr) + link_dr_pct)

    profile = StructuredDefenseProfile(
        base_def_55=base_def_55,
        pre_attack_def=round(pre_attack_def, 1),
        post_attack_def=round(post_attack_def, 1),
        pre_hit_dr=min(100.0, acc.pre_hit_dr),
        post_attack_dr=min(100.0, post_attack_dr_base + acc.post_attack_dr_add),
        pre_hit_guard=acc.pre_hit_guard,
        post_attack_guard=acc.pre_hit_guard or acc.post_attack_guard,
        dodge_chance=min(100.0, acc.dodge_chance),
        int_free_dodge=int_free_dodge,
        link_def_pct=link_def_pct,
        temp_guard_turns=acc.temp_guard_turns,
        temp_dr_turns=acc.temp_dr_turns,
        sa_def_raise_pct=sa_def_raise_pct,
        temp_pre_hit_dr=min(100.0, acc.temp_pre_hit_dr),
        temp_pre_hit_guard=acc.temp_pre_hit_guard,
        slot1_def_pct=acc.slot1_def_pct,
        slot1_dr=min(100.0, acc.slot1_dr),
        slot1_guard=acc.slot1_guard,
        slot1_dodge=min(100.0, acc.slot1_dodge),
        per_attack_dr_step=acc.per_attack_dr_step,
        per_attack_dr_cap=acc.per_attack_dr_cap,
        temp_dodge_turns=acc.temp_dodge_turns,
        temp_dodge_chance=min(100.0, acc.temp_dodge_chance),
        incoming_support_def_pct=float(ally_support_def_pct),
        orb_def_per_sphere=acc.orb_def_per_sphere,
        orb_dr_per_sphere=min(100.0, acc.orb_dr_per_sphere),
        orb_dodge_per_sphere=min(100.0, acc.orb_dodge_per_sphere),
        hp_cond_def_pct=acc.hp_cond_def_pct,
        hp_cond_dr=min(100.0, acc.hp_cond_dr),
        hp_cond_guard=acc.hp_cond_guard,
        prob_dodge_chance=min(100.0, acc.prob_dodge_chance),
        prob_dr=min(100.0, acc.prob_dr),
        prob_dr_chance=min(100.0, acc.prob_dr_chance),
        has_survive_ko=acc.has_survive_ko,
    )
    if profile_cache is not None:
        _lru_set(profile_cache, cache_key, profile)
    return profile


def clear_profile_mem_cache() -> None:
    """Clears the in-memory structured defense profile & mechanics caches."""
    _PROFILE_MEM_CACHES.clear()
    _MECHANICS_MEM_CACHES.clear()


def compute_card_mechanics(
    card_id: int,
    *,
    client: DokkanDBStatsProtocol | None = None,
    region: str = "glb",
    cache_only: bool = True,
) -> StructuredCardMechanics | None:
    """Returns cached structured Active Skill, Domain, Standby, and transformation IDs."""
    cid = int(card_id)
    if cid <= 0 or client is None:
        return None
    mkey: _MechanicsCacheKey = (cid, region.lower())
    mech_cache = _get_client_cache(_MECHANICS_MEM_CACHES, client) if cache_only else None
    if mech_cache is not None:
        hit, cached_mech = _lru_get(mech_cache, mkey)
        if hit:
            return cached_mech

    card = client.get_card(cid, region=region, cache_only=cache_only)
    if not isinstance(card, dict) or not card:
        if mech_cache is not None:
            _lru_set(mech_cache, mkey, None)
        return None

    raw_tids: Any = card.get("transformation_ids") or []
    tids = tuple(
        t
        for x in (cast("list[Any]", raw_tids) if isinstance(raw_tids, list) else [])
        if (t := safe_int(x, 0)) > 0
    )
    standby_form_card = (
        client.get_card(tids[0], region=region, cache_only=cache_only)
        if (tids and (card.get("standby_skill_name") or card.get("standby_skill_effect")))
        else None
    )
    _, unit_sas, ex_sa = partition_super_attacks(
        card,
        card_is_eza=bool(
            card.get("special_descriptions_eza") or card.get("eza_passive_skill_description")
        ),
    )
    mech = StructuredCardMechanics(
        active=parse_active_skill_structured(card),
        domain=parse_domain_structured(card),
        standby=parse_standby_structured(card, list(tids), standby_form_data=standby_form_card),
        unit_super_attacks=unit_sas,
        ex_super_attack=ex_sa,
        transformation_ids=tids,
    )
    if mech_cache is not None:
        _lru_set(mech_cache, mkey, mech)
    return mech


def compute_multi_form_profiles(
    card_id: int,
    lead_pct: float,
    *,
    transformation_ids: list[int] | None = None,
    shared_link_ids: list[int] | None = None,
    client: DokkanDBStatsProtocol | None = None,
    region: str = "glb",
    cache_only: bool = True,
    potential_percent: int = 55,
) -> dict[int, StructuredDefenseProfile]:
    """Computes HiPo-aware profiles for base `card_id` and all its transformed/standby/exchange forms."""
    profiles: dict[int, StructuredDefenseProfile] = {}
    base_prof = compute_defense_profile(
        card_id,
        lead_pct=lead_pct,
        shared_link_ids=shared_link_ids,
        client=client,
        region=region,
        cache_only=cache_only,
        potential_percent=potential_percent,
    )
    if base_prof.base_def_55 > 0:
        profiles[int(card_id)] = base_prof

    tids: list[int] = [int(t) for t in (transformation_ids or []) if int(t) > 0]
    if not tids:
        mech = compute_card_mechanics(card_id, client=client, region=region, cache_only=cache_only)
        if mech is not None:
            tids = list(mech.transformation_ids)

    for tid in tids:
        f_prof = compute_defense_profile(
            tid,
            lead_pct=lead_pct,
            shared_link_ids=shared_link_ids,
            client=client,
            region=region,
            cache_only=cache_only,
            fallback_base_def_55=base_prof.base_def_55,
            potential_percent=potential_percent,
        )
        if f_prof.base_def_55 > 0:
            profiles[tid] = f_prof
    return profiles


def hydrate_defense_profiles(
    card_ids: list[int],
    *,
    include_transformations: bool = True,
    client: DokkanDBStatsProtocol | None = None,
    region: str = "glb",
) -> int:
    """Ensures 55% HiPo stats and calculator passive rows are cached on disk for `card_ids` (and transforms)."""
    if client is None:
        return 0
    hydrated = 0
    seen: set[int] = set()
    queue: list[int] = sorted({int(x) for x in card_ids if int(x) > 0})
    while queue:
        cid = queue.pop(0)
        if cid in seen:
            continue
        seen.add(cid)
        with contextlib.suppress(KeyError, ValueError, TypeError, OSError, RuntimeError):
            card = client.get_card(cid, region=region)
            stats = client.get_card_stats_with_hp(cid, region=region)
            passive = client.get_card_calculator_passive(cid, region=region)
            if card and (stats or cid >= 4_000_000) and passive:
                hydrated += 1
            if include_transformations and isinstance(card, dict):
                raw_tids: Any = card.get("transformation_ids") or []
                if isinstance(raw_tids, list):
                    for raw_tid in cast("list[Any]", raw_tids):
                        tid = safe_int(raw_tid, 0)
                        if tid > 0 and tid not in seen:
                            queue.append(tid)
    if hydrated > 0:
        clear_profile_mem_cache()
    return hydrated
