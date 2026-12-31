"""Pure stage-boss payload assembly for DokkanDB event-stats, enemy skills, and AI conditions."""

from __future__ import annotations

import re
from typing import Any, cast

_AOE_TOKENS = ("all enemies", "all targets", "entire party", "aoe")
_CRIT_DEF_IGNORE_RE = re.compile(r"ignores?\s+(\d+)%\s*def", re.IGNORECASE)
_CRIT_MULT_RE = re.compile(r"(\d+(?:\.\d+)?)x\s*(?:multiplier|damage)", re.IGNORECASE)
_KI_SPHERE_DMG_TYPE_RE = re.compile(
    r"per\s+(agl|teq|int|str|phy|rainbow)?\s*ki\s+sphere",
    re.IGNORECASE,
)
_KI_SPHERE_DMG_AMT_RE = re.compile(r"(\d[\d,]*)\s+damage", re.IGNORECASE)
_AURA_ATK_DEBUFF_RE = re.compile(
    r"(?:all\s+)?enemies['\u2019]?\s*atk\s*-\s*(\d+)%",
    re.IGNORECASE,
)
_CATEGORY_DEBUFF_RE = re.compile(
    r'(atk|def|damage\s+reduction(?:\s+rate)?)\s*-\s*(\d+)%\s+when\s+(?:a|an)\s+"([^"]+)"\s+category',
    re.IGNORECASE,
)

_ACTION_TYPE_NAMES: dict[int, str] = {
    0: "None",
    1: "Normal",
    2: "Super Attack 1",
    3: "Super Attack 2",
    4: "Super Attack 3",
}


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _extract_sa_row_effects(
    specials_rows: list[dict[str, Any]],
    card_special_id: int | None,
) -> dict[str, Any]:
    """Extracts structured enemy Super Attack side effects (DEF/ATK down, ATK raise, seal, stun, AoE)."""
    lowers_def_pct = 0
    lowers_atk_pct = 0
    raises_atk_pct = 0
    seals_sa = False
    stuns = False
    is_aoe = False

    for row in specials_rows:
        if card_special_id is not None and _to_int(row.get("card_special_id"), -1) not in (
            -1,
            card_special_id,
        ):
            continue
        eff = _to_int(row.get("efficacy_type"), -1)
        calc = _to_int(row.get("calc_option"), -1)
        target = _to_int(row.get("target_type"), -1)
        v1 = _to_int(row.get("eff_value1"), 0)
        v2 = _to_int(row.get("eff_value2"), 0)

        if target == 4:
            is_aoe = True
        if eff == 48:
            seals_sa = True
        elif eff == 47:
            stuns = True
        elif calc == 3 and target in (3, 4):
            # Debuff targeting player
            if eff == 1:
                lowers_atk_pct = max(lowers_atk_pct, v1)
            elif eff == 2:
                lowers_def_pct = max(lowers_def_pct, v1)
            elif eff == 3:
                lowers_atk_pct = max(lowers_atk_pct, v1)
                lowers_def_pct = max(lowers_def_pct, v2 or v1)
        elif calc == 2 and target == 1 and eff in (1, 3):
            # Self ATK raise on Super Attack
            raises_atk_pct = max(raises_atk_pct, v1)

    return {
        "lowers_def_pct": lowers_def_pct,
        "lowers_atk_pct": lowers_atk_pct,
        "raises_atk_pct": raises_atk_pct,
        "seals_sa": seals_sa,
        "stuns": stuns,
        "is_aoe": is_aoe,
    }


