"""Static data exporter for the Dokkan Scouter Event Clearing web app.

Supports ``--source {auto,cache,live,fixtures}``:
- ``fixtures``: deterministic offline export from ``tests/fixtures/`` (CI default).
- ``cache``: full export from ``AppPaths.get_cache_dir()`` and ``user_box.json``.
- ``live``: syncs challenge events, details, missions, links, categories, and
  card catalog via ``DokkanDBClient`` + ``DokkanSyncer`` with rate-limit fallback.
- ``auto``: uses ``cache`` when ``catalog_index.json`` exists locally, else ``fixtures``.

Writes compact JSON bundles (``separators=(",", ":")``) into ``web/data/``.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict, cast

from dokkan_scouter.ai.models.art_variants import (
    get_canonical_card_id,
    get_variant_card_ids,
    is_art_variant,
)
from dokkan_scouter.ai.solver.mission_solver import MissionBundler, MissionParser
from dokkan_scouter.core.catalogs.boss_catalog import list_boss_stages
from dokkan_scouter.core.catalogs.syncer import DokkanSyncer
from dokkan_scouter.core.system_tools import AppPaths, atomic_write_bytes
from dokkan_scouter.integrations.dokkandb.cache import DokkanDBCache
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient
from dokkan_scouter.ui.desktop_serializers import resolve_art_urls

ExportSource = Literal["auto", "cache", "live", "fixtures"]
EventCategory = Literal[
    "Red Zone",
    "Magnificent Battle",
    "Special & Anniv",
    "SBR & Legends",
    "Challenge",
]
ElementCode = Literal["AGL", "TEQ", "INT", "STR", "PHY"]
ClassCode = Literal["Super", "Extreme"]
RarityCode = Literal["LR", "UR"]

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DATA_DIR = REPO_ROOT / "web" / "data"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
BOSS_FIXTURE_PATH = FIXTURES_DIR / "boss_stages_fixture.json"
USER_BOX_FIXTURE_PATH = FIXTURES_DIR / "sample_user_box.json"

_DOKKANDB_ASSET_BASE = (
    "https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets/mirror/"
)
_SUPABASE_THUMB_TMPL = (
    "https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets"
    "/character/thumb/card_{thumb_id}_thumb_folder/card_{thumb_id}_thumb.png"
)
_CANONICAL_FEATURED_EVENT_ID = "smb_beast_gohan"
_MIN_REAL_CARD_ID, _MAX_REAL_CARD_ID = 1_000_000, 9_999_999
_MAX_LIVE_EVENT_DETAILS, _MAX_LIVE_STAGE_STATS = 80, 60
_MAX_MISSIONS_PER_EVENT, _MAX_STAGES_PER_EVENT = 500, 120

_DEMO_CARD_ID_MAP: dict[int, int] = {
    10001: 1018251,
    10002: 1015031,
    10003: 1028021,
    10004: 1023461,
    10005: 1027621,
    10006: 1010311,
    10007: 1034091,
    10008: 1023981,
    10009: 1028321,
    10010: 1025511,
    10011: 1025531,
    10012: 1025591,
    10013: 1019881,
    10014: 1028831,
    10015: 1028961,
    10016: 1028161,
    10017: 1024831,
    10018: 1024511,
    10019: 1025151,
    10020: 1027081,
}

CATEGORY_ACCENTS: dict[EventCategory, str] = {
    "Red Zone": "#f87171",
    "Magnificent Battle": "#38bdf8",
    "Special & Anniv": "#c084fc",
    "SBR & Legends": "#fbbf24",
    "Challenge": "#34d399",
}

ELEMENT_MAP: dict[int, ElementCode] = {
    0: "AGL",
    1: "TEQ",
    2: "INT",
    3: "STR",
    4: "PHY",
    10: "AGL",
    11: "TEQ",
    12: "INT",
    13: "STR",
    14: "PHY",
    20: "AGL",
    21: "TEQ",
    22: "INT",
    23: "STR",
    24: "PHY",
}

_DR_RE = re.compile(r"reduces?\s+damage\s+(?:received\s+)?by\s+(\d{1,3})\s*%", re.IGNORECASE)
_DODGE_RE = re.compile(
    r"(?:great|high|medium|rare)?\s*chance\s+of\s+evading\s+enemy(?:'s)?\s+attack|"
    r"evades?\s+enemy(?:'s)?\s+attack",
    re.IGNORECASE,
)
_TURN_LIMIT_RE = re.compile(r"within\s+(\d+)\s+turns?", re.IGNORECASE)
_CAT_QUOTE_RE = re.compile(r'"([^"]+)"\s+category', re.IGNORECASE)
_STAGE_NUM_RE = re.compile(r"\bstage\s+(\d+)\b", re.IGNORECASE)


class MissionItem(TypedDict):
    id: str
    label: str
    requirement: str
    reward: str


class BundleItem(TypedDict):
    id: str
    label: str
    mission_ids: list[str]


class PhaseItem(TypedDict):
    phase_index: int
    name: str
    element: ElementCode
    class_type: ClassCode
    hp: int
    atk: int
    def_stat: int
    gimmicks: list[str]


class DifficultyItem(TypedDict):
    stage_id: int
    difficulty: int
    label: str
    stamina: int


class StageItem(TypedDict):
    stage_id: int
    slug: str
    stage: str
    stamina: int
    phases: list[PhaseItem]
    gimmicks: list[str]
    difficulties: NotRequired[list[DifficultyItem]]


class WebEvent(TypedDict):
    id: str
    name: str
    category: EventCategory
    stage: str
    stamina: int
    missions: list[MissionItem]
    bundles: list[BundleItem]
    phases: list[PhaseItem]
    gimmicks: list[str]
    featured: bool
    banner_accent: str
    banner_url: str | None
    stages: NotRequired[list[StageItem]]


class WebTransformation(TypedDict):
    id: int
    name: str
    subname: str
    element: ElementCode
    card_class: ClassCode
    rarity: RarityCode
    links: list[str]
    thumb_url: str | None
    art_url: str | None


class WebCard(TypedDict):
    id: int
    name: str
    subname: str
    element: ElementCode
    card_class: ClassCode
    rarity: RarityCode
    slot1_def: int
    slot2_def: int
    score: int
    links: list[str]
    kit_tags: list[str]
    leader_skill: str
    passive_summary: str
    categories: list[str]
    thumb_url: str | None
    art_url: str | None
    is_art_variant: NotRequired[bool]
    base_card_id: NotRequired[int]
    variant_card_ids: NotRequired[list[int]]
    is_eza: NotRequired[bool]
    is_seza: NotRequired[bool]
    transformations: NotRequired[list[WebTransformation]]


class DemoBoxPayload(TypedDict):
    ownedIds: list[int]
    excludedIds: list[int]
    potentialMap: dict[str, int]


def _load_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return None


def _write_compact_json(path: Path, payload: Any) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    atomic_write_bytes(path, encoded)


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())


def _classify_event(event_name: str, stage_name: str) -> EventCategory:
    combined = f"{event_name} {stage_name}".lower()
    if "red zone" in combined:
        return "Red Zone"
    if any(t in combined for t in ("magnificent", "spectacle", "blue zone")):
        return "Magnificent Battle"
    if any(
        t in combined
        for t in (
            "memorial",
            "memorable battles",
            "anniversary",
            "anniv.",
            "special battle",
        )
    ):
        return "Special & Anniv"
    if any(
        t in combined
        for t in (
            "battle road",
            "fighting legend",
            "infinite dragon ball history",
            "collection of epic battles",
            "boss rush",
        )
    ):
        return "SBR & Legends"
    return "Challenge"


def _parse_element_code(element_val: Any, fallback: ElementCode = "STR") -> ElementCode:
    if isinstance(element_val, int):
        return ELEMENT_MAP.get(element_val, fallback)
    text = str(element_val or "").upper()
    for code in ("AGL", "TEQ", "INT", "STR", "PHY"):
        if code in text:
            return code
    return fallback


def _parse_class_code(element_val: Any, element_name: str = "") -> ClassCode:
    if isinstance(element_val, int):
        return "Extreme" if element_val >= 20 else "Super"
    return "Extreme" if "extreme" in element_name.lower() else "Super"


def _extract_phase_gimmicks(phase: dict[str, Any]) -> list[str]:
    pairs = (
        ("cancels_dodge", "Dodge Cancel"),
        ("has_aoe", "AoE SA"),
        ("locks_slots", "Slot Lock"),
        ("nullifies_stun_seal", "Immunity"),
    )
    return [label for key, label in pairs if phase.get(key)]


def resolve_card_artwork(card_id: int) -> tuple[str | None, str | None]:
    """Resolves remote Dokkan thumbnail and full-art URLs for real card IDs only."""
    if not (_MIN_REAL_CARD_ID <= card_id <= _MAX_REAL_CARD_ID):
        return (None, None)
    thumb_id = f"{str(card_id)[:-1]}0"
    thumb_url = _SUPABASE_THUMB_TMPL.format(thumb_id=thumb_id)
    art_url, _ = resolve_art_urls(card_id)
    return (thumb_url, art_url or None)


def resolve_event_banner_url(raw: dict[str, Any]) -> str | None:
    """Extracts a normalized DokkanDB mirror banner URL when present in raw stage data."""
    direct = str(raw.get("banner_url") or raw.get("hero_image_url") or "").strip()
    if direct.startswith(("https://", "http://")):
        return direct
    raw_path = str(
        raw.get("listbutton_image_path")
        or raw.get("banner_image_path")
        or raw.get("event_image_path")
        or ""
    ).lstrip("/")
    if raw_path and "dummy_image.png" not in raw_path:
        return f"{_DOKKANDB_ASSET_BASE}{raw_path}"
    raw_event_id = raw.get("event_id")
    if isinstance(raw_event_id, int) and raw_event_id > 0:
        return f"{_DOKKANDB_ASSET_BASE}ingame/events/event_{raw_event_id}.png"
    return None


def _load_id_name_maps(cache_dir: Path) -> tuple[dict[int, str], dict[int, str]]:
    """Loads link_id -> name and category_id -> name maps from local cache files."""
    link_map: dict[int, str] = {}
    cat_map: dict[int, str] = {}

    for fname in ("dokkandb_links_glb.json", "dokkandb_links.json", "link_skills_lv10_glb.json"):
        data = _load_json(cache_dir / fname)
        if isinstance(data, list):
            for raw in cast("list[Any]", data):
                if isinstance(raw, dict):
                    item = cast("dict[str, Any]", raw)
                    lid, name = item.get("id"), _clean_text(item.get("name"))
                    if isinstance(lid, int) and name:
                        link_map.setdefault(lid, name)
        elif isinstance(data, dict):
            for key, raw in cast("dict[str, Any]", data).items():
                if isinstance(raw, dict):
                    item = cast("dict[str, Any]", raw)
                    lid, name = item.get("id"), _clean_text(item.get("name"))
                    if name and isinstance(lid, int):
                        link_map.setdefault(lid, name)
                    elif name and str(key).isdigit():
                        link_map.setdefault(int(key), name)

    for fname in ("dokkandb_categories_glb.json", "dokkandb_categories.json"):
        data = _load_json(cache_dir / fname)
        if isinstance(data, list):
            for raw in cast("list[Any]", data):
                if isinstance(raw, dict):
                    item = cast("dict[str, Any]", raw)
                    cid, name = item.get("id"), _clean_text(item.get("name"))
                    if isinstance(cid, int) and name:
                        cat_map.setdefault(cid, name)
    return link_map, cat_map


def _build_default_missions(
    event_id: str, category: EventCategory
) -> tuple[list[MissionItem], list[BundleItem]]:
    cat_mission = "Pure Saiyans" if category in ("Red Zone", "Special & Anniv") else "Super Heroes"
    missions: list[MissionItem] = [
        {
            "id": f"{event_id}_clear",
            "label": "Clear Stage",
            "requirement": "Defeat all phases",
            "reward": "5 Dragon Stones",
        },
        {
            "id": f"{event_id}_no_item",
            "label": "No Support Items",
            "requirement": "Clear without items",
            "reward": "3 Dragon Stones",
        },
        {
            "id": f"{event_id}_turn_limit",
            "label": "Speed Clear (<= 7 turns)",
            "requirement": "Finish within 7 turns",
            "reward": "2 Elder Kais",
        },
        {
            "id": f"{event_id}_cat_1",
            "label": f"{cat_mission} Team",
            "requirement": f"Clear with 6 {cat_mission} allies",
            "reward": "5 Dragon Stones",
        },
    ]
    bundles: list[BundleItem] = [
        {
            "id": f"{event_id}_bundle_core",
            "label": "Full Mission Sweep",
            "mission_ids": [m["id"] for m in missions],
        },
        {
            "id": f"{event_id}_bundle_speed",
            "label": "No-Item Speed Clear",
            "mission_ids": [f"{event_id}_no_item", f"{event_id}_turn_limit"],
        },
    ]
    return missions, bundles


def _format_mission_reward(raw_rewards: Any) -> str:
    if not isinstance(raw_rewards, list) or not raw_rewards:
        return "Reward"
    first = cast("dict[str, Any]", raw_rewards[0]) if isinstance(raw_rewards[0], dict) else {}
    qty = int(first.get("quantity") or 1)
    item_type = str(first.get("item_type") or "")
    if "Stone" in item_type:
        return f"{qty} Dragon Stone{'s' if qty != 1 else ''}"
    if "Support" in item_type:
        return f"{qty}x Support Item"
    if "Card" in item_type:
        return f"{qty}x Character"
    if "Zeni" in item_type:
        return f"{qty:,} Zeni"
    return f"{qty}x Reward"


def _normalize_dokkandb_missions(
    event_slug: str, detail: dict[str, Any], category: EventCategory
) -> tuple[list[MissionItem], list[BundleItem]]:
    raw_cats = detail.get("mission_categories")
    if not isinstance(raw_cats, list):
        return _build_default_missions(event_slug, category)

    missions: list[MissionItem] = []
    seen_ids: set[str] = set()
    for mc in cast("list[Any]", raw_cats):
        if not isinstance(mc, dict):
            continue
        for raw_m in cast("list[Any]", cast("dict[str, Any]", mc).get("missions") or []):
            if not isinstance(raw_m, dict) or len(missions) >= _MAX_MISSIONS_PER_EVENT:
                continue
            m = cast("dict[str, Any]", raw_m)
            mid = f"{event_slug}_m{m.get('id', len(missions) + 1)}"
            if mid in seen_ids:
                continue
            seen_ids.add(mid)
            desc = _clean_text(m.get("description") or m.get("name"))
            title = _clean_text(m.get("name") or desc[:60])
            cat_match, turn_match = _CAT_QUOTE_RE.search(desc), _TURN_LIMIT_RE.search(desc)
            if cat_match:
                req = f"Clear with 6 {cat_match.group(1).strip()} allies"
            elif turn_match:
                req = f"Finish within {turn_match.group(1)} turns"
            elif "no item" in desc.lower() or "without using support" in desc.lower():
                req = "Clear without items"
            else:
                req = desc[:120] if desc else "Defeat all phases"
            missions.append(
                {
                    "id": mid,
                    "label": title[:72] if title else "Event Mission",
                    "requirement": req,
                    "reward": _format_mission_reward(m.get("rewards")),
                },
            )

    if not missions:
        return _build_default_missions(event_slug, category)

    # Use the real Python MissionParser + MissionBundler so bundles only group
    # missions that are genuinely compatible in a single run.
    raw_by_slug: dict[str, dict[str, Any]] = {}
    for mc in cast("list[Any]", raw_cats):
        if not isinstance(mc, dict):
            continue
        for raw_m in cast("list[Any]", cast("dict[str, Any]", mc).get("missions") or []):
            if not isinstance(raw_m, dict):
                continue
            m_dict = cast("dict[str, Any]", raw_m)
            mid_slug = f"{event_slug}_m{m_dict.get('id', '')}"
            raw_by_slug[mid_slug] = m_dict

    parsed_missions = []
    for m_item in missions:
        raw_src = raw_by_slug.get(m_item["id"])
        if raw_src is not None:
            parsed_missions.append(MissionParser.parse(raw_src))
    restricted = [pm for pm in parsed_missions if pm.is_restricted]
    bundles: list[BundleItem] = []
    if restricted:
        real_batches = MissionBundler.bundle_missions(restricted)
        for idx, batch in enumerate(real_batches[:6], start=1):
            b_ids = [
                f"{event_slug}_m{pm.id}"
                for pm in batch.missions
                if f"{event_slug}_m{pm.id}" in seen_ids
            ]
            if b_ids:
                bundles.append(
                    {
                        "id": f"{event_slug}_bundle_{idx}",
                        "label": batch.summary or f"Bundle {idx}",
                        "mission_ids": b_ids,
                    }
                )
    if not bundles:
        bundles.append(
            {
                "id": f"{event_slug}_bundle_1",
                "label": "Clear Stage",
                "mission_ids": [m["id"] for m in missions[:1]],
            }
        )
    return missions, bundles


def _parse_stage_stats_phases(stage_stats: Any) -> list[PhaseItem]:
    if not isinstance(stage_stats, list) or not stage_stats:
        return []
    first = cast("dict[str, Any]", stage_stats[0]) if isinstance(stage_stats[0], dict) else {}
    enemy_info: Any = first.get("enemy_info")
    if isinstance(enemy_info, str):
        try:
            enemy_info = json.loads(enemy_info)
        except (json.JSONDecodeError, TypeError, ValueError):
            return []
    if not isinstance(enemy_info, dict):
        return []

    phases: list[PhaseItem] = []
    phase_idx = 0
    for battle in cast("list[Any]", cast("dict[str, Any]", enemy_info).get("battles") or []):
        if not isinstance(battle, dict):
            continue
        for rnd in cast("list[Any]", cast("dict[str, Any]", battle).get("rounds") or []):
            if not isinstance(rnd, dict):
                continue
            enemies = [
                cast("dict[str, Any]", e)
                for e in cast("list[Any]", cast("dict[str, Any]", rnd).get("enemies") or [])
                if isinstance(e, dict)
            ]
            if not enemies:
                continue
            phase_idx += 1
            lead = enemies[0]
            el_val = lead.get("element")
            gimmicks: list[str] = []
            if len(cast("list[Any]", lead.get("enemy_skill_ids") or [])) >= 2:
                gimmicks.append("Immunity")
            if lead.get("attack_count_per_turn") and int(lead["attack_count_per_turn"]) >= 6:
                gimmicks.append("AoE SA")
            phases.append(
                {
                    "phase_index": phase_idx,
                    "name": _clean_text(lead.get("name") or f"Phase {phase_idx}"),
                    "element": _parse_element_code(el_val),
                    "class_type": _parse_class_code(el_val),
                    "hp": sum(int(e.get("hp") or 0) for e in enemies) or 20_000_000,
                    "atk": max(
                        (int(e.get("attack") or e.get("atk") or 0) for e in enemies), default=0
                    )
                    or 450_000,
                    "def_stat": max(
                        (int(e.get("defence") or e.get("def_stat") or 0) for e in enemies),
                        default=0,
                    )
                    or 120_000,
                    "gimmicks": gimmicks,
                },
            )
    return phases


def _normalize_stage_to_event(raw: dict[str, Any], *, featured: bool = False) -> WebEvent:
    event_name = _clean_text(raw.get("event_name") or "Challenge Event")
    stage_name = _clean_text(raw.get("stage_name") or f"Stage {raw.get('stage_id', 1)}")
    slug = str(raw.get("slug") or f"stage_{raw.get('stage_id', 0)}").strip().lower()
    category = _classify_event(event_name, stage_name)

    phases_out: list[PhaseItem] = []
    event_gimmicks: list[str] = []
    for raw_phase in cast("list[dict[str, Any]]", raw.get("phases") or []):
        bosses = cast("list[dict[str, Any]]", raw_phase.get("bosses") or [])
        el_int = raw_phase.get("element")
        el_name = str(raw_phase.get("element_name") or "")
        p_gimmicks = _extract_phase_gimmicks(raw_phase)
        for g in p_gimmicks:
            if g not in event_gimmicks:
                event_gimmicks.append(g)
        phases_out.append(
            {
                "phase_index": int(raw_phase.get("phase_index") or len(phases_out) + 1),
                "name": _clean_text(bosses[0].get("name"))
                if bosses
                else f"Phase {raw_phase.get('phase_index', 1)}",
                "element": _parse_element_code(el_int if el_int is not None else el_name),
                "class_type": _parse_class_code(el_int, el_name),
                "hp": int(raw_phase.get("hp") or 20_000_000),
                "atk": int(raw_phase.get("atk") or 400_000),
                "def_stat": int(raw_phase.get("def_stat") or 100_000),
                "gimmicks": p_gimmicks,
            },
        )

    missions, bundles = _build_default_missions(slug, category)
    return {
        "id": slug,
        "name": event_name,
        "category": category,
        "stage": stage_name,
        "stamina": 0,
        "missions": missions,
        "bundles": bundles,
        "phases": phases_out,
        "gimmicks": event_gimmicks,
        "featured": featured,
        "banner_accent": CATEGORY_ACCENTS[category],
        "banner_url": resolve_event_banner_url(raw),
    }


def _curated_seed_events() -> list[WebEvent]:
    """Deterministic endgame seeds ensuring >= 26 events in fixture mode."""
    rows = (
        "rz_omega|Ultimate Red Zone: Shadow Dragon|Red Zone|Stage 7: Omega Shenron|STR|Extreme|Slot Lock,AoE SA,Immunity",
        "rz_cell_max|Ultimate Red Zone: Movie Edition|Red Zone|Stage 8: Cell Max|TEQ|Extreme|AoE SA,Immunity",
        "rz_cooler|Ultimate Red Zone: Wicked Bloodline|Red Zone|Stage 5: Final Form Cooler|STR|Extreme|Immunity",
        "rz_metal_cooler_core|Ultimate Red Zone: Wicked Bloodline|Red Zone|Stage 6: Metal Cooler Core|PHY|Extreme|AoE SA,Immunity",
        "rz_goku_black|Ultimate Red Zone: Dismal Future|Red Zone|Stage 3: Rosé Goku Black|INT|Extreme|Immunity",
        "rz_kid_buu|Ultimate Red Zone: Majin Buu Saga|Red Zone|Stage 6: Kid Buu|INT|Extreme|AoE SA,Immunity",
        "rz_janemba|Ultimate Red Zone: Movie Bosses|Red Zone|Stage 4: Super Janemba|PHY|Extreme|Dodge Cancel,Immunity",
        "smb_gogeta|Supreme Magnificent Battle: Movie Edition|Magnificent Battle|Stage 4: Super Saiyan Gogeta|PHY|Super|AoE SA,Immunity",
        "smb_trunks|Supreme Magnificent Battle: Super Hero|Magnificent Battle|Stage 1: Trunks & Goten|AGL|Super|Immunity",
        "smb_gamma|Supreme Magnificent Battle: Super Hero|Magnificent Battle|Stage 2: Gamma 1 & Gamma 2|INT|Super|Slot Lock,Immunity",
        "smb_goku_frieza|Supreme Magnificent Battle: ToP Edition|Magnificent Battle|Stage 4: Goku & Frieza|TEQ|Super|Dodge Cancel,Immunity",
        "smb_jiren|Supreme Magnificent Battle: ToP Edition|Magnificent Battle|Stage 3: Full Power Jiren|STR|Super|Slot Lock,AoE SA",
        "smb_golden_frieza|Supreme Magnificent Battle: Movie Edition|Magnificent Battle|Stage 2: Golden Frieza|AGL|Extreme|Immunity",
        "mem_9th_gogeta|9th Anniversary Memorial Battle|Special & Anniv|Stage 1: Super Saiyan Gogeta|STR|Super|Dodge Cancel,Immunity",
        "mem_9th_broly|9th Anniversary Memorial Battle|Special & Anniv|Stage 2: Full Power Broly|AGL|Extreme|AoE SA,Immunity",
        "mem_9th_beast|9th Anniversary Memorial Battle|Special & Anniv|Stage 3: Beast Gohan|STR|Super|Slot Lock,Dodge Cancel",
        "mem_wwdc_broly|Worldwide Memorial Battle 2024|Special & Anniv|Stage 1: LSSJ Broly|TEQ|Extreme|AoE SA,Immunity",
        "mem_wwdc_gohan|Worldwide Memorial Battle 2024|Special & Anniv|Stage 2: SSJ2 Gohan|STR|Super|Immunity",
        "portal_lge_gt|Fighting Legend: Goku (GT Edition)|SBR & Legends|Final: Full Power SSJ4 Goku|TEQ|Super|Immunity",
        "portal_lve|Fighting Legend: Vegeta|SBR & Legends|Final: SSGSS Evolved Vegeta|AGL|Super|Immunity",
        "portal_idbh_movie|Infinite Dragon Ball History|SBR & Legends|Stage 18: Movie Heroes|PHY|Super|Slot Lock",
        "portal_idbh_future|Infinite Dragon Ball History|SBR & Legends|Stage 21: Future Saga|INT|Extreme|Immunity",
    )
    events: list[WebEvent] = []
    for idx, row in enumerate(rows, start=1):
        slug, name, cat_s, stage, el_s, cls_s, gimmicks_s = row.split("|")
        category = cast("EventCategory", cat_s)
        el = cast("ElementCode", el_s)
        cls = cast("ClassCode", cls_s)
        gimmicks: list[str] = [str(g) for g in gimmicks_s.split(",")]
        missions, bundles = _build_default_missions(slug, category)
        boss_name = stage.split(": ")[-1]
        events.append(
            {
                "id": slug,
                "name": name,
                "category": category,
                "stage": stage,
                "stamina": 0,
                "missions": missions,
                "bundles": bundles,
                "phases": [
                    {
                        "phase_index": 1,
                        "name": f"Phase 1 — {boss_name}",
                        "element": el,
                        "class_type": cls,
                        "hp": 25_000_000 + idx * 1_500_000,
                        "atk": 480_000 + idx * 25_000,
                        "def_stat": 110_000 + idx * 5_000,
                        "gimmicks": gimmicks[:1],
                    },
                    {
                        "phase_index": 2,
                        "name": boss_name,
                        "element": el,
                        "class_type": cls,
                        "hp": 52_000_000 + idx * 2_200_000,
                        "atk": 950_000 + idx * 35_000,
                        "def_stat": 180_000 + idx * 8_000,
                        "gimmicks": gimmicks,
                    },
                ],
                "gimmicks": gimmicks,
                "featured": False,
                "banner_accent": CATEGORY_ACCENTS[category],
                "banner_url": None,
            },
        )
    return events


def _load_challenge_category_ids(cache_dir: Path) -> set[int]:
    challenge_cats: set[int] = {20}
    tabs = _load_json(cache_dir / "dokkandb_area_tabs_glb.json")
    if not isinstance(tabs, list):
        return challenge_cats
    for t in cast("list[Any]", tabs):
        if not isinstance(t, dict):
            continue
        tab = cast("dict[str, Any]", t)
        if tab.get("id") != 5 and _clean_text(tab.get("name")).lower() not in ("challenge", "挑戦"):
            continue
        raw: Any = tab.get("area_category_ids")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
        if isinstance(raw, dict):
            raw = cast("dict[str, Any]", raw).get("area_category_ids")
        if isinstance(raw, list):
            challenge_cats.update(cid for cid in cast("list[Any]", raw) if isinstance(cid, int))
    return challenge_cats


_DIFF_LABELS: dict[int, str] = {
    0: "NORMAL",
    1: "HARD",
    2: "Z-HARD",
    3: "SUPER",
    4: "SUPER 2",
    5: "SUPER 3",
}


def format_stage_label(q_name: str, st_id: int, fallback_num: int) -> str:
    """Prefixes ``Stage N: `` when the stage title does not already include a stage number."""
    cleaned = _clean_text(q_name) or f"Stage {fallback_num}"
    if _STAGE_NUM_RE.search(cleaned):
        return cleaned
    stage_num = (st_id // 10) % 1000 if st_id >= 100 else fallback_num
    if stage_num <= 0:
        stage_num = fallback_num
    return f"Stage {stage_num}: {cleaned}"


def _build_cached_event_entry(
    ev_raw: dict[str, Any],
    cache_dir: Path,
    boss_stages_by_event: dict[int, list[dict[str, Any]]],
) -> WebEvent:
    ev_id = int(ev_raw.get("id") or 0)
    ev_name = _clean_text(ev_raw.get("name") or f"Challenge Event {ev_id}")
    slug = f"ev_{ev_id}"
    category = _classify_event(ev_name, "")
    detail_raw = _load_json(cache_dir / f"dokkandb_event_details_{ev_id}_glb.json")
    detail = cast("dict[str, Any]", detail_raw) if isinstance(detail_raw, dict) else {}

    stages: list[StageItem] = []
    if isinstance(detail.get("quests"), list):
        for q in cast("list[Any]", detail["quests"]):
            if not isinstance(q, dict) or len(stages) >= _MAX_STAGES_PER_EVENT:
                continue
            quest = cast("dict[str, Any]", q)
            q_name = _clean_text(quest.get("quest_name") or "Stage")
            raw_stages = cast("list[Any]", quest.get("stages") or [])
            if not raw_stages:
                continue
            valid_stages = [cast("dict[str, Any]", s) for s in raw_stages if isinstance(s, dict)]
            if not valid_stages:
                continue
            valid_stages.sort(key=lambda s: int(s.get("difficulty") or 0), reverse=True)
            chosen = valid_stages[0]
            st_id = int(chosen.get("stage_id") or 0)
            diffs: list[DifficultyItem] = []
            for s in valid_stages:
                d_val = int(s.get("difficulty") or 0)
                d_lbl = _clean_text(
                    s.get("difficulty_name") or _DIFF_LABELS.get(d_val, f"DIFF {d_val}")
                )
                d_sid = int(s.get("stage_id") or 0)
                if d_sid > 0:
                    diffs.append(
                        {
                            "stage_id": d_sid,
                            "difficulty": d_val,
                            "label": d_lbl,
                            "stamina": int(s.get("act") or 0),
                        }
                    )
            phases = _parse_stage_stats_phases(
                _load_json(cache_dir / f"dokkandb_stage_stats_{st_id}_glb.json")
            )
            if not phases:
                num_match = _STAGE_NUM_RE.search(q_name)
                scale = int(num_match.group(1)) if num_match else max(1, len(stages) + 1)
                default_phase: PhaseItem = {
                    "phase_index": 1,
                    "name": q_name,
                    "element": ELEMENT_MAP[scale % 5],
                    "class_type": "Extreme" if category == "Red Zone" else "Super",
                    "hp": 25_000_000 + min(scale, 10) * 3_500_000,
                    "atk": 500_000 + min(scale, 10) * 55_000,
                    "def_stat": 120_000 + min(scale, 10) * 8_000,
                    "gimmicks": ["Immunity"]
                    if category in ("Red Zone", "Magnificent Battle")
                    else [],
                }
                phases = [default_phase]
            gimmicks = sorted({g for p in phases for g in p["gimmicks"]})
            st_item: StageItem = {
                "stage_id": st_id,
                "slug": f"{slug}_s{st_id}",
                "stage": format_stage_label(q_name, st_id, len(stages) + 1),
                "stamina": int(chosen.get("act") or 0),
                "phases": phases,
                "gimmicks": gimmicks,
            }
            if diffs:
                st_item["difficulties"] = diffs
            stages.append(st_item)

    if not stages and ev_id in boss_stages_by_event:
        for b_raw in boss_stages_by_event[ev_id][:_MAX_STAGES_PER_EVENT]:
            norm = _normalize_stage_to_event(b_raw)
            stages.append(
                {
                    "stage_id": int(b_raw.get("stage_id") or 0),
                    "slug": norm["id"],
                    "stage": norm["stage"],
                    "stamina": norm["stamina"],
                    "phases": norm["phases"],
                    "gimmicks": norm["gimmicks"],
                },
            )

    primary_stage = stages[-1] if stages else None
    missions, bundles = (
        _normalize_dokkandb_missions(slug, detail, category)
        if detail
        else _build_default_missions(slug, category)
    )
    event_gimmicks = sorted(
        {g for s in stages for g in s["gimmicks"]}
        if stages
        else ({"Immunity"} if category in ("Red Zone", "Magnificent Battle") else set()),
    )
    entry: WebEvent = {
        "id": slug,
        "name": ev_name,
        "category": category,
        "stage": primary_stage["stage"] if primary_stage else "Stage 1",
        "stamina": primary_stage["stamina"] if primary_stage else 0,
        "missions": missions,
        "bundles": bundles,
        "phases": primary_stage["phases"] if primary_stage else [],
        "gimmicks": event_gimmicks,
        "featured": False,
        "banner_accent": CATEGORY_ACCENTS[category],
        "banner_url": resolve_event_banner_url(ev_raw) or resolve_event_banner_url(detail),
    }
    if stages:
        entry["stages"] = stages
    return entry


def _select_featured_event(events: list[WebEvent], *, prefer_first: bool = False) -> None:
    for ev in events:
        ev["featured"] = False
    if prefer_first:
        if events:
            events[0]["featured"] = True
        return
    featured = next((ev for ev in events if ev["id"] == _CANONICAL_FEATURED_EVENT_ID), None) or (
        events[0] if events else None
    )
    if featured is not None:
        featured["featured"] = True


def _current_utc_iso() -> str:
    """Returns current UTC timestamp formatted for lexicographical ISO comparisons."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")


