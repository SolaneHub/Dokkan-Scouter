"""Unified passive/SA/leader tag parsing and conditional team defense evaluation."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from dokkan_scouter.ai.models.card_models import (
    DefenseProfile,
    TeamConditionalBuff,
    build_defense_profile,
    team_buffs_from_parsed,
)
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags, SATags
from dokkan_scouter.ai.parsers.passive_text_rules import (
    BEFORE_RECEIVING_PATTERNS,
    BUILDUP_ACTION_PATTERNS,
    DOMAIN_CONDITIONAL_PATTERNS,
    DR_VALUE_RE,
    GUARD_PHRASES,
    extract_enemy_condition_targets,
    extract_sot_def_percent,
    has_orb_conditional_defense_clause,
    is_ally_targeted_defense_line,
    join_continuation_lines,
    parse_dodge_percentage_from_text,
    split_sections_lower,
)
from dokkan_scouter.ai.parsers.skill_parser import (
    ParsedLeaderSpec,
    ParsedPassiveSnapshot,
    ParsedSATags,
    extract_passive_tactical_flags,
    parse_leader_spec_data,
    parse_passive_snapshot,
    parse_sa_tags_data,
    parse_team_conditional_buff_data,
)


def passive_tags_from_snapshot(snap: ParsedPassiveSnapshot) -> PassiveTags:
    """Converts a ParsedPassiveSnapshot into a PassiveTags model."""
    return PassiveTags(
        slot1_viable=snap.slot1_viable,
        dr_base_percent=snap.dr_base_for_tags,
        permanent_dr_percent=snap.pre_hit_dr,
        dr_turns_limit=snap.dr_turns_limit,
        is_dr_permanent=snap.is_dr_permanent,
        dodge_chance_percent=snap.base_dodge,
        dodge_turns_limit=snap.dodge_turns_limit,
        is_dodge_permanent=snap.is_dodge_permanent,
        has_guard=snap.has_tag_guard,
        is_guard_permanent=snap.is_guard_permanent,
        is_guard_unconditional=snap.is_guard_unconditional,
        guard_turns_limit=snap.guard_turns_limit,
        has_revive=snap.has_revive,
        has_taunt=snap.has_taunt,
        has_support=snap.has_support,
        has_standby=snap.has_standby,
        has_domain=snap.has_domain,
        has_orb_changing=snap.has_orb_changing,
        has_rainbow_orb_changing=snap.has_rainbow_orb_changing,
        has_orb_conditional_dr=snap.has_orb_conditional_dr,
        has_orb_conditional_dodge=snap.has_orb_conditional_dodge,
        has_orb_conditional_guard=snap.has_orb_conditional_guard,
        is_orb_hungry=snap.is_orb_hungry,
        has_on_hit_defense=snap.has_on_hit_defense,
        has_on_hit_guard=snap.has_on_hit_guard,
        has_on_hit_dr=snap.has_on_hit_dr,
        has_on_hit_def=snap.has_on_hit_def,
        is_once_only_dr=snap.is_once_only_dr,
        has_pre_attack_only_dr=snap.has_pre_attack_only_dr,
        pre_attack_dr_percent=snap.pre_attack_dr,
        pre_attack_dr_ki_req=snap.pre_attack_ki_req,
        has_pre_attack_only_guard=snap.has_pre_attack_only_guard,
        pre_hit_guard=snap.pre_hit_guard,
        pre_hit_dr_percent=snap.pre_hit_dr,
        has_slot_2_3_buff=snap.has_slot_2_3_buff,
        has_slot_2_3_guard=snap.has_slot_2_3_guard,
        has_slot_1_only_guard=snap.has_slot_1_only_guard,
        has_slot_1_only_dr=snap.has_slot_1_only_dr,
        has_slot_1_buff=snap.has_slot_1_buff,
        has_slot_2_buff=snap.has_slot_2_buff,
        has_slot_3_buff=snap.has_slot_3_buff,
        is_slot_1_or_3_only=snap.is_slot_1_or_3_only,
        slot_1_dr_percent=snap.slot_1_dr,
        slot_1_dodge_percent=snap.slot_1_dodge,
        slot_3_dr_percent=snap.slot_3_dr,
        slot_3_dodge_percent=snap.slot_3_dodge,
        has_enemy_conditional_defense=snap.has_enemy_conditional_defense,
        enemy_conditional_categories=list(snap.enemy_conditional_categories),
        enemy_conditional_classes=list(snap.enemy_conditional_classes),
        enemy_conditional_dr=snap.enemy_conditional_dr,
        enemy_conditional_guard=snap.enemy_conditional_guard,
        enemy_conditional_dodge=snap.enemy_conditional_dodge,
        has_sa_nullification=snap.mechanics.has_sa_nullify or snap.mechanics.has_ki_blast_absorb,
        has_counter=snap.mechanics.has_counter,
        has_passive_revive=snap.has_revive,
        ally_granted_dr=snap.mechanics.ally_support_dr_pct,
        ally_granted_guard=False,
        team_conditional_buffs=team_buffs_from_parsed(snap.team_conditional_buffs),
    )


def sa_tags_from_parsed(sa: ParsedSATags) -> SATags:
    """Converts ParsedSATags into an SATags model."""
    return SATags(
        stacks_def=sa.stacks_def,
        stacks_atk=sa.stacks_atk,
        raise_def_turns=sa.raise_def_turns,
        raise_atk_turns=sa.raise_atk_turns,
        is_aoe=sa.is_aoe,
    )


def leader_spec_from_parsed(parsed: ParsedLeaderSpec) -> LeaderSkillSpec:
    """Converts a ParsedLeaderSpec into a LeaderSkillSpec model."""
    return LeaderSkillSpec(
        main_category_ids=list(parsed.main_category_ids),
        extra_category_ids=list(parsed.extra_category_ids),
        sub_elements_classes=list(parsed.sub_elements_classes),
        base_boost_pct=parsed.base_boost_pct,
        extra_boost_pct=parsed.extra_boost_pct,
        sub_boost_pct=parsed.sub_boost_pct,
        hp_stat_pct=parsed.hp_stat_pct,
        atk_stat_pct=parsed.atk_stat_pct,
        def_stat_pct=parsed.def_stat_pct,
        category_base_boosts=dict(parsed.category_base_boosts),
        extra_eligible_main_category_ids=list(parsed.extra_eligible_main_category_ids),
    )


def parse_team_conditional_buffs(raw_text: str) -> list[TeamConditionalBuff]:
    """Parses defensive buffs gated by team composition or turn allies."""
    return team_buffs_from_parsed(parse_team_conditional_buff_data(raw_text))


def parse_sa_tags(sa_text: str) -> SATags:
    """Parses Super Attack text to determine stacking, turn duration, AoE, and ATK debuffs."""
    return sa_tags_from_parsed(parse_sa_tags_data(sa_text))


def parse_passive_tags(passive_text: str, sa_tags: SATags | None = None) -> PassiveTags:
    """Parses tactical tags from passive skill text into PassiveTags."""
    _ = sa_tags
    text = passive_text or ""
    snap = parse_passive_snapshot(text)
    tags = passive_tags_from_snapshot(snap)
    flags = extract_passive_tactical_flags(text)
    tags.has_sa_nullification = tags.has_sa_nullification or flags.has_sa_nullification
    tags.has_counter = tags.has_counter or flags.has_counter
    tags.has_passive_revive = flags.has_passive_revive
    tags.ally_granted_dr = max(tags.ally_granted_dr, flags.ally_granted_dr)
    tags.ally_granted_guard = tags.ally_granted_guard or flags.ally_granted_guard
    return tags


def parse_leader_spec(
    leader_text: str,
    categories_catalog: list[dict[str, Any]] | None = None,
) -> LeaderSkillSpec:
    """Parses Leader Skill text into a structured LeaderSkillSpec."""
    return leader_spec_from_parsed(
        parse_leader_spec_data(leader_text, categories_catalog=categories_catalog)
    )


def get_defense_profile(card: Any) -> DefenseProfile:
    """Returns precomputed DefenseProfile in O(1), parsing once only for duck-typed objects."""
    prof = getattr(card, "defense_profile", None)
    if isinstance(prof, DefenseProfile):
        return prof
    passive = getattr(card, "passive_skill", "") or ""
    sa = getattr(card, "super_attack", "") or ""
    active = getattr(card, "active_skill_effect", "") or ""
    snap = parse_passive_snapshot(passive, sa, active)
    return build_defense_profile(
        snap,
        getattr(card, "base_form", None),
        has_passive_text=bool(passive.strip()),
    )


def parse_defense_mechanics(card: Any) -> dict[str, Any]:
    """Returns defensive/tactical attributes dictionary backed by precomputed DefenseProfile."""
    return get_defense_profile(card).to_legacy_dict()


def _card_is_extreme(c: Any) -> bool:
    elem = getattr(c, "element", 0) or 0
    return bool(getattr(c, "is_extreme", False) or elem >= 20)


def _card_is_super(c: Any) -> bool:
    elem = getattr(c, "element", 0) or 0
    return bool(getattr(c, "is_super", False) or (10 <= elem < 20))


def _card_cats_lower(c: Any) -> set[str]:
    return {str(tc).lower() for tc in (getattr(c, "categories", None) or ())}


def _evaluate_team_buff(
    b: TeamConditionalBuff,
    card: Any,
    team: list[Any],
    extreme_count: int,
    super_count: int,
    total_allies: int,
    team_cats_list: list[set[str]],
) -> tuple[bool, int, int]:
    """Evaluates a single TeamConditionalBuff returning (activated, per_ally_dr_add, per_ally_dodge_add)."""
    c_type = b.condition_type
    if c_type in ("class_count", "dual_orb_class"):
        cnt = extreme_count if b.req_class == "Extreme" else super_count
        return cnt >= b.min_allies, 0, 0

    if c_type == "all_class":
        cnt = extreme_count if b.req_class == "Extreme" else super_count
        req_cats = [x.lower() for x in b.req_categories]
        cat_match = False
        if req_cats:
            self_id = getattr(card, "id", None)
            cat_match = any(
                any(rc in cats for rc in req_cats)
                for member, cats in zip(team, team_cats_list, strict=True)
                if member is not card and getattr(member, "id", None) != self_id
            )
        return (cnt == total_allies and total_allies > 0) or cat_match, 0, 0

    if c_type == "turn_allies":
        req_cats = [x.lower() for x in b.req_categories]
        matching = 0
        for member, cats in zip(team, team_cats_list, strict=True):
            if (b.req_class == "Extreme" and not _card_is_extreme(member)) or (
                b.req_class == "Super" and not _card_is_super(member)
            ):
                continue
            if req_cats and not any(rc in cats for rc in req_cats):
                continue
            matching += 1
        return matching >= b.min_allies, 0, 0

    if c_type == "category_count":
        req_cats = [x.lower() for x in b.req_categories]
        cnt = sum(1 for cats in team_cats_list if any(rc in cats for rc in req_cats))
        return cnt >= b.min_allies, 0, 0

    if c_type == "another_category":
        req_cats = [x.lower() for x in b.req_categories]
        cnt = sum(1 for cats in team_cats_list if any(rc in cats for rc in req_cats))
        self_cats = _card_cats_lower(card)
        satisfied = cnt >= 2 or (cnt >= 1 and any(rc not in self_cats for rc in req_cats))
        return satisfied, 0, 0

    if c_type == "per_name":
        substr = (b.name_substr or "").lower()
        name_cnt = sum(
            1 for member in team if substr in (getattr(member, "name", "") or "").lower()
        )
        add_dr = min(b.max_dr or 999, name_cnt * b.per_ally_dr) if b.per_ally_dr else 0
        add_dodge = min(b.max_dodge or 999, name_cnt * b.per_ally_dodge) if b.per_ally_dodge else 0
        return False, add_dr, add_dodge

    if c_type == "per_category":
        req_cats = [x.lower() for x in b.req_categories]
        cat_cnt = sum(1 for cats in team_cats_list if any(rc in cats for rc in req_cats))
        add_dr = min(b.max_dr or 999, cat_cnt * b.per_ally_dr) if b.per_ally_dr else 0
        add_dodge = min(b.max_dodge or 999, cat_cnt * b.per_ally_dodge) if b.per_ally_dodge else 0
        return False, add_dr, add_dodge

    return False, 0, 0


_ALLY_DR_PLUS_RE = re.compile(r"damage\s+reduction\s+rate\s*\+\s*(\d+)%", re.IGNORECASE)
_ALLY_CAT_TARGET_RE = re.compile(r'"([^"]+)"\s+category\s+allies', re.IGNORECASE)


@lru_cache(maxsize=2048)
def _parse_ally_defense_grants(
    passive: str,
) -> tuple[tuple[str, tuple[str, ...], int, bool, int], ...]:
    """Parse and cache ally-targeted DR/Guard/Dodge grants from a passive string."""
    if not passive or "allies" not in passive.lower():
        return ()
    grants: list[tuple[str, tuple[str, ...], int, bool, int]] = []
    for _header, content in split_sections_lower(passive):
        for line in join_continuation_lines(content):
            line_clean = " ".join(line.split())
            if not is_ally_targeted_defense_line(line_clean):
                continue
            dr = sum(int(d) for d in DR_VALUE_RE.findall(line_clean)) + sum(
                int(d) for d in _ALLY_DR_PLUS_RE.findall(line_clean)
            )
            guard = (
                "guard" in line_clean
                and "chance of guarding" not in line_clean
                and "disables enemy" not in line_clean
                and (
                    any(k in line_clean for k in GUARD_PHRASES)
                    or "guards all" in line_clean
                    or "guard all" in line_clean
                )
            )
            dodge = (
                parse_dodge_percentage_from_text(line_clean)
                if any(k in line_clean for k in ("evad", "evasion", "dodge"))
                else 0
            )
            if dr <= 0 and not guard and dodge <= 0:
                continue
            if "super class allies" in line_clean:
                target_kind = "super"
                cats: tuple[str, ...] = ()
            elif "extreme class allies" in line_clean:
                target_kind = "extreme"
                cats = ()
            else:
                cat_matches = tuple(
                    cat.strip().lower() for cat in _ALLY_CAT_TARGET_RE.findall(line_clean)
                )
                target_kind = "cats" if cat_matches else "all"
                cats = cat_matches
            grants.append((target_kind, cats, dr, guard, dodge))
    return tuple(grants)


def _compute_incoming_ally_defense(card: Any, team: list[Any]) -> tuple[int, bool, int]:
    """Aggregates DR%, Guard, and Dodge% granted to `card` by teammates' ally-targeted lines."""
    card_id = getattr(card, "id", None)
    card_cats = _card_cats_lower(card)
    card_is_super = _card_is_super(card)
    card_is_ext = _card_is_extreme(card)
    ally_dr = 0
    ally_guard = False
    ally_dodge = 0
    skipped_self = False
    for ally in team:
        if not skipped_self and (
            ally is card or (card_id is not None and getattr(ally, "id", None) == card_id)
        ):
            skipped_self = True
            continue
        passive = str(getattr(ally, "passive_skill", "") or "")
        for target_kind, cats, dr, guard, dodge in _parse_ally_defense_grants(passive):
            if target_kind == "super" and not card_is_super:
                continue
            if target_kind == "extreme" and not card_is_ext:
                continue
            if target_kind == "cats" and not any(cat in card_cats for cat in cats):
                continue
            ally_dr += dr
            if guard:
                ally_guard = True
            ally_dodge += dodge
    return min(80, ally_dr), ally_guard, min(100, ally_dodge)


