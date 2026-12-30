from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from tests.harness.fake_http import FakeHTTPResponse, FakeHTTPTransport

from dokkan_scouter.core.catalogs import load_catalog_pool
from dokkan_scouter.core.storage import load_user_box
from dokkan_scouter.core.storage.box_store import (
    load_existing_box,
    load_user_box_data,
    save_box,
    sync_owned_cards_into_box,
    update_card_potential,
)
from dokkan_scouter.core.storage.ownership_store import OwnershipStore
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient

if TYPE_CHECKING:
    from pathlib import Path


def test_ownership_store_atomic_persistence_and_mutual_exclusion(tmp_path: Path) -> None:
    store_path = tmp_path / "nested" / "ownership.json"
    store = OwnershipStore(store_path)

    store.mark_owned([101, 102])
    store.mark_missing([102, 103])
    store.save()

    raw_saved = json.loads(store_path.read_text(encoding="utf-8"))
    assert "version" not in raw_saved

    reloaded = OwnershipStore(store_path)
    assert reloaded.is_owned(101)
    assert not reloaded.is_owned(102)
    assert reloaded.is_missing(102)
    assert reloaded.is_missing(103)
    assert reloaded.excluded_ids == {102, 103}

    reloaded.mark_owned([103])
    reloaded.save()
    reloaded2 = OwnershipStore(store_path)
    assert reloaded2.is_owned(103)
    assert not reloaded2.is_missing(103)

    reloaded2.reset_missing()
    assert reloaded2.excluded_ids == set()
    assert reloaded2.is_owned(101)

    reloaded2.reset_all()
    assert reloaded2.owned_ids == set()
    assert reloaded2.excluded_ids == set()


def test_ownership_potential_overrides_and_box_update(tmp_path: Path) -> None:
    ownership_path = tmp_path / "ownership.json"
    store = OwnershipStore(path=ownership_path)
    store.mark_owned([1001])
    assert store.set_potential(1001, 80) == 79  # Snaps to canonical milestone
    assert store.set_potential(1002, 100) == 100
    store.save()

    reloaded = OwnershipStore(path=ownership_path)
    assert reloaded.get_potential(1001) == 79
    assert reloaded.get_potential(1002) == 100
    assert reloaded.potential_map == {1001: 79, 1002: 100}

    reloaded.clear_potential(1002)
    assert reloaded.get_potential(1002) is None
    reloaded.reset_all()
    assert reloaded.potential_map == {}

    box_path = tmp_path / "user_box.json"
    save_box(
        str(box_path),
        {1001: {"id": 1001, "name": "Goku", "potential_percent": 55, "is_rainbow": False}},
        enrich=False,
    )
    updated = update_card_potential(1001, 100, path=str(box_path))
    assert updated["potential_percent"] == 100
    assert updated["is_rainbow"] is True
    assert load_user_box_data(str(box_path))["cards"][0]["is_rainbow"] is True

    with pytest.raises(KeyError, match="9999"):
        update_card_potential(9999, 79, path=str(box_path))

    # load_existing_box merges sibling ownership.json owned cards into box scanner state
    own_store = OwnershipStore(path=ownership_path)
    own_store.mark_owned([2002])
    assert own_store.set_potential(2002, 0) == 55  # 0% removed -> floor 55%
    own_store.save()

    merged_for_scanner = load_existing_box(str(box_path))
    assert 1001 in merged_for_scanner
    assert 2002 in merged_for_scanner
    assert merged_for_scanner[2002]["potential_percent"] == 55

    # sync_owned_cards_into_box preserves existing scan metadata and updates potential
    total = sync_owned_cards_into_box(
        [{"id": 1001, "potential_percent": 90}, {"id": 2002, "name": "Vegeta"}],
        path=str(box_path),
    )
    assert total == 2
    after_sync = load_user_box_data(str(box_path))
    by_id = {c["id"]: c for c in after_sync["cards"]}
    assert by_id[1001]["potential_percent"] == 90
    assert by_id[1001]["is_rainbow"] is False
    assert by_id[2002]["potential_percent"] == 55


