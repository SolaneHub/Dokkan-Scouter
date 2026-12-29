from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
import requests
from tests.harness.fake_http import FakeHTTPResponse, FakeHTTPTransport

from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient
from dokkan_scouter.integrations.dokkandb.stage_queries import (
    enrich_boss_cards,
    fetch_challenge_missions,
    fetch_stage_boss_info,
    parse_stage_battles,
)

if TYPE_CHECKING:
    from pathlib import Path


class TestParseStageBattles:
    """Tests battle/round extraction from sugoroku events and enemy_info fallback."""

    def test_parses_sugoroku_type_301_sorted_numerically_and_wraps_dict_enemies(self) -> None:
        stage_data: dict[str, Any] = {
            "payload": {
                "sugoroku": {
                    "events": {
                        "10": {"type": 301, "content": {"enemies": [[{"card_id": 200}]]}},
                        "2": {"type": 301, "content": {"enemies": [{"card_id": 100}]}},
                        "1": {"type": 100, "content": {}},
                    }
                }
            }
        }
        battles = parse_stage_battles(stage_data, {"battles": []})
        assert len(battles) == 2
        assert battles[0]["battle_no"] == 1
        assert battles[0]["rounds"] == [{"round_no": 1, "enemies": [{"card_id": 100}]}]
        assert battles[1]["battle_no"] == 2
        assert battles[1]["rounds"] == [{"round_no": 1, "enemies": [{"card_id": 200}]}]

    def test_falls_back_to_enemy_info_battles_when_no_sugoroku_301(self) -> None:
        stage_data: dict[str, Any] = {"payload": "malformed"}
        enemy_info: dict[str, Any] = {
            "battles": [
                {"rounds": [{"round_no": 2, "enemies": [{"card_id": 300}]}]},
            ]
        }
        battles = parse_stage_battles(stage_data, enemy_info)
        assert battles == [
            {
                "battle_no": 1,
                "rounds": [{"round_no": 2, "enemies": [{"card_id": 300}]}],
            }
        ]


class TestFetchStageBossInfo:
    """Tests stage boss query resolution, enrichment, malformed payloads, and empty fallbacks."""

    def test_resolves_stage_boss_info_with_enrichment_and_chained_ai(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        enemy_info = {
            "battles": [
                {
                    "rounds": [
                        {
                            "round_no": 1,
                            "enemies": [
                                {
                                    "card_id": 1001,
                                    "hp": 5_000_000,
                                    "attack": 120_000,
                                    "defence": 50_000,
                                    "enemy_skill_ids": [701],
                                    "ai_type": 10,
                                }
                            ],
                        }
                    ]
                }
            ]
        }

        transport = (
            FakeHTTPTransport(default=FakeHTTPResponse(404, json_data=[]))
            .add_route(
                "event-stats?code=50&code2=501",
                FakeHTTPResponse(
                    200,
                    json_data=[
                        {
                            "id": 501,
                            "name": "Stage 1: Ultimate Clash",
                            "enemy_info": json.dumps(enemy_info),
                        }
                    ],
                ),
            )
            .add_route(
                "cards-by-ids",
                FakeHTTPResponse(200, json_data=[{"id": 1001, "name": "Broly", "element": 23}]),
            )
            .add_route(
                "card?code=1001",
                FakeHTTPResponse(
                    200,
                    json_data=[
                        {
                            "id": 1001,
                            "name": "Broly",
                            "category_names": ["Movie Bosses"],
                            "category_ids": [16],
                            "special_descriptions": ["Causes immense damage"],
                            "special_increase_rates": [300],
                        }
                    ],
                ),
            )
            .add_route(
                "enemy-skills-by-ids",
                FakeHTTPResponse(
                    200,
                    json_data=[
                        {
                            "id": 701,
                            "name": "Damage Reduction",
                            "description": "Reduces damage received by 50%",
                        }
                    ],
                ),
            )
            .add_route(
                "enemy-ai-conditions-by-ai-types?ai_types=10",
                FakeHTTPResponse(
                    200,
                    json_data=[
                        {"ai_type": 10, "action_type": "attack", "next_ai_type": 20},
                        {"ai_type": None, "action_type": "skip"},
                        {"ai_type": 10, "action_type": "super", "next_ai_type": "not_an_int"},
                    ],
                ),
            )
            .add_route(
                "enemy-ai-conditions-by-ai-types?ai_types=20",
                FakeHTTPResponse(
                    200, json_data=[{"ai_type": 20, "action_type": "super", "next_ai_type": 10}]
                ),
            )
        )

        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)
        with transport.patch_requests(monkeypatch):
            summary = fetch_stage_boss_info(client, event_id=50, stage_id=501, region="glb")

        assert summary is not None
        assert summary["event_id"] == 50
        assert summary["stage_id"] == 501
        assert len(summary["phases"]) == 1
        assert summary["phases"][0]["element_name"] == "Extreme STR"
        assert summary["phases"][0]["bosses"][0]["name"] == "Broly"
        assert summary["phases"][0]["bosses"][0]["categories"] == ["Movie Bosses"]
        assert any("ai_types=20" in url for url in transport.urls)

    @pytest.mark.parametrize(
        "stage_payload",
        [
            [],
            [None],
            [{"id": 501, "enemy_info": "{bad json"}],
            [{"id": 501, "enemy_info": 12345}],
            [{"id": 501, "enemy_info": {"battles": []}}],
        ],
    )
    def test_returns_none_on_empty_or_malformed_stage_payloads(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        stage_payload: list[Any],
    ) -> None:
        transport = FakeHTTPTransport(default=FakeHTTPResponse(200, json_data=stage_payload))
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            assert fetch_stage_boss_info(client, event_id=50, stage_id=501) is None

    def test_returns_none_on_http_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        transport = FakeHTTPTransport(
            default=FakeHTTPResponse(500, json_data={"error": "server down"})
        )
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            assert fetch_stage_boss_info(client, event_id=50, stage_id=501) is None

    def test_enrich_boss_cards_resilient_to_transport_errors(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        transport = FakeHTTPTransport(default=requests.RequestException("network timeout"))
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)
        cards_map: dict[Any, dict[str, Any]] = {1001: {"id": 1001, "name": "Goku"}}

        with transport.patch_requests(monkeypatch):
            enrich_boss_cards(client, {1001, 9999}, cards_map, region="glb")
        assert cards_map[1001]["name"] == "Goku"