def calculate_team_conditional_defense(card: Any, team: list[Any] | None) -> dict[str, Any]:
    """Calculates dynamic DR, Guard, and Dodge activated by team composition."""
    prof = get_defense_profile(card)
    buffs = prof.team_conditional_buffs
    has_text = bool((getattr(card, "passive_skill", "") or "").strip())

    if buffs or has_text:
        base_dr = prof.pre_hit_dr
        base_guard = prof.pre_hit_guard
        base_dodge = prof.base_dodge if has_text else prof.dodge_chance_percent
    else:
        base_dr = prof.max_dr
        base_guard = prof.has_guard
        base_dodge = prof.dodge_chance_percent

    if not team:
        return {
            "dr": base_dr,
            "post_attack_dr": base_dr,
            "orb_post_attack_dr": base_dr,
            "guard": base_guard,
            "dodge": base_dodge,
            "def_pct_bonus": 0,
            "on_receive_def_pct": 0,
            "ki_with_orb_bonus": 0,
            "grants_additional_sa": False,
            "ally_support_pct": 0,
            "is_slot1_safe": False,
            "bypasses_orb_requirement": False,
        }

    ally_dr, ally_guard, ally_dodge = _compute_incoming_ally_defense(card, team)

    if not buffs:
        dr_tot = base_dr + ally_dr
        guard_tot = base_guard or ally_guard
        dodge_tot = base_dodge + ally_dodge
        is_safe = (
            (guard_tot and dr_tot >= 30)
            or dr_tot >= 50
            or dodge_tot >= 70
            or (
                guard_tot
                and not prof.has_on_hit_defense
                and not prof.has_orb_conditional_defense
                and not prof.has_slot_2_3_guard
            )
        )
        return {
            "dr": dr_tot,
            "post_attack_dr": dr_tot,
            "orb_post_attack_dr": dr_tot,
            "guard": guard_tot,
            "dodge": dodge_tot,
            "def_pct_bonus": 0,
            "on_receive_def_pct": 0,
            "ki_with_orb_bonus": 0,
            "grants_additional_sa": False,
            "ally_support_pct": 0,
            "is_slot1_safe": is_safe,
            "bypasses_orb_requirement": False,
        }

    extreme_count = sum(1 for c in team if _card_is_extreme(c))
    super_count = sum(1 for c in team if _card_is_super(c))
    total_allies = len(team)
    team_cats_list = [_card_cats_lower(c) for c in team]

    dr = base_dr + ally_dr
    post_dr = base_dr + ally_dr
    orb_post_dr = base_dr + ally_dr
    guard = base_guard or ally_guard
    dodge = base_dodge + ally_dodge
    def_pct_bonus = 0
    on_recv_def_pct = 0
    ki_with_orb_bonus = 0
    grants_add_sa = False
    ally_support_pct = 0
    bypasses_orbs = False
    satisfied_or_groups: set[int] = set()

    for b in buffs:
        if b.or_group_id > 0 and b.or_group_id in satisfied_or_groups:
            continue
        satisfied, add_dr, add_dodge = _evaluate_team_buff(
            b, card, team, extreme_count, super_count, total_allies, team_cats_list
        )
        dr += add_dr
        post_dr += add_dr
        orb_post_dr += add_dr
        dodge += add_dodge
        if satisfied:
            if b.or_group_id > 0:
                satisfied_or_groups.add(b.or_group_id)
            dr += b.dr_percent
            if not b.is_pre_attack_only_dr:
                post_dr += b.dr_percent
                orb_post_dr += b.dr_percent
            if b.has_guard:
                guard = True
            dodge += b.dodge_percent
            def_pct_bonus += b.def_percent
            if b.is_on_receive_def:
                on_recv_def_pct += b.def_percent
            ki_with_orb_bonus += b.ki_with_orb_bonus
            grants_add_sa = grants_add_sa or b.grants_additional_sa
            ally_support_pct = min(80, ally_support_pct + b.ally_support_pct)
            if b.has_orb_alternative and (b.dr_percent > 0 or b.has_guard or b.dodge_percent > 0):
                bypasses_orbs = True
        elif b.has_orb_alternative and 0 < b.orb_count <= 5 and not b.is_pre_attack_only_dr:
            # In Slot 2/3, collecting <=5 Ki Spheres before post-attack hits reliably activates low/mid orb tiers
            orb_post_dr += b.dr_percent

    if prof.has_orb_conditional_defense or prof.is_orb_hungry:
        is_slot1_safe = bool(bypasses_orbs and ((guard and dr >= 30) or dr >= 50 or dodge >= 70))
    else:
        is_slot1_safe = (
            (guard and dr >= 30)
            or dr >= 50
            or dodge >= 70
            or (guard and not prof.has_on_hit_defense and not prof.has_slot_2_3_guard)
        )

    return {
        "dr": dr,
        "post_attack_dr": post_dr,
        "orb_post_attack_dr": orb_post_dr,
        "guard": guard,
        "dodge": dodge,
        "def_pct_bonus": def_pct_bonus,
        "on_receive_def_pct": on_recv_def_pct,
        "ki_with_orb_bonus": ki_with_orb_bonus,
        "grants_additional_sa": grants_add_sa,
        "ally_support_pct": ally_support_pct,
        "is_slot1_safe": is_slot1_safe,
        "bypasses_orb_requirement": bypasses_orbs,
    }


