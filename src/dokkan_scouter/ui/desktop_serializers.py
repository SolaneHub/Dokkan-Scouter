"""Serialization and presentation helpers for the PyWebView desktop API."""

from __future__ import annotations

import contextlib
import re
from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter.ai.models.boss_models import BossStage
from dokkan_scouter.core.system_tools import read_cached_thumbnail_base64
from dokkan_scouter.ui.desktop_tactical import build_unit_eval, extract_rich_kit_tags

if TYPE_CHECKING:
    from collections.abc import Iterable

_PASSIVE_IMG_TAG_RE = re.compile(r"\{passiveimg:([^}]+)\}", re.IGNORECASE)
_PASSIVE_IMG_DISPLAY: dict[str, str] = {
    "once": "[Once] ",
    "forever": "[Permanent] ",
    "down_r": " down",
    "down_y": " down",
    "atk_down": " ATK down",
    "def_down": " DEF down",
    "stun": " stun",
    "astute": " seal",
}


def _format_passive_for_display(text: str) -> str:
    """Replaces raw DokkanDB ``{passiveImg:...}`` tokens with readable display labels."""
    if not text or "{" not in text:
        return text
    cleaned = _PASSIVE_IMG_TAG_RE.sub(
        lambda m: _PASSIVE_IMG_DISPLAY.get(m.group(1).strip().lower(), ""),
        text,
    )
    cleaned = cleaned.replace("[Once] [Permanent] ", "[Once, Permanent] ")
    return "\n".join(" ".join(line.split()) for line in cleaned.splitlines())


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


def card_type_code(card: Any) -> str:
    """Returns the 3-letter element code (AGL/TEQ/INT/STR/PHY) for a card."""
    elem = int(getattr(card, "element", -1) or -1)
    if elem in _ELEMENT_SHORT:
        return _ELEMENT_SHORT[elem]
    ename = str(getattr(card, "element_name", "") or "").upper()
    for code in ("AGL", "TEQ", "INT", "STR", "PHY"):
        if code in ename:
            return code
    return "STR"


def card_type_color(card: Any) -> str:
    """Returns the hex accent color for a card's element."""
    elem = int(getattr(card, "element", -1) or -1)
    if elem in _ELEMENT_COLORS:
        return _ELEMENT_COLORS[elem]
    code = card_type_code(card)
    for idx, short in _ELEMENT_SHORT.items():
        if short == code:
            return _ELEMENT_COLORS[idx]
    return "#38bdf8"


def card_rarity_label(card: Any) -> str:
    """Returns the rarity label (LR/UR/SSR) for a card."""
    rarity = getattr(card, "rarity", None)
    if rarity == 5:
        return "LR"
    if rarity == 4:
        return "UR"
    if rarity == 3:
        return "SSR"
    return "UR"


def resolve_thumb_src(card_id: int) -> str:
    """Resolves a card thumbnail to a cached data URI or remote Supabase URL."""
    if card_id <= 0:
        return ""
    thumb_id = str(card_id)[:-1] + "0"
    encoded = read_cached_thumbnail_base64(thumb_id)
    if encoded is not None:
        return f"data:image/png;base64,{encoded}"
    return _SUPABASE_THUMB_TMPL.format(thumb_id=thumb_id)


def resolve_art_urls(card_id: int) -> tuple[str, str]:
    """Returns official Dokkan character full-art and card background URLs."""
    if card_id <= 0:
        return ("", "")
    art_id = str(card_id)[:-1] + "0"
    base = f"https://api.dokkandb.com/assets/character/card/{art_id}_folder/card_{art_id}"
    return (f"{base}_character.png", f"{base}_bg.png")


def resolve_card_fx_urls(card_id: int) -> tuple[str, str]:
    """Returns official DokkanDB card effect FX and wide cut-in banner URLs."""
    if card_id <= 0:
        return ("", "")
    art_id = str(card_id)[:-1] + "0"
    base = f"https://api.dokkandb.com/assets/character/card/{art_id}_folder/card_{art_id}"
    return (f"{base}_effect.png", f"{base}_cutin.png")


