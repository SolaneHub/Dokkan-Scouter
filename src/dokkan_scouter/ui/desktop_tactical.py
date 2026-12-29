"""Structured tactical intelligence, phase telemetry, and loadout builders for the desktop GUI."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter.ai.catalogs.support_catalog import (
    get_recommended_support_items,
    get_recommended_support_memory,
)
from dokkan_scouter.ai.combat.card_heuristics import is_slot1_viable
from dokkan_scouter.ai.combat.rotations import (
    build_dynamic_rotation_notes,
    build_dynamic_rotation_shifts,
)
from dokkan_scouter.ai.models.defense_profile import resolve_exchange_unlock_turn
from dokkan_scouter.ai.solver.scoring import (
    calculate_team_conditional_defense,
    compute_combined_lead_boost,
    evaluate_card,
    get_defense_profile,
    is_entrance_active,
)

if TYPE_CHECKING:
    from collections.abc import Callable


_ELEM_CODES: dict[int, tuple[str, str]] = {
    0: ("AGL", "#38bdf8"),
    1: ("TEQ", "#22c55e"),
    2: ("INT", "#a855f7"),
    3: ("STR", "#ef4444"),
    4: ("PHY", "#f59e0b"),
}


def fmt_m(val: float | None) -> str:
    """Format large Dokkan stat/damage numbers concisely (e.g. 1.50B, ~1.25M, ~450k)."""
    if not val or val <= 0:
        return "-"
    if val >= 1_000_000_000:
        return f"~{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"~{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"~{int(val) // 1000}k"
    return str(int(val))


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
        if raw_elem is not None and int(raw_elem) >= 0:
            elem_code, elem_color = _ELEM_CODES.get(int(raw_elem) % 10, ("", "#94a3b8"))
        out.append(
            {
                "phase": f"F{p_idx}",
                "battle_index": int(getattr(p, "battle_index", 1) or 1),
                "round_index": int(getattr(p, "round_index", idx) or idx),
                "is_new_battle": bool(getattr(p, "is_new_battle", False)),
                "boss_name": b_name,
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


def _exchange_switch_note(card_item: Any, phases: list[Any], roster_7: list[Any]) -> dict[str, str]:
    cname = str(getattr(card_item, "name", "") or "").replace("\n", " ")
    side_a, side_b = [pt.strip() for pt in cname.split(" + ", 1)]
    prof = get_defense_profile(card_item)
    unlock_turn = resolve_exchange_unlock_turn(card_item, prof, roster_7)
    unlock_tag = (
        f"T{unlock_turn}+ · Team"
        if prof.has_team_exchange_condition and unlock_turn < (prof.exchange_unlock_turn or 99)
        else f"T{unlock_turn}+"
    )
    transforms = list(getattr(card_item, "transformations", None) or [])
    if transforms and phases:
        num_p = len(phases)
        eligible = [
            p
            for idx, p in enumerate(phases)
            if ((idx + 1) * 2 if num_p >= 3 else idx * 2 + 1) >= unlock_turn
        ]
        target_p = eligible[0] if eligible else phases[-1]
        pi = int(getattr(target_p, "phase_index", num_p) or num_p)
        if getattr(target_p, "cancels_dodge", False) and not prof.pre_hit_guard:
            return {
                "category": "Switch",
                "severity": "tip",
                "title": f"{side_a} + {side_b} ({unlock_tag})",
                "detail": f"Switch to {side_b} in F{pi} (stage cancels dodge).",
            }
    return {
        "category": "Switch",
        "severity": "tip",
        "title": f"{side_a} + {side_b} ({unlock_tag})",
        "detail": f"Keep {side_a} or switch to {side_b} when active.",
    }


def _collect_gimmick_notes(
    phases: list[Any],
    item_names: set[str],
    stage_obj: Any,
) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []
    if getattr(stage_obj, "is_multi_battle", False):
        notes.append(
            {
                "category": "Multi-Battle",
                "severity": "warn",
                "title": "Stacking DEF Resets Between Battles",
                "detail": "Stacking buffs reset to 0 and Entrance animations re-trigger on new battles.",
            }
        )
    slot0 = [f"F{p.phase_index}" for p in phases if getattr(p, "sa_guaranteed_slot0", False)]
    if slot0:
        notes.append(
            {
                "category": "Slot 0 SA",
                "severity": "critical",
                "title": f"Boss Supers Before Slot 1 Attacks ({', '.join(slot0)})",
                "detail": "Put an unconditional pre-hit Guard/DR tank in Slot 1.",
            }
        )
    locks = [f"F{p.phase_index}" for p in phases if getattr(p, "locks_slots", False)]
    if locks:
        hint = (
            "Keep Ghost Usher / Senzu ready."
            if "Ghost Usher" in item_names
            else (
                "No items: keep defensive units on rotation." if not item_names else "Save items."
            )
        )
        notes.append(
            {
                "category": "Locks Slot",
                "severity": "critical",
                "title": f"Slot Lock Threat ({', '.join(locks)})",
                "detail": hint,
            }
        )
    no_dodge = [f"F{p.phase_index}" for p in phases if getattr(p, "cancels_dodge", False)]
    if no_dodge:
        notes.append(
            {
                "category": "No Dodge",
                "severity": "warn",
                "title": f"Evasion Disabled ({', '.join(no_dodge)})",
                "detail": "0% dodge chance in these phases — rely on raw DEF, Guard, or DR.",
            }
        )
    aoes = [f"F{p.phase_index}" for p in phases if getattr(p, "has_aoe", False)]
    if aoes:
        notes.append(
            {
                "category": "AoE",
                "severity": "warn",
                "title": f"AoE Attacks ({', '.join(aoes)})",
                "detail": "Slot 2 & Floaters take hits before attacking; avoid fragile glass cannons.",
            }
        )
    return notes


def build_tactical_notes(
    rec: Any,
    stage_obj: Any,
    all_team: list[Any],
    roster_7: list[Any],
    stats_client: Any | None = None,
) -> list[dict[str, str]]:
    """Build structured 'What To Do' tactical alerts and tips for the UI Playbook."""
    notes: list[dict[str, str]] = []
    phases = list(getattr(stage_obj, "phases", None) or []) if stage_obj is not None else []
    items = get_recommended_support_items(boss_stage=stage_obj)
    item_names = {str(it.get("name", "")) for it in items}

    leader = getattr(rec, "leader", None)
    friend = getattr(rec, "friend_leader", None)
    eff_friend = friend if friend is not None else leader

    # 1. Lethal Slot 1 itemless warning
    lethal_s1: list[str] = []
    seen_s1: set[int] = set()
    for rot in (getattr(rec, "rotation_a", None), getattr(rec, "rotation_b", None)):
        s1_u = getattr(rot, "slot1", None) if rot is not None else None
        if s1_u is None or leader is None or stage_obj is None:
            continue
        uid = int(getattr(s1_u, "id", 0) or 0)
        if uid in seen_s1:
            continue
        seen_s1.add(uid)
        ev_u = evaluate_card(
            s1_u,
            leader,
            stage_obj,
            selected_team=roster_7,
            friend_leader=eff_friend,
            stats_client=stats_client,
        )
        dmg_u = int(getattr(ev_u, "estimated_damage_taken", 0) or 0)
        if dmg_u >= 750_000:
            uname = str(getattr(s1_u, "name", "Slot 1") or "Slot 1").replace("\n", " ").strip()
            lethal_s1.append(f"{uname} ({fmt_m(dmg_u)})")
    if lethal_s1:
        hint = (
            "Use Whis / Icarus / Ghost Usher on Turn 1."
            if item_names
            else "No items allowed — rely on Dodge / Active / Revive."
        )
        notes.append(
            {
                "category": "Survival",
                "severity": "critical",
                "title": f"Slot 1 Itemless SA Risk: {', '.join(lethal_s1)}",
                "detail": hint,
            }
        )

    # 2. Gimmick & multi-battle alerts
    notes.extend(_collect_gimmick_notes(phases, item_names, stage_obj))

    # 3. Reversible Exchange tips
    seen_ex: set[int] = set()
    for c_item in all_team:
        cid = int(getattr(c_item, "id", 0) or 0)
        cname = str(getattr(c_item, "name", "") or "").replace("\n", " ")
        if cid in seen_ex or " + " not in cname:
            continue
        seen_ex.add(cid)
        notes.append(_exchange_switch_note(c_item, phases, roster_7))

    # 4. Domain clash & Inactive Entrance warnings
    domain_units = [c for c in roster_7 if get_defense_profile(c).has_domain]
    if len(domain_units) >= 2:
        notes.append(
            {
                "category": "Domain",
                "severity": "warn",
                "title": f"{len(domain_units)} Domain Units on Roster",
                "detail": "An active Domain blocks the second unit's Domain/transformation while active.",
            }
        )

    inactive_ent = [
        str(getattr(c, "name", "") or "").replace("\n", " ")
        for c in roster_7
        if not is_entrance_active(c, roster_7, boss_stage=stage_obj)
    ]
    if inactive_ent:
        notes.append(
            {
                "category": "Entrance",
                "severity": "warn",
                "title": "Inactive Entrance Animation",
                "detail": ", ".join(dict.fromkeys(inactive_ent)),
            }
        )

    # 5. Dynamic rotation transitions (first-appearance Slot 1 -> float in Slot 3)
    rot_a = getattr(rec, "rotation_a", None)
    rot_b = getattr(rec, "rotation_b", None)
    floaters_list = list(getattr(rec, "floaters", None) or [])
    if rot_a is not None and rot_b is not None:
        dyn_shifts = build_dynamic_rotation_shifts(
            rot_a, rot_b, floaters_list, boss_stage=stage_obj
        )
        dyn_notes = build_dynamic_rotation_notes(rot_a, rot_b, floaters_list, boss_stage=stage_obj)
        notes.extend(
            {
                "category": "Rotation",
                "severity": "warn",
                "title": f"{sh['rotation']}: Turn 1 → Float",
                "detail": dn,
            }
            for sh, dn in zip(dyn_shifts, dyn_notes, strict=False)
            if sh["rotation"].startswith("Rotation")
        )

    return notes


def build_loadout(all_team: list[Any], stage_obj: Any) -> dict[str, Any]:
    """Build recommended Support Items and Support Memory loadout."""
    raw_slots = getattr(stage_obj, "max_item_slots", 2) if stage_obj is not None else 2
    max_slots = 2 if raw_slots is None else int(raw_slots)
    mem_allowed = bool(
        getattr(stage_obj, "allow_support_memory", True) if stage_obj is not None else True
    )
    items_raw = get_recommended_support_items(boss_stage=stage_obj)
    items: list[dict[str, Any]] = []
    for it in items_raw[:4]:
        item_id = int(it.get("id") or 0)
        items.append(
            {
                "id": item_id,
                "name": str(it.get("name", "")),
                "effect": str(it.get("effect", "")),
                "timing": str(it.get("tactical_timing", "")),
                "image_url": (
                    f"https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_{item_id:05d}.png"
                    if item_id > 0
                    else ""
                ),
            }
        )
    mem_raw = (
        get_recommended_support_memory(all_team, boss_stage=stage_obj) if mem_allowed else None
    )
    if isinstance(mem_raw, dict):
        mem_id = int(mem_raw.get("id") or 0)
        support_memory: dict[str, Any] | None = {
            "id": mem_id,
            "name": str(mem_raw.get("name", "")),
            "duration": str(mem_raw.get("duration", "")),
            "effect": str(mem_raw.get("effect", "")),
            "image_url": (
                f"https://cdn.dokkan.fyi/assets/en/item/support_memory/thumb/support_memory_thumb_{mem_id}.png"
                if mem_id > 0
                else ""
            ),
        }
    else:
        support_memory = None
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
