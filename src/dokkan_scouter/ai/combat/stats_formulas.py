"""Pure stateless stat, multiplier, and passive-row formulas for defense profiles."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, cast

from dokkan_scouter.ai.models._coerce import safe_float, safe_int
from dokkan_scouter.ai.models.card_models import snap_potential_percentage
from dokkan_scouter.ai.parsers.card_mechanics_parser import partition_super_attacks

PHASE_1_TIMINGS = frozenset({1, 15})
PHASE_2_TIMINGS = frozenset({4, 5, 7})
# Dokkan element IDs: 0/10/20=AGL, 1/11/21=TEQ, 2/12/22=INT, 3/13/23=STR, 4/14/24=PHY
INT_ELEMENTS = frozenset({2, 12, 22})

# Causality types that represent conditional triggers (HP, hits, attacks, Ki, etc.)
# rather than unconditional or Entrance-turn (34) buffs.
_CONDITIONAL_CAUSALITY_TYPES = frozenset({3, 5, 19, 24, 40, 41, 42, 43, 44, 51, 55})
_PHASE_2_ATTACK_CAUSALITY_TYPES = frozenset({24, 41, 42, 43})

_SA_DEF_EXPLICIT_RE = re.compile(
    r"raises\s+(?:atk\s*&\s*)?def\s+by\s+(\d+)%",
    re.IGNORECASE,
)


@dataclass(slots=True)
class DefenseAccum:
    """Mutable accumulator for structured defensive & survival metrics across passive rows."""

    phase1_def_pct: float = 0.0
    phase2_def_pct: float = 0.0
    pre_hit_dr: float = 0.0
    post_attack_dr_add: float = 0.0
    pre_hit_guard: bool = False
    post_attack_guard: bool = False
    dodge_chance: float = 0.0
    temp_guard_turns: int = 0
    temp_dr_turns: int = 0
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


def is_unconditional_or_entrance(
    row: dict[str, Any],
    *,
    entrance_active: bool = True,
) -> bool:
    """Return True if row is unconditional or an Entrance-turn (causality_type=34) buff."""
    if not entrance_active and safe_int(row.get("is_once"), 0) == 1:
        return False
    causality_rows = cast("list[dict[str, Any]]", row.get("causality_rows") or [])
    if not causality_rows:
        return True
    for c in causality_rows:
        ctype = safe_int(c.get("causality_type"), -1)
        if ctype in _CONDITIONAL_CAUSALITY_TYPES:
            return False
    return all(safe_int(c.get("causality_type"), -1) == 34 for c in causality_rows)


def _has_phase2_attack_causality(row: dict[str, Any]) -> bool:
    """Return True if a Phase 2 row's causality is unconditional, SA-triggered, or <=18 Ki."""
    causality_rows = cast("list[dict[str, Any]]", row.get("causality_rows") or [])
    if not causality_rows:
        return True
    timing = safe_int(row.get("exec_timing_type"), -1)
    for c in causality_rows:
        ctype = safe_int(c.get("causality_type"), -1)
        if ctype in _PHASE_2_ATTACK_CAUSALITY_TYPES:
            continue
        # DokkanDB Ki-meter SA trigger (causality_type=3, <=18 Ki => cau_val1 in [0, 600])
        if ctype == 3 and timing in (4, 7) and 0 <= safe_int(c.get("cau_val1"), 0) <= 600:
            continue
        return False
    return True


def is_phase2_attack_eligible(row: dict[str, Any]) -> bool:
    """Return True if a Phase 2 row is unconditional, SA-triggered, or <=24 Ki on attack."""
    if safe_int(row.get("probability"), 100) < 100:
        return False
    return _has_phase2_attack_causality(row)


