"""Unified deterministic Dokkan skill text parser.

Consolidates passive skill, team-conditional, SA stacking/utility, and leader skill
parsing into a single deterministic pass used by domain models, syncer, and runtime helpers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.skill_models import EntranceClause, EntranceCondition
from dokkan_scouter.ai.parsers.passive_text_rules import (
    ALLY_CONDITIONAL_PATTERNS,
    BEFORE_RECEIVING_PATTERNS,
    BUILDUP_ACTION_PATTERNS,
    DOMAIN_CONDITIONAL_PATTERNS,
    DR_VALUE_RE,
    FOR_TURNS_RE,
    GUARD_PHRASES,
    KI_REQ_RE,
    ON_HIT_DEF_RE,
    ON_HIT_PATTERNS,
    ONCE_ONLY_PATTERNS,
    PRE_ATTACK_PATTERNS,
    SA_RAISES_DEF_SIMPLE_RE,
    SA_STACKS_DEF_RE_1,
    SLOT_1_PATTERNS,
    SLOT_2_PATTERNS,
    SLOT_3_PATTERNS,
    ParsedLeaderSpec,
    ParsedPassiveSnapshot,
    ParsedSATags,
    ParsedTeamBuff,
    extract_enemy_condition_targets,
    extract_sot_def_percent,
    has_orb_conditional_defense_clause,
    is_ally_targeted_defense_line,
    join_continuation_lines,
    parse_dodge_percentage_from_text,
    split_sections_lower,
)
from dokkan_scouter.ai.parsers.skill_parser_state import (
    PassiveScanState,
    finalize_passive_state,
)
from dokkan_scouter.ai.parsers.skill_tag_parser import (
    parse_leader_spec_data,
    parse_sa_tags_data,
    parse_team_conditional_buff_data,
)


def _append_unique(dst: list[str], items: list[str]) -> None:
    for item in items:
        if item not in dst:
            dst.append(item)


@dataclass(slots=True)
class _HeaderContext:
    header: str
    is_basic: bool
    is_conditional: bool
    is_timed: bool
    turns: int | None
    is_entrance: bool
    is_on_hit: bool
    is_once_only: bool
    is_slot_1: bool
    is_slot_2_3: bool
    is_ally_cond: bool
    is_pre_attack: bool
    is_domain: bool
    is_before_receiving: bool
    is_buildup: bool
    is_sphere: bool
    ki_req: int | None
    is_enemy_cond: bool
    req_cats: list[str]
    req_classes: list[str]


@dataclass(slots=True)
class _LineFlags:
    timed: bool
    turns: int | None
    on_hit: bool
    once_only: bool
    slot_1: bool
    slot_2_3: bool
    ally_cond: bool
    pre_attack: bool
    domain: bool
    before_receiving: bool
    buildup: bool
    sphere_rel: bool
    ki_req: int | None
    ally_targeted: bool
    enemy_cond: bool
    req_cats: list[str]
    req_classes: list[str]


def _extract_header_context(header: str) -> _HeaderContext:
    is_timed = False
    turns: int | None = None
    if m_ht := FOR_TURNS_RE.search(header):
        is_timed = True
        turns = int(m_ht.group(1))
    elif "for 1 turn" in header or "within the character's next attacking turn" in header:
        is_timed = True
        turns = 1

    is_entrance = "entrance animation" in header or "upon the character's entry" in header
    is_on_hit = any(p in header for p in ON_HIT_PATTERNS)
    is_once_only = any(p in header for p in ONCE_ONLY_PATTERNS)
    is_slot_1 = any(p in header for p in SLOT_1_PATTERNS)
    is_slot_2 = any(p in header for p in SLOT_2_PATTERNS)
    is_slot_3 = any(p in header for p in SLOT_3_PATTERNS)
    is_slot_2_3 = is_slot_2 or is_slot_3
    is_ally_cond = any(p in header for p in ALLY_CONDITIONAL_PATTERNS)
    is_pre_attack = any(p in header for p in PRE_ATTACK_PATTERNS)
    is_domain = any(p in header for p in DOMAIN_CONDITIONAL_PATTERNS)
    is_before_receiving = any(p in header for p in BEFORE_RECEIVING_PATTERNS)
    is_buildup = any(p in header for p in BUILDUP_ACTION_PATTERNS)
    is_sphere = (
        "ki spheres obtained" in header
        or "sphere" in header
        or "spheres" in header
        or "collecting" in header
    )
    m_hki = KI_REQ_RE.search(header)
    ki_req = int(m_hki.group(1)) if m_hki else None
    header_clean = " ".join(header.split())
    is_enemy_cond, req_cats, req_classes = extract_enemy_condition_targets(header_clean)
    if not is_enemy_cond and re.search(
        r"(?:facing|are)\s+[2-9]\s+or\s+more\s+enemies", header_clean
    ):
        is_enemy_cond = True
    is_basic = "basic effect" in header or header == ""
    is_conditional = (
        is_sphere
        or "when hp is" in header
        or "whenever hp is" in header
        or "when attacking" in header
        or is_slot_1
        or is_slot_2_3
        or is_on_hit
        or is_pre_attack
        or is_ally_cond
        or is_enemy_cond
        or is_domain
        or is_before_receiving
        or is_buildup
        or "at the start of each turn" in header
        or "starting from" in header
        or "after the character's" in header
        or is_timed
        or is_entrance
    )
    return _HeaderContext(
        header=header,
        is_basic=is_basic,
        is_conditional=is_conditional,
        is_timed=is_timed,
        turns=turns,
        is_entrance=is_entrance,
        is_on_hit=is_on_hit,
        is_once_only=is_once_only,
        is_slot_1=is_slot_1,
        is_slot_2_3=is_slot_2_3,
        is_ally_cond=is_ally_cond,
        is_pre_attack=is_pre_attack,
        is_domain=is_domain,
        is_before_receiving=is_before_receiving,
        is_buildup=is_buildup,
        is_sphere=is_sphere,
        ki_req=ki_req,
        is_enemy_cond=is_enemy_cond,
        req_cats=req_cats,
        req_classes=req_classes,
    )


def _scan_line_flags(line: str, hctx: _HeaderContext, st: PassiveScanState) -> _LineFlags:
    is_forever = "{passiveimg:forever}" in line
    timed, turns = hctx.is_timed, hctx.turns
    if is_forever:
        timed, turns = False, None
    elif m_lt := FOR_TURNS_RE.search(line):
        timed, turns = True, int(m_lt.group(1))
    elif (
        "for 1 turn" in line
        or "within the same turn" in line
        or "within the character's next attacking turn" in line
    ):
        timed, turns = True, 1
    elif hctx.is_entrance and not timed:
        timed, turns = True, 4

    slot_1 = hctx.is_slot_1 or any(p in line for p in SLOT_1_PATTERNS)
    slot_2 = any(p in line for p in SLOT_2_PATTERNS)
    slot_3 = any(p in line for p in SLOT_3_PATTERNS)
    if slot_1:
        st.has_slot_1_buff = True
    if slot_2 or any(p in hctx.header for p in SLOT_2_PATTERNS):
        st.has_slot_2_buff = True
    if slot_3 or any(p in hctx.header for p in SLOT_3_PATTERNS):
        st.has_slot_3_buff = True

    ki_req = hctx.ki_req
    if not ki_req and (m_lki := KI_REQ_RE.search(line)):
        ki_req = int(m_lki.group(1))

    line_clean = " ".join(line.split())
    own_enemy_cond, l_cats, l_classes = extract_enemy_condition_targets(line_clean)
    if not own_enemy_cond and re.search(
        r"(?:facing|are)\s+[2-9]\s+or\s+more\s+enemies", line_clean
    ):
        own_enemy_cond = True
    guard_activated_hit = any(
        p in hctx.header or p in line
        for p in (
            "whenever guard is activated",
            "when guard is activated",
            "after guard is activated",
        )
    )
    return _LineFlags(
        timed=timed,
        turns=turns,
        on_hit=hctx.is_on_hit or guard_activated_hit or any(p in line for p in ON_HIT_PATTERNS),
        once_only=(
            False
            if is_forever
            else (hctx.is_once_only or any(p in line for p in ONCE_ONLY_PATTERNS))
        ),
        slot_1=slot_1,
        slot_2_3=hctx.is_slot_2_3 or slot_2 or slot_3,
        ally_cond=hctx.is_ally_cond or any(p in line for p in ALLY_CONDITIONAL_PATTERNS),
        pre_attack=hctx.is_pre_attack or any(p in line for p in PRE_ATTACK_PATTERNS),
        domain=hctx.is_domain or any(p in line for p in DOMAIN_CONDITIONAL_PATTERNS),
        before_receiving=hctx.is_before_receiving
        or any(p in line for p in BEFORE_RECEIVING_PATTERNS),
        buildup=(
            hctx.is_buildup
            or guard_activated_hit
            or any(p in line for p in BUILDUP_ACTION_PATTERNS)
            or "(up to " in line
        ),
        sphere_rel=(
            hctx.is_sphere
            or "per ki sphere" in line
            or "per rainbow" in line
            or "ki sphere" in line
            or "spheres obtained" in line
        ),
        ki_req=ki_req,
        ally_targeted=is_ally_targeted_defense_line(line_clean),
        enemy_cond=hctx.is_enemy_cond or own_enemy_cond,
        req_cats=list(hctx.req_cats) if hctx.req_cats else l_cats,
        req_classes=list(hctx.req_classes) if hctx.req_classes else l_classes,
    )


def _apply_dr_line(line: str, lf: _LineFlags, hctx: _HeaderContext, st: PassiveScanState) -> None:
    if lf.ally_targeted:
        return
    for d in DR_VALUE_RE.findall(line):
        val = int(d)
        st.max_dr = max(st.max_dr, val)
        if lf.sphere_rel:
            st.has_orb_conditional_defense = True
            st.has_orb_conditional_dr = True
        if lf.on_hit:
            st.has_on_hit_dr = True
        is_multi_turn_entrance = (
            "entrance animation" in hctx.header.lower() and lf.turns is not None and lf.turns >= 3
        )
        if lf.before_receiving or (lf.once_only and not is_multi_turn_entrance):
            st.is_once_only_dr = True
        hdr_l = hctx.header.lower()
        line_l = line.lower()
        if (
            "per attack performed" in hdr_l
            or "each attack performed" in hdr_l
            or "for every attack performed" in hdr_l
            or "when attacking" in hdr_l
        ) and ("within the turn" in line_l or "within the turn" in hdr_l):
            st.has_post_attack_dr = True
            extra_dr = 30 if val <= 10 else val
            st.post_attack_dr_percent = max(
                st.post_attack_dr_percent, min(80, st.pre_hit_dr + extra_dr)
            )
        if lf.pre_attack:
            st.has_pre_attack_only_dr = True
            st.pre_attack_dr = max(st.pre_attack_dr, val)
            if lf.ki_req:
                st.pre_attack_ki_req = lf.ki_req
        if lf.slot_1:
            st.has_slot_1_only_dr = True
            st.slot_1_dr = max(st.slot_1_dr, val)
        if any(p in line or p in hctx.header for p in SLOT_3_PATTERNS) and val > st.slot_3_dr:
            st.slot_3_dr = val

        if lf.enemy_cond:
            st.has_enemy_conditional_defense = True
            st.enemy_conditional_dr = max(st.enemy_conditional_dr, val)
            _append_unique(st.enemy_conditional_categories, lf.req_cats)
            _append_unique(st.enemy_conditional_classes, lf.req_classes)
        elif not any(
            (
                lf.pre_attack,
                lf.once_only,
                lf.before_receiving,
                lf.on_hit,
                lf.buildup,
                lf.domain,
                lf.sphere_rel and not hctx.is_basic,
            )
        ):
            st.dr_base_for_tags = max(st.dr_base_for_tags, val)

        if lf.timed:
            if lf.turns:
                st.dr_turn_limits.append(lf.turns)
        elif (
            hctx.is_basic
            or not hctx.is_conditional
            or (
                hctx.is_entrance
                and "{passiveimg:forever}" in line
                and not hctx.is_ally_cond
                and not hctx.is_enemy_cond
                and not any(k in hctx.header for k in ("when ", "if ", "hp is"))
            )
        ) and not any(
            (
                lf.on_hit,
                lf.once_only,
                lf.before_receiving,
                lf.buildup,
                lf.domain,
                lf.slot_1,
                lf.slot_2_3,
                lf.enemy_cond,
                lf.pre_attack,
                lf.sphere_rel and not hctx.is_basic,
            )
        ):
            st.permanent_dr = max(st.permanent_dr, val)
            if not lf.ally_cond and not lf.sphere_rel:
                st.pre_hit_dr = max(st.pre_hit_dr, val)


def _apply_guard_line(
    line: str, lf: _LineFlags, hctx: _HeaderContext, st: PassiveScanState
) -> None:
    if (
        lf.ally_targeted
        or "guard" not in line
        or "chance of guarding" in line
        or "disables enemy" in line
        or not any(k in line for k in GUARD_PHRASES)
    ):
        return

    st.has_guard = True
    if lf.sphere_rel:
        st.has_orb_conditional_defense = True
        st.has_orb_conditional_guard = True
    if lf.domain:
        st.has_domain_guard = True
    if lf.slot_2_3:
        st.has_slot_2_3_guard = True
    if lf.on_hit:
        st.has_on_hit_guard = True
    if lf.slot_1:
        st.has_slot_1_only_guard = True
    if lf.pre_attack:
        st.has_pre_attack_only_guard = True
    if lf.enemy_cond:
        st.has_enemy_conditional_defense = True
        st.enemy_conditional_guard = True
        _append_unique(st.enemy_conditional_categories, lf.req_cats)
        _append_unique(st.enemy_conditional_classes, lf.req_classes)
    else:
        st.has_non_enemy_guard = True

    if lf.timed:
        if lf.turns:
            st.guard_turn_limits.append(lf.turns)
        return

    if not any(
        (
            lf.enemy_cond,
            lf.slot_1,
            lf.slot_2_3,
            lf.pre_attack,
            lf.domain,
            lf.before_receiving,
            lf.buildup,
        )
    ):
        st.is_guard_permanent = True
        st.has_non_domain_perm_guard = True

    if (
        hctx.is_basic
        or not hctx.is_conditional
        or (
            hctx.is_entrance
            and "{passiveimg:forever}" in line
            and not hctx.is_ally_cond
            and not hctx.is_enemy_cond
            and not any(k in hctx.header for k in ("when ", "if ", "hp is"))
        )
    ) and not any(
        (
            lf.on_hit,
            lf.once_only,
            lf.before_receiving,
            lf.buildup,
            lf.domain,
            lf.ally_cond,
            lf.slot_1,
            lf.slot_2_3,
            lf.enemy_cond,
            lf.pre_attack,
            lf.sphere_rel,
        )
    ):
        st.is_guard_unconditional = True
        st.pre_hit_guard = True


def _apply_dodge_line(
    line: str, lf: _LineFlags, hctx: _HeaderContext, st: PassiveScanState
) -> None:
    if lf.ally_targeted or not any(k in line for k in ("evad", "evasion", "dodge")):
        return
    if lf.sphere_rel:
        st.has_orb_conditional_dodge = True
    line_val = parse_dodge_percentage_from_text(line)
    if line_val <= 0:
        return

    st.has_dodge = True
    if lf.sphere_rel and not hctx.is_basic:
        st.has_orb_conditional_defense = True
    if lf.once_only:
        st.once_only_dodge = max(st.once_only_dodge, line_val)
    else:
        st.repeatable_max_dodge = max(st.repeatable_max_dodge, line_val)
        st.max_dodge = st.repeatable_max_dodge

    if lf.enemy_cond:
        st.has_enemy_conditional_defense = True
        st.enemy_conditional_dodge = max(st.enemy_conditional_dodge, line_val)
        _append_unique(st.enemy_conditional_categories, lf.req_cats)
        _append_unique(st.enemy_conditional_classes, lf.req_classes)

    if lf.slot_1 and line_val > st.slot_1_dodge:
        st.slot_1_dodge = line_val
    if any(p in line or p in hctx.header for p in SLOT_3_PATTERNS) and line_val > st.slot_3_dodge:
        st.slot_3_dodge = line_val

    if lf.timed:
        if lf.turns:
            st.dodge_turn_limits.append(lf.turns)
    elif (
        (
            hctx.is_basic
            or not hctx.is_conditional
            or (
                hctx.is_entrance
                and "{passiveimg:forever}" in line
                and not hctx.is_ally_cond
                and not hctx.is_enemy_cond
                and not any(k in hctx.header for k in ("when ", "if ", "hp is"))
            )
        )
        and not any(
            (
                lf.on_hit,
                lf.once_only,
                lf.before_receiving,
                lf.buildup,
                lf.domain,
                lf.slot_1,
                lf.slot_2_3,
                lf.enemy_cond,
                lf.pre_attack,
            )
        )
        and line_val > st.base_dodge
    ):
        st.base_dodge = line_val


@dataclass(frozen=True, slots=True)
class PassiveTacticalFlags:
    """Additional tactical flags extracted from passive skill text."""

    has_sa_nullification: bool = False
    has_counter: bool = False
    has_passive_revive: bool = False
    ally_granted_dr: int = 0
    ally_granted_guard: bool = False
    ally_granted_dodge: int = 0


_SA_NULLIFY_RE = re.compile(r"nullif(?:y|ies|ying)\b[^.\n]*?\bsuper\s+attack", re.IGNORECASE)
_SA_ABSORB_RE = re.compile(
    r"absorbs?\b[^.\n]*?\bsuper\s+attack|absorbs?\s+(?:it|ki\s+blast[^.\n]*)\s+and\s+recovers",
    re.IGNORECASE,
)
_COUNTER_RE = re.compile(
    r"counter(?:s|ing)?\s+with\s+(?:tremendous|ferocious|enormous)\s+power",
    re.IGNORECASE,
)
_PASSIVE_REVIVE_RE = re.compile(r"\brevives?\s+with\b[^.\n]*?\bhp\b", re.IGNORECASE)
_PASSIVE_KO_REVIVE_RE = re.compile(
    r"when\s+the\s+character\s+or\s+an\s+ally[^.\n]*?\bis\s+k\.?o\.?'?d\b",
    re.IGNORECASE,
)
_ALLY_DR_PLUS_RE = re.compile(r"damage\s+reduction\s+rate\s*\+\s*(\d+)%", re.IGNORECASE)


def extract_passive_tactical_flags(passive_text: str) -> PassiveTacticalFlags:
    """Extracts SA nullification, counter, passive revive, and ally-granted defense flags."""
    if not passive_text or not passive_text.strip():
        return PassiveTacticalFlags()
    low = " ".join(passive_text.lower().split())
    has_sa_nullification = bool(_SA_NULLIFY_RE.search(low) or _SA_ABSORB_RE.search(low))
    has_counter = bool(_COUNTER_RE.search(low))
    has_passive_revive = bool(_PASSIVE_REVIVE_RE.search(low) or _PASSIVE_KO_REVIVE_RE.search(low))
    ally_dr = 0
    ally_guard = False
    ally_dodge = 0
    for _header, content in split_sections_lower(passive_text):
        for line in join_continuation_lines(content):
            line_clean = " ".join(line.split())
            if not is_ally_targeted_defense_line(line_clean):
                continue
            for d in DR_VALUE_RE.findall(line_clean):
                ally_dr = max(ally_dr, int(d))
            for d in _ALLY_DR_PLUS_RE.findall(line_clean):
                ally_dr = max(ally_dr, int(d))
            if (
                "guard" in line_clean
                and "chance of guarding" not in line_clean
                and "disables enemy" not in line_clean
                and (
                    any(k in line_clean for k in GUARD_PHRASES)
                    or "guards all" in line_clean
                    or "guard all" in line_clean
                )
            ):
                ally_guard = True
            if any(k in line_clean for k in ("evad", "evasion", "dodge")):
                ally_dodge = max(ally_dodge, parse_dodge_percentage_from_text(line_clean))
    return PassiveTacticalFlags(
        has_sa_nullification=has_sa_nullification,
        has_counter=has_counter,
        has_passive_revive=has_passive_revive,
        ally_granted_dr=ally_dr,
        ally_granted_guard=ally_guard,
        ally_granted_dodge=ally_dodge,
    )


def parse_passive_snapshot(
    passive_text: str,
    sa_text: str = "",
    active_text: str = "",
) -> ParsedPassiveSnapshot:
    """Single-pass deterministic passive + SA parser returning all tactical and defensive flags."""
    passive = passive_text or ""
    sa = sa_text or ""
    active_low = (active_text or "").lower()
    sa_data = parse_sa_tags_data(sa)
    combined_ps = f"{passive} {sa}".lower()
    has_reversible_exchange = ("reversible" in active_low) or ("reversible" in passive.lower())
    raises_def_on_sa = bool(
        sa_data.stacks_def
        or sa_data.raise_def_turns > 0
        or (
            sa
            and (
                SA_STACKS_DEF_RE_1.search(sa.lower()) or SA_RAISES_DEF_SIMPLE_RE.search(sa.lower())
            )
        )
    )

    st = PassiveScanState()
    if passive.strip():
        for header, content in split_sections_lower(passive):
            hctx = _extract_header_context(header)
            for line in join_continuation_lines(content):
                lf = _scan_line_flags(line, hctx, st)
                if lf.on_hit and ON_HIT_DEF_RE.search(line):
                    st.has_on_hit_def = True
                _apply_dr_line(line, lf, hctx, st)
                _apply_guard_line(line, lf, hctx, st)
                _apply_dodge_line(line, lf, hctx, st)

    return finalize_passive_state(
        st,
        sa_data,
        passive,
        passive.lower(),
        combined_ps,
        raises_def_on_sa,
        has_reversible_exchange,
        active_low=active_low,
        sa_text=sa,
    )


_ENTRANCE_HEADER_RE = re.compile(r"\*Activates the Entrance Animation([^*]*)\*", re.IGNORECASE)
_QUOTED_RE = re.compile(r'"([^"]+)"')
_ENTRANCE_COUNT_RE = re.compile(r"(?:another\s+)?(\d+)\s+or\s+more", re.IGNORECASE)
_ENTRANCE_HP_RE = re.compile(r"hp\s+is\s+(\d+)%\s+or\s+(less|more)", re.IGNORECASE)


def _split_or_outside_quotes(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
            i += 1
            continue
        if not in_quotes:
            if text[i : i + 5].lower() == ", or ":
                parts.append("".join(buf).strip())
                buf.clear()
                i += 5
                continue
            if text[i : i + 4].lower() == " or ":
                left = "".join(buf).lower()
                right = text[i + 4 :].lower()
                if any(k in left for k in ("ally", "allies", "enemy", "hp ")) and any(
                    k in right for k in ("ally", "allies", "enemy", "hp ", "when ", '"')
                ):
                    parts.append("".join(buf).strip())
                    buf.clear()
                    i += 4
                    continue
        buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]


def _parse_entrance_clause(raw: str) -> list[EntranceClause]:
    low = " ".join(raw.lower().split())
    quoted = tuple(q.strip().lower() for q in _QUOTED_RE.findall(raw) if q.strip())

    if m_hp := _ENTRANCE_HP_RE.search(low):
        pct = int(m_hp.group(1))
        op = m_hp.group(2).lower()
        return [EntranceClause(kind="hp", hp_max_pct=pct if op == "less" else 100)]

    if "all allies are extreme class" in low:
        return [EntranceClause(kind="ally_class", required_class="extreme", all_allies_class=True)]
    if "all allies are super class" in low:
        return [EntranceClause(kind="ally_class", required_class="super", all_allies_class=True)]

    if ("super class allies" in low or "extreme class allies" in low) and not quoted:
        req_cls = "super" if "super class allies" in low else "extreme"
        m_cnt = _ENTRANCE_COUNT_RE.search(low)
        min_cnt = int(m_cnt.group(1)) if m_cnt else 1
        return [EntranceClause(kind="ally_class", required_class=req_cls, min_count=min_cnt)]

    if "enemy" in low:
        if "ally" in low and quoted:
            excl = ("captain ginyu", "jr.") if "excluded" in low else ()
            return [
                EntranceClause(kind="enemy", enemy_names=quoted),
                EntranceClause(
                    kind="ally_name", ally_names=quoted, excluded_names=excl, exclude_self=True
                ),
            ]
        if "category enemy" in low or "category" in low:
            return [EntranceClause(kind="enemy", enemy_categories=quoted)]
        return [EntranceClause(kind="enemy", enemy_names=quoted)]

    if ("category ally" in low or "category allies" in low) and quoted:
        excl_self = "another" in low or "(self excluded)" in low
        m_cnt = _ENTRANCE_COUNT_RE.search(low)
        min_cnt = int(m_cnt.group(1)) if m_cnt else 1
        return [
            EntranceClause(
                kind="ally_category",
                categories=quoted,
                min_count=min_cnt,
                exclude_self=excl_self,
            )
        ]

    if quoted and ("ally" in low or "on the team" in low):
        excl = ("captain ginyu", "jr.") if "excluded" in low else ()
        return [
            EntranceClause(
                kind="ally_name",
                ally_names=quoted,
                excluded_names=excl,
                exclude_self=True,
            )
        ]

    return []


@lru_cache(maxsize=2048)
def parse_entrance_condition(passive_text: str) -> EntranceCondition | None:
    """Parse `*Activates the Entrance Animation ...*` header into structured OR-clauses."""
    if not passive_text or "entrance animation" not in passive_text.lower():
        return None
    m = _ENTRANCE_HEADER_RE.search(passive_text)
    if not m:
        return None
    body = " ".join(m.group(1).split())
    low = body.lower()
    if "when " not in low and "if " not in low:
        return EntranceCondition(header=body, clauses=(EntranceClause(kind="unconditional"),))

    clauses: list[EntranceClause] = []
    raw_parts = _split_or_outside_quotes(body)
    for idx, part in enumerate(raw_parts):
        parsed = _parse_entrance_clause(part)
        if not parsed and "enemy" in part.lower() and idx + 1 < len(raw_parts):
            next_quoted = tuple(
                q.strip().lower() for q in _QUOTED_RE.findall(raw_parts[idx + 1]) if q.strip()
            )
            if next_quoted:
                parsed = [EntranceClause(kind="enemy", enemy_names=next_quoted)]
        clauses.extend(parsed)

    if not clauses:
        return EntranceCondition(header=body, clauses=(EntranceClause(kind="unconditional"),))
    return EntranceCondition(header=body, clauses=tuple(clauses))


def _other_allies_excluding_self(card: Any, team_cards: list[Any]) -> list[Any]:
    card_id = getattr(card, "id", None)
    skipped_self = False
    others: list[Any] = []
    for ally in team_cards:
        if not skipped_self and (
            ally is card or (card_id is not None and getattr(ally, "id", None) == card_id)
        ):
            skipped_self = True
            continue
        others.append(ally)
    return others


def _entrance_clause_satisfied(
    clause: EntranceClause,
    team_cards: list[Any],
    other_allies: list[Any],
    boss_stage: Any = None,
) -> bool:
    if clause.kind == "unconditional":
        return True
    if clause.kind == "hp":
        return clause.hp_max_pct >= 80
    if clause.kind == "ally_category":
        pool = other_allies if clause.exclude_self else team_cards
        req = set(clause.categories)
        hits = sum(
            1
            for ally in pool
            if req.intersection(str(c).lower() for c in (getattr(ally, "categories", None) or ()))
        )
        return hits >= clause.min_count
    if clause.kind == "ally_name":
        for ally in other_allies:
            name_low = str(getattr(ally, "name", "") or "").lower()
            if any(req in name_low for req in clause.ally_names) and not any(
                ex in name_low for ex in clause.excluded_names
            ):
                return True
        return False
    if clause.kind == "ally_class":
        if clause.all_allies_class:
            if clause.required_class == "extreme":
                return bool(team_cards) and all(
                    bool(getattr(c, "is_extreme", False)) for c in team_cards
                )
            return bool(team_cards) and all(bool(getattr(c, "is_super", False)) for c in team_cards)
        if clause.required_class == "super":
            return (
                sum(1 for c in team_cards if bool(getattr(c, "is_super", False)))
                >= clause.min_count
            )
        return (
            sum(1 for c in team_cards if bool(getattr(c, "is_extreme", False))) >= clause.min_count
        )
    if clause.kind == "enemy":
        if boss_stage is None:
            return False
        if clause.enemy_names:
            phases = getattr(boss_stage, "phases", None) or ()
            for ph in phases:
                bname = str(getattr(ph, "boss_name", "") or getattr(ph, "name", "") or "").lower()
                if any(req in bname for req in clause.enemy_names):
                    return True
        if clause.enemy_categories:
            stage_cats = {str(c).lower() for c in (getattr(boss_stage, "categories", None) or ())}
            if stage_cats and any(cat in stage_cats for cat in clause.enemy_categories):
                return True
        return False
    return False


def is_entrance_active(card: Any, team_cards: list[Any] | None, boss_stage: Any = None) -> bool:
    """Return True if `card`'s Entrance Animation activates on `team_cards` (or if unconditioned/no team)."""
    passive = str(getattr(card, "passive_skill", "") or "")
    cond = parse_entrance_condition(passive)
    if cond is None or not cond.clauses:
        return True
    if team_cards is None:
        return True
    other_allies = _other_allies_excluding_self(card, team_cards)
    return any(
        _entrance_clause_satisfied(cl, team_cards, other_allies, boss_stage=boss_stage)
        for cl in cond.clauses
    )


DokkanCard.bind_passive_snapshot_parser(parse_passive_snapshot)

__all__ = [
    "BEFORE_RECEIVING_PATTERNS",
    "BUILDUP_ACTION_PATTERNS",
    "DOMAIN_CONDITIONAL_PATTERNS",
    "ParsedLeaderSpec",
    "ParsedPassiveSnapshot",
    "ParsedSATags",
    "ParsedTeamBuff",
    "PassiveTacticalFlags",
    "extract_enemy_condition_targets",
    "extract_passive_tactical_flags",
    "extract_sot_def_percent",
    "has_orb_conditional_defense_clause",
    "is_ally_targeted_defense_line",
    "is_entrance_active",
    "parse_dodge_percentage_from_text",
    "parse_entrance_condition",
    "parse_leader_spec_data",
    "parse_passive_snapshot",
    "parse_sa_tags_data",
    "parse_team_conditional_buff_data",
]