_ALL_ALLIES_DEF_RE = re.compile(
    r"all\s+allies['’]?\s+(?:ki\s*\+\d+\s+and\s+)?(?:atk\s*&\s*)?def\s*(?:\+\s*)?(\d+)%",
    re.IGNORECASE,
)
_CAT_ALLIES_DEF_RE = re.compile(
    r'"([^"]+)"\s+category\s+allies[\'’]?\s+(?:ki\s*\+\d+\s+and\s+)?(?:atk\s*&\s*)?def\s*(?:\+\s*)?(\d+)%',
    re.IGNORECASE,
)
_CLASS_ALLIES_DEF_RE = re.compile(
    r"(super|extreme)\s+class\s+allies['’]?\s+(?:ki\s*\+\d+\s+and\s+)?(?:atk\s*&\s*)?def\s*(?:\+\s*)?(\d+)%",
    re.IGNORECASE,
)


@lru_cache(maxsize=2048)
def _parse_ally_support_text(
    passive: str,
) -> tuple[float, tuple[tuple[str, float], ...], float, float]:
    all_pct = 0.0
    for m in _ALL_ALLIES_DEF_RE.finditer(passive):
        all_pct += float(int(m.group(1)))
    cat_pcts = tuple(
        (m.group(1).strip().lower(), float(int(m.group(2))))
        for m in _CAT_ALLIES_DEF_RE.finditer(passive)
    )
    sup_pct = 0.0
    ext_pct = 0.0
    for m in _CLASS_ALLIES_DEF_RE.finditer(passive):
        cls_low = m.group(1).strip().lower()
        val = float(int(m.group(2)))
        if cls_low == "super":
            sup_pct += val
        else:
            ext_pct += val
    return all_pct, cat_pcts, sup_pct, ext_pct