def _collect_chained_ai_groups(
    start_ai_type: int,
    ai_map: dict[int, list[dict[str, Any]]],
    *,
    max_depth: int = 6,
) -> list[list[dict[str, Any]]]:
    """Traverses `next_ai_type` transitions (e.g. Countdown -> Nuke) without revisiting cycles."""
    if start_ai_type <= 0 or start_ai_type not in ai_map:
        return []
    groups: list[list[dict[str, Any]]] = []
    visited: set[int] = set()
    queue: list[int] = [start_ai_type]
    while queue and len(groups) < max_depth:
        cur = queue.pop(0)
        if cur in visited or cur not in ai_map:
            continue
        visited.add(cur)
        rows = ai_map[cur]
        groups.append(rows)
        for row in rows:
            nxt = _to_int(row.get("next_ai_type"), 0)
            if nxt > 0 and nxt not in visited and nxt in ai_map:
                queue.append(nxt)
    return groups


def _build_action_summary(ai_groups: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Normalizes raw enemy AI condition groups (including `next_ai_type` steps) into action summary entries."""
    if not ai_groups:
        return []
    is_scripted = len(ai_groups) > 1 or any(
        _to_int(r.get("next_ai_type"), 0) > 0 for grp in ai_groups for r in grp
    )
    summary: list[dict[str, Any]] = []
    for ai_rows in ai_groups:
        total_weight = sum(max(0, _to_int(r.get("weight"), 0)) for r in ai_rows)
        for row in ai_rows:
            action_type = _to_int(row.get("action_type"), 1)
            weight = max(0, _to_int(row.get("weight"), 0))
            chance_pct = round((weight * 100.0) / total_weight, 1) if total_weight > 0 else 0.0
            summary.append(
                {
                    "action_type": action_type,
                    "action_name": _ACTION_TYPE_NAMES.get(action_type, f"Action {action_type}"),
                    "weight": weight,
                    "chance_pct": chance_pct,
                    "max_per_turn": _to_int(row.get("max_num_per_turn"), 0),
                    "cooldown": _to_int(row.get("min_interval"), 0),
                    "attack_order": _to_int(row.get("attack_order"), -1),
                    "hp_rate_begin": _to_int(row.get("hp_rate_begin"), 0),
                    "hp_rate_end": _to_int(row.get("hp_rate_end"), 100),
                    "atk_rate_1": _to_int(row.get("atk_rate_1"), 100),
                    "atk_rate_2": _to_int(row.get("atk_rate_2"), 100),
                    "ai_type": _to_int(row.get("ai_type"), 0),
                    "next_ai_type": _to_int(row.get("next_ai_type"), 0),
                    "is_scripted": is_scripted,
                }
            )
    return summary


def _build_super_attacks(
    card: dict[str, Any],
    enemy_atk: int,
    action_summary: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combines enemy card Super Attack definitions with AI action weights, slots, and multipliers."""
    sa_names: list[Any] = list(card.get("special_names") or [])
    sa_descs: list[Any] = list(
        card.get("special_descriptions_eza") or card.get("special_descriptions") or []
    )
    sa_types: list[Any] = list(card.get("special_types") or [])
    sa_rates: list[Any] = list(card.get("special_increase_rates") or [])
    sa_ids: list[Any] = list(card.get("special_ids") or [])
    specials_rows: list[dict[str, Any]] = [
        cast("dict[str, Any]", r)
        for r in cast("list[Any]", card.get("specials_rows") or [])
        if isinstance(r, dict)
    ]

    sa_actions = [a for a in action_summary if a["action_type"] >= 2]
    if action_summary and not sa_actions:
        return []
    count = max(len(sa_actions), len(sa_rates), len(sa_names))
    if count == 0:
        return []

    super_attacks: list[dict[str, Any]] = []
    for idx in range(count):
        ai_act = sa_actions[idx] if idx < len(sa_actions) else (sa_actions[0] if sa_actions else {})
        name = str(
            sa_names[idx] if idx < len(sa_names) else (sa_names[0] if sa_names else "Super Attack")
        )
        desc = " ".join(
            str(sa_descs[idx] if idx < len(sa_descs) else (sa_descs[0] if sa_descs else "")).split()
        )
        category = str(
            sa_types[idx] if idx < len(sa_types) else (sa_types[0] if sa_types else "Other")
        )
        increase_rate = _to_int(
            sa_rates[idx] if idx < len(sa_rates) else (sa_rates[0] if sa_rates else 0),
            0,
        )
        cs_id = _to_int(sa_ids[idx], -1) if idx < len(sa_ids) else None
        if cs_id == -1:
            cs_id = None

        effects = _extract_sa_row_effects(specials_rows, cs_id)
        if any(tok in desc.lower() for tok in _AOE_TOKENS):
            effects["is_aoe"] = True

        atk_rate_mult = max(0.0, _to_float(ai_act.get("atk_rate_1"), 100.0) / 100.0) or 1.0
        raw_rate_2 = _to_float(ai_act.get("atk_rate_2"), _to_float(ai_act.get("atk_rate_1"), 100.0))
        atk_rate_2_mult = max(0.0, raw_rate_2 / 100.0) or atk_rate_mult
        sa_mult = (
            (1.0 + (increase_rate + effects["raises_atk_pct"]) / 100.0) * atk_rate_mult
            if increase_rate > 0
            else 0.0
        )
        sa_mult_2 = (
            (1.0 + (increase_rate + effects["raises_atk_pct"]) / 100.0) * atk_rate_2_mult
            if increase_rate > 0
            else 0.0
        )
        sa_damage = round(enemy_atk * sa_mult) if (enemy_atk > 0 and sa_mult > 0.0) else 0
        sa_damage_2 = round(enemy_atk * sa_mult_2) if (enemy_atk > 0 and sa_mult_2 > 0.0) else 0

        super_attacks.append(
            {
                "name": name,
                "description": desc,
                "category": category,
                "increase_rate": increase_rate,
                "multiplier": round(sa_mult, 4),
                "multiplier_2nd": round(sa_mult_2, 4),
                "damage": sa_damage,
                "damage_2nd": sa_damage_2,
                "chance_pct": _to_float(ai_act.get("chance_pct"), 0.0),
                "max_per_turn": _to_int(ai_act.get("max_per_turn"), 1 if sa_actions else 0),
                "cooldown": _to_int(ai_act.get("cooldown"), 0),
                "attack_order": _to_int(ai_act.get("attack_order"), -1),
                "lowers_def_pct": effects["lowers_def_pct"],
                "lowers_atk_pct": effects["lowers_atk_pct"],
                "raises_atk_pct": effects["raises_atk_pct"],
                "seals_sa": effects["seals_sa"],
                "stuns": effects["stuns"],
                "is_aoe": effects["is_aoe"],
            }
        )
    return super_attacks


def extract_enemy_skill_modifiers(
    skills: list[dict[str, Any]],
    *,
    actions_per_turn: int = 1,
) -> dict[str, int]:
    """Parses structured DokkanDB enemy skill rows into numeric combat modifiers."""
    damage_reduction_pct = 0
    damage_negation_threshold = 0
    atk_boost_guaranteed_pct = 0
    atk_boost_max_pct = 0
    fixed_turn_damage = 0
    pct_turn_damage = 0
    sa_crits = 0
    disables_dr = 0
    disables_crit = 0

    for s in skills:
        eff = _to_int(s.get("efficacy_type"), -1)
        calc = _to_int(s.get("calc_option"), -1)
        v1 = _to_int(s.get("eff_value1"), 0)
        v2 = _to_int(s.get("eff_value2"), 0)
        v3 = _to_int(s.get("eff_value3"), 0)
        causality_rows: list[Any] = list(s.get("causality_rows") or [])
        name_low = str(s.get("name") or "").lower()
        desc_low = str(s.get("description") or s.get("effect") or "").lower()
        text_low = f"{name_low} {desc_low}"

        if eff == 7 and v1 > 0:
            damage_reduction_pct = max(damage_reduction_pct, v1)
        elif eff == 20 and v2 > 0:
            damage_negation_threshold = max(damage_negation_threshold, v2)
        elif eff == 22:
            if "damage reduction" in text_low:
                disables_dr = 1
            if "critical hit" in text_low:
                disables_crit = 1
        elif eff in (26, 27) and calc == 2:
            if "critical hit" in text_low:
                sa_crits = 1
        elif eff == 28 and v1 > 0:
            if calc == 2 or "% of enemy" in desc_low or "max hp" in desc_low:
                pct_turn_damage += v1
            elif "ki sphere" not in desc_low:
                fixed_turn_damage += v1
        elif eff == 25 and calc == 2 and v3 == 0 and v1 > 0:
            cap = v2 if v2 > 0 else v1 * 5
            atk_boost_max_pct += cap
            is_per_attack_received = any(
                tok in desc_low
                for tok in (
                    "each attack received",
                    "every attack received",
                    "per attack received",
                )
            )
            is_per_attack_performed = any(
                tok in desc_low
                for tok in (
                    "each attack performed",
                    "every attack performed",
                    "per attack performed",
                    "each super attack",
                )
            )
            if is_per_attack_received:
                # Realistic mid-phase exposure: ~4 player attacks/turn × 2 turns
                atk_boost_guaranteed_pct += min(cap, v1 * 8)
            elif is_per_attack_performed:
                # Per-attack ramping ATK boost (e.g. +5% per attack × actions/turn × 2 turns)
                atk_boost_guaranteed_pct += min(cap, v1 * max(1, actions_per_turn) * 2)
            else:
                # Per-turn ramping ATK boost (e.g. +10% per turn up to +50%/100%)
                atk_boost_guaranteed_pct += min(cap, v1 * 2)
        elif eff == 23 and calc == 2 and v1 > 0:
            # Unconditional or HP-threshold ATK boost (e.g. HP <= 50% => ATK +100%)
            is_hp_threshold = any(
                isinstance(c, dict)
                and _to_int(cast("dict[str, Any]", c).get("causality_type"), -1) == 2
                for c in causality_rows
            )
            atk_boost_max_pct += v1
            if not causality_rows or is_hp_threshold:
                atk_boost_guaranteed_pct += v1

    return {
        "damage_reduction_pct": damage_reduction_pct,
        "damage_negation_threshold": damage_negation_threshold,
        "atk_boost_guaranteed_pct": atk_boost_guaranteed_pct,
        "atk_boost_max_pct": atk_boost_max_pct,
        "fixed_turn_damage": fixed_turn_damage,
        "pct_turn_damage": pct_turn_damage,
        "sa_crits": sa_crits,
        "disables_dr": disables_dr,
        "disables_crit": disables_crit,
    }


def extract_enemy_skill_details(skills: list[dict[str, Any]]) -> dict[str, Any]:
    """Extracts extended structured enemy skill details (crit stats, orb dmg, auras, cat debuffs)."""
    crit_chance_pct = 0
    crit_def_ignore_pct = 0
    crit_multiplier = 0.0
    ki_sphere_damage = 0
    ki_sphere_damage_type = ""
    aura_atk_debuff_pct = 0
    category_debuffs: list[dict[str, Any]] = []

    for s in skills:
        eff = _to_int(s.get("efficacy_type"), -1)
        calc = _to_int(s.get("calc_option"), -1)
        v1 = _to_int(s.get("eff_value1"), 0)
        v2 = _to_int(s.get("eff_value2"), 0)
        desc = str(s.get("description") or s.get("effect") or "")
        text_low = f"{s.get('name') or ''} {desc}".lower()
        desc_low = desc.lower()

        if eff in (26, 27) and calc == 2 and "critical hit" in text_low:
            if eff == 26:
                prob = _to_int(s.get("probability"), 100)
                crit_chance_pct = max(crit_chance_pct, v1 if v1 > 0 else prob)
                if m_ign := _CRIT_DEF_IGNORE_RE.search(desc):
                    crit_def_ignore_pct = max(crit_def_ignore_pct, int(m_ign.group(1)))
                elif v2 > 0:
                    crit_def_ignore_pct = max(crit_def_ignore_pct, v2)
            else:
                crit_chance_pct = max(crit_chance_pct, v2 if v2 > 0 else v1)
            if m_mult := _CRIT_MULT_RE.search(desc):
                crit_multiplier = max(crit_multiplier, float(m_mult.group(1)))

        if eff in (28, 30) and "ki sphere" in desc_low:
            if m_amt := _KI_SPHERE_DMG_AMT_RE.search(desc):
                amt = int(m_amt.group(1).replace(",", ""))
            elif eff == 30 and v2 > 0:
                amt = v2 * 1000
            else:
                amt = v1
            if amt > 0:
                ki_sphere_damage = max(ki_sphere_damage, amt)
                if m_orb := _KI_SPHERE_DMG_TYPE_RE.search(desc):
                    tok = (m_orb.group(1) or "All").strip()
                    ki_sphere_damage_type = tok.upper() if tok.lower() != "rainbow" else "Rainbow"
                elif not ki_sphere_damage_type:
                    ki_sphere_damage_type = "All"

        if m_aura := _AURA_ATK_DEBUFF_RE.search(desc):
            aura_atk_debuff_pct = max(aura_atk_debuff_pct, int(m_aura.group(1)))

        for m_cat in _CATEGORY_DEBUFF_RE.finditer(desc):
            raw_stat = " ".join(m_cat.group(1).lower().split())
            stat_key = "dr" if "damage reduction" in raw_stat else raw_stat
            category_debuffs.append(
                {
                    "stat": stat_key,
                    "pct": int(m_cat.group(2)),
                    "category": m_cat.group(3),
                }
            )

    return {
        "crit_chance_pct": crit_chance_pct,
        "crit_def_ignore_pct": crit_def_ignore_pct,
        "crit_multiplier": crit_multiplier,
        "ki_sphere_damage": ki_sphere_damage,
        "ki_sphere_damage_type": ki_sphere_damage_type,
        "aura_atk_debuff_pct": aura_atk_debuff_pct,
        "category_debuffs": category_debuffs,
    }


def assemble_stage_boss_summary(
    *,
    event_id: int,
    stage_id: int,
    stage_data: dict[str, Any],
    parsed_battles: list[dict[str, Any]],
    cards_map: dict[Any, dict[str, Any]],
    skills_map: dict[Any, dict[str, Any]],
    ai_map: dict[int, list[dict[str, Any]]],
    element_names: dict[int, str],
) -> dict[str, Any]:
    """Assembles the full structured stage boss summary with exact SA, skills, and action summary."""
    summary: dict[str, Any] = {
        "event_id": event_id,
        "stage_id": stage_id,
        "event_name": stage_data.get("name", "Unknown Event"),
        "stage_name": stage_data.get("quest_name", "Unknown Stage"),
        "difficulty": stage_data.get("difficulty", 1),
        "total_battles": len(parsed_battles),
        "is_multi_battle": len(parsed_battles) > 1,
        "phases": [],
    }

    stage_diff = _to_int(stage_data.get("difficulty"), 1)
    total_phase_index = 0
    for b in parsed_battles:
        for r in b["rounds"]:
            total_phase_index += 1
            phase_hp = phase_atk = phase_def = phase_actions = 0
            phase_base_sa = phase_peak_atk = phase_peak_sa = 0
            phase_dr = phase_dmg_neg = phase_fixed_dmg = phase_pct_turn_dmg = phase_sa_def_down = 0
            phase_sa_slot0 = False
            phase_sa_seals = False
            phase_sa_crits = False
            phase_disables_dr = False
            phase_disables_crit = False
            phase_sa_max_per_turn = 0
            phase_sa_chance = 0.0
            phase_sa_cooldown = 0
            phase_is_scripted_ai = False
            phase_crit_chance = 0
            phase_crit_def_ignore = 0
            phase_crit_mult = 0.0
            phase_ki_sphere_dmg = 0
            phase_ki_sphere_dmg_type = ""
            phase_aura_atk_debuff = 0
            phase_cat_debuffs: list[dict[str, Any]] = []
            phase_aoe_dmg_2nd = 0
            bosses: list[dict[str, Any]] = []

            for en in r["enemies"]:
                cid = _to_int(en.get("card_id"), 0)
                ai_type = _to_int(en.get("ai_type"), 0)
                card = cards_map.get(cid, {})
                elem = _to_int(card.get("element"), 0)
                e_hp, e_atk = _to_int(en.get("hp"), 0), _to_int(en.get("attack"), 0)
                e_def, e_actions = (
                    _to_int(en.get("defence"), 0),
                    _to_int(en.get("multi_atk_num"), 0),
                )
                phase_hp += e_hp
                phase_atk = max(phase_atk, e_atk)
                phase_def = max(phase_def, e_def)
                phase_actions += max(1, e_actions)

                raw_skills = [
                    skills_map[sid] for sid in en.get("enemy_skill_ids", []) if sid in skills_map
                ]
                boss_mechanics = [
                    {
                        "id": s.get("id"),
                        "name": s.get("name"),
                        "description": s.get("description") or s.get("effect", ""),
                        "efficacy_type": _to_int(s.get("efficacy_type"), 0),
                        "eff_value1": s.get("eff_value1"),
                        "eff_value2": s.get("eff_value2"),
                        "eff_value3": s.get("eff_value3"),
                        "calc_option": _to_int(s.get("calc_option"), 0),
                        "probability": _to_int(s.get("probability"), 100),
                        "turn": _to_int(s.get("turn"), 0),
                        "causality_rows": list(s.get("causality_rows") or []),
                    }
                    for s in raw_skills
                    if s.get("name")
                ]

                skill_mods = extract_enemy_skill_modifiers(
                    raw_skills, actions_per_turn=max(1, e_actions)
                )
                skill_details = extract_enemy_skill_details(raw_skills)
                action_summary = _build_action_summary(_collect_chained_ai_groups(ai_type, ai_map))
                e_is_scripted = any(bool(a.get("is_scripted")) for a in action_summary)
                phase_is_scripted_ai = phase_is_scripted_ai or e_is_scripted
                super_attacks = _build_super_attacks(card, e_atk, action_summary)

                if not any(
                    any(
                        tok in f"{m.get('name', '')} {m.get('description', '')}".lower()
                        for tok in _AOE_TOKENS
                    )
                    for m in boss_mechanics
                ):
                    for sa_desc in list(card.get("special_descriptions") or []) + list(
                        card.get("special_descriptions_eza") or []
                    ):
                        sa_clean = " ".join(str(sa_desc or "").split())
                        if any(tok in sa_clean.lower() for tok in _AOE_TOKENS):
                            boss_mechanics.append(
                                {"id": 0, "name": "AoE Super Attack", "description": sa_clean}
                            )
                            break

                e_base_sa = max((sa["damage"] for sa in super_attacks), default=0)
                can_super = (not action_summary) or any(
                    a["action_type"] >= 2 for a in action_summary
                )
                if e_base_sa <= 0 and e_atk > 0 and can_super:
                    fallback_mult = (
                        3.5
                        if (stage_diff >= 5 or e_atk >= 1_000_000)
                        else (3.2 if (stage_diff >= 4 or e_atk >= 600_000) else 2.8)
                    )
                    e_base_sa = round(e_atk * fallback_mult)

                atk_boost_pct = skill_mods["atk_boost_guaranteed_pct"]
                e_peak_atk = round(e_atk * (1.0 + atk_boost_pct / 100.0)) if e_atk > 0 else 0
                e_peak_sa = round(e_base_sa * (1.0 + atk_boost_pct / 100.0)) if e_base_sa > 0 else 0

                e_sa_slot0 = any(sa["attack_order"] == 0 for sa in super_attacks)
                e_sa_seals = any(sa["seals_sa"] for sa in super_attacks)
                e_sa_def_down = max((sa["lowers_def_pct"] for sa in super_attacks), default=0)
                e_sa_max_turn = sum(sa["max_per_turn"] for sa in super_attacks)
                e_sa_chance = max((sa["chance_pct"] for sa in super_attacks), default=0.0)
                e_sa_cd = min(
                    (sa["cooldown"] for sa in super_attacks if sa["max_per_turn"] > 0),
                    default=0,
                )

                phase_base_sa = max(phase_base_sa, e_base_sa)
                phase_peak_atk = max(phase_peak_atk, e_peak_atk)
                phase_peak_sa = max(phase_peak_sa, e_peak_sa)
                phase_dr = max(phase_dr, skill_mods["damage_reduction_pct"])
                phase_dmg_neg = max(phase_dmg_neg, skill_mods["damage_negation_threshold"])
                phase_fixed_dmg += skill_mods["fixed_turn_damage"]
                phase_pct_turn_dmg += skill_mods["pct_turn_damage"]
                phase_sa_crits = phase_sa_crits or bool(skill_mods["sa_crits"])
                phase_disables_dr = phase_disables_dr or bool(skill_mods["disables_dr"])
                phase_disables_crit = phase_disables_crit or bool(skill_mods["disables_crit"])
                phase_sa_def_down = max(phase_sa_def_down, e_sa_def_down)
                phase_sa_slot0 = phase_sa_slot0 or e_sa_slot0
                phase_sa_seals = phase_sa_seals or e_sa_seals
                phase_sa_max_per_turn += e_sa_max_turn
                phase_sa_chance = max(phase_sa_chance, e_sa_chance)
                phase_sa_cooldown = (
                    e_sa_cd if phase_sa_cooldown == 0 else min(phase_sa_cooldown, e_sa_cd)
                )
                phase_crit_chance = max(phase_crit_chance, int(skill_details["crit_chance_pct"]))
                phase_crit_def_ignore = max(
                    phase_crit_def_ignore, int(skill_details["crit_def_ignore_pct"])
                )
                phase_crit_mult = max(phase_crit_mult, float(skill_details["crit_multiplier"]))
                if int(skill_details["ki_sphere_damage"]) > phase_ki_sphere_dmg:
                    phase_ki_sphere_dmg = int(skill_details["ki_sphere_damage"])
                    phase_ki_sphere_dmg_type = str(skill_details["ki_sphere_damage_type"])
                phase_aura_atk_debuff = max(
                    phase_aura_atk_debuff, int(skill_details["aura_atk_debuff_pct"])
                )
                for cdb in skill_details["category_debuffs"]:
                    if cdb not in phase_cat_debuffs:
                        phase_cat_debuffs.append(cdb)
                for sa in super_attacks:
                    if sa.get("is_aoe") and int(sa.get("damage_2nd", 0) or 0) > phase_aoe_dmg_2nd:
                        phase_aoe_dmg_2nd = int(sa["damage_2nd"])

                bosses.append(
                    {
                        "name": card.get("name", "Unknown Boss"),
                        "subname": card.get("subname", ""),
                        "card_id": cid,
                        "element": elem,
                        "type_name": element_names.get(elem, f"Type {elem}"),
                        "hp": e_hp,
                        "atk": e_atk,
                        "defence": e_def,
                        "def_stat": e_def,
                        "multi_atk_num": e_actions,
                        "actions_per_turn": max(1, e_actions),
                        "ai_type": ai_type,
                        "damage_reduction_pct": skill_mods["damage_reduction_pct"],
                        "damage_negation_threshold": skill_mods["damage_negation_threshold"],
                        "atk_boost_guaranteed_pct": atk_boost_pct,
                        "atk_boost_max_pct": skill_mods["atk_boost_max_pct"],
                        "fixed_turn_damage": skill_mods["fixed_turn_damage"],
                        "pct_turn_damage": skill_mods["pct_turn_damage"],
                        "sa_crits": skill_mods["sa_crits"],
                        "disables_dr": skill_mods["disables_dr"],
                        "disables_crit": skill_mods["disables_crit"],
                        "crit_chance_pct": skill_details["crit_chance_pct"],
                        "crit_def_ignore_pct": skill_details["crit_def_ignore_pct"],
                        "crit_multiplier": skill_details["crit_multiplier"],
                        "ki_sphere_damage": skill_details["ki_sphere_damage"],
                        "ki_sphere_damage_type": skill_details["ki_sphere_damage_type"],
                        "aura_atk_debuff_pct": skill_details["aura_atk_debuff_pct"],
                        "category_debuffs": skill_details["category_debuffs"],
                        "is_scripted_ai": e_is_scripted,
                        "base_sa_damage": e_base_sa,
                        "peak_atk": e_peak_atk,
                        "peak_sa_damage": e_peak_sa,
                        "action_summary": action_summary,
                        "super_attacks": super_attacks,
                        "categories": card.get("category_names") or card.get("categories") or [],
                        "category_ids": card.get("category_ids") or [],
                        "card_class": "Extreme" if elem >= 20 else ("Super" if elem >= 10 else ""),
                        "mechanics": boss_mechanics,
                    }
                )

            if len(bosses) > 1:
                is_rbw = {b_item["element"] % 10 for b_item in bosses} >= {0, 1, 2, 3, 4}
                phase_elem = (
                    f"Rainbow ({len(bosses)} Enemies: All 5 Types)"
                    if is_rbw
                    else f"Multi-Type ({len(bosses)} Enemies)"
                )
            else:
                phase_elem = bosses[0]["type_name"] if bosses else ""

            summary["phases"].append(
                {
                    "phase_index": total_phase_index,
                    "phase": total_phase_index,
                    "battle_index": b["battle_no"],
                    "round_index": r["round_no"],
                    "is_new_battle": r["round_no"] == 1,
                    "element": bosses[0]["element"] if bosses else 0,
                    "element_name": phase_elem,
                    "hp": phase_hp,
                    "atk": phase_atk,
                    "def_stat": phase_def,
                    "actions_per_turn": phase_actions,
                    "estimated_sa_damage": phase_base_sa,
                    "peak_atk": phase_peak_atk or phase_atk,
                    "peak_sa_damage": phase_peak_sa or phase_base_sa,
                    "damage_reduction_pct": phase_dr,
                    "damage_negation_threshold": phase_dmg_neg,
                    "fixed_turn_damage": phase_fixed_dmg,
                    "pct_turn_damage": phase_pct_turn_dmg,
                    "sa_crits": phase_sa_crits,
                    "disables_dr": phase_disables_dr,
                    "disables_crit": phase_disables_crit,
                    "sa_lowers_def_pct": phase_sa_def_down,
                    "sa_guaranteed_slot0": phase_sa_slot0,
                    "sa_seals": phase_sa_seals,
                    "sa_max_per_turn": phase_sa_max_per_turn,
                    "sa_chance_pct": phase_sa_chance,
                    "sa_cooldown": phase_sa_cooldown,
                    "is_scripted_ai": phase_is_scripted_ai,
                    "crit_chance_pct": phase_crit_chance,
                    "crit_def_ignore_pct": phase_crit_def_ignore,
                    "crit_multiplier": phase_crit_mult,
                    "ki_sphere_damage": phase_ki_sphere_dmg,
                    "ki_sphere_damage_type": phase_ki_sphere_dmg_type,
                    "aura_atk_debuff_pct": phase_aura_atk_debuff,
                    "category_debuffs": phase_cat_debuffs,
                    "aoe_damage_2nd": phase_aoe_dmg_2nd,
                    "bosses": bosses,
                }
            )

    return summary


__all__ = [
    "assemble_stage_boss_summary",
    "extract_enemy_skill_details",
    "extract_enemy_skill_modifiers",
]