def _is_live_timestamp(raw_value: Any, now_iso: str) -> bool:
    """Returns True when an ISO timestamp is empty/missing or already live (<= now_iso)."""
    text = str(raw_value or "").strip()
    if not text:
        return True
    return text[:19] <= now_iso


def _is_active_challenge_event(item: dict[str, Any], now_iso: str | None = None) -> bool:
    """Returns True when a DokkanDB event is active/open and already live."""
    active_ok = str(item.get("active") or "").strip().lower() in ("normal", "portal")
    return active_ok and _is_live_timestamp(item.get("start_at"), now_iso or _current_utc_iso())


def _is_live_card(raw_card: dict[str, Any], now_iso: str) -> bool:
    """Returns True when a card's initial release date is already live (<= now_iso)."""
    release_ts = raw_card.get("open_at_card") or raw_card.get("open_at")
    return _is_live_timestamp(release_ts, now_iso)


def _effective_live_sort_date(raw_card: dict[str, Any], now_iso: str) -> str:
    """Returns the latest card release/EZA/update timestamp that is already live (<= now_iso)."""
    open_at = str(raw_card.get("open_at") or "").strip()
    if open_at and open_at[:19] <= now_iso:
        return open_at
    open_at_card = str(raw_card.get("open_at_card") or "").strip()
    if open_at_card and open_at_card[:19] <= now_iso:
        return open_at_card
    return ""


