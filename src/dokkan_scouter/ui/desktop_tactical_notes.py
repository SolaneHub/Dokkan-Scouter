"""Structured tactical playbook notes and mechanic timing builders for the desktop GUI."""

from __future__ import annotations

import re
from typing import Any

from dokkan_scouter.ai.catalogs.support_catalog import get_recommended_support_items
from dokkan_scouter.ai.combat.card_heuristics import is_slot1_viable
from dokkan_scouter.ai.combat.rotations import (
    build_dynamic_rotation_notes,
    build_dynamic_rotation_shifts,
)
from dokkan_scouter.ai.models.defense_profile import resolve_exchange_unlock_turn
from dokkan_scouter.ai.solver.scoring import (
    evaluate_card,
    get_defense_profile,
    is_entrance_active,
)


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


def _phase_turn_estimate(idx: int, num_phases: int) -> int:
    return (idx + 1) * 2 if num_phases >= 3 else idx * 2 + 1


def _pick_target_phase(
    phases: list[Any],
    min_turn: int,
    *,
    prefer_danger: bool = False,
    prefer_hp: bool = False,
) -> Any | None:
    if not phases:
        return None
    num_p = len(phases)
    eligible = [p for idx, p in enumerate(phases) if _phase_turn_estimate(idx, num_p) >= min_turn]
    pool = eligible or [phases[-1]]
    if prefer_danger:
        return max(
            pool,
            key=lambda p: (
                int(getattr(p, "sa_guaranteed_slot0", False))
                + int(getattr(p, "locks_slots", False))
                + int(getattr(p, "has_aoe", False)),
                int(getattr(p, "peak_sa_damage", 0) or getattr(p, "estimated_sa_damage", 0) or 0),
            ),
        )
    if prefer_hp:
        return max(
            pool,
            key=lambda p: (
                int(getattr(p, "hp", 0) or 0),
                int(getattr(p, "phase_index", 0) or 0),
            ),
        )
    return pool[0]


def _format_timing(min_turn: int, phase: Any | None) -> str:
    turn_part = f"T{max(1, min_turn)}+"
    if phase is None:
        return turn_part
    pi = int(getattr(phase, "phase_index", 0) or 0)
    return f"{turn_part} · F{pi}" if pi > 0 else turn_part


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
        target_p = _pick_target_phase(phases, unlock_turn)
        if target_p is not None:
            pi = int(getattr(target_p, "phase_index", len(phases)) or len(phases))
            if getattr(target_p, "cancels_dodge", False) and not prof.pre_hit_guard:
                return {
                    "category": "Switch",
                    "severity": "tip",
                    "timing": _format_timing(unlock_turn, target_p),
                    "title": f"{side_a} + {side_b} ({unlock_tag})",
                    "detail": f"Switch to {side_b} in F{pi} (stage cancels dodge).",
                }
            return {
                "category": "Switch",
                "severity": "tip",
                "timing": _format_timing(unlock_turn, target_p),
                "title": f"{side_a} + {side_b} ({unlock_tag})",
                "detail": f"Keep {side_a} or switch to {side_b} from F{pi} onward.",
            }
    return {
        "category": "Switch",
        "severity": "tip",
        "timing": f"T{unlock_turn}+",
        "title": f"{side_a} + {side_b} ({unlock_tag})",
        "detail": f"Keep {side_a} or switch to {side_b} when active.",
    }


def _extract_min_turn(text: str, default: int = 1) -> int:
    turns = [
        int(m.group(1))
        for m in re.finditer(r"\b(\d+)(?:st|nd|rd|th)\s+turn\b", text, re.IGNORECASE)
    ]
    if turns:
        return min(turns)
    if re.search(r"\bnext\s+attacking\s+turn\b", text, re.IGNORECASE):
        return max(default, 3)
    return default