def extract_kit_tags(card: Any) -> list[str]:
    """Extracts up to 3 concise tactical kit tags from a card's passive or EZA status."""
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


def extract_boss_threats(stage: Any) -> list[str]:
    """Extracts high-level boss gimmick threat labels from a stage's phases."""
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


def check_threat_coverage(threats: list[str], cards: list[Any]) -> list[str]:
    """Returns the subset of boss threats covered by the team's kit tags."""
    all_tags = {tag for c in cards for tag in extract_kit_tags(c)}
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


def serialize_card(card: Any, *, potential_override: int | None = None) -> dict[str, Any]:
    """Serializes a DokkanCard-like object into the desktop UI JSON payload."""
    cid = int(getattr(card, "card_id", getattr(card, "id", 0)) or 0)
    name = str(getattr(card, "name", "Unknown") or "Unknown").replace("\n", " ").strip()
    sub = str(getattr(card, "subname", "") or getattr(card, "title", "") or "").strip()
    raw_links = cast("list[Any]", getattr(card, "links", None) or [])
    links = [str(lnk) for lnk in raw_links]
    leader_desc = str(
        getattr(card, "leader_skill", "") or getattr(card, "leader_skill_desc", "") or "-"
    ).strip()
    passive_desc = _format_passive_for_display(
        str(getattr(card, "passive_skill", "") or getattr(card, "passive_desc", "") or "-").strip()
    )
    art_url, bg_url = resolve_art_urls(cid)
    effect_url, cutin_url = resolve_card_fx_urls(cid)
    if potential_override is not None:
        raw_pot = int(potential_override)
    else:
        raw_pot = int(getattr(card, "potential_percent", 0) or 0)
    is_rbw = bool(getattr(card, "is_rainbow", False) or raw_pot >= 100)
    pot = 100 if is_rbw else max(raw_pot, 55)
    base_pt = (
        getattr(card.base_form, "passive_tags", None)
        if getattr(card, "base_form", None) is not None
        else None
    )
    base_dr = int(getattr(base_pt, "dr_base_percent", 0) or 0) if base_pt else 0
    base_guard = bool(getattr(base_pt, "has_guard", False)) if base_pt else False
    base_dodge = int(getattr(base_pt, "dodge_chance_percent", 0) or 0) if base_pt else 0
    base_stacks_def = bool(getattr(card, "has_stacking_def", False))
    act_eff_low = str(getattr(card, "active_skill_effect", "") or "").lower()
    active_has_taunt = "directs enemy" in act_eff_low and "attack" in act_eff_low

    forms: list[dict[str, Any]] = []
    for f in cast("list[Any]", getattr(card, "transformations", None) or []):
        fid = int(getattr(f, "form_id", 0) or 0)
        fname = str(getattr(f, "form_name", "") or "").replace("\n", " ").strip()
        fturn = int(getattr(f, "min_turn", 0) or 0)
        if fid > 0 and fname and fturn >= 1:
            f_pt = getattr(f, "passive_tags", None)
            has_form_data = bool(str(getattr(f, "passive_skill_text", "") or "").strip())
            f_dr = int(getattr(f_pt, "dr_base_percent", 0) or 0) if (f_pt and has_form_data) else 0
            f_guard = bool(getattr(f_pt, "has_guard", False)) if (f_pt and has_form_data) else False
            f_dodge = (
                int(getattr(f_pt, "dodge_chance_percent", 0) or 0)
                if (f_pt and has_form_data)
                else 0
            )
            f_revive = (
                bool(getattr(f_pt, "has_revive", False)) if (f_pt and has_form_data) else False
            )
            f_taunt = bool(getattr(f_pt, "has_taunt", False)) if (f_pt and has_form_data) else False
            is_reversible_pair = " + " in name or " + " in fname
            has_taunt_trigger = f_taunt or (not is_reversible_pair and active_has_taunt)

            # Decide if switching is generally sensible (only penalize when form passive is known!)
            is_revive_exchange = f_revive or (
                "/" in name
                and any(
                    tok in passive_desc.lower()
                    for tok in ("revive", "revival", "when the character is ko")
                )
            )
            loses_guard = (
                has_form_data
                and not is_revive_exchange
                and not has_taunt_trigger
                and base_guard
                and not f_guard
                and f_dr < base_dr + 20
            )
            loses_dr = (
                has_form_data
                and not is_revive_exchange
                and not has_taunt_trigger
                and base_dr >= 30
                and f_dr < base_dr
                and not f_guard
                and f_dodge < 70
            )
            is_upgrade = (
                (f_guard and not base_guard)
                or f_dr > base_dr
                or f_dodge > max(base_dodge, 49)
                or is_revive_exchange
                or has_taunt_trigger
            )
            if loses_guard:
                recommended = False
                reason = "Optional — base keeps Guard"
            elif loses_dr:
                recommended = False
                reason = f"Optional — base has higher DR ({base_dr}% vs {f_dr}%)"
            elif has_form_data and base_stacks_def and not is_upgrade and fturn <= 4:
                recommended = False
                reason = "Optional — delay switch to keep stacking DEF"
            elif is_upgrade:
                recommended = True
                if has_taunt_trigger:
                    reason = "Recommended — Taunt + Transformation"
                elif is_revive_exchange:
                    reason = "Revive Exchange — switches after K.O. revive"
                elif f_guard and not base_guard:
                    reason = "Recommended — gains Guard"
                elif f_dr > base_dr:
                    reason = "Recommended — DR " + f"{base_dr}% → {f_dr}%"
                else:
                    reason = f"Recommended — {f_dodge}% Dodge"
            else:
                recommended = True
                reason = f"Available Turn {fturn}+"

            is_rev_ex_form = " + " in fname
            if has_taunt_trigger:
                form_mech = "taunt"
            elif is_revive_exchange:
                form_mech = "revive"
            elif "giant" in fname.lower() or "rage" in fname.lower():
                form_mech = "giant form"
            elif bool(
                getattr(card, "standby_skill_name", "") or getattr(card, "has_standby", False)
            ) and (fturn <= 4 or " + " not in name):
                form_mech = "standby"
            elif is_rev_ex_form:
                form_mech = "switch"
            else:
                form_mech = "transform"

            raw_f_links = cast("list[Any]", getattr(f, "links", None) or [])
            dur_match = re.search(
                r"\bfor\s+(\d+)\s+turns?\b",
                f"{getattr(card, 'active_skill_effect', '') or ''} {getattr(card, 'standby_skill_effect', '') or ''}"
                if form_mech in ("giant form", "standby")
                else str(getattr(f, "passive_skill_text", "") or ""),
                re.IGNORECASE,
            )
            duration_turns: int | None = None
            if form_mech == "giant form":
                duration_turns = int(dur_match.group(1)) if dur_match else 2
            elif form_mech == "standby":
                duration_turns = int(dur_match.group(1)) if dur_match else 5
            forms.append(
                {
                    "form_id": fid,
                    "name": fname,
                    "min_turn": fturn,
                    "thumb_url": resolve_thumb_src(fid),
                    "links": [str(lnk) for lnk in raw_f_links],
                    "recommended": recommended,
                    "reason": reason,
                    "mechanic": form_mech,
                    "duration_turns": duration_turns,
                }
            )
    return {
        "card_id": cid,
        "name": name,
        "subtitle": sub,
        "card_type": card_type_code(card),
        "color": card_type_color(card),
        "rarity": card_rarity_label(card),
        "is_eza": bool(getattr(card, "is_eza", False) or getattr(card, "has_eza", False)),
        "is_seza": bool(getattr(card, "is_seza", False)),
        "is_rainbow": is_rbw,
        "potential_percent": pot,
        "leader_skill": leader_desc,
        "passive_summary": passive_desc,
        "links": links,
        "kit_tags": extract_kit_tags(card),
        "forms": forms,
        "slot1_def": "-",
        "slot2_def": "-",
        "thumb_url": resolve_thumb_src(cid),
        "art_url": art_url,
        "bg_url": bg_url,
        "effect_url": effect_url,
        "cutin_url": cutin_url,
    }