def _export_events_from_cache(cache_dir: Path) -> list[WebEvent]:
    events: list[WebEvent] = []
    seen_ids: set[str] = set()
    boss_stages_by_event: dict[int, list[dict[str, Any]]] = {}
    for stage in list_boss_stages(cache_dir=cache_dir / "stages"):
        boss_stages_by_event.setdefault(stage.event_id, []).append(stage.to_dict())

    challenge_cats = _load_challenge_category_ids(cache_dir)
    now_iso = _current_utc_iso()
    raw_events_data = _load_json(cache_dir / "dokkandb_events_glb.json")
    if isinstance(raw_events_data, list):
        challenge_events = [
            cast("dict[str, Any]", item)
            for item in cast("list[Any]", raw_events_data)
            if isinstance(item, dict)
            and cast("dict[str, Any]", item).get("category") in challenge_cats
            and _is_active_challenge_event(cast("dict[str, Any]", item), now_iso)
            and "dummy_image.png"
            not in str(cast("dict[str, Any]", item).get("banner_image_path") or "")
        ]
        challenge_events.sort(
            key=lambda x: (-int(x.get("event_priority") or 0), -int(x.get("id") or 0))
        )
        for ev_raw in challenge_events:
            ev = _build_cached_event_entry(ev_raw, cache_dir, boss_stages_by_event)
            if ev["id"] not in seen_ids:
                seen_ids.add(ev["id"])
                events.append(ev)

    if not events:
        stages_dir = cache_dir / "stages"
        if stages_dir.is_dir():
            for fp in sorted(stages_dir.glob("stage_*.json")):
                raw_stage = _load_json(fp)
                if isinstance(raw_stage, dict):
                    ev = _normalize_stage_to_event(cast("dict[str, Any]", raw_stage))
                    if ev["id"] not in seen_ids:
                        seen_ids.add(ev["id"])
                        events.append(ev)

    if not events:
        return export_events(source="fixtures")
    _select_featured_event(events, prefer_first=True)
    return events