def compute_incoming_ally_support(card: Any, team: list[Any] | None) -> float:
    """Estimate average per-turn DEF% support received by `card` from teammates on `team`."""
    if not team:
        return 0.0
    card_id = getattr(card, "id", None)
    card_cats = _card_cats_lower(card)
    card_is_super = _card_is_super(card)
    card_is_ext = _card_is_extreme(card)

    support_values: list[float] = []
    skipped_self = False
    for ally in team:
        if not skipped_self and (
            ally is card or (card_id is not None and getattr(ally, "id", None) == card_id)
        ):
            skipped_self = True
            continue
        passive = str(getattr(ally, "passive_skill", "") or "")
        if not passive or "allies" not in passive.lower():
            continue
        all_pct, cat_pcts, sup_pct, ext_pct = _parse_ally_support_text(passive)
        ally_supp = all_pct
        for cat_name, val in cat_pcts:
            if cat_name in card_cats:
                ally_supp += val
        if card_is_super:
            ally_supp += sup_pct
        if card_is_ext:
            ally_supp += ext_pct
        if ally_supp > 0:
            support_values.append(min(80.0, ally_supp))
    if not support_values:
        return 0.0
    # In a 3-unit rotation (2 main + 1 floater), at most 2 teammates share the turn with `card`.
    support_values.sort(reverse=True)
    return min(80.0, sum(support_values[:2]) * 0.5)


__all__ = [
    "BEFORE_RECEIVING_PATTERNS",
    "BUILDUP_ACTION_PATTERNS",
    "DOMAIN_CONDITIONAL_PATTERNS",
    "calculate_team_conditional_defense",
    "compute_incoming_ally_support",
    "extract_enemy_condition_targets",
    "extract_sot_def_percent",
    "get_defense_profile",
    "has_orb_conditional_defense_clause",
    "is_ally_targeted_defense_line",
    "leader_spec_from_parsed",
    "parse_defense_mechanics",
    "parse_dodge_percentage_from_text",
    "parse_leader_spec",
    "parse_passive_tags",
    "parse_sa_tags",
    "parse_team_conditional_buffs",
    "passive_tags_from_snapshot",
    "sa_tags_from_parsed",
]