def _is_hp_conditional_row(row: dict[str, Any]) -> bool:
    """Return True if row is gated by an HP threshold (causality_type=2, 50 <= cau_val1 <= 80)."""
    if safe_int(row.get("probability"), 100) < 100:
        return False
    causality_rows = cast("list[dict[str, Any]]", row.get("causality_rows") or [])
    if not causality_rows:
        return False
    has_hp_cond = False
    timing = safe_int(row.get("exec_timing_type"), -1)
    for c in causality_rows:
        ctype = safe_int(c.get("causality_type"), -1)
        if ctype == 2:
            val = safe_int(c.get("cau_val1"), 0)
            if 50 <= val <= 80:
                has_hp_cond = True
                continue
            return False
        if ctype == 34 or (
            timing in PHASE_2_TIMINGS
            and (
                ctype in _PHASE_2_ATTACK_CAUSALITY_TYPES
                or (ctype == 3 and timing in (4, 7) and 0 <= safe_int(c.get("cau_val1"), 0) <= 800)
            )
        ):
            continue
        return False
    return has_hp_cond


def _is_filtered_ally_support_row(row: dict[str, Any]) -> bool:
    """Return True for category/ally-filtered support rows (`target_type=2` + `sub_target_type_set_id>0`).

    DokkanDB's stats calculator does not unconditionally credit filtered ally support rows to self.
    """
    return (
        safe_int(row.get("target_type"), 0) == 2
        and safe_int(row.get("sub_target_type_set_id"), 0) > 0
    )


def is_slot23_position_row(row: dict[str, Any]) -> bool:
    """Return True if a timing=11 row targets Slot 2 or Slot 3 (causality_type=19, cau_val1 in {1, 2})."""
    if safe_int(row.get("probability"), 100) < 100:
        return False
    causality_rows = cast("list[dict[str, Any]]", row.get("causality_rows") or [])
    if not causality_rows:
        return False
    if not all(safe_int(c.get("causality_type"), -1) == 19 for c in causality_rows):
        return False
    return any(safe_int(c.get("cau_val1"), -1) in (1, 2) for c in causality_rows)


def is_slot1_position_row(row: dict[str, Any]) -> bool:
    """Return True if a timing=11 row targets Slot 1 (causality_type=19, cau_val1=0)."""
    if safe_int(row.get("probability"), 100) < 100:
        return False
    causality_rows = cast("list[dict[str, Any]]", row.get("causality_rows") or [])
    if not causality_rows:
        return False
    if not all(safe_int(c.get("causality_type"), -1) == 19 for c in causality_rows):
        return False
    return any(safe_int(c.get("cau_val1"), -1) == 0 for c in causality_rows)


def extract_sa_def_raise_pct(card: dict[str, Any]) -> float:
    """Extracts the single-SA DEF raise percentage from guaranteed base SAs (EZA > Base)."""
    has_eza_sa = bool(card.get("special_descriptions_eza"))
    base_descs, _, _ = partition_super_attacks(card, card_is_eza=has_eza_sa)
    descs: list[Any] = list(
        base_descs or card.get("special_descriptions_eza") or card.get("special_descriptions") or []
    )
    best = 0.0
    for raw in descs:
        text = " ".join(str(raw or "").split()).lower()
        if "def" not in text or "raises" not in text:
            continue
        # Ignore ally-only raises (e.g., "raises allies' ATK by 30%")
        if "allies'" in text and "raises atk & def" not in text and "raises def" not in text:
            continue
        explicit = _SA_DEF_EXPLICIT_RE.search(text)
        if explicit:
            best = max(best, float(int(explicit.group(1))))
            continue
        if "massively raises" in text and (
            "def" in text.split("causes")[0] or "raises def" in text or "atk & def" in text
        ):
            best = max(best, 100.0)
        elif "greatly raises" in text and (
            "def" in text.split("causes")[0] or "raises def" in text or "atk & def" in text
        ):
            best = max(best, 50.0)
        elif "raises atk & def" in text or "raises def" in text:
            best = max(best, 30.0)
    return best


def extract_def_pct(row: dict[str, Any]) -> float:
    """Extracts percentage DEF buff from a passive or link efficacy row."""
    eff = safe_int(row.get("efficacy_type"), -1)
    calc = safe_int(row.get("calc_option"), -1)
    if calc != 2:
        return 0.0
    if eff == 2:
        return safe_float(row.get("eff_value1"))
    if eff == 3:
        return safe_float(row.get("eff_value2"))
    return 0.0