def export_events(
    *, source: ExportSource = "fixtures", cache_dir: Path | None = None
) -> list[WebEvent]:
    """Exports normalized events for the chosen source."""
    if source in ("cache", "live"):
        return _export_events_from_cache(cache_dir or Path(AppPaths.get_cache_dir()))

    events: list[WebEvent] = []
    seen_ids: set[str] = set()
    raw_fixture = _load_json(BOSS_FIXTURE_PATH)
    if isinstance(raw_fixture, dict):
        for stage in cast(
            "list[dict[str, Any]]", cast("dict[str, Any]", raw_fixture).get("stages") or []
        ):
            ev = _normalize_stage_to_event(stage)
            if ev["id"] not in seen_ids:
                seen_ids.add(ev["id"])
                events.append(ev)
    for seed in _curated_seed_events():
        if seed["id"] not in seen_ids:
            seen_ids.add(seed["id"])
            events.append(seed)
    _select_featured_event(events)
    events.sort(key=lambda e: (not e["featured"], e["category"], e["id"]))
    return events


def _derive_kit_tags_and_stats(
    raw_card: dict[str, Any], card_stats: dict[str, Any] | None = None
) -> tuple[list[str], int, int, int]:
    base_form = cast("dict[str, Any]", raw_card.get("base_form") or {})
    passive_tags = cast("dict[str, Any]", base_form.get("passive_tags") or {})
    sa_tags = cast("dict[str, Any]", base_form.get("sa_tags") or {})
    passive_text = _clean_text(
        raw_card.get("eza_passive_skill_description")
        or raw_card.get("passive_skill_description")
        or ""
    )
    sa_descs = (
        raw_card.get("special_descriptions_eza") or raw_card.get("special_descriptions") or []
    )
    sa_text = _clean_text(
        " ".join(str(s) for s in sa_descs) if isinstance(sa_descs, list) else sa_descs
    )
    passive_low, sa_low = passive_text.lower(), sa_text.lower()

    base_def = (
        int(card_stats.get("def_max_eza") or card_stats.get("def_max") or 0)
        if isinstance(card_stats, dict)
        else 0
    )
    def_bonus = min(140_000, max(0, (base_def - 7_000) * 14)) if base_def else 0
    tags: list[str] = []
    score, slot1_def, slot2_def = 68, 400_000 + def_bonus, 580_000 + def_bonus

    if (
        passive_tags.get("has_guard")
        or "guards all attacks" in passive_low
        or "guard all attacks" in passive_low
    ):
        tags.append("Guard")
        score, slot1_def, slot2_def = score + 12, slot1_def + 360_000, slot2_def + 260_000
    dr = int(passive_tags.get("dr_base_percent") or 0)
    if dr <= 0 and passive_text:
        dr_matches = [int(m.group(1)) for m in _DR_RE.finditer(passive_text)]
        dr = min(90, max(dr_matches)) if dr_matches else 0
    if dr > 0:
        tags.append(f"DR {dr}%")
        score, slot1_def, slot2_def = (
            score + min(18, dr // 5),
            slot1_def + dr * 6_500,
            slot2_def + dr * 5_500,
        )
    dodge = int(passive_tags.get("dodge_chance_percent") or 0)
    if dodge > 0:
        tags.append(f"Dodge {dodge}%")
        score += 8
    elif _DODGE_RE.search(passive_text):
        tags.append("Dodge")
        score += 7
    if passive_tags.get("has_support") or "allies' ki +" in passive_low:
        tags.append("Support")
        score += 6
    if passive_tags.get("has_orb_changing") or "ki spheres to" in passive_low:
        tags.append("Orb Change")
        score += 4
    if sa_tags.get("stacks_def") or ("raises def" in sa_low and "for 1 turn" not in sa_low):
        tags.append("DEF Stack")
        score, slot2_def = score + 6, slot2_def + 220_000
    if passive_tags.get("slot1_viable") or ("Guard" in tags and dr >= 20):
        tags.append("Slot 1")

    rarity_str = str(raw_card.get("rarity") or "4").strip().upper()
    if rarity_str == "LR" or (rarity_str.isdigit() and int(rarity_str) >= 5):
        score, slot1_def, slot2_def = score + 6, slot1_def + 120_000, slot2_def + 180_000
    if (
        raw_card.get("eza_passive_skill_description")
        or int(raw_card.get("optimal_awakening_step") or 0) > 0
    ):
        score, slot1_def, slot2_def = score + 3, slot1_def + 50_000, slot2_def + 60_000
    return tags, slot1_def, slot2_def, min(99, score)


def _resolve_card_names(
    raw_ids: Any, id_map: dict[int, str], fallback_items: Any = None
) -> list[str]:
    names: list[str] = []
    if isinstance(fallback_items, list) and fallback_items:
        for item in cast("list[Any]", fallback_items):
            n = (
                _clean_text(cast("dict[str, Any]", item).get("name"))
                if isinstance(item, dict)
                else _clean_text(item)
            )
            if n and n not in names:
                names.append(n)
    if names:
        return names
    if isinstance(raw_ids, list):
        for rid in cast("list[Any]", raw_ids):
            if isinstance(rid, int) and (mapped := id_map.get(rid)) and mapped not in names:
                names.append(mapped)
    return names


_PASSIVE_UP_RE = re.compile(r"(\d+%?)\s*\{passiveImg:up[^}]*\}")
_PASSIVE_DOWN_RE = re.compile(r"(\d+%?)\s*\{passiveImg:down[^}]*\}")
_PASSIVE_ONCE_RE = re.compile(r"\{passiveImg:once\}\s*")
_PASSIVE_TAG_RE = re.compile(r"\{passiveImg:[^}]*\}")
_PASSIVE_STAR_BLOCK_RE = re.compile(r"\*([^*]+)\*")


def _format_passive_summary(raw_card: dict[str, Any], kit_tags: list[str]) -> str:
    raw_passive = str(
        raw_card.get("eza_passive_skill_description")
        or raw_card.get("passive_skill_description")
        or ""
    ).strip()
    if raw_passive:
        text = raw_passive.replace("\r\n", "\n").replace("\r", "\n")
        text = _PASSIVE_UP_RE.sub(r"+\1", text)
        text = _PASSIVE_DOWN_RE.sub(r"-\1", text)
        text = _PASSIVE_ONCE_RE.sub("[Once] ", text)
        text = _PASSIVE_TAG_RE.sub("", text)
        # Join wrapped lines inside *Condition* headers onto one clean line
        text = _PASSIVE_STAR_BLOCK_RE.sub(
            lambda m: f"\n{' '.join(m.group(1).split())}:",
            text,
        )
        lines: list[str] = []
        for raw_line in text.splitlines():
            line = " ".join(raw_line.split())
            if not line:
                continue
            if line.startswith("- "):
                lines.append(f"• {line[2:]}")
            elif line.endswith(":"):
                lines.append(line)
            elif lines and not lines[-1].endswith(":"):
                lines[-1] = f"{lines[-1]} {line}"
            else:
                lines.append(line)
        cleaned = "\n".join(lines).strip()
        if cleaned:
            return cleaned
    if kit_tags:
        return f"Key mechanics: {' · '.join(kit_tags)}."
    return "Standard passive kit (sync card details for full passive breakdown)."


def _normalize_raw_card(
    raw_card: dict[str, Any],
    *,
    link_map: dict[int, str],
    cat_map: dict[int, str],
    card_stats: dict[str, Any] | None = None,
    map_demo_id: bool = False,
) -> WebCard | None:
    raw_card_id = int(raw_card.get("id") or raw_card.get("card_id") or 0)
    if raw_card_id <= 0:
        return None
    card_id = (
        _DEMO_CARD_ID_MAP.get(raw_card_id, raw_card_id)
        if map_demo_id and raw_card_id < _MIN_REAL_CARD_ID
        else raw_card_id
    )
    kit_tags, slot1_def, slot2_def, score = _derive_kit_tags_and_stats(raw_card, card_stats)
    el_val = raw_card.get("element")
    rarity_str = str(raw_card.get("rarity") or "").strip().upper()
    is_lr = rarity_str == "LR" or (rarity_str.isdigit() and int(rarity_str) >= 5)
    cls_raw = str(raw_card.get("card_class") or "")
    thumb_url, art_url = resolve_card_artwork(card_id)
    card_payload: WebCard = {
        "id": card_id,
        "name": _clean_text(raw_card.get("name") or f"Card {card_id}"),
        "subname": _clean_text(raw_card.get("subname") or ""),
        "element": _parse_element_code(
            el_val if el_val is not None else str(raw_card.get("element_name") or "")
        ),
        "card_class": "Extreme"
        if cls_raw.lower() == "extreme" or (isinstance(el_val, int) and el_val >= 20)
        else "Super",
        "rarity": "LR" if is_lr else "UR",
        "slot1_def": slot1_def,
        "slot2_def": slot2_def,
        "score": score,
        "links": _resolve_card_names(raw_card.get("link_ids"), link_map, raw_card.get("links")),
        "kit_tags": kit_tags,
        "leader_skill": _clean_text(
            raw_card.get("eza_leader_skill") or raw_card.get("leader_skill") or ""
        ),
        "passive_summary": _format_passive_summary(raw_card, kit_tags),
        "categories": _resolve_card_names(
            raw_card.get("category_ids"),
            cat_map,
            raw_card.get("category_names") or raw_card.get("categories"),
        ),
        "thumb_url": thumb_url,
        "art_url": art_url,
    }
    if is_art_variant(card_id):
        card_payload["is_art_variant"] = True
        card_payload["base_card_id"] = get_canonical_card_id(card_id)
    elif variant_ids := sorted(get_variant_card_ids(card_id)):
        card_payload["variant_card_ids"] = variant_ids
    oas = int(raw_card.get("optimal_awakening_step") or 0)
    has_seza = bool(raw_card.get("is_seza")) or (is_lr and oas >= 4) or (not is_lr and oas >= 8)
    if has_seza:
        card_payload["is_seza"] = True
    elif bool(raw_card.get("is_eza")) or oas > 0 or bool(raw_card.get("eza_leader_skill_set_id")):
        card_payload["is_eza"] = True
    raw_forms = raw_card.get("transformation_data")
    if isinstance(raw_forms, list) and raw_forms:
        forms: list[WebTransformation] = []
        seen_form_ids: set[int] = set()
        for raw_form in cast("list[Any]", raw_forms):
            if not isinstance(raw_form, dict):
                continue
            f_dict = cast("dict[str, Any]", raw_form)
            f_id = int(f_dict.get("id") or 0)
            if f_id <= 0 or f_id in seen_form_ids:
                continue
            seen_form_ids.add(f_id)
            f_el = f_dict.get("element")
            f_rarity = str(f_dict.get("rarity") or "").strip().upper()
            f_is_lr = f_rarity == "LR" or (f_rarity.isdigit() and int(f_rarity) >= 5)
            f_cls = str(f_dict.get("card_class") or "")
            f_thumb, f_art = resolve_card_artwork(f_id)
            forms.append(
                {
                    "id": f_id,
                    "name": _clean_text(f_dict.get("name") or f"Form {f_id}"),
                    "subname": _clean_text(f_dict.get("subname") or ""),
                    "element": _parse_element_code(
                        f_el if f_el is not None else str(f_dict.get("element_name") or "")
                    ),
                    "card_class": "Extreme"
                    if f_cls.lower() == "extreme" or (isinstance(f_el, int) and f_el >= 20)
                    else "Super",
                    "rarity": "LR" if f_is_lr else "UR",
                    "links": _resolve_card_names(
                        f_dict.get("link_ids"), link_map, f_dict.get("links")
                    ),
                    "thumb_url": f_thumb,
                    "art_url": f_art,
                }
            )
        if forms:
            card_payload["transformations"] = forms
    return card_payload


def _is_playable_ur_lr(raw_card: dict[str, Any]) -> bool:
    return DokkanDBCache.is_tur_or_lr(raw_card)


def _export_demo_box_from_file(path: Path, *, map_demo_id: bool) -> DemoBoxPayload:
    owned_ids: set[int] = set()
    potential_map: dict[str, int] = {}
    data = _load_json(path)
    if isinstance(data, dict):
        for raw in cast("list[Any]", cast("dict[str, Any]", data).get("cards") or []):
            if not isinstance(raw, dict):
                continue
            raw_card = cast("dict[str, Any]", raw)
            raw_id = int(raw_card.get("id") or raw_card.get("card_id") or 0)
            if raw_id <= 0:
                continue
            cid = (
                _DEMO_CARD_ID_MAP.get(raw_id, raw_id)
                if map_demo_id and raw_id < _MIN_REAL_CARD_ID
                else raw_id
            )
            owned_ids.add(cid)
            potential_map[str(cid)] = int(raw_card.get("potential_percent") or 55)
    return {"ownedIds": sorted(owned_ids), "excludedIds": [], "potentialMap": potential_map}


def export_cards(
    *, source: ExportSource = "fixtures", cache_dir: Path | None = None
) -> tuple[list[WebCard], DemoBoxPayload]:
    """Exports normalized cards and demo box payload for the chosen source."""
    if source == "fixtures":
        cards_by_id: dict[int, WebCard] = {}
        data = _load_json(USER_BOX_FIXTURE_PATH)
        if isinstance(data, dict):
            for raw in cast("list[Any]", cast("dict[str, Any]", data).get("cards") or []):
                if isinstance(raw, dict) and (
                    norm := _normalize_raw_card(
                        cast("dict[str, Any]", raw), link_map={}, cat_map={}, map_demo_id=True
                    )
                ):
                    cards_by_id[norm["id"]] = norm
        return sorted(
            cards_by_id.values(), key=lambda c: (-c["score"], -c["id"])
        ), _export_demo_box_from_file(USER_BOX_FIXTURE_PATH, map_demo_id=True)

    resolved_cache = cache_dir or Path(AppPaths.get_cache_dir())
    link_map, cat_map = _load_id_name_maps(resolved_cache)
    raw_by_id: dict[int, dict[str, Any]] = {}
    stats_by_id: dict[int, dict[str, Any]] = {}

    for fname in ("catalog_index.json", "dokkandb_cards_catalog_glb.json", "dokkandb_catalog.json"):
        payload = _load_json(resolved_cache / fname)
        items = (
            payload
            if isinstance(payload, list)
            else (
                cast("dict[str, Any]", payload).get("cards") if isinstance(payload, dict) else None
            )
        )
        if isinstance(items, list):
            for item in cast("list[Any]", items):
                if (
                    isinstance(item, dict)
                    and (cid := int(cast("dict[str, Any]", item).get("id") or 0)) > 0
                    and _is_playable_ur_lr(cast("dict[str, Any]", item))
                ):
                    raw_by_id.setdefault(cid, dict(cast("dict[str, Any]", item)))

    has_catalog_index = bool(raw_by_id)
    cards_dir = resolved_cache / "cards"
    if cards_dir.is_dir():
        for fp in sorted(cards_dir.glob("card_stats_*.json")):
            if (
                isinstance((st := _load_json(fp)), dict)
                and (cid := int(cast("dict[str, Any]", st).get("card_id") or 0)) > 0
            ):
                stats_by_id[cid] = cast("dict[str, Any]", st)
        for fp in sorted(cards_dir.glob("card_*.json")):
            if fp.name.startswith("card_stats_") or not isinstance((det := _load_json(fp)), dict):
                continue
            name_parts = fp.stem.split("_")
            if len(name_parts) >= 2 and name_parts[1].isdigit():
                file_cid = int(name_parts[1])
                if not (_MIN_REAL_CARD_ID <= file_cid < 4_000_000):
                    continue
            else:
                file_cid = 0
            d_card = cast("dict[str, Any]", det)
            cid = int(d_card.get("id") or 0)
            if file_cid and cid != file_cid:
                continue
            if has_catalog_index and cid not in raw_by_id:
                continue
            if _MIN_REAL_CARD_ID <= cid < 4_000_000:
                if not _is_playable_ur_lr(d_card):
                    raw_by_id.pop(cid, None)
                    continue
                merged = dict(raw_by_id.get(cid, {}))
                catalog_open_at = str(merged.get("open_at") or "")
                merged.update({k: v for k, v in d_card.items() if v is not None})
                detail_open_at = str(merged.get("open_at") or "")
                if catalog_open_at and catalog_open_at > detail_open_at:
                    merged["open_at"] = catalog_open_at
                raw_by_id[cid] = merged

    local_box_path = Path(AppPaths.get_user_box_path())
    if local_box_path.is_file():
        box_data = _load_json(local_box_path)
        if isinstance(box_data, dict):
            for raw in cast("list[Any]", cast("dict[str, Any]", box_data).get("cards") or []):
                if (
                    isinstance(raw, dict)
                    and (
                        cid := int(
                            cast("dict[str, Any]", raw).get("id")
                            or cast("dict[str, Any]", raw).get("card_id")
                            or 0
                        )
                    )
                    > 0
                ):
                    merged = dict(raw_by_id.get(cid, {}))
                    for k, v in cast("dict[str, Any]", raw).items():
                        if v is not None and not merged.get(k):
                            merged[k] = v
                    raw_by_id[cid] = merged
        demo_box = _export_demo_box_from_file(local_box_path, map_demo_id=False)
    else:
        demo_box = _export_demo_box_from_file(USER_BOX_FIXTURE_PATH, map_demo_id=True)

    if not raw_by_id:
        return export_cards(source="fixtures")

    now_iso = _current_utc_iso()
    cards = [
        norm
        for cid, raw_card in raw_by_id.items()
        if _is_playable_ur_lr(raw_card)
        and _is_live_card(raw_card, now_iso)
        and (
            norm := _normalize_raw_card(
                raw_card, link_map=link_map, cat_map=cat_map, card_stats=stats_by_id.get(cid)
            )
        )
        is not None
    ]
    cards.sort(
        key=lambda c: (
            _effective_live_sort_date(raw_by_id.get(c["id"], {}), now_iso),
            c["id"],
        ),
        reverse=True,
    )
    return cards, demo_box


def merge_events_preserving_existing(
    new_events: list[WebEvent],
    existing_events: list[WebEvent],
) -> list[WebEvent]:
    """Preserves previously exported stages, missions, and bundles when live sync misses details."""
    if not new_events:
        return list(existing_events)
    old_by_id = {str(ev["id"]): ev for ev in existing_events if ev.get("id")}
    merged: list[WebEvent] = []
    for ev in new_events:
        old = old_by_id.get(str(ev["id"]))
        if old is None:
            merged.append(ev)
            continue
        item: dict[str, Any] = dict(ev)
        old_stages = old.get("stages")
        if not item.get("stages") and isinstance(old_stages, list) and old_stages:
            item["stages"] = old_stages
            if old.get("stage"):
                item["stage"] = old["stage"]
            if not item.get("phases") and old.get("phases"):
                item["phases"] = old["phases"]
            if not item.get("gimmicks") and old.get("gimmicks"):
                item["gimmicks"] = old["gimmicks"]
            if not item.get("stamina") and old.get("stamina"):
                item["stamina"] = old["stamina"]
        raw_new_m = item.get("missions")
        new_missions = cast("list[Any]", raw_new_m) if isinstance(raw_new_m, list) else []
        old_missions = old["missions"]
        if len(new_missions) <= 4 and len(old_missions) > len(new_missions):
            item["missions"] = old_missions
            if old.get("bundles"):
                item["bundles"] = old["bundles"]
        merged.append(cast("WebEvent", item))
    return merged


def _load_existing_bundle_list(path: Path, key: str) -> list[dict[str, Any]]:
    raw = _load_json(path)
    if not isinstance(raw, dict):
        return []
    items = cast("dict[str, Any]", raw).get(key)
    if not isinstance(items, list):
        return []
    return [cast("dict[str, Any]", x) for x in cast("list[Any]", items) if isinstance(x, dict)]


def _write_github_output(key: str, value: str) -> None:
    import os

    out_path = os.environ.get("GITHUB_OUTPUT", "").strip()
    if not out_path:
        return
    with Path(out_path).open("a", encoding="utf-8") as fh:
        fh.write(f"{key}={value}\n")


def check_live_updates(
    *,
    cache_dir: Path,
    web_data_dir: Path = WEB_DATA_DIR,
    client: DokkanDBClient | None = None,
) -> tuple[bool, int, int]:
    """Checks DokkanDB with lightweight calls for newly live cards or challenge events."""
    active_client = client if client is not None else DokkanDBClient(cache_dir=str(cache_dir))
    now_iso = _current_utc_iso()
    existing_events = _load_existing_bundle_list(web_data_dir / "events.json", "events")
    existing_cards = _load_existing_bundle_list(web_data_dir / "cards.json", "cards")
    existing_event_ids = {str(e.get("id") or "") for e in existing_events if e.get("id")}
    existing_card_ids = {
        int(c["id"]) for c in existing_cards if isinstance(c.get("id"), int) and int(c["id"]) > 0
    }

    try:
        raw_catalog = active_client.get_cards_catalog(force_refresh=True)
        raw_events = active_client.get_events(force_refresh=True)
        active_client.get_area_tabs(force_refresh=True)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        sys.stderr.write(f"[warn] Live update check failed: {exc}\n")
        return False, 0, 0

    live_cards = active_client.cache.build_playable_index(raw_catalog)
    cards_dir = cache_dir / "cards"
    new_card_ids: set[int] = set()
    for raw in live_cards:
        if not _is_live_card(raw, now_iso):
            continue
        cid = int(raw.get("id") or raw.get("card_id") or 0)
        if cid <= 0 or cid in existing_card_ids:
            continue
        # Skip candidates already hydrated in cache that export_cards() filters out (e.g. lv_max < 120 URs).
        cached_detail = _load_json(cards_dir / f"card_{cid}.json")
        if isinstance(cached_detail, dict) and not _is_playable_ur_lr(
            cast("dict[str, Any]", cached_detail)
        ):
            continue
        new_card_ids.add(cid)

    challenge_cats = _load_challenge_category_ids(cache_dir)
    new_event_ids = {
        f"ev_{int(raw['id'])}"
        for raw in raw_events
        if raw.get("category") in challenge_cats
        and _is_active_challenge_event(raw, now_iso)
        and "dummy_image.png" not in str(raw.get("banner_image_path") or "")
        and raw.get("id") is not None
        and f"ev_{int(raw['id'])}" not in existing_event_ids
    }

    has_updates = bool(new_card_ids or new_event_ids)
    return has_updates, len(new_card_ids), len(new_event_ids)


def _sync_live_data(cache_dir: Path) -> None:
    """Best-effort live sync via DokkanDBClient + DokkanSyncer with rate-limit fallback."""
    client = DokkanDBClient(cache_dir=str(cache_dir))
    syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)
    try:
        client.get_links()
        client.get_categories()
        client.get_area_tabs()
        syncer.sync_catalog(rarities=(4, 5))
        # Hydrate card details for non-EZA URs lacking awakening_data so lv_max >= 120 is exact.
        raw_cat = client.get_cards_catalog()
        cards_dir = cache_dir / "cards"
        for item in raw_cat:
            if client.get_rate_limit_cooldown() > 0:
                break
            cid = int(item.get("id") or 0)
            if (
                not (_MIN_REAL_CARD_ID <= cid < 2_000_000)
                or str(item.get("rarity") or "").strip().upper() not in {"UR", "4"}
                or int(item.get("optimal_awakening_step") or 0) > 0
                or item.get("awakening_data")
            ):
                continue
            if not (cards_dir / f"card_{cid}_glb.json").is_file():
                client.get_card(cid)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        sys.stderr.write(f"[warn] Live metadata/catalog sync degraded to cache: {exc}\n")

    try:
        client.get_events(force_refresh=True)
        challenge_events = client.get_challenge_events(active_only=False)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        sys.stderr.write(f"[warn] Live challenge events fetch failed, using cache: {exc}\n")
        return

    details_fetched = stages_fetched = 0
    for ev in challenge_events:
        if client.get_rate_limit_cooldown() > 0:
            sys.stderr.write("[warn] Rate limit active; falling back to local cache.\n")
            break
        ev_id = int(ev.get("id") or 0)
        if ev_id <= 0:
            continue
        detail_path = cache_dir / f"dokkandb_event_details_{ev_id}_glb.json"
        if not detail_path.is_file() and details_fetched < _MAX_LIVE_EVENT_DETAILS:
            detail = client.get_event_details(ev_id)
            details_fetched += 1
        else:
            detail = _load_json(detail_path)
        if not isinstance(detail, dict) or stages_fetched >= _MAX_LIVE_STAGE_STATS:
            continue
        quests = cast("list[Any]", cast("dict[str, Any]", detail).get("quests") or [])
        if not quests or not isinstance(quests[-1], dict):
            continue
        raw_stages = cast("list[Any]", cast("dict[str, Any]", quests[-1]).get("stages") or [])
        if not raw_stages or not isinstance(raw_stages[-1], dict):
            continue
        st_id = int(cast("dict[str, Any]", raw_stages[-1]).get("stage_id") or 0)
        if st_id > 0 and not (cache_dir / f"dokkandb_stage_stats_{st_id}_glb.json").is_file():
            with contextlib.suppress(OSError, ValueError, TypeError, RuntimeError):
                client.get_stage_boss_info(ev_id, st_id)
            stages_fetched += 1