def serialize_excluded(
    excluded_ids: Iterable[int],
    card_meta_cache: dict[int, tuple[str, str, str, str]],
    card_name_cache: dict[int, tuple[str, str]],
) -> list[dict[str, Any]]:
    """Serializes excluded/missing card IDs using cached card metadata (newest first)."""
    out: list[dict[str, Any]] = []
    for cid in sorted(excluded_ids, reverse=True):
        meta = card_meta_cache.get(cid)
        cached = card_name_cache.get(cid)
        name = meta[0] if meta else (cached[0] if cached else f"Card #{cid}")
        color = meta[1] if meta else (cached[1] if cached else "#94a3b8")
        out.append(
            {
                "card_id": cid,
                "name": name,
                "color": color,
                "card_type": meta[2] if meta else "",
                "rarity": meta[3] if meta else "",
                "thumb_url": resolve_thumb_src(cid),
            }
        )
    return out


def serialize_events(events_raw: list[dict[str, Any]], *, limit: int = 80) -> list[dict[str, Any]]:
    """Serializes raw DokkanDB challenge events for the desktop sidebar."""
    events: list[dict[str, Any]] = []
    for ev in events_raw[:limit]:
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
    return events


def serialize_missions(missions: list[Any]) -> list[dict[str, Any]]:
    """Serializes parsed ChallengeMission objects for the UI."""
    return [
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
        for m in missions
    ]


