"""Structured tactical intelligence, phase telemetry, and loadout builders for the desktop GUI."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter.ai.catalogs.support_catalog import (
    get_recommended_support_items,
    get_recommended_support_memory,
)
from dokkan_scouter.ai.combat.card_heuristics import is_slot1_viable
from dokkan_scouter.ai.solver.scoring import (
    calculate_team_conditional_defense,
    compute_combined_lead_boost,
    evaluate_card,
    get_defense_profile,
)
from dokkan_scouter.ui.desktop_tactical_notes import build_tactical_notes, fmt_m

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = [
    "build_bench_shortlist",
    "build_loadout",
    "build_phase_telemetry",
    "build_stage_meta",
    "build_tactical_notes",
    "build_unit_eval",
    "extract_rich_kit_tags",
    "fmt_m",
]


_ELEM_CODES: dict[int, tuple[str, str]] = {
    0: ("AGL", "#38bdf8"),
    1: ("TEQ", "#22c55e"),
    2: ("INT", "#a855f7"),
    3: ("STR", "#ef4444"),
    4: ("PHY", "#f59e0b"),
}


def _fmt_hp(hp_val: int) -> str:
    if hp_val <= 0:
        return "-"
    if hp_val >= 1_000_000_000:
        b = hp_val / 1_000_000_000
        return f"{b:.2f}".rstrip("0").rstrip(".") + "B"
    if hp_val >= 1_000_000:
        m = hp_val / 1_000_000
        return f"{m:.2f}".rstrip("0").rstrip(".") + "M"
    return fmt_m(hp_val)


def _phase_gimmicks(phase: Any) -> list[dict[str, str]]:
    gims: list[dict[str, str]] = []
    if getattr(phase, "sa_guaranteed_slot0", False):
        gims.append({"label": "Slot 0 SA", "severity": "critical"})
    if getattr(phase, "locks_slots", False):
        gims.append({"label": "Locks Slot", "severity": "critical"})
    if getattr(phase, "cancels_dodge", False):
        gims.append({"label": "Cancels Dodge", "severity": "warn"})
    if getattr(phase, "has_aoe", False):
        gims.append({"label": "AoE", "severity": "critical"})
    if getattr(phase, "sa_seals", False):
        gims.append({"label": "Seals SA", "severity": "warn"})
    dmg_neg = int(getattr(phase, "damage_negation_threshold", 0) or 0)
    if dmg_neg >= 1_000_000:
        gims.append({"label": f"Null <{dmg_neg // 1_000_000}M", "severity": "warn"})
    fixed_dmg = int(getattr(phase, "fixed_turn_damage", 0) or 0)
    if fixed_dmg > 0:
        gims.append({"label": f"{fixed_dmg // 1000}k/turn", "severity": "info"})
    boss_dr = int(getattr(phase, "damage_reduction_pct", 0) or 0)
    if boss_dr > 0:
        gims.append({"label": f"DR {boss_dr}%", "severity": "info"})
    if getattr(phase, "immune_stun", False) and getattr(phase, "immune_seal", False):
        gims.append({"label": "Immune Stun/Seal", "severity": "info"})
    return gims


def build_phase_telemetry(stage_obj: Any) -> list[dict[str, Any]]:
    """Build per-phase boss stats and gimmicks for the Boss Phase Radar."""
    if stage_obj is None:
        return []
    phases = list(getattr(stage_obj, "phases", None) or [])
    out: list[dict[str, Any]] = []
    for idx, p in enumerate(phases, 1):
        p_idx = int(getattr(p, "phase_index", idx) or idx)
        bosses = list(getattr(p, "bosses", None) or [])
        if bosses:
            first_name = str(getattr(bosses[0], "name", "") or "Boss")
            if len(bosses) > 1:
                all_same = all(str(getattr(b, "name", "") or "") == first_name for b in bosses)
                b_name = (
                    f"{first_name} ×{len(bosses)}"
                    if all_same
                    else f"{first_name} (+{len(bosses) - 1})"
                )
            else:
                b_name = first_name
        else:
            b_name = str(getattr(p, "boss_name", "") or "Boss")
        hp_val = int(getattr(p, "hp", 0) or 0)
        atk_val = int(getattr(p, "atk", 0) or 0)
        sa_val = int(getattr(p, "estimated_sa_damage", 0) or 0)
        peak_sa = int(getattr(p, "peak_sa_damage", 0) or 0)
        sa_top = peak_sa or sa_val
        sa_range = f"{fmt_m(sa_val)} → {fmt_m(peak_sa)}" if peak_sa > sa_val > 0 else fmt_m(sa_top)
        raw_elem = getattr(p, "element", None)
        elem_code, elem_color = ("", "#94a3b8")
        boss_class = "Extreme"
        if raw_elem is not None and int(raw_elem) >= 0:
            elem_int = int(raw_elem)
            elem_code, elem_color = _ELEM_CODES.get(elem_int % 10, ("", "#94a3b8"))
            if 10 <= elem_int < 20:
                boss_class = "Super"
            elif elem_int >= 20:
                boss_class = "Extreme"
            elif bosses and str(getattr(bosses[0], "card_class", "") or "").lower().startswith("s"):
                boss_class = "Super"
        boss_card_id = int(getattr(bosses[0], "card_id", 0) or 0) if bosses else 0
        boss_thumb_url = ""
        if boss_card_id > 0:
            raw_id = str(boss_card_id)
            if len(raw_id) == 7 and raw_id[0] == "9":
                t_id = f"10{raw_id[2:6]}0"
            else:
                t_id = raw_id[:-1] + "0"
            boss_thumb_url = (
                "https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets"
                f"/character/thumb/card_{t_id}_thumb_folder/card_{t_id}_thumb.png"
            )
        out.append(
            {
                "phase": f"F{p_idx}",
                "battle_index": int(getattr(p, "battle_index", 1) or 1),
                "round_index": int(getattr(p, "round_index", idx) or idx),
                "is_new_battle": bool(getattr(p, "is_new_battle", False)),
                "boss_name": b_name,
                "boss_card_id": boss_card_id,
                "thumb_url": boss_thumb_url,
                "card_class": boss_class,
                "rarity": "UR",
                "element": elem_code,
                "element_color": elem_color,
                "hp": _fmt_hp(hp_val),
                "atk": fmt_m(atk_val),
                "sa": fmt_m(sa_top),
                "sa_range": sa_range,
                "actions": int(getattr(p, "actions_per_turn", 0) or 0),
                "gimmicks": _phase_gimmicks(p),
                "is_multi_enemy": bool(getattr(p, "is_multi_enemy", False)),
                "enemy_count": int(getattr(p, "enemy_count", 1) or 1),
            }
        )
    return out


def build_stage_meta(stage_obj: Any) -> dict[str, Any]:
    """Extract stage-level restrictions, mechanics, item limits, and worst SA."""
    if stage_obj is None:
        return {
            "total_battles": 1,
            "is_multi_battle": False,
            "max_item_slots": 2,
            "allow_support_memory": True,
            "worst_sa": "-",
            "restrictions": [],
            "mechanics": [],
        }
    phases = list(getattr(stage_obj, "phases", None) or [])
    worst_sa = max(
        (
            int(getattr(p, "peak_sa_damage", 0) or getattr(p, "estimated_sa_damage", 0) or 0)
            for p in phases
        ),
        default=0,
    )
    restr_obj = getattr(stage_obj, "restrictions", None)
    mech_obj = getattr(stage_obj, "mechanics", None)
    restr_desc = str(restr_obj.describe() if restr_obj else "" or "").strip()
    mech_desc = str(mech_obj.describe() if mech_obj else "" or "").strip()
    raw_slots = getattr(stage_obj, "max_item_slots", 2)
    max_slots = 2 if raw_slots is None else int(raw_slots)
    return {
        "total_battles": int(getattr(stage_obj, "total_battles", 1) or 1),
        "is_multi_battle": bool(getattr(stage_obj, "is_multi_battle", False)),
        "max_item_slots": max_slots,
        "allow_support_memory": bool(getattr(stage_obj, "allow_support_memory", True)),
        "worst_sa": fmt_m(worst_sa),
        "restrictions": [s.strip() for s in restr_desc.split("|") if s.strip()],
        "mechanics": [s.strip() for s in mech_desc.split("|") if s.strip()],
    }


def extract_rich_kit_tags(card: Any, all_team: list[Any]) -> list[str]:
    """Build concise, accurate defensive/utility kit tags matching the CLI presentation."""
    prof = get_defense_profile(card)
    tdef = calculate_team_conditional_defense(card, all_team) if all_team else {}
    tags: list[str] = []

    if prof.is_guard_unconditional or prof.pre_hit_guard or tdef.get("guard"):
        tags.append("Guard")
    elif prof.has_guard:
        tags.append("Guard (Cond)")

    pre_dr = max(int(prof.pre_hit_dr or 0), int(tdef.get("dr", 0) or 0))
    post_dr = int(prof.post_attack_dr_percent or 0)
    if pre_dr > 0 and post_dr > pre_dr:
        tags.append(f"DR {pre_dr}%→{post_dr}%")
    elif pre_dr > 0:
        tags.append(f"DR {pre_dr}%")
    elif post_dr > 0:
        tags.append(f"DR {post_dr}% Post-SA")

    if prof.has_stacking_def:
        tags.append("Stack DEF")
    if int(prof.dodge_chance_percent or 0) > 0:
        tags.append(f"Dodge {int(prof.dodge_chance_percent)}%")
    if prof.has_revive:
        tags.append("Revive")
    if getattr(card, "is_seza", False):
        tags.append("SEZA")
    elif getattr(card, "is_eza", False) or getattr(card, "has_eza", False):
        tags.append("EZA")
    return tags[:4]


def build_unit_eval(
    card: Any,
    leader: Any,
    eff_friend: Any,
    stage_obj: Any,
    roster_7: list[Any],
    stats_client: Any | None = None,
) -> dict[str, Any]:
    """Compute real Slot 1 / Post-SA DEF, Worst SA damage, Lead %, and S1 viability."""
    try:
        s1_ok = is_slot1_viable(card, boss_stage=stage_obj, team=roster_7)
    except AttributeError:
        s1_ok = False

    lead_str = "-"
    if leader is not None:
        boost_l, boost_f, _ = compute_combined_lead_boost(card, leader, eff_friend)
        if boost_l > 0 or boost_f > 0:
            lead_str = (
                f"{int(boost_l)}%"
                if int(boost_l) == int(boost_f)
                else f"{int(boost_l)}+{int(boost_f)}%"
            )
        elif card is leader or getattr(card, "id", None) == getattr(leader, "id", None):
            ls = getattr(leader, "leader_spec", None)
            lead_str = f"{int(ls.base_boost_pct + ls.extra_boost_pct)}%" if ls else "Lead"

    ev = (
        evaluate_card(
            card,
            leader,
            stage_obj,
            selected_team=roster_7,
            friend_leader=eff_friend,
            stats_client=stats_client,
        )
        if (leader is not None and stage_obj is not None)
        else None
    )
    if ev is None:
        return {
            "slot1_def": "-",
            "slot2_def": "-",
            "worst_sa_dmg": "-",
            "post_sa_dmg": "-",
            "worst_phase": "-",
            "slot1_viable": s1_ok,
            "lead_boost": lead_str,
            "score": 0.0,
        }

    return {
        "slot1_def": fmt_m(getattr(ev, "est_sot_def", None)),
        "slot2_def": fmt_m(getattr(ev, "est_post_sa_def", None)),
        "worst_sa_dmg": fmt_m(getattr(ev, "estimated_damage_taken", None)),
        "post_sa_dmg": fmt_m(getattr(ev, "estimated_post_sa_damage", None)),
        "worst_phase": f"F{ev.worst_phase_index}" if ev.worst_phase_index else "-",
        "slot1_viable": s1_ok,
        "lead_boost": lead_str,
        "score": round(float(ev.score), 1),
    }


def build_loadout(all_team: list[Any], stage_obj: Any) -> dict[str, Any]:
    """Build recommended Support Items and Support Memory loadout."""
    raw_slots = getattr(stage_obj, "max_item_slots", 2) if stage_obj is not None else 2
    max_slots = 2 if raw_slots is None else int(raw_slots)
    mem_allowed = bool(
        getattr(stage_obj, "allow_support_memory", True) if stage_obj is not None else True
    )
    items_raw = get_recommended_support_items(boss_stage=stage_obj)
    items: list[dict[str, Any]] = [
        {
            "id": iid,
            "name": str(it.get("name", "")),
            "effect": str(it.get("effect", "")),
            "timing": str(it.get("tactical_timing", "")),
            "image_url": f"https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_{iid:05d}.png"
            if iid > 0
            else "",
        }
        for it in items_raw[:4]
        for iid in (int(it.get("id") or 0),)
    ]
    mem_raw = (
        get_recommended_support_memory(all_team, boss_stage=stage_obj) if mem_allowed else None
    )
    support_memory: dict[str, Any] | None = None
    if isinstance(mem_raw, dict):
        mem_id = int(mem_raw.get("id") or 0)
        mem_url = (
            f"https://cdn.dokkan.fyi/assets/en/item/support_memory/thumb/support_memory_thumb_{mem_id}.png"
            if mem_id > 0
            else ""
        )
        support_memory = {
            "id": mem_id,
            "name": str(mem_raw.get("name", "")),
            "duration": str(mem_raw.get("duration", "")),
            "effect": str(mem_raw.get("effect", "")),
            "image_url": mem_url,
        }
    return {
        "items_allowed": max_slots > 0,
        "max_item_slots": max_slots,
        "items": items,
        "memory_allowed": mem_allowed,
        "support_memory": support_memory,
    }


def build_bench_shortlist(
    shortlist: list[Any],
    serialize_card_fn: Callable[[Any], dict[str, Any]],
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Serialize Top 5 bench alternatives from CandidateEvaluation shortlist."""
    bench: list[dict[str, Any]] = []
    for cand in shortlist[:limit]:
        card = getattr(cand, "card", None)
        if card is None:
            continue
        base = serialize_card_fn(card)
        base["score"] = round(float(getattr(cand, "score", 0.0) or 0.0), 1)
        base["slot1_viable"] = bool(getattr(cand, "base_slot1_viable", False))
        base["worst_sa_dmg"] = fmt_m(getattr(cand, "estimated_damage_taken", None))
        raw_points = cast("list[Any]", getattr(cand, "counter_points", None) or [])
        base["highlights"] = [str(p) for p in raw_points[:3]]
        bench.append(base)
    return bench