def _resolve_source(
    requested: ExportSource, legacy_cache_flag: bool, cache_dir: Path
) -> ExportSource:
    if requested != "auto":
        return requested
    if legacy_cache_flag or (cache_dir / "catalog_index.json").is_file():
        return "cache"
    return "fixtures"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export static JSON bundles into web/data/.")
    parser.add_argument(
        "--source",
        choices=("auto", "cache", "live", "fixtures"),
        default="auto",
        help="Data source mode (default: auto).",
    )
    parser.add_argument(
        "--include-local-cache",
        action="store_true",
        default=False,
        help="Deprecated alias for --source cache.",
    )
    parser.add_argument(
        "--from-cache",
        action="store_true",
        default=False,
        help="Deprecated alias for --source cache.",
    )
    parser.add_argument(
        "--check-updates",
        action="store_true",
        default=False,
        help="Check DokkanDB for newly live cards or events without exporting.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Runs the static web data export and writes compact JSON bundles."""
    args = _parse_args([] if argv is None else argv)
    cache_dir = Path(AppPaths.get_cache_dir())
    if args.check_updates:
        has_updates, new_cards, new_events = check_live_updates(
            cache_dir=cache_dir, web_data_dir=WEB_DATA_DIR
        )
        flag = "true" if has_updates else "false"
        _write_github_output("updates_found", flag)
        _write_github_output("new_cards", str(new_cards))
        _write_github_output("new_events", str(new_events))
        sys.stdout.write(f"UPDATES_FOUND={flag} new_cards={new_cards} new_events={new_events}\n")
        return 0

    source = _resolve_source(
        cast("ExportSource", args.source),
        bool(args.include_local_cache or args.from_cache),
        cache_dir,
    )
    if source == "live":
        _sync_live_data(cache_dir)

    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    events = export_events(source=source, cache_dir=cache_dir)
    cards, demo_box = export_cards(source=source, cache_dir=cache_dir)
    if source in ("live", "cache"):
        existing_events = cast(
            "list[WebEvent]", _load_existing_bundle_list(WEB_DATA_DIR / "events.json", "events")
        )
        if existing_events:
            events = merge_events_preserving_existing(events, existing_events)
        existing_cards = _load_existing_bundle_list(WEB_DATA_DIR / "cards.json", "cards")
        if (
            source == "live"
            and len(existing_cards) >= 100
            and len(cards) < len(existing_cards) // 2
        ):
            sys.stderr.write(
                f"[error] Refusing to shrink cards.json from {len(existing_cards)} to {len(cards)} cards.\n"
            )
            return 1
    _write_compact_json(WEB_DATA_DIR / "events.json", {"events": events})
    _write_compact_json(WEB_DATA_DIR / "cards.json", {"cards": cards})
    _write_compact_json(WEB_DATA_DIR / "demo_box.json", demo_box)
    sys.stdout.write(
        f"[{source}] Exported {len(events)} events, {len(cards)} cards, and {len(demo_box['ownedIds'])} demo box entries to {WEB_DATA_DIR}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
