"""Canonical persistence layer for ``user_box.json``."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter.ai.models.art_variants import (
    get_canonical_card_id,
    is_art_variant,
)
from dokkan_scouter.ai.models.card_models import DokkanCard, snap_potential_percentage
from dokkan_scouter.core.system_tools import AppPaths, atomic_write_json

if TYPE_CHECKING:
    from collections.abc import Callable

type BoxEnrichFn = Callable[[Any, list[dict[str, Any]]], list[dict[str, Any]]]

logger = logging.getLogger(__name__)


def resolve_box_path(preferred_path: str | None = None) -> str:
    """Resolves canonical user box path (``AppPaths.get_user_box_path()`` unless overridden)."""
    return preferred_path or AppPaths.get_user_box_path()


def load_user_box_data(path: str | None = None) -> dict[str, Any]:
    """Loads a user box JSON file and validates its structure.

    Raises ValueError/TypeError/OSError if the file is unreadable, corrupted, or malformed.
    """
    target_path = resolve_box_path(path)
    with open(target_path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Corrupted JSON in box file {target_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise TypeError(
            f"Corrupted box file {target_path}: expected JSON object, got {type(data).__name__}."
        )
    data_dict = cast("dict[str, Any]", data)
    if not isinstance(data_dict.get("cards"), list):
        raise TypeError(f"Corrupted box file {target_path}: 'cards' must be a list.")
    return data_dict


def get_user_box_card_ids(path: str | None = None) -> list[int]:
    """Reads player-owned card IDs from ``user_box.json`` if available."""
    target_path = resolve_box_path(path)
    if not os.path.exists(target_path):
        return []
    try:
        data = load_user_box_data(target_path)
        cards = cast("list[Any]", data.get("cards", []))
        return [
            int(cast("dict[str, Any]", item)["id"])
            for item in cards
            if isinstance(item, dict) and "id" in item
        ]
    except (OSError, ValueError, TypeError) as e:
        logger.warning("Error reading user box file %s: %s", target_path, e)
        return []


def _normalize_box_potential(raw_pct: Any, *, is_rainbow: bool = False) -> int:
    """Snaps Hidden Potential to selectable milestones (55, 69, 79, 90, 100)."""
    if is_rainbow:
        return 100
    snapped = snap_potential_percentage(raw_pct)
    return max(snapped, 55)


def load_existing_box(output_file: str | None = None) -> dict[int, dict[str, Any]]:
    """Loads previously scanned cards plus sibling ``ownership.json`` owned cards."""
    target_path = resolve_box_path(output_file)
    cards: dict[int, dict[str, Any]] = {}
    if os.path.exists(target_path):
        data = load_user_box_data(target_path)
        for raw_item in cast("list[Any]", data.get("cards", [])):
            if isinstance(raw_item, dict) and "id" in raw_item:
                item = cast("dict[str, Any]", raw_item)
                cards[int(item["id"])] = item
        logger.info("Loaded %d existing cards from %s", len(cards), target_path)

    sibling_ownership = os.path.join(
        os.path.dirname(os.path.abspath(target_path)), "ownership.json"
    )
    if os.path.exists(sibling_ownership):
        from dokkan_scouter.core.storage.ownership_store import OwnershipStore

        store = OwnershipStore(path=sibling_ownership)
        added = 0
        for cid in sorted(store.owned_ids):
            override = store.get_potential(cid)
            if cid not in cards:
                pct = _normalize_box_potential(override)
                cards[cid] = {
                    "id": cid,
                    "copies": 1,
                    "subname": "",
                    "potential_percent": pct,
                    "is_rainbow": pct >= 100,
                    "leader_skill": "",
                    "super_attack": "",
                    "categories": [],
                }
                added += 1
            elif override is not None:
                pct = _normalize_box_potential(override)
                cards[cid]["potential_percent"] = pct
                cards[cid]["is_rainbow"] = pct >= 100
        if added:
            logger.info("Merged %d owned cards from %s into box state", added, sibling_ownership)
    return cards


def save_box_payload(output_file: str | os.PathLike[str], payload: dict[str, Any]) -> None:
    """Atomically persists a pre-built ``user_box.json`` payload dictionary."""
    atomic_write_json(output_file, payload)


def update_card_potential(
    card_id: int,
    potential_percent: int,
    path: str | None = None,
) -> dict[str, Any]:
    """Updates Hidden Potential (snapped to 55/69/79/90/100) for a card in ``user_box.json``."""
    target_path = resolve_box_path(path)
    data = load_user_box_data(target_path)
    cid = int(card_id)
    snapped = _normalize_box_potential(potential_percent)
    cards = cast("list[Any]", data.get("cards", []))
    matched: dict[str, Any] | None = None
    for raw_item in cards:
        if not isinstance(raw_item, dict):
            continue
        item = cast("dict[str, Any]", raw_item)
        item_id = int(item.get("id", item.get("card_id", 0)) or 0)
        if item_id == cid:
            item["potential_percent"] = snapped
            item["is_rainbow"] = snapped >= 100
            matched = item
    if matched is None:
        raise KeyError(f"Card #{cid} not found in {target_path}")
    data["updated_at"] = datetime.now(UTC).isoformat()
    save_box_payload(target_path, data)
    return matched


def sync_owned_cards_into_box(
    card_entries: list[dict[str, Any]],
    path: str | None = None,
) -> int:
    """Merges owned card dicts into ``user_box.json`` without overwriting scan metadata."""
    target_path = resolve_box_path(path)
    data: dict[str, Any] = (
        load_user_box_data(target_path) if os.path.exists(target_path) else {"cards": []}
    )
    cards_by_id: dict[int, dict[str, Any]] = {}
    for raw_item in cast("list[Any]", data.get("cards", [])):
        if isinstance(raw_item, dict):
            item = cast("dict[str, Any]", raw_item)
            cid = int(item.get("id", item.get("card_id", 0)) or 0)
            if cid > 0:
                cards_by_id[cid] = item

    for entry in card_entries:
        cid = int(entry.get("id", entry.get("card_id", 0)) or 0)
        if cid <= 0:
            continue
        if cid in cards_by_id:
            if "potential_percent" in entry or "is_rainbow" in entry:
                pct = _normalize_box_potential(
                    entry.get("potential_percent"),
                    is_rainbow=bool(entry.get("is_rainbow", False)),
                )
                cards_by_id[cid]["potential_percent"] = pct
                cards_by_id[cid]["is_rainbow"] = pct >= 100
        else:
            merged = dict(entry)
            merged["id"] = cid
            pct = _normalize_box_potential(
                merged.get("potential_percent"),
                is_rainbow=bool(merged.get("is_rainbow", False)),
            )
            merged["potential_percent"] = pct
            merged["is_rainbow"] = pct >= 100
            merged.setdefault("copies", 1)
            merged.setdefault("subname", "")
            merged.setdefault("leader_skill", "")
            merged.setdefault("super_attack", "")
            merged.setdefault("categories", [])
            cards_by_id[cid] = merged

    card_list = list(cards_by_id.values())
    total_instances = sum(int(c.get("copies", 1)) for c in card_list)
    payload = {
        "updated_at": datetime.now(UTC).isoformat(),
        "total_cards": total_instances,
        "unique_cards": len(card_list),
        "cards": card_list,
    }
    save_box_payload(target_path, payload)
    return len(card_list)


def save_box(
    output_file: str,
    scanned_cards: dict[int, dict[str, Any]],
    dokkandb: Any = None,
    enrich: bool = True,
    enrich_fn: BoxEnrichFn | None = None,
) -> None:
    """Persists discovered cards to ``output_file``, optionally enriching with ``enrich_fn``."""
    card_list = list(scanned_cards.values())
    if enrich and dokkandb and enrich_fn is not None:
        try:
            card_list = enrich_fn(dokkandb, card_list)
            for ec in card_list:
                cid = int(ec.get("id") or 0)
                if cid and cid in scanned_cards:
                    orig = scanned_cards[cid]
                    ec["copies"] = orig.get("copies", 1)
                    ec["swipe_page"] = orig.get("swipe_page", 0)
                    ec["grid_slot"] = orig.get("grid_slot", 0)
                    ec["subname"] = orig.get("subname") or ec.get("subname", "")
                    ec["is_rainbow"] = orig.get("is_rainbow", False)
                    ec["is_eza"] = orig.get("is_eza", False)
                    ec["is_seza"] = orig.get("is_seza", False)
                    ec["potential_percent"] = orig.get("potential_percent", 0)
                    ec["canonical_id"] = orig.get("canonical_id", get_canonical_card_id(cid))
                    ec["is_art_variant"] = orig.get("is_art_variant", is_art_variant(cid))
                    if "scanned_at" in orig:
                        ec["scanned_at"] = orig["scanned_at"]
                    ec.setdefault("leader_skill", orig.get("leader_skill", ""))
                    ec.setdefault("super_attack", orig.get("super_attack", ""))
                    ec.setdefault("categories", orig.get("categories", []))
                    for k in (
                        "leader_spec",
                        "passive_tags",
                        "sa_tags",
                        "link_ids",
                        "category_ids",
                        "links",
                        "categories",
                        "leader_skill",
                        "super_attack",
                        "best_in_box_partners",
                    ):
                        if k not in ec and k in orig:
                            ec[k] = orig[k]
                    scanned_cards[cid] = ec
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            logger.warning("Error enriching box with DokkanDB: %s", exc)

    # Ensure base contract guarantees on all card dictionaries in card_list
    for c in card_list:
        c.setdefault("subname", "")
        c.setdefault("is_rainbow", False)
        c.setdefault("leader_skill", "")
        c.setdefault("super_attack", "")
        c.setdefault("categories", [])

    total_instances = sum(int(c.get("copies", 1)) for c in scanned_cards.values())
    payload = {
        "updated_at": datetime.now(UTC).isoformat(),
        "total_cards": total_instances,
        "unique_cards": len(scanned_cards),
        "cards": card_list,
    }
    save_box_payload(output_file, payload)


def load_user_box(box_path: str | None = None) -> list[DokkanCard]:
    """Loads and parses ``user_box.json`` into ``DokkanCard`` objects."""
    from dokkan_scouter.core.catalogs.syncer import DokkanSyncer

    target_path = resolve_box_path(box_path)
    if not os.path.exists(target_path):
        raise FileNotFoundError(
            f"Box file {target_path} not found. Run a box scan first or check your box path."
        )

    data_dict = load_user_box_data(target_path)
    card_dicts: list[Any] = data_dict.get("cards", [])
    syncer = DokkanSyncer()

    cards: list[DokkanCard] = []
    for c in card_dicts:
        if not isinstance(c, dict):
            continue
        c_dict = cast("dict[str, Any]", c)
        try:
            cards.append(DokkanCard.from_dict(c_dict))
        except (ValueError, TypeError, KeyError, AttributeError):
            try:
                cards.append(syncer.build_dokkan_card(c_dict))
            except (ValueError, TypeError, KeyError, AttributeError) as inner_e:
                logger.debug("Failed parsing card %s: %s", c_dict.get("id"), inner_e)

    if not cards:
        raise ValueError(
            f"Box file {target_path} contains 0 valid cards. Run a box scan or check the file."
        )

    logger.info("Loaded %d cards from %s", len(cards), target_path)
    return cards


__all__ = [
    "BoxEnrichFn",
    "get_user_box_card_ids",
    "load_existing_box",
    "load_user_box",
    "load_user_box_data",
    "resolve_box_path",
    "save_box",
    "save_box_payload",
    "sync_owned_cards_into_box",
    "update_card_potential",
]