def test_get_playable_catalog_real_compact_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample_catalog = [
        {
            "id": 1013391,
            "name": "Great Saiyaman 1 & 2",
            "rarity": 5,
            "element": 14,
            "category_ids": [9, 91],
            "leader_skill_set_id": 1234,
            "link_ids": [1, 2],
            "transformation_ids": [],
        },
        {
            "id": 4013391,
            "name": "Transformed Form",
            "rarity": 5,
            "element": 14,
            "category_ids": [9, 91],
        },
        {
            "id": 1000001,
            "name": "Fodder N",
            "rarity": 1,
            "element": 10,
            "category_ids": [91],
        },
    ]

    transport = (
        FakeHTTPTransport()
        .add_route(
            "cards-catalog-with-transformations?chunk=1",
            FakeHTTPResponse(json_data=sample_catalog),
        )
        .add_route(
            "cards-catalog-with-transformations?chunk=2",
            FakeHTTPResponse(json_data=[]),
        )
    )
    client = DokkanDBClient(cache_dir=str(tmp_path))
    with transport.patch_requests(monkeypatch):
        playable = client.get_playable_catalog(category_ids=[91])
    assert [c["id"] for c in playable] == [1013391]


def test_load_catalog_pool_prefilters_and_hydrates_only_matching_stubs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stubs = [
        {
            "id": 1030001,
            "name": "Tournament Unit",
            "rarity": 5,
            "element": 13,
            "category_ids": [91],
            "leader_skill_set_id": 100,
            "link_ids": [1, 2],
            "transformation_ids": [],
        },
        {
            "id": 1030002,
            "name": "Other Category Unit",
            "rarity": 5,
            "element": 10,
            "category_ids": [17],
            "leader_skill_set_id": 101,
            "link_ids": [1],
            "transformation_ids": [],
        },
    ]
    transport = (
        FakeHTTPTransport()
        .add_route(
            "cards-catalog-with-transformations?chunk=1",
            FakeHTTPResponse(json_data=stubs),
        )
        .add_route(
            "cards-catalog-with-transformations?chunk=2",
            FakeHTTPResponse(json_data=[]),
        )
        .add_route(
            "categories",
            FakeHTTPResponse(json_data=[{"id": 91, "name": "Tournament Participants"}]),
        )
        .add_route(
            "card?code=1030001",
            FakeHTTPResponse(
                json_data=[
                    {
                        "id": 1030001,
                        "name": "Tournament Unit",
                        "rarity": 5,
                        "element": 13,
                        "categories": [{"id": 91, "name": "Tournament Participants"}],
                        "leader_skill": {
                            "description": "Tournament Participants Ki +3 and HP, ATK & DEF +200%"
                        },
                        "passive_skill_set": {"description": "ATK & DEF +200%"},
                    }
                ]
            ),
        )
        .add_route("link-skills-with-efficacies", FakeHTTPResponse(json_data=[]))
    )
    client = DokkanDBClient(cache_dir=str(tmp_path))
    with transport.patch_requests(monkeypatch):
        pool = load_catalog_pool(client, required_category_names=["Tournament Participants"])
    hydrated_card_urls = [url for url in transport.urls if "card?code=" in url]
    assert len(hydrated_card_urls) == 1
    assert "card?code=1030001" in hydrated_card_urls[0]
    assert len(pool) == 1
    assert pool[0].card_id == 1030001


def test_load_user_box_data_accepts_valid_payload(tmp_path: Path) -> None:
    box_file = tmp_path / "user_box.json"
    box_payload = {
        "updated_at": "2026-10-29T15:06:01+00:00",
        "total_cards": 1,
        "unique_cards": 1,
        "cards": [
            {
                "id": 1013391,
                "name": "Great Saiyaman 1 & 2",
                "potential_percent": 100,
                "is_eza": True,
                "is_rainbow": True,
            }
        ],
    }
    box_file.write_text(json.dumps(box_payload), encoding="utf-8")

    loaded = load_user_box_data(str(box_file))

    assert len(loaded["cards"]) == 1
    assert loaded["cards"][0]["id"] == 1013391
    assert loaded["cards"][0]["potential_percent"] == 100
    assert loaded["cards"][0]["is_eza"] is True


def test_load_user_box_data_rejects_non_dict_root(tmp_path: Path) -> None:
    box_file = tmp_path / "user_box.json"
    box_file.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")

    with pytest.raises(TypeError, match="expected JSON object"):
        load_user_box_data(str(box_file))


def test_load_user_box_data_raises_on_corrupted_json(tmp_path: Path) -> None:
    box_file = tmp_path / "user_box.json"
    box_file.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(ValueError, match="Corrupted JSON"):
        load_user_box_data(str(box_file))


def test_team_builder_load_user_box_fails_fast_on_empty_box(tmp_path: Path) -> None:
    box_file = tmp_path / "empty_box.json"
    box_file.write_text(json.dumps({"cards": []}), encoding="utf-8")

    with pytest.raises(ValueError, match="0 valid cards"):
        load_user_box(str(box_file))