def extract_dr_pct(row: dict[str, Any]) -> float:
    """Extracts guaranteed damage reduction percentage from an efficacy row."""
    eff = safe_int(row.get("efficacy_type"), -1)
    calc = safe_int(row.get("calc_option"), -1)
    prob = safe_int(row.get("probability"), 100)
    if prob < 100:
        return 0.0
    if eff == 13 and calc in (0, 2):
        # In DokkanDB, efficacy_type=13 stores residual damage taken % (e.g. 60 => 40% DR).
        return max(0.0, 100.0 - safe_float(row.get("eff_value1")))
    return 0.0


def extract_dodge_pct(row: dict[str, Any]) -> float:
    """Extracts evasion/dodge chance percentage from an efficacy row."""
    eff = safe_int(row.get("efficacy_type"), -1)
    calc = safe_int(row.get("calc_option"), -1)
    if eff == 91 and calc in (0, 2) and safe_float(row.get("eff_value1")) > 0:
        return safe_float(row.get("eff_value1"))
    return 0.0


def is_guard_row(row: dict[str, Any]) -> bool:
    """Return True if an efficacy row grants Guard all attacks."""
    return safe_int(row.get("efficacy_type"), -1) == 78 and safe_int(
        row.get("calc_option"), -1
    ) in (
        0,
        2,
    )


def compute_base_def_for_potential(
    card: dict[str, Any],
    stats: dict[str, Any],
    *,
    potential_percent: int = 55,
) -> int:
    """Computes Hidden Potential base DEF from DokkanDB stats payload for a snapped HiPo %."""
    if not stats:
        return 0
    snapped = snap_potential_percentage(potential_percent)
    eff_pot = 100 if snapped >= 100 else max(55, snapped)
    key_str = str(eff_pot)
    for table_key in ("def_table_eza", "def_table_max"):
        tbl = stats.get(table_key)
        if isinstance(tbl, dict):
            tbl_dict = cast("dict[Any, Any]", tbl)
            val = safe_int(
                tbl_dict.get(key_str) if key_str in tbl_dict else tbl_dict.get(eff_pot), 0
            )
            if val > 0:
                return val
            val_55 = safe_int(tbl_dict.get("55") if "55" in tbl_dict else tbl_dict.get(55), 0)
            val_100 = safe_int(tbl_dict.get("100") if "100" in tbl_dict else tbl_dict.get(100), 0)
            if val_55 > 0 and val_100 >= val_55 and eff_pot > 55:
                return round(val_55 + (val_100 - val_55) * ((eff_pot - 55) / 45.0))
            if val_55 > 0:
                return val_55
    eza_def = safe_int(stats.get("def_max_eza"))
    base_def = (
        eza_def
        if eza_def > 0
        else (safe_int(stats.get("def_max")) or safe_int(card.get("def_max")))
    )
    if base_def <= 0:
        return 0
    rarity = safe_int(card.get("rarity"))
    if rarity < 4:
        return base_def + 1200
    # DokkanDB standard HiPo DEF bonus: +2000 at 55%, scaling to +5000 (LR) / +4600 (UR) at 100%.
    bonus_100 = 5000 if rarity >= 5 else 4600
    hipo_bonus = round(2000 + (bonus_100 - 2000) * ((eff_pot - 55) / 45.0))
    return base_def + hipo_bonus


def compute_base_def_55(card: dict[str, Any], stats: dict[str, Any]) -> int:
    """Computes 55% Hidden Potential base DEF from DokkanDB stats payload."""
    return compute_base_def_for_potential(card, stats, potential_percent=55)


def sum_link_def_and_survival(
    link_map: dict[int, dict[str, Any]], shared_link_ids: list[int]
) -> tuple[float, float, float]:
    """Sums Link Lv.10 DEF%, DR%, and Dodge% across active shared link IDs."""
    link_def_pct = 0.0
    link_dr_pct = 0.0
    link_dodge_pct = 0.0
    for lid in shared_link_ids:
        link_data = link_map.get(lid)
        if not link_data:
            continue
        for raw_eff in cast("list[Any]", link_data.get("efficacies_10") or []):
            if not isinstance(raw_eff, dict):
                continue
            eff = cast("dict[str, Any]", raw_eff)
            link_def_pct += extract_def_pct(eff)
            link_dr_pct += extract_dr_pct(eff)
            link_dodge_pct += extract_dodge_pct(eff)
    return link_def_pct, link_dr_pct, link_dodge_pct