def serialize_mission_batches(batches_raw: list[Any]) -> list[dict[str, Any]]:
    """Serializes bundled MissionBatch objects for the UI."""
    return [
        {
            "index": idx,
            "summary": b.summary or f"Batch {idx}",
            "mission_ids": [m.id for m in b.missions],
            "mission_names": [m.name for m in b.missions],
        }
        for idx, b in enumerate(batches_raw, 1)
    ]


def pack_team_slot(
    card: Any,
    default_slot: str,
    rec: Any,
    eff_friend: Any,
    stage: Any,
    all_team_cards: list[Any],
    roster_7: list[Any],
    *,
    potential_override: int | None = None,
    stats_client: Any | None = None,
) -> dict[str, Any]:
    """Serializes a solved team slot with leader/friend badges, rich tags, and unit eval."""
    data = serialize_card(card, potential_override=potential_override)
    is_friend = bool(getattr(card, "is_friend_leader", False))
    is_lead = (
        not is_friend
        and rec.leader is not None
        and getattr(card, "id", None) == getattr(rec.leader, "id", None)
        and card is rec.leader
    )
    data["is_friend"] = is_friend
    data["slot_badge"] = "Friend Lead" if is_friend else ("Leader" if is_lead else default_slot)
    data["kit_tags"] = extract_rich_kit_tags(card, all_team_cards)
    data.update(
        build_unit_eval(card, rec.leader, eff_friend, stage, roster_7, stats_client=stats_client)
    )
    return data


def build_solve_error_payload(
    error: str,
    threats: list[str],
    stage_meta: dict[str, Any],
    phases: list[dict[str, Any]],
    excluded_cards: list[dict[str, Any]],
) -> dict[str, Any]:
    """Builds the standardized failure payload for ``DesktopScouterApi.solve_stage``."""
    return {
        "ok": False,
        "error": error,
        "threats": threats,
        "covered_threats": [],
        "stage_meta": stage_meta,
        "phases": phases,
        "excluded_cards": excluded_cards,
    }


def collect_unconfirmed_cards(
    all_team_cards: list[Any],
    *,
    mode: str,
    is_owned_fn: Any,
    card_name_cache: dict[int, tuple[str, str]],
) -> list[dict[str, Any]]:
    """Updates card name cache and returns unconfirmed Lazy Box units from a solved team."""
    unconfirmed: list[dict[str, Any]] = []
    seen_unconf: set[int] = set()
    for c in all_team_cards:
        cid = int(getattr(c, "card_id", getattr(c, "id", 0)) or 0)
        if cid > 0:
            cname = str(getattr(c, "name", f"Card {cid}") or f"Card {cid}").replace("\n", " ")
            color = card_type_color(c)
            card_name_cache[cid] = (cname, color)
            if (
                mode == "lazy"
                and not getattr(c, "is_friend_leader", False)
                and not is_owned_fn(cid)
                and cid not in seen_unconf
            ):
                seen_unconf.add(cid)
                unconfirmed.append({"card_id": cid, "name": cname, "color": color})
    return unconfirmed