def _extract_revive_min_turn(card: Any) -> int:
    """Extracts the minimum entry-relative turn required for a card's Revive condition."""
    passive = str(getattr(card, "passive_skill", "") or "")
    for cond_hdr, body in re.findall(r"\*([^*]+)\*\s*([^*\n][^*]*)", passive):
        if "reviv" in body.lower() or "reviv" in cond_hdr.lower():
            t = _extract_min_turn(cond_hdr, default=0) or _extract_min_turn(body, default=0)
            if t > 0:
                return t
    m = re.search(r"reviv", passive, re.IGNORECASE)
    return (
        _extract_min_turn(passive[max(0, m.start() - 240) : m.end() + 120], default=1) if m else 1
    )


def _note(cat: str, sev: str, title: str, detail: str, timing: str = "") -> dict[str, str]:
    d = {"category": cat, "severity": sev, "title": title, "detail": detail}
    if timing:
        d["timing"] = timing
    return d


def _build_mechanic_timing_notes(
    unique_roster: list[Any],
    phases: list[Any],
    item_names: set[str],
) -> list[dict[str, str]]:
    """Builds phase/turn timing notes explaining when to trigger actives, forms, domains, standbys, and items."""
    out: list[dict[str, str]] = []
    # Support item timing matched to specific phases
    if item_names and phases:
        lock_phases = [
            f"F{int(getattr(p, 'phase_index', 0) or 0)}"
            for p in phases
            if getattr(p, "locks_slots", False) or getattr(p, "sa_guaranteed_slot0", False)
        ]
        if "Ghost Usher" in item_names and lock_phases:
            lp = ", ".join(lock_phases)
            out.append(
                _note(
                    "Item Timing",
                    "tip",
                    "When to Use Ghost Usher",
                    f"Hold Ghost Usher for {lp} to bypass Slot Lock / Slot 0 SA.",
                    " / ".join(lock_phases),
                )
            )
        dr_item = "Whis" if "Whis" in item_names else ("Icarus" if "Icarus" in item_names else "")
        if dr_item and (peak_p := _pick_target_phase(phases, 1, prefer_danger=True)) is not None:
            pi = int(getattr(peak_p, "phase_index", 1) or 1)
            ramps = len(phases) == 1 and any(
                int(getattr(b, "atk_boost_max_pct", 0) or 0) >= 50
                for b in (getattr(peak_p, "bosses", None) or ())
            )
            detail = (
                f"Hold {dr_item} for T3+ once F{pi} ramps ATK near max (use T1–T2 defenses/Actives first), then chain the 2nd on T5+."
                if ramps
                else f"Pop {dr_item} entering F{pi} to cover peak SA / AoE pressure across 2 turns."
            )
            out.append(
                _note(
                    "Item Timing",
                    "tip",
                    f"When to Use {dr_item}",
                    detail,
                    f"F{pi} · T3+" if ramps else f"F{pi}",
                )
            )

    for c in unique_roster:
        name = str(getattr(c, "name", "") or "").replace("\n", " ").strip()
        if not name:
            continue
        prof = get_defense_profile(c)

        # Active Skill (Taunt / Ghost Usher / Giant Form / Survive K.O.)
        act_name = str(getattr(c, "active_skill_name", "") or "").strip()
        act_cond = str(getattr(c, "active_skill_condition", "") or "").strip()
        act_eff = str(getattr(c, "active_skill_effect", "") or "").strip()
        if act_name or act_eff:
            eff_low = act_eff.lower()
            act_turn = _extract_min_turn(act_cond, default=1)
            is_taunt = "directs enemy" in eff_low and "attack" in eff_low
            is_usher = "delays" in eff_low or "ghost usher" in eff_low
            is_survive = "survive k.o" in eff_low or "survives k.o" in eff_low
            is_giant = (
                "giant" in eff_low
                or "rage" in eff_low
                or bool(getattr(getattr(prof, "mechanics", None), "has_giant_form", False))
            )
            if is_taunt or is_usher or is_survive:
                tp = _pick_target_phase(phases, act_turn, prefer_danger=True)
                kind = (
                    "Target Focus / Taunt"
                    if is_taunt
                    else ("Ghost Usher Active" if is_usher else "Survive K.O. Active")
                )
                ph = f" in F{tp.phase_index}" if tp is not None else ""
                out.append(
                    _note(
                        "Active",
                        "tip",
                        f"{name}: {f'{act_name!r}' if act_name else kind}",
                        f"Save {kind} for the highest-threat turn{ph} to shield the rotation.",
                        _format_timing(act_turn, tp),
                    )
                )
            elif is_giant:
                tp = _pick_target_phase(phases, act_turn, prefer_danger=True)
                ph = f" in F{tp.phase_index}" if tp is not None else ""
                out.append(
                    _note(
                        "Giant Form",
                        "tip",
                        f"{name}: Giant Form Window",
                        f"Trigger to absorb lethal Super Attacks / cancel AoE or Locks{ph}.",
                        _format_timing(act_turn, tp),
                    )
                )
            else:
                is_pure_form_change = any(
                    tok in eff_low
                    for tok in ("awakens", "transforms", "exchanges", "fuses", "potara fusion")
                )
                is_pure_domain = (
                    "creates the domain" in eff_low or "activates the domain" in eff_low
                )
                is_burst_dmg = any(
                    tok in eff_low
                    for tok in (
                        "ultimate damage",
                        "mega-colossal damage",
                        "massive damage",
                        "supreme damage",
                        "destructive damage",
                    )
                )
                is_support_or_def = any(
                    tok in eff_low
                    for tok in (
                        "recovers",
                        "def +",
                        "guard",
                        "evad",
                        "dodge",
                        "stun",
                        "seal",
                        "atk -",
                        "damage received",
                    )
                )
                has_non_form_effect = (
                    is_burst_dmg or is_support_or_def or "atk +" in eff_low or "ki +" in eff_low
                )
                if has_non_form_effect or (
                    not is_pure_form_change and not is_pure_domain and act_eff
                ):
                    tp = _pick_target_phase(
                        phases,
                        act_turn,
                        prefer_hp=is_burst_dmg and not is_support_or_def,
                        prefer_danger=is_support_or_def and not is_burst_dmg,
                    )
                    label = f"'{act_name}'" if act_name else "Active Skill"
                    phase_hint = f" in F{tp.phase_index}" if tp is not None else ""
                    if is_burst_dmg:
                        detail = (
                            f"Burst damage Active — trigger{phase_hint} to maximize damage"
                            f"{' on the highest HP phase' if tp is not None else ''}."
                        )
                    elif is_support_or_def:
                        detail = f"Use{phase_hint} for healing, defense, or utility to stabilize the rotation."
                    else:
                        clipped = " ".join(act_eff.split())
                        if len(clipped) > 120:
                            clipped = clipped[:117].rstrip() + "..."
                        detail = f"Trigger{phase_hint}: {clipped}"
                    out.append(
                        {
                            "category": "Active",
                            "severity": "tip",
                            "timing": _format_timing(act_turn, tp),
                            "title": f"{name}: {label}",
                            "detail": detail,
                        }
                    )

        # Transformations (first meaningful turn-gated form)
        for form in list(getattr(c, "transformations", None) or []):
            f_turn = int(getattr(form, "min_turn", 0) or 0)
            f_name = str(getattr(form, "form_name", "") or "").replace("\n", " ").strip()
            if f_turn >= 2 and f_name:
                tp = _pick_target_phase(phases, f_turn)
                ph = f" (ideal entering F{tp.phase_index})" if tp is not None else ""
                out.append(
                    _note(
                        "Transform",
                        "tip",
                        f"{name} → {f_name}",
                        f"Unlocks Turn {f_turn}+{ph}.",
                        _format_timing(f_turn, tp),
                    )
                )
                break

        # Domain timing
        if prof.has_domain:
            dom_turn = _extract_min_turn(f"{act_cond} {getattr(c, 'passive_skill', '')}", default=4)
            tp = _pick_target_phase(phases, dom_turn, prefer_hp=True)
            ph = f"F{tp.phase_index}" if tp is not None else "the final phase"
            out.append(
                _note(
                    "Domain",
                    "tip",
                    f"{name}: Open Domain",
                    f"Best opened in {ph} to maximize damage against the highest HP phase.",
                    _format_timing(dom_turn, tp),
                )
            )

        # Standby timing
        stb_name = str(getattr(c, "standby_skill_name", "") or "").strip()
        stb_cond = str(getattr(c, "standby_skill_condition", "") or "").strip()
        if prof.has_standby or stb_name:
            stb_turn = _extract_min_turn(stb_cond, default=3)
            tp = _pick_target_phase(phases, stb_turn, prefer_danger=True)
            stb_lbl = f" ({stb_name})" if stb_name else ""
            ph_hint = f" entering F{tp.phase_index}" if tp is not None else ""
            out.append(
                _note(
                    "Standby",
                    "tip",
                    f"{name}: Trigger Standby{stb_lbl}",
                    f"Open from Turn {stb_turn}+{ph_hint} to cover heavy damage before the Finish attack.",
                    _format_timing(stb_turn, tp),
                )
            )

        # Revive timing (per-unit so Turn Viewer respects "from the Nth turn from entry")
        if prof.has_revive:
            rev_turn = _extract_revive_min_turn(c)
            tp = _pick_target_phase(phases, rev_turn, prefer_danger=True)
            phase_hint = f" (ideal in F{tp.phase_index})" if tp is not None else ""
            out.append(
                _note(
                    "Revive",
                    "tip",
                    f"{name}: Revive Safety Net",
                    f"Available from Turn {rev_turn}+ from entry{phase_hint}.",
                    _format_timing(rev_turn, tp),
                )
            )
    return out