def extract_active_passive_text(card: dict[str, Any]) -> str:
    """Extracts the most advanced passive skill text from a raw DokkanDB card payload."""
    base_text = ""
    reg_key = ""
    for key, rk in (
        ("eza_passive_skill_description", "eza_passive_skill_description_regular"),
        ("passive_skill_description", "passive_skill_description_regular"),
        ("passive_skill", ""),
    ):
        val = card.get(key)
        if isinstance(val, str) and val.strip():
            base_text = val
            reg_key = rk
            break
    if reg_key:
        reg_val = card.get(reg_key) or card.get("passive_skill_description_regular")
        if isinstance(reg_val, str) and reg_val.strip() and reg_val.strip() not in base_text:
            return f"{base_text}\n{reg_val}".strip() if base_text else reg_val.strip()
    return base_text


def select_active_variant(variants: list[dict[str, Any]]) -> dict[str, Any]:
    """Selects the most advanced passive variant (SEZA > EZA > Base > Pre-EZA)."""
    priority = {"seza": 3, "super-eza": 3, "eza": 2, "base": 1, "pre-eza": 0, "pre_eza": 0}
    return max(
        variants,
        key=lambda v: (
            priority.get(str(v.get("variant") or "").strip().lower(), 1),
            len(v.get("rows") or []),
        ),
    )