def extract_mission_category_ids(mission_batch: Any) -> list[int] | None:
    """Extracts category IDs from a mission batch if present."""
    if not mission_batch:
        return None
    cat_ids: set[int] = set()
    missions_raw: Any = getattr(mission_batch, "missions", None)
    missions: list[Any] = (
        cast("list[Any]", missions_raw)
        if isinstance(missions_raw, list)
        else (
            cast("list[Any]", mission_batch) if isinstance(mission_batch, list) else [mission_batch]
        )
    )
    for m in missions:
        for cid in getattr(m, "category_ids", []) or []:
            if isinstance(cid, int) or (isinstance(cid, str) and cid.isdigit()):
                cat_ids.add(int(cid))
    return sorted(cat_ids) if cat_ids else None


def extract_mission_category_names(mission_batch: Any) -> list[str] | None:
    """Extracts required category names from a mission batch if present."""
    if not mission_batch:
        return None
    names: list[str] = []
    seen: set[str] = set()

    def _add_name(val: Any) -> None:
        target: Any = val
        if isinstance(val, tuple):
            val_t = cast("tuple[Any, ...]", val)
            target = val_t[1] if len(val_t) >= 2 else val_t
        s = str(target).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            names.append(s)

    for entry in getattr(mission_batch, "required_categories", []) or []:
        _add_name(entry)

    missions_raw2: Any = getattr(mission_batch, "missions", None)
    missions: list[Any] = (
        cast("list[Any]", missions_raw2)
        if isinstance(missions_raw2, list)
        else (
            cast("list[Any]", mission_batch) if isinstance(mission_batch, list) else [mission_batch]
        )
    )
    for m in missions:
        for attr in ("required_categories", "categories", "category_names", "category"):
            val = getattr(m, attr, None)
            if isinstance(val, (list, tuple, set)):
                seq = cast("list[Any] | tuple[Any, ...] | set[Any]", val)
                for item in seq:
                    _add_name(item)
            elif val:
                _add_name(val)
    return names or None


def build_boss_stage(
    boss_info: dict[str, Any] | None,
    *,
    stage_id: int,
    event_id: int,
    stage_name: str,
    event_name: str,
    difficulty: int,
    stage_num: int | None = None,
    dokkandb: Any | None = None,
) -> Any:
    """Constructs a BossStage domain model from DokkanDB boss_info or fallback metadata."""
    if isinstance(boss_info, dict) and boss_info.get("phases"):
        boss_payload = dict(boss_info)
        boss_payload.setdefault("stage_id", stage_id)
        boss_payload.setdefault("event_id", event_id)
        boss_payload.setdefault("stage_name", stage_name)
        boss_payload.setdefault("event_name", event_name)
        boss_payload["difficulty"] = difficulty
        if stage_num is not None:
            boss_payload.setdefault("stage_num", stage_num)
        return BossStage.from_dokkandb(boss_payload)

    fallback_payload: dict[str, Any] = {
        "stage_id": stage_id,
        "event_id": event_id,
        "stage_name": stage_name,
        "event_name": event_name,
        "difficulty": difficulty,
        "phases": [],
    }
    if stage_num is not None:
        fallback_payload["stage_num"] = stage_num
    if dokkandb is not None and event_id and hasattr(dokkandb, "get_event_news_descriptions"):
        with contextlib.suppress(Exception):
            ann_id, news_descs = dokkandb.get_event_news_descriptions(event_id)
            if ann_id is not None:
                fallback_payload["announcement_id"] = ann_id
            if news_descs:
                fallback_payload["news_descriptions"] = news_descs
    return BossStage.from_dokkandb(fallback_payload)