def _collect_gimmick_notes(
    phases: list[Any],
    item_names: set[str],
    stage_obj: Any,
) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []
    if getattr(stage_obj, "is_multi_battle", False):
        notes.append(
            _note(
                "Multi-Battle",
                "warn",
                "Stacking DEF Resets Between Battles",
                "Stacking buffs reset to 0 and Entrance animations re-trigger on new battles.",
            )
        )
    slot0 = [f"F{p.phase_index}" for p in phases if getattr(p, "sa_guaranteed_slot0", False)]
    if slot0:
        notes.append(
            _note(
                "Slot 0 SA",
                "critical",
                f"Boss Supers Before Slot 1 Attacks ({', '.join(slot0)})",
                "Put an unconditional pre-hit Guard/DR tank in Slot 1.",
            )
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
            _note("Locks Slot", "critical", f"Slot Lock Threat ({', '.join(locks)})", hint)
        )
    no_dodge = [f"F{p.phase_index}" for p in phases if getattr(p, "cancels_dodge", False)]
    if no_dodge:
        notes.append(
            _note(
                "No Dodge",
                "warn",
                f"Evasion Disabled ({', '.join(no_dodge)})",
                "0% dodge chance in these phases — rely on raw DEF, Guard, or DR.",
            )
        )
    aoes = [f"F{p.phase_index}" for p in phases if getattr(p, "has_aoe", False)]
    if aoes:
        notes.append(
            _note(
                "AoE",
                "warn",
                f"AoE Attacks ({', '.join(aoes)})",
                "Slot 2 & Floaters take hits before attacking; avoid fragile glass cannons.",
            )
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

    # 4. Domain / Standby clash, Slot 1 depth & Inactive Entrance warnings
    unique_roster: list[Any] = []
    seen_roster_ids: set[int] = set()
    for c in roster_7:
        cid = int(getattr(c, "id", 0) or 0)
        if cid in seen_roster_ids and cid > 0:
            continue
        seen_roster_ids.add(cid)
        unique_roster.append(c)

    s1_count = sum(1 for c in roster_7 if is_slot1_viable(c, boss_stage=stage_obj, team=roster_7))
    if stage_obj is not None and s1_count < 2:
        hint = (
            "Rely on Whis / Icarus / Ghost Usher to stabilize Slot 1 turns."
            if item_names
            else "No items allowed — rely on Dodge, Taunt, Revive, or Giant Form."
        )
        notes.append(
            {
                "category": "Items",
                "severity": "warn",
                "title": f"Item-Dependent Team ({s1_count}/2 Reliable Slot 1)",
                "detail": hint,
            }
        )

    domain_units = [c for c in unique_roster if get_defense_profile(c).has_domain]
    if len(domain_units) >= 2:
        notes.append(
            {
                "category": "Domain",
                "severity": "warn",
                "title": f"{len(domain_units)} Domain Units on Roster",
                "detail": "An active Domain blocks the second unit's Domain/transformation while active.",
            }
        )

    standby_units = [
        c
        for c in unique_roster
        if get_defense_profile(c).has_standby
        or bool(
            (getattr(c, "standby_skill_name", "") or getattr(c, "standby_skill_effect", "")).strip()
        )
    ]
    if len(standby_units) >= 2:
        notes.append(
            {
                "category": "Standby",
                "severity": "warn",
                "title": f"{len(standby_units)} Standby Units on Roster",
                "detail": "Only one Standby can run at a time; stagger activations across turns.",
            }
        )

    stage_mech = getattr(stage_obj, "mechanics", None) if stage_obj is not None else None
    has_attack_limit = bool(
        stage_mech is not None
        and (
            getattr(stage_mech, "charge_or_turn_limit", False)
            or getattr(stage_mech, "damage_threshold_zero", False)
        )
    )
    taunt_names = [
        str(getattr(c, "name", "") or "").replace("\n", " ").strip()
        for c in unique_roster
        if get_defense_profile(c).has_target_taunt
    ]
    if taunt_names:
        notes.append(
            {
                "category": "Taunt",
                "severity": "tip",
                "title": "Target Focus / Taunt Available",
                "detail": f"{', '.join(taunt_names)}: save to shield fragile rotations on lethal turns.",
            }
        )
    # Revive timing is emitted per unit inside _build_mechanic_timing_notes so Turn Viewer
    # respects each unit's exact minimum entry turn (no untimed "T1" override).
    giant_names = [
        str(getattr(c, "name", "") or "").replace("\n", " ").strip()
        for c in unique_roster
        if getattr(getattr(get_defense_profile(c), "mechanics", None), "has_giant_form", False)
    ]
    if giant_names and has_attack_limit:
        notes.append(
            {
                "category": "Giant Form",
                "severity": "warn",
                "title": "Giant Form Risk on Attack/Turn Limit",
                "detail": f"{', '.join(giant_names)}: Giant Form turns can waste attack/turn budget.",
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

    # 5. Mechanic "When to Use" timing notes (Active, Transform, Domain, Standby, Items)
    notes.extend(_build_mechanic_timing_notes(unique_roster, phases, item_names))

    # 6. Dynamic rotation transitions (first-appearance Slot 1 -> float in Slot 3)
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
        for rot_label, rot in (("Rotation 1", rot_a), ("Rotation 2", rot_b)):
            u1 = getattr(rot, "slot1", None)
            u2 = getattr(rot, "slot2", None)
            if u1 is None or u2 is None:
                continue
            profs = (get_defense_profile(u1), get_defense_profile(u2))
            both_hungry = all(bool(p.is_orb_hungry or p.has_orb_conditional_defense) for p in profs)
            has_changer = any(bool(p.has_orb_changing or p.has_rainbow_orb_changing) for p in profs)
            if both_hungry and not has_changer:
                n1 = str(getattr(u1, "name", "") or "").replace("\n", " ").strip()
                n2 = str(getattr(u2, "name", "") or "").replace("\n", " ").strip()
                notes.append(
                    {
                        "category": "Ki / Orbs",
                        "severity": "warn",
                        "title": f"{rot_label}: Orb Competition",
                        "detail": f"{n1} and {n2} both compete for Ki spheres without an orb changer on rotation.",
                    }
                )

    return notes