def accumulate_passive_rows(
    rows: list[dict[str, Any]],
    acc: DefenseAccum,
    *,
    entrance_active: bool,
) -> None:
    """Accumulates structured defensive & survival metrics across passive rows."""
    for row in rows:
        if _is_filtered_ally_support_row(row):
            continue
        timing = safe_int(row.get("exec_timing_type"), -1)
        turn = safe_int(row.get("turn"), 1)
        is_once = safe_int(row.get("is_once"), 0)

        if timing in PHASE_1_TIMINGS and is_unconditional_or_entrance(
            row, entrance_active=entrance_active
        ):
            raw_turn = row.get("turn")
            is_t1_only = is_once == 1 and raw_turn is not None and safe_int(raw_turn, 0) <= 1
            acc.phase1_def_pct += extract_def_pct(row)
            dr = extract_dr_pct(row)
            if dr > 0:
                if is_t1_only:
                    acc.temp_pre_hit_dr = min(100.0, acc.temp_pre_hit_dr + dr)
                    acc.temp_dr_turns = max(acc.temp_dr_turns, 1)
                elif is_once == 1 and 1 <= turn < 99:
                    acc.temp_pre_hit_dr = min(100.0, acc.temp_pre_hit_dr + dr)
                    acc.temp_dr_turns = max(acc.temp_dr_turns, turn)
                elif is_once == 1 and turn >= 99:
                    acc.pre_hit_dr = max(acc.pre_hit_dr, dr)
                else:
                    acc.pre_hit_dr += dr
            if is_guard_row(row):
                if is_t1_only:
                    acc.temp_pre_hit_guard = True
                    acc.temp_guard_turns = max(acc.temp_guard_turns, 1)
                elif is_once == 1 and 1 <= turn < 99:
                    acc.temp_pre_hit_guard = True
                    acc.temp_guard_turns = max(acc.temp_guard_turns, turn)
                else:
                    acc.pre_hit_guard = True
            dodge_val = extract_dodge_pct(row)
            if dodge_val > 0:
                prob = safe_int(row.get("probability"), 100)
                if 50 <= prob < 100:
                    acc.prob_dodge_chance += min(float(prob), dodge_val)
                elif prob >= 100:
                    if is_t1_only or (is_once == 1 and 1 <= turn < 99):
                        acc.temp_dodge_chance = min(100.0, acc.temp_dodge_chance + dodge_val)
                        acc.temp_dodge_turns = max(acc.temp_dodge_turns, 1 if is_t1_only else turn)
                    else:
                        acc.dodge_chance += dodge_val
            eff = safe_int(row.get("efficacy_type"), -1)
            v3 = safe_int(row.get("eff_value3"), -1)
            if eff == 98 and v3 in (2, 3):
                acc.per_attack_dr_step = max(
                    acc.per_attack_dr_step, safe_float(row.get("eff_value1"))
                )
                acc.per_attack_dr_cap = max(
                    acc.per_attack_dr_cap, safe_float(row.get("eff_value2"))
                )
        elif timing in PHASE_2_TIMINGS and is_phase2_attack_eligible(row):
            acc.phase2_def_pct += extract_def_pct(row)
            acc.post_attack_dr_add += extract_dr_pct(row)
            acc.dodge_chance += extract_dodge_pct(row)
            eff = safe_int(row.get("efficacy_type"), -1)
            v3 = safe_int(row.get("eff_value3"), -1)
            if eff == 98 and v3 == 1 and safe_int(row.get("calc_option"), -1) == 2:
                step = safe_float(row.get("eff_value1"))
                cap = safe_float(row.get("eff_value2"))
                acc.phase2_def_pct += min(cap, step) if cap > 0 else step
            elif eff == 98 and v3 in (2, 3):
                acc.per_attack_dr_step = max(
                    acc.per_attack_dr_step, safe_float(row.get("eff_value1"))
                )
                acc.per_attack_dr_cap = max(
                    acc.per_attack_dr_cap, safe_float(row.get("eff_value2"))
                )
            elif timing == 4 and eff == 98 and v3 == 4 and turn == 1:
                step = safe_float(row.get("eff_value1"))
                cap = safe_float(row.get("eff_value2"))
                acc.post_attack_dr_add += min(cap, step * 3.0) if cap > 0 else step * 3.0
            if is_guard_row(row):
                acc.post_attack_guard = True
        elif (
            timing == 6
            and safe_int(row.get("probability"), 100) >= 100
            and (
                not (row.get("causality_rows") or [])
                or all(
                    safe_int(c.get("causality_type"), -1) == 3
                    and 0 <= safe_int(c.get("cau_val1"), 0) <= 600
                    for c in cast("list[dict[str, Any]]", row.get("causality_rows") or [])
                )
            )
        ):
            acc.phase2_def_pct += extract_def_pct(row)
            acc.pre_hit_dr += extract_dr_pct(row)
            acc.dodge_chance += extract_dodge_pct(row)
            if is_guard_row(row):
                acc.pre_hit_guard = True
            if safe_int(row.get("efficacy_type"), -1) == 52:
                acc.has_survive_ko = True
        elif (
            timing == 11
            and not (row.get("causality_rows") or [])
            and safe_int(row.get("probability"), 100) >= 100
        ):
            acc.phase1_def_pct += extract_def_pct(row)
            acc.pre_hit_dr += extract_dr_pct(row)
            acc.dodge_chance += extract_dodge_pct(row)
            if is_guard_row(row):
                acc.pre_hit_guard = True
        elif timing == 11 and is_slot1_position_row(row):
            acc.slot1_def_pct += extract_def_pct(row)
            acc.slot1_dr += extract_dr_pct(row)
            acc.slot1_dodge += extract_dodge_pct(row)
            if is_guard_row(row):
                acc.slot1_guard = True
            if safe_int(row.get("efficacy_type"), -1) == 52:
                acc.has_survive_ko = True
        elif timing == 11 and is_slot23_position_row(row):
            acc.phase2_def_pct += extract_def_pct(row)
            acc.post_attack_dr_add += extract_dr_pct(row)
            acc.dodge_chance += extract_dodge_pct(row)
            if is_guard_row(row):
                acc.post_attack_guard = True
            if safe_int(row.get("efficacy_type"), -1) == 52:
                acc.has_survive_ko = True
        elif (
            timing == 2
            and is_unconditional_or_entrance(row, entrance_active=entrance_active)
            and safe_int(row.get("probability"), 100) >= 100
            and safe_int(row.get("target_type"), 1) not in (3, 4)
        ):
            acc.orb_def_per_sphere += extract_def_pct(row)
            acc.orb_dr_per_sphere += extract_dr_pct(row)
            acc.orb_dodge_per_sphere += extract_dodge_pct(row)
        elif timing in (
            PHASE_1_TIMINGS | PHASE_2_TIMINGS | frozenset({6})
        ) and _is_hp_conditional_row(row):
            acc.hp_cond_def_pct += extract_def_pct(row)
            acc.hp_cond_dr += extract_dr_pct(row)
            if is_guard_row(row):
                acc.hp_cond_guard = True
        elif 50 <= safe_int(row.get("probability"), 100) < 100:
            prob = safe_int(row.get("probability"), 100)
            dodge_val = extract_dodge_pct(row)
            if dodge_val > 0 and (
                (timing in PHASE_2_TIMINGS and _has_phase2_attack_causality(row))
                or (timing == 6 and not (row.get("causality_rows") or []))
            ):
                acc.prob_dodge_chance += min(float(prob), dodge_val)
            dr_val = extract_dr_pct(row)
            if dr_val > 0 and not (row.get("causality_rows") or []):
                acc.prob_dr = max(acc.prob_dr, dr_val)
                acc.prob_dr_chance = max(acc.prob_dr_chance, float(prob))
        elif (
            safe_int(row.get("efficacy_type"), -1) == 98
            and safe_int(row.get("eff_value3"), -1) in (2, 3)
            and safe_int(row.get("probability"), 100) >= 100
            and all(
                safe_int(c.get("causality_type"), -1) == 40
                for c in cast("list[dict[str, Any]]", row.get("causality_rows") or [])
            )
        ):
            acc.per_attack_dr_step = max(acc.per_attack_dr_step, safe_float(row.get("eff_value1")))
            acc.per_attack_dr_cap = max(acc.per_attack_dr_cap, safe_float(row.get("eff_value2")))
        else:
            # Handle timed entry-turn buffs (causality_type=51, optionally paired with 19/34)
            cau_rows = cast("list[dict[str, Any]]", row.get("causality_rows") or [])
            ctypes = {safe_int(c.get("causality_type"), -1) for c in cau_rows}
            if (
                cau_rows
                and safe_int(row.get("probability"), 100) >= 100
                and 51 in ctypes
                and ctypes.issubset({19, 34, 51})
            ):
                dur = max(
                    (
                        safe_int(c.get("cau_val1"), 0)
                        for c in cau_rows
                        if safe_int(c.get("causality_type"), -1) == 51
                    ),
                    default=0,
                )
                if dur > 0:
                    d_val = extract_dodge_pct(row)
                    dr_val = extract_dr_pct(row)
                    g_val = is_guard_row(row)
                    if 19 in ctypes:
                        is_s1 = any(
                            safe_int(c.get("causality_type"), -1) == 19
                            and safe_int(c.get("cau_val1"), -1) == 0
                            for c in cau_rows
                        )
                        if is_s1:
                            if d_val > 0:
                                acc.slot1_dodge = min(100.0, acc.slot1_dodge + d_val)
                            if dr_val > 0:
                                acc.slot1_dr = min(100.0, acc.slot1_dr + dr_val)
                            if g_val:
                                acc.slot1_guard = True
                    else:
                        if d_val > 0:
                            acc.temp_dodge_turns = max(acc.temp_dodge_turns, dur)
                            acc.temp_dodge_chance = min(
                                100.0, max(acc.temp_dodge_chance, acc.dodge_chance) + d_val
                            )
                        if dr_val > 0:
                            acc.temp_dr_turns = max(acc.temp_dr_turns, dur)
                            acc.temp_pre_hit_dr = min(
                                100.0, max(acc.temp_pre_hit_dr, acc.pre_hit_dr) + dr_val
                            )
                        if g_val:
                            acc.temp_guard_turns = max(acc.temp_guard_turns, dur)
                            acc.temp_pre_hit_guard = True
                        if safe_int(row.get("efficacy_type"), -1) == 52:
                            acc.has_survive_ko = True
            elif (
                not cau_rows
                and safe_int(row.get("probability"), 100) >= 100
                and safe_int(row.get("efficacy_type"), -1) == 52
            ):
                acc.has_survive_ko = True
