"""Fast contract tests for static web data bundles and exporter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from tools import export_web_data

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WEB_DATA_DIR = REPO_ROOT / "web" / "data"


@pytest.mark.fast
def test_existing_web_data_bundles_valid() -> None:
    events_path = WEB_DATA_DIR / "events.json"
    cards_path = WEB_DATA_DIR / "cards.json"
    demo_box_path = WEB_DATA_DIR / "demo_box.json"

    assert events_path.is_file()
    assert cards_path.is_file()
    assert demo_box_path.is_file()

    events_data = cast("dict[str, Any]", json.loads(events_path.read_text(encoding="utf-8")))
    cards_data = cast("dict[str, Any]", json.loads(cards_path.read_text(encoding="utf-8")))
    demo_box_data = cast("dict[str, Any]", json.loads(demo_box_path.read_text(encoding="utf-8")))

    assert isinstance(events_data.get("events"), list)
    assert isinstance(cards_data.get("cards"), list)
    assert {"ownedIds", "excludedIds", "potentialMap"}.issubset(demo_box_data.keys())

    events = cast("list[dict[str, Any]]", events_data["events"])
    cards = cast("list[dict[str, Any]]", cards_data["cards"])

    assert len(events) >= 26
    assert len(cards) >= 20

    featured_events = [ev for ev in events if ev.get("featured") is True]
    assert len(featured_events) == 1
    assert "banner_url" in featured_events[0]
    for ev in events:
        assert "banner_url" in ev
        assert ev["banner_url"] is None or str(ev["banner_url"]).startswith("https://")

    for card in cards:
        assert "thumb_url" in card
        assert "art_url" in card
        assert isinstance(card["thumb_url"], str)
        assert card["thumb_url"].startswith("https://")
        assert isinstance(card["art_url"], str)
        assert card["art_url"].startswith("https://")


@pytest.mark.fast
def test_resolve_card_artwork_and_banner_url() -> None:
    assert export_web_data.resolve_card_artwork(10001) == (None, None)

    thumb_url, art_url = export_web_data.resolve_card_artwork(1028371)
    assert thumb_url is not None
    assert "card_1028370_thumb.png" in thumb_url
    assert art_url is not None
    assert "card_1028370_character.png" in art_url

    assert export_web_data.resolve_event_banner_url({}) is None
    banner_url = export_web_data.resolve_event_banner_url(
        {"listbutton_image_path": "/ingame/events/event_101.png"},
    )
    assert banner_url is not None
    assert banner_url.endswith("/mirror/ingame/events/event_101.png")


@pytest.mark.fast
def test_export_web_data_fixtures_mode_compact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(export_web_data, "WEB_DATA_DIR", tmp_path)

    exit_code = export_web_data.main(["--source", "fixtures"])

    assert exit_code == 0
    for filename in ("events.json", "cards.json", "demo_box.json"):
        bundle_path = tmp_path / filename
        assert bundle_path.is_file()
        raw = bundle_path.read_text(encoding="utf-8")
        assert "\n" not in raw
        parsed = json.loads(raw)
        assert isinstance(parsed, dict)

    events_data = cast(
        "dict[str, Any]", json.loads((tmp_path / "events.json").read_text(encoding="utf-8"))
    )
    cards_data = cast(
        "dict[str, Any]", json.loads((tmp_path / "cards.json").read_text(encoding="utf-8"))
    )
    assert len(cast("list[dict[str, Any]]", events_data["events"])) >= 26
    assert len(cast("list[dict[str, Any]]", cards_data["cards"])) >= 20


@pytest.mark.fast
def test_export_web_data_auto_fallback_to_fixtures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    missing_cache = tmp_path / "does_not_exist"
    missing_box = tmp_path / "missing_box.json"

    monkeypatch.setattr(export_web_data, "WEB_DATA_DIR", out_dir)
    monkeypatch.setattr(export_web_data.AppPaths, "get_cache_dir", lambda: str(missing_cache))
    monkeypatch.setattr(export_web_data.AppPaths, "get_user_box_path", lambda: str(missing_box))

    exit_code = export_web_data.main(["--source", "auto"])
    assert exit_code == 0

    events_data = cast(
        "dict[str, Any]", json.loads((out_dir / "events.json").read_text(encoding="utf-8"))
    )
    cards_data = cast(
        "dict[str, Any]", json.loads((out_dir / "cards.json").read_text(encoding="utf-8"))
    )
    assert len(cast("list[dict[str, Any]]", events_data["events"])) >= 26
    assert len(cast("list[dict[str, Any]]", cards_data["cards"])) >= 20


@pytest.mark.fast
def test_export_web_data_cache_multi_card_and_multi_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    cache_dir = tmp_path / "cache"
    cards_dir = cache_dir / "cards"
    cards_dir.mkdir(parents=True)
    user_box_path = tmp_path / "user_box.json"

    (cache_dir / "dokkandb_links_glb.json").write_text(
        json.dumps(
            [
                {"id": 29, "name": "Super Saiyan"},
                {"id": 97, "name": "Prepared for Battle"},
            ]
        ),
        encoding="utf-8",
    )
    (cache_dir / "dokkandb_categories_glb.json").write_text(
        json.dumps(
            [
                {"id": 17, "name": "Pure Saiyans"},
                {"id": 30, "name": "Goku's Family"},
            ]
        ),
        encoding="utf-8",
    )
    (cache_dir / "catalog_index.json").write_text(
        json.dumps(
            [
                {
                    "id": 1030011,
                    "name": "Cached Gogeta",
                    "element": 24,
                    "rarity": 5,
                    "open_at_card": "2026-12-01T05:00:00",
                    "link_ids": [29, 97, None],
                    "category_ids": [17, 30],
                },
                {
                    "id": 1030021,
                    "name": "Ignored SSR",
                    "element": 10,
                    "rarity": 3,
                    "link_ids": [29],
                    "category_ids": [17],
                },
            ]
        ),
        encoding="utf-8",
    )
    (cards_dir / "card_1030011_glb.json").write_text(
        json.dumps(
            {
                "id": 1030011,
                "name": "Cached Gogeta",
                "subname": "Apex Fusion",
                "rarity": 5,
                "element": 24,
                "leader_skill": "Pure Saiyans Ki +3 and HP, ATK & DEF +200%",
                "passive_skill_description": (
                    "Guards all attacks; reduces damage received by 40%; "
                    "great chance of evading enemy's attack"
                ),
                "special_descriptions": ["Raises DEF and causes colossal damage"],
                "link_ids": [29, 97],
                "category_ids": [17, 30],
            }
        ),
        encoding="utf-8",
    )
    (cards_dir / "card_stats_1030011_glb.json").write_text(
        json.dumps({"card_id": 1030011, "def_max": 12500}),
        encoding="utf-8",
    )
    user_box_path.write_text(
        json.dumps(
            {
                "cards": [
                    {
                        "id": 1029991,
                        "name": "Local Box Vegito",
                        "subname": "Unstoppable Fusion",
                        "element": 13,
                        "rarity": 5,
                        "card_class": "Super",
                        "potential_percent": 79,
                        "categories": ["Potara", "Super Heroes"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    (cache_dir / "dokkandb_area_tabs_glb.json").write_text(
        json.dumps(
            [
                {
                    "id": 5,
                    "name": "Challenge",
                    "area_category_ids": '{"area_category_ids":[20]}',
                }
            ]
        ),
        encoding="utf-8",
    )
    (cache_dir / "dokkandb_events_glb.json").write_text(
        json.dumps(
            [
                {
                    "id": 1737,
                    "category": 20,
                    "name": "Ultimate Red Zone",
                    "event_priority": 900,
                    "active": "normal",
                    "listbutton_image_path": "banners/en/event/eve_listbutton/rz_1737.png",
                },
                {
                    "id": 1738,
                    "category": 20,
                    "name": "Supreme Magnificent Battle",
                    "event_priority": 850,
                    "active": "normal",
                    "listbutton_image_path": "banners/en/event/eve_listbutton/smb_1738.png",
                },
                {
                    "id": 1799,
                    "category": 20,
                    "name": "Inactive Challenge Event",
                    "event_priority": 999,
                    "active": None,
                    "listbutton_image_path": "banners/en/event/eve_listbutton/inactive_1799.png",
                },
            ]
        ),
        encoding="utf-8",
    )
    (cache_dir / "dokkandb_event_details_1737_glb.json").write_text(
        json.dumps(
            {
                "id": 1737,
                "name": "Ultimate Red Zone",
                "quests": [
                    {
                        "quest_name": "Stage 1: Golden Frieza",
                        "stages": [{"stage_id": 17370015, "difficulty": 5, "act": 0}],
                    },
                    {
                        "quest_name": "Stage 2: Cell Max",
                        "stages": [{"stage_id": 17370025, "difficulty": 5, "act": 0}],
                    },
                ],
                "mission_categories": [
                    {
                        "missions": [
                            {
                                "id": 9901,
                                "name": "Clear Stage 2 with Pure Saiyans",
                                "description": (
                                    'Clear Stage 2 with 6 "Pure Saiyans" Category characters!'
                                ),
                                "rewards": [{"item_type": "Point::Stone", "quantity": 5}],
                            }
                        ]
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (cache_dir / "dokkandb_stage_stats_17370025_glb.json").write_text(
        json.dumps(
            [
                {
                    "enemy_info": json.dumps(
                        {
                            "battles": [
                                {
                                    "rounds": [
                                        {
                                            "enemies": [
                                                {
                                                    "name": "Cell Max",
                                                    "element": 21,
                                                    "hp": 90_000_000,
                                                    "attack": 1_850_000,
                                                    "defence": 250_000,
                                                    "enemy_skill_ids": [1, 2],
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ]
                        }
                    )
                }
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(export_web_data, "WEB_DATA_DIR", out_dir)
    monkeypatch.setattr(export_web_data.AppPaths, "get_cache_dir", lambda: str(cache_dir))
    monkeypatch.setattr(export_web_data.AppPaths, "get_user_box_path", lambda: str(user_box_path))

    exit_code = export_web_data.main(["--source", "cache"])
    assert exit_code == 0

    cards_raw = (out_dir / "cards.json").read_text(encoding="utf-8")
    assert "\n" not in cards_raw
    cards_data = cast("dict[str, Any]", json.loads(cards_raw))
    cards_list = cast("list[dict[str, Any]]", cards_data["cards"])
    assert [int(c["id"]) for c in cards_list] == [1030011, 1029991]
    cards_by_id = {int(c["id"]): c for c in cards_list}

    assert 1030021 not in cards_by_id
    assert 1029991 in cards_by_id
    assert 1030011 in cards_by_id
    gogeta = cards_by_id[1030011]
    assert gogeta["links"] == ["Super Saiyan", "Prepared for Battle"]
    assert gogeta["categories"] == ["Pure Saiyans", "Goku's Family"]
    assert "Guard" in gogeta["kit_tags"]
    assert "DR 40%" in gogeta["kit_tags"]
    assert "DEF Stack" in gogeta["kit_tags"]
    assert "Pure Saiyans" in gogeta["leader_skill"]

    events_data = cast(
        "dict[str, Any]", json.loads((out_dir / "events.json").read_text(encoding="utf-8"))
    )
    events = cast("list[dict[str, Any]]", events_data["events"])
    assert len(events) == 2
    assert [e["id"] for e in events] == ["ev_1737", "ev_1738"]
    assert events[0]["featured"] is True
    assert sum(1 for e in events if e["featured"]) == 1

    rz = next(e for e in events if e["id"] == "ev_1737")
    assert len(rz["stages"]) == 2
    assert rz["phases"][0]["name"] == "Cell Max"
    assert rz["phases"][0]["hp"] == 90_000_000
    assert rz["missions"][0]["requirement"] == "Clear with 6 Pure Saiyans allies"
    assert rz["missions"][0]["reward"] == "5 Dragon Stones"
    assert str(rz["banner_url"]).endswith("/mirror/banners/en/event/eve_listbutton/rz_1737.png")

    demo_box = cast(
        "dict[str, Any]", json.loads((out_dir / "demo_box.json").read_text(encoding="utf-8"))
    )
    assert 1029991 in demo_box["ownedIds"]
    assert demo_box["potentialMap"]["1029991"] == 79


@pytest.mark.fast
def test_export_web_data_from_cache_missing_dir_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "out"
    missing_cache = tmp_path / "does_not_exist"
    missing_box = tmp_path / "missing_box.json"

    monkeypatch.setattr(export_web_data, "WEB_DATA_DIR", out_dir)
    monkeypatch.setattr(export_web_data.AppPaths, "get_cache_dir", lambda: str(missing_cache))
    monkeypatch.setattr(export_web_data.AppPaths, "get_user_box_path", lambda: str(missing_box))

    exit_code = export_web_data.main(["--from-cache"])
    assert exit_code == 0

    events_data = cast(
        "dict[str, Any]", json.loads((out_dir / "events.json").read_text(encoding="utf-8"))
    )
    cards_data = cast(
        "dict[str, Any]", json.loads((out_dir / "cards.json").read_text(encoding="utf-8"))
    )
    assert len(cast("list[dict[str, Any]]", events_data["events"])) >= 26
    assert len(cast("list[dict[str, Any]]", cards_data["cards"])) >= 20


@pytest.mark.fast
def test_merge_events_preserving_existing_keeps_stages_and_missions() -> None:
    existing = cast(
        "list[export_web_data.WebEvent]",
        [
            {
                "id": "ev_1737",
                "name": "Ultimate Red Zone",
                "category": "Red Zone",
                "stage": "Stage 40",
                "stamina": 0,
                "banner_accent": "#f87171",
                "banner_url": None,
                "featured": False,
                "phases": [{"phase_index": 1}],
                "gimmicks": ["Lock"],
                "missions": [{"id": f"m{i}"} for i in range(10)],
                "bundles": [{"id": "b1"}],
                "stages": [{"stage_id": 173701}],
            }
        ],
    )
    degraded_new = cast(
        "list[export_web_data.WebEvent]",
        [
            {
                "id": "ev_1737",
                "name": "Ultimate Red Zone",
                "category": "Red Zone",
                "stage": "Stage 1",
                "stamina": 0,
                "banner_accent": "#f87171",
                "banner_url": None,
                "featured": False,
                "phases": [],
                "gimmicks": [],
                "missions": [{"id": f"fb{i}"} for i in range(4)],
                "bundles": [],
            }
        ],
    )

    merged = export_web_data.merge_events_preserving_existing(degraded_new, existing)
    assert len(merged) == 1
    assert merged[0].get("stages") == [{"stage_id": 173701}]
    assert merged[0]["stage"] == "Stage 40"
    assert len(merged[0]["missions"]) == 10
    assert merged[0]["bundles"] == [{"id": "b1"}]


@pytest.mark.fast
def test_check_live_updates_detects_new_cards_and_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient

    data_dir = tmp_path / "web_data"
    cache_dir = tmp_path / "cache"
    data_dir.mkdir()
    cache_dir.mkdir()
    (data_dir / "events.json").write_text(
        json.dumps({"events": [{"id": "ev_100"}]}), encoding="utf-8"
    )
    (data_dir / "cards.json").write_text(json.dumps({"cards": [{"id": 1000001}]}), encoding="utf-8")

    def _fake_catalog(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [
            {"id": 1000001, "name": "Old", "rarity": "LR", "open_at_card": "2020-01-01T00:00:00"},
            {"id": 1000002, "name": "New", "rarity": "LR", "open_at_card": "2020-01-01T00:00:00"},
            {
                "id": 1000003,
                "name": "Future",
                "rarity": "LR",
                "open_at_card": "2099-01-01T00:00:00",
            },
        ]

    def _fake_events(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "id": 100,
                "category": 9,
                "active": "normal",
                "start_at": "2020-01-01T00:00:00",
            },
            {
                "id": 200,
                "category": 9,
                "active": "normal",
                "start_at": "2020-01-01T00:00:00",
            },
            {
                "id": 300,
                "category": 9,
                "active": "normal",
                "start_at": "2099-01-01T00:00:00",
            },
        ]

    def _fake_tabs(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    def _fake_cats(_cache_dir: Path) -> set[int]:
        return {9}

    client = DokkanDBClient(cache_dir=str(cache_dir))
    monkeypatch.setattr(client, "get_cards_catalog", _fake_catalog)
    monkeypatch.setattr(client, "get_events", _fake_events)
    monkeypatch.setattr(client, "get_area_tabs", _fake_tabs)
    monkeypatch.setattr(export_web_data, "_load_challenge_category_ids", _fake_cats)

    has_updates, new_cards, new_events = export_web_data.check_live_updates(
        cache_dir=cache_dir, web_data_dir=data_dir, client=client
    )
    assert has_updates is True
    assert new_cards == 1
    assert new_events == 1


@pytest.mark.parametrize(
    ("raw_card", "expected"),
    [
        ({"id": 1034961, "rarity": 4, "lv_max": 120}, True),
        ({"id": 1017241, "rarity": 4, "lv_max": 140}, True),
        ({"id": 1028021, "rarity": 5, "lv_max": 150}, True),
        ({"id": 1035001, "rarity": 4, "awakening_data": []}, True),
        ({"id": 1016691, "rarity": 4, "lv_max": 100}, False),
        (
            {
                "id": 1016691,
                "rarity": 4,
                "awakening_data": [
                    {"id": 1002681, "type": "CardAwakeningRoute::Zet", "rarity": 2},
                    {"id": 1002691, "type": "CardAwakeningRoute::Zet", "rarity": 3},
                ],
            },
            False,
        ),
        ({"id": 1000001, "rarity": 3, "lv_max": 100}, False),
        ({"id": 2000771, "rarity": 4, "awakening_data": []}, False),
    ],
)
def test_is_tur_or_lr_excludes_sub_120_ur_cards(raw_card: dict[str, Any], expected: bool) -> None:
    """Only Lv. 120+ TURs (including EZA/SEZA) and LRs pass the playable catalog filter."""
    from dokkan_scouter.integrations.dokkandb.cache import DokkanDBCache

    assert DokkanDBCache.is_tur_or_lr(raw_card) is expected


@pytest.mark.parametrize(
    ("raw_name", "stage_id", "fallback", "expected"),
    [
        ("Vs. Gokua", 17940013, 1, "Stage 1: Vs. Gokua"),
        ("Skill Orb Stage", 17940063, 6, "Stage 6: Skill Orb Stage"),
        ("Vs. Beerus", 17840035, 3, "Stage 3: Vs. Beerus"),
        ("Stage 17", 17510174, 17, "Stage 17"),
        ("DAIMA Edition Stage 3", 17370795, 79, "DAIMA Edition Stage 3"),
    ],
)
def test_format_stage_label_prefixes_stage_number(
    raw_name: str, stage_id: int, fallback: int, expected: str
) -> None:
    """Stages without an explicit 'Stage N' get prefixed from their DokkanDB stage_id."""
    assert export_web_data.format_stage_label(raw_name, stage_id, fallback) == expected
