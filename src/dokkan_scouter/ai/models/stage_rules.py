"""Per-stage team-formation restrictions and tactical mechanics models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

from dokkan_scouter.ai.models._coerce import (
    safe_bool as _safe_bool,
)
from dokkan_scouter.ai.models._coerce import (
    safe_int as _safe_int,
)
from dokkan_scouter.ai.models._coerce import (
    safe_str as _safe_str,
)

_TYPE_NAMES: dict[int, str] = {0: "AGL", 1: "TEQ", 2: "INT", 3: "STR", 4: "PHY"}


def _int_list(val: object) -> list[int]:
    if not isinstance(val, (list, tuple, set)):
        return []
    out: list[int] = []
    for item in cast("list[object] | tuple[object, ...] | set[object]", val):
        parsed = _safe_int(item, 0)
        if parsed > 0:
            out.append(parsed)
    return out


def _str_list(val: object) -> list[str]:
    if not isinstance(val, (list, tuple, set)):
        return []
    out: list[str] = []
    for item in cast("list[object] | tuple[object, ...] | set[object]", val):
        s = _safe_str(item, "").strip()
        if s:
            out.append(s)
    return out


def infer_stage_number(stage_id: int, event_id: int, stage_name: str = "") -> int | None:
    """Infers 1-based stage number from DokkanDB stage_id/event_id or stage_name."""
    if event_id > 0 and stage_id > 0:
        ev_str = str(event_id)
        st_str = str(stage_id)
        if st_str.startswith(ev_str) and len(st_str) > len(ev_str) + 1:
            middle = st_str[len(ev_str) : -1]
            if middle.isdigit():
                num = int(middle)
                if num > 0:
                    return num
    if stage_name:
        lower = stage_name.lower()
        marker = "stage "
        idx = lower.find(marker)
        if idx >= 0:
            rest = lower[idx + len(marker) :].lstrip()
            digits = ""
            for ch in rest:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            if digits:
                return int(digits)
    return None


@dataclass(slots=True)
class StageRestrictions:
    """Active team-formation and character eligibility rules parsed from event news."""

    banned_card_ids: list[int] = field(default_factory=list[int])
    allowed_card_ids: list[int] = field(default_factory=list[int])
    required_card_ids: list[int] = field(default_factory=list[int])
    f2p_only: bool = False
    eza_only: bool = False
    required_class: str | None = None
    required_element: int | None = None
    required_categories: list[str] = field(default_factory=list[str])
    allowed_rarities: list[int] = field(default_factory=list[int])
    no_same_name: bool = False
    source_announcement_id: int | None = None
    summary_notes: list[str] = field(default_factory=list[str])

    @property
    def is_empty(self) -> bool:
        return not (
            self.banned_card_ids
            or self.allowed_card_ids
            or self.required_card_ids
            or self.f2p_only
            or self.eza_only
            or self.required_class
            or self.required_element is not None
            or self.required_categories
            or self.allowed_rarities
            or self.no_same_name
        )

    @property
    def has_active_rules(self) -> bool:
        return not self.is_empty

    def describe(self) -> list[str]:
        """Returns concise human-readable summaries of all active restriction rules."""
        lines: list[str] = []
        if self.banned_card_ids:
            lines.append(f"Banned characters: {len(self.banned_card_ids)} card(s) excluded")
        if self.allowed_card_ids:
            lines.append(f"Eligible roster whitelist: {len(self.allowed_card_ids)} card(s) only")
        if self.required_card_ids:
            ids_preview = ", ".join(str(cid) for cid in self.required_card_ids[:5])
            lines.append(f"Required on team: card ID(s) {ids_preview}")
        if self.f2p_only:
            lines.append("F2P / Event-recruited characters only")
        if self.eza_only:
            lines.append("Extreme Z-Awakened (EZA/SEZA) characters only")
        if self.required_class:
            lines.append(f"{self.required_class} Class characters only")
        if self.required_element is not None:
            el_name = _TYPE_NAMES.get(self.required_element % 10, str(self.required_element))
            lines.append(f"{el_name} Type characters only")
        if self.required_categories:
            lines.append(f"Required Category: {', '.join(self.required_categories)}")
        if self.allowed_rarities:
            rarity_map = {2: "SR", 3: "SSR", 4: "UR", 5: "LR"}
            labels = [rarity_map.get(r, str(r)) for r in self.allowed_rarities]
            lines.append(f"Allowed Rarity: {', '.join(labels)}")
        if self.no_same_name:
            lines.append("No same-name characters allowed")
        return lines

    def to_dict(self) -> dict[str, Any]:
        return {
            "banned_card_ids": list(self.banned_card_ids),
            "allowed_card_ids": list(self.allowed_card_ids),
            "required_card_ids": list(self.required_card_ids),
            "f2p_only": self.f2p_only,
            "eza_only": self.eza_only,
            "required_class": self.required_class,
            "required_element": self.required_element,
            "required_categories": list(self.required_categories),
            "allowed_rarities": list(self.allowed_rarities),
            "no_same_name": self.no_same_name,
            "source_announcement_id": self.source_announcement_id,
            "summary_notes": list(self.summary_notes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | Any) -> StageRestrictions:
        if isinstance(data, cls):
            return data
        if not isinstance(data, dict):
            return cls()
        d = cast("dict[str, Any]", data)
        raw_class = _safe_str(d.get("required_class"), "").strip()
        raw_elem = d.get("required_element")
        raw_ann = d.get("source_announcement_id")
        return cls(
            banned_card_ids=_int_list(d.get("banned_card_ids")),
            allowed_card_ids=_int_list(d.get("allowed_card_ids")),
            required_card_ids=_int_list(d.get("required_card_ids")),
            f2p_only=_safe_bool(d.get("f2p_only"), False),
            eza_only=_safe_bool(d.get("eza_only"), False),
            required_class=raw_class or None,
            required_element=_safe_int(raw_elem, 0) if raw_elem is not None else None,
            required_categories=_str_list(d.get("required_categories")),
            allowed_rarities=_int_list(d.get("allowed_rarities")),
            no_same_name=_safe_bool(d.get("no_same_name"), False),
            source_announcement_id=_safe_int(raw_ann, 0) if raw_ann is not None else None,
            summary_notes=_str_list(d.get("summary_notes")),
        )


@dataclass(slots=True)
class StageMechanics:
    """Per-stage tactical mechanics, SA-type interactions, and item overrides parsed from news."""

    requires_rainbow_ki: bool = False
    requires_ki_spheres: bool = False
    ki_drain_or_super_check: bool = False
    required_sa_types: list[str] = field(default_factory=list[str])
    nullified_sa_types: list[str] = field(default_factory=list[str])
    charge_or_turn_limit: bool = False
    damage_threshold_zero: bool = False
    counter_character_names: list[str] = field(default_factory=list[str])
    recommends_stun: bool = False
    recommends_seal: bool = False
    recommends_dodge: bool = False
    recommends_atk_def_down: bool = False
    manual_play_warnings: list[str] = field(default_factory=list[str])
    max_item_slots_override: int | None = None
    allow_support_memory_override: bool | None = None
    source_announcement_id: int | None = None
    summary_notes: list[str] = field(default_factory=list[str])

    @property
    def has_active_mechanics(self) -> bool:
        return bool(
            self.requires_rainbow_ki
            or self.requires_ki_spheres
            or self.ki_drain_or_super_check
            or self.required_sa_types
            or self.nullified_sa_types
            or self.charge_or_turn_limit
            or self.damage_threshold_zero
            or self.counter_character_names
            or self.recommends_stun
            or self.recommends_seal
            or self.recommends_dodge
            or self.recommends_atk_def_down
            or self.manual_play_warnings
            or self.max_item_slots_override is not None
            or self.allow_support_memory_override is not None
        )

    def describe(self) -> list[str]:
        """Returns concise human-readable tactical bullets for the parsed stage mechanics."""
        lines: list[str] = []
        if self.requires_rainbow_ki:
            lines.append("Rainbow Ki Spheres gauge/KO check (bring Rainbow Orb Changers)")
        if self.requires_ki_spheres:
            lines.append("Ki Sphere gauge / DR-down mechanic (bring Orb Changers)")
        if self.ki_drain_or_super_check:
            lines.append(
                "Ki drain / Super Attack count check (prioritize self-sufficient Ki & Additionals)"
            )
        if self.required_sa_types:
            lines.append(f"Favors {', '.join(self.required_sa_types)} Super Attacks")
        if self.nullified_sa_types:
            lines.append(f"Boss nullifies {', '.join(self.nullified_sa_types)} Super Attacks")
        if self.charge_or_turn_limit:
            lines.append("Strict turn/charge DPS limit (prioritize Turn-1 damage & Crits)")
        if self.damage_threshold_zero:
            lines.append("Minimum damage threshold (hits below threshold deal 0 damage)")
        if self.counter_character_names:
            lines.append(
                f"Counter / advantage character(s): {', '.join(self.counter_character_names)}"
            )
        tactics: list[str] = []
        if self.recommends_dodge:
            tactics.append("Dodge")
        if self.recommends_stun:
            tactics.append("Stun")
        if self.recommends_seal:
            tactics.append("SA Seal")
        if self.recommends_atk_def_down:
            tactics.append("ATK/DEF Down")
        if tactics:
            lines.append(f"Effective tactics: {', '.join(tactics)}")
        if self.max_item_slots_override is not None:
            if self.max_item_slots_override == 0:
                lines.append("Support Items: Not allowed")
            else:
                lines.append(f"Support Items: Max {self.max_item_slots_override} type(s)")
        if self.allow_support_memory_override is False:
            lines.append("Support Memories: Not allowed")
        lines.extend(f"Manual tactic: {warn}" for warn in self.manual_play_warnings)
        return lines

    def to_dict(self) -> dict[str, Any]:
        return {
            "requires_rainbow_ki": self.requires_rainbow_ki,
            "requires_ki_spheres": self.requires_ki_spheres,
            "ki_drain_or_super_check": self.ki_drain_or_super_check,
            "required_sa_types": list(self.required_sa_types),
            "nullified_sa_types": list(self.nullified_sa_types),
            "charge_or_turn_limit": self.charge_or_turn_limit,
            "damage_threshold_zero": self.damage_threshold_zero,
            "counter_character_names": list(self.counter_character_names),
            "recommends_stun": self.recommends_stun,
            "recommends_seal": self.recommends_seal,
            "recommends_dodge": self.recommends_dodge,
            "recommends_atk_def_down": self.recommends_atk_def_down,
            "manual_play_warnings": list(self.manual_play_warnings),
            "max_item_slots_override": self.max_item_slots_override,
            "allow_support_memory_override": self.allow_support_memory_override,
            "source_announcement_id": self.source_announcement_id,
            "summary_notes": list(self.summary_notes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | Any) -> StageMechanics:
        if isinstance(data, cls):
            return data
        if not isinstance(data, dict):
            return cls()
        d = cast("dict[str, Any]", data)
        raw_items = d.get("max_item_slots_override")
        raw_mem = d.get("allow_support_memory_override")
        raw_ann = d.get("source_announcement_id")
        return cls(
            requires_rainbow_ki=_safe_bool(d.get("requires_rainbow_ki"), False),
            requires_ki_spheres=_safe_bool(d.get("requires_ki_spheres"), False),
            ki_drain_or_super_check=_safe_bool(d.get("ki_drain_or_super_check"), False),
            required_sa_types=_str_list(d.get("required_sa_types")),
            nullified_sa_types=_str_list(d.get("nullified_sa_types")),
            charge_or_turn_limit=_safe_bool(d.get("charge_or_turn_limit"), False),
            damage_threshold_zero=_safe_bool(d.get("damage_threshold_zero"), False),
            counter_character_names=_str_list(d.get("counter_character_names")),
            recommends_stun=_safe_bool(d.get("recommends_stun"), False),
            recommends_seal=_safe_bool(d.get("recommends_seal"), False),
            recommends_dodge=_safe_bool(d.get("recommends_dodge"), False),
            recommends_atk_def_down=_safe_bool(d.get("recommends_atk_def_down"), False),
            manual_play_warnings=_str_list(d.get("manual_play_warnings")),
            max_item_slots_override=_safe_int(raw_items, 0) if raw_items is not None else None,
            allow_support_memory_override=bool(raw_mem) if raw_mem is not None else None,
            source_announcement_id=_safe_int(raw_ann, 0) if raw_ann is not None else None,
            summary_notes=_str_list(d.get("summary_notes")),
        )


__all__ = [
    "StageMechanics",
    "StageRestrictions",
    "infer_stage_number",
]