class TestFetchChallengeMissions:
    """Tests event mission resolution, catalog fallback, and empty response handling."""

    def test_resolves_missions_from_event_name_and_filters_stage(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        transport = (
            FakeHTTPTransport(default=FakeHTTPResponse(404, json_data=[]))
            .add_route(
                "events-all",
                FakeHTTPResponse(
                    200, json_data=[{"id": 77, "name": "Ultimate Red Zone [Movie Edition]"}]
                ),
            )
            .add_route(
                "event-details?code=77",
                FakeHTTPResponse(
                    200,
                    json_data=[
                        {
                            "id": 77,
                            "mission_categories": [
                                {
                                    "missions": [
                                        {
                                            "id": 1,
                                            "name": "Clear Stage 2",
                                            "description": "Stage 2",
                                        },
                                        {
                                            "id": 2,
                                            "name": "Clear Stage 3",
                                            "description": "Stage 3",
                                        },
                                    ]
                                }
                            ],
                        }
                    ],
                ),
            )
        )
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            missions = fetch_challenge_missions(client, "Ultimate Red Zone", stage_num=2)
            # Integer event_name is treated directly as event_id
            missions_int = fetch_challenge_missions(client, 77, stage_num=3)

        assert [m["id"] for m in missions] == [1]
        assert [m["id"] for m in missions_int] == [2]

    def test_falls_back_to_challenge_catalog_and_deduplicates(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        transport = (
            FakeHTTPTransport(default=FakeHTTPResponse(404, json_data=[]))
            .add_route(
                "events-all",
                FakeHTTPResponse(500, json_data={"error": "unavailable"}),
            )
            .add_route(
                "missions-catalog-filtered?p_category=3",
                FakeHTTPResponse(
                    200,
                    json_data=[
                        {
                            "missions": [
                                {
                                    "id": 10,
                                    "name": "Movie Edition Clear Stage 1",
                                    "description": "Clear Stage 1 with 6 Pure Saiyans",
                                },
                                {
                                    "id": 10,
                                    "name": "Movie Edition Clear Stage 1",
                                    "description": "Duplicate entry",
                                },
                                {
                                    "id": 11,
                                    "name": "GT Edition Clear Stage 1",
                                    "description": "Clear Stage 1",
                                },
                            ]
                        },
                        "malformed-non-dict-group",
                    ],
                ),
            )
        )
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            missions = fetch_challenge_missions(client, "RE Red Zone [Movie Edition]", stage_num=1)
        assert [m["id"] for m in missions] == [10]

    def test_returns_empty_list_when_catalog_is_empty(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        transport = FakeHTTPTransport(default=FakeHTTPResponse(200, json_data=[]))
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            assert fetch_challenge_missions(client, "Unknown Event") == []


def test_extract_enemy_skill_modifiers_covers_all_audit_patterns() -> None:
    from dokkan_scouter.integrations.dokkandb.stage_parser import _extract_enemy_skill_modifiers

    # Per-attack performed (e.g. Frieza 17840045: +5% × 9 actions × 2 turns = 90%)
    mods_atk = _extract_enemy_skill_modifiers(
        [
            {
                "efficacy_type": 25,
                "calc_option": 2,
                "eff_value1": 5,
                "eff_value2": 100,
                "eff_value3": 0,
                "description": "ATK +5% with each attack performed (up to 100%)",
            }
        ],
        actions_per_turn=9,
    )
    assert mods_atk["atk_boost_guaranteed_pct"] == 90
    assert mods_atk["atk_boost_max_pct"] == 100

    # Per-attack received (+10% × ~8 player attacks over 2 turns, capped at 50%)
    mods_recv = _extract_enemy_skill_modifiers(
        [
            {
                "efficacy_type": 25,
                "calc_option": 2,
                "eff_value1": 10,
                "eff_value2": 50,
                "eff_value3": 0,
                "description": "ATK +10% with each attack received (up to 50%)",
            }
        ],
        actions_per_turn=2,
    )
    assert mods_recv["atk_boost_guaranteed_pct"] == 50

    # Deactivate DR/Crit, SA crits, and % max HP burn damage (not flat fixed damage)
    mods_misc = _extract_enemy_skill_modifiers(
        [
            {
                "efficacy_type": 22,
                "calc_option": 0,
                "description": 'Deactivate "Damage Reduction Rate Boost"',
            },
            {
                "efficacy_type": 22,
                "calc_option": 0,
                "description": 'Deactivate "Critical Hit"',
            },
            {
                "efficacy_type": 26,
                "calc_option": 2,
                "description": "Performs a critical hit when launching a Super Attack",
            },
            {
                "efficacy_type": 28,
                "calc_option": 2,
                "eff_value1": 15,
                "description": "Deals 15% of enemy's max HP as damage every turn",
            },
        ]
    )
    assert mods_misc["disables_dr"] == 1
    assert mods_misc["disables_crit"] == 1
    assert mods_misc["sa_crits"] == 1
    assert mods_misc["pct_turn_damage"] == 15
    assert mods_misc["fixed_turn_damage"] == 0
