"""End-to-end integration tests for CatalogSyncer, BossCatalog, and updater."""

from __future__ import annotations

import hashlib
import json
import urllib.error
from typing import TYPE_CHECKING, Any

import pytest
import requests
from tests.harness.fake_dokkandb import FakeDokkanDBClient
from tests.harness.fake_http import FakeHTTPResponse, FakeHTTPTransport

from dokkan_scouter.ai.models.boss_models import BossStage
from dokkan_scouter.core.catalogs.boss_catalog import (
    DEFAULT_STAGE_CACHE_TTL_SECONDS,
    get_boss_stage,
    get_cached_stage_path,
    list_boss_stages,
    load_boss_catalog,
    load_cached_stage,
    resolve_stage_input,
    save_cached_stage,
)
from dokkan_scouter.core.catalogs.syncer import (
    DokkanSyncer,
    enrich_card_data,
    find_best_linking_partners,
)
from dokkan_scouter.core.updater import (
    GITHUB_API_LATEST,
    check_for_updates,
    compute_file_sha256,
    verify_sha256,
)
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient

if TYPE_CHECKING:
    from pathlib import Path

    from tests.harness.fake_clock import VirtualClock


def _sample_card_detail(
    card_id: int,
    name: str,
    *,
    rarity: int = 5,
    element: int = 13,
    category_ids: list[int] | None = None,
    leader_skill: str = '"Pure Saiyans" Category Ki +3 and HP, ATK & DEF +170%',
    passive: str = "ATK & DEF +150%; Guards all attacks",
) -> dict[str, Any]:
    return {
        "id": card_id,
        "name": name,
        "subname": "Integration Unit",
        "rarity": rarity,
        "element": element,
        "category_ids": category_ids if category_ids is not None else [1],
        "category_names": ["Pure Saiyans"],
        "link_ids": [1, 2, 3],
        "leader_skill": leader_skill,
        "passive_skill_description": passive,
        "special_descriptions": ["Raises DEF and causes colossal damage"],
    }


def _sample_stage_payload(
    stage_id: int = 60100765,
    event_id: int = 601,
    stage_name: str = "Movie Boss Broly",
    event_name: str = "Red Zone [Movie Edition]",
    difficulty: int = 5,
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "stage_id": stage_id,
        "event_name": event_name,
        "stage_name": stage_name,
        "difficulty": difficulty,
        "total_battles": 2,
        "is_multi_battle": True,
        "phases": [
            {
                "phase_index": 1,
                "phase": 1,
                "battle_index": 1,
                "round_index": 1,
                "is_new_battle": True,
                "element": 21,
                "element_name": "Extreme TEQ",
                "hp": 12000000,
                "atk": 300000,
                "def_stat": 90000,
                "actions_per_turn": 5,
                "estimated_sa_damage": 700000,
                "bosses": [
                    {
                        "name": "Broly (Phase 1)",
                        "card_id": 9901,
                        "element": 21,
                        "type_name": "Extreme TEQ",
                        "hp": 12000000,
                        "atk": 300000,
                        "defence": 90000,
                        "mechanics": [],
                    }
                ],
            },
            {
                "phase_index": 2,
                "phase": 2,
                "battle_index": 2,
                "round_index": 1,
                "is_new_battle": True,
                "element": 20,
                "element_name": "Extreme AGL",
                "hp": 25000000,
                "atk": 450000,
                "def_stat": 110000,
                "actions_per_turn": 7,
                "estimated_sa_damage": 1200000,
                "bosses": [
                    {
                        "name": "Broly (Final)",
                        "card_id": 9902,
                        "element": 20,
                        "type_name": "Extreme AGL",
                        "hp": 25000000,
                        "atk": 450000,
                        "defence": 110000,
                        "mechanics": [],
                    }
                ],
            },
        ],
    }


def _assert_no_temp_artifacts(directory: Path) -> None:
    leftovers = [p.name for p in directory.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


class TestCatalogSyncerIntegration:
    """End-to-end integration tests for DokkanSyncer over FakeHTTPTransport."""

    def test_full_catalog_sync_filters_deduplicates_and_persists_atomically(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        transport = FakeHTTPTransport()
        transport.add_route(
            "chunk=1",
            FakeHTTPResponse(
                json_data=[
                    {"id": 1001, "name": "LR Goku", "rarity": 5},
                    {"id": 1002, "name": "UR Vegeta", "rarity": 4},
                    {"id": 1003, "name": "SSR Raditz", "rarity": 3},
                    "malformed-entry",
                ]
            ),
        )
        transport.add_route(
            "chunk=2",
            FakeHTTPResponse(
                json_data=[
                    {"id": 1002, "name": "UR Vegeta (Duplicate)", "rarity": 4},
                    {"id": 1004, "name": "R Saibaman", "rarity": 2},
                    {"id": 1005, "name": "LR Gohan", "rarity": 5},
                ]
            ),
        )
        transport.add_route("chunk=3", FakeHTTPResponse(404, json_data=[]))

        with transport.patch_requests(monkeypatch):
            synced = syncer.sync_catalog(rarities=(4, 5))

        assert [c["id"] for c in synced] == [1001, 1002, 1005]
        catalog_file = cache_dir / "dokkandb_catalog.json"
        assert catalog_file.exists()
        _assert_no_temp_artifacts(cache_dir)

        persisted = json.loads(catalog_file.read_text(encoding="utf-8"))
        # SSR (rarity 3) is retained in cache alongside UR/LR, R (rarity 2) is dropped
        assert [c["id"] for c in persisted] == [1001, 1002, 1003, 1005]
        assert len(transport.urls) == 3

    def test_catalog_cache_hit_missing_ssr_invalidation_and_force_refresh(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        cached_ur_only = [{"id": 2000 + i, "name": f"Card {i}", "rarity": 4} for i in range(805)]
        (cache_dir / "dokkandb_catalog.json").write_text(
            json.dumps(cached_ur_only), encoding="utf-8"
        )

        # 1. Cache hit when requesting UR/LR only (zero network calls)
        offline_transport = FakeHTTPTransport(default=requests.ConnectionError("offline"))
        with offline_transport.patch_requests(monkeypatch):
            loaded = syncer.sync_catalog(rarities=(4, 5))
        assert len(loaded) == 805
        assert offline_transport.urls == []

        # 2. Missing SSR triggers refresh when rarity 3 is requested
        refresh_transport = FakeHTTPTransport()
        refresh_transport.add_route(
            "chunk=1",
            FakeHTTPResponse(
                json_data=[
                    {"id": 3001, "name": "SSR Goku", "rarity": 3},
                    {"id": 3002, "name": "UR Goku", "rarity": 4},
                ]
            ),
        )
        refresh_transport.add_route("chunk=2", FakeHTTPResponse(404, json_data=[]))
        with refresh_transport.patch_requests(monkeypatch):
            refreshed = syncer.sync_catalog(rarities=(3, 4, 5))
        assert [c["id"] for c in refreshed] == [3001, 3002]
        assert len(refresh_transport.urls) == 2

        # 3. Force refresh re-downloads even with fresh cache
        force_transport = FakeHTTPTransport()
        force_transport.add_route(
            "chunk=1",
            FakeHTTPResponse(json_data=[{"id": 4001, "name": "LR Gogeta", "rarity": 5}]),
        )
        force_transport.add_route("chunk=2", FakeHTTPResponse(404, json_data=[]))
        with force_transport.patch_requests(monkeypatch):
            forced = syncer.sync_catalog(force=True, rarities=(5,))
        assert [c["id"] for c in forced] == [4001]
        assert len(force_transport.urls) == 2

    def test_categories_sync_cache_and_http_error_resilience(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        failing = FakeHTTPTransport(default=FakeHTTPResponse(500, json_data={"error": "down"}))
        with failing.patch_requests(monkeypatch):
            assert syncer.get_categories() == []

        ok_transport = FakeHTTPTransport()
        ok_transport.add_route(
            "/categories",
            FakeHTTPResponse(json_data=[{"id": 1, "name": "Pure Saiyans"}]),
        )
        with ok_transport.patch_requests(monkeypatch):
            cats = syncer.get_categories()
        assert cats == [{"id": 1, "name": "Pure Saiyans"}]
        assert (cache_dir / "dokkandb_categories.json").exists()
        _assert_no_temp_artifacts(cache_dir)

        # Second call served from memory/disk cache without HTTP
        ok_transport.reset_requests()
        with ok_transport.patch_requests(monkeypatch):
            assert syncer.get_categories() == [{"id": 1, "name": "Pure Saiyans"}]
        assert ok_transport.urls == []

    def test_corrupted_catalog_cache_recovers_from_http(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        (cache_dir / "dokkandb_catalog.json").write_text("{corrupt json", encoding="utf-8")
        transport = FakeHTTPTransport()
        transport.add_route(
            "chunk=1",
            FakeHTTPResponse(json_data=[{"id": 1001, "name": "LR Goku", "rarity": 5}]),
        )
        transport.add_route("chunk=2", FakeHTTPResponse(404, json_data=[]))

        with transport.patch_requests(monkeypatch):
            recovered = syncer.sync_catalog(rarities=(5,))

        assert [c["id"] for c in recovered] == [1001]
        assert json.loads((cache_dir / "dokkandb_catalog.json").read_text(encoding="utf-8")) == [
            {"id": 1001, "name": "LR Goku", "rarity": 5}
        ]

    def test_thumbnails_sync_skips_existing_and_tolerates_partial_errors(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
        cards = [
            {"id": 10011, "name": "Card A"},
            {"id": 10021, "name": "Card B"},
        ]

        transport = FakeHTTPTransport()
        transport.add_route("card_10010_thumb.png", FakeHTTPResponse(200, content=valid_png))
        transport.add_route("card_10020_thumb.png", FakeHTTPResponse(500, text="boom"))

        with transport.patch_requests(monkeypatch):
            downloaded = syncer.sync_thumbnails(cards=cards, max_workers=2)

        assert downloaded == 1
        assert (cache_dir / "thumbs" / "card_10010_thumb.png").exists()
        assert not (cache_dir / "thumbs" / "card_10020_thumb.png").exists()

        # Re-running with card A already cached and card B still failing downloads 0 new files
        transport.reset_requests()
        with transport.patch_requests(monkeypatch):
            downloaded_again = syncer.sync_thumbnails(cards=cards, max_workers=2)
        assert downloaded_again == 0
        assert all("card_10010_thumb.png" not in u for u in transport.urls)

    def test_fetch_card_detail_sync_retries_429_and_falls_back_to_cache(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        detail_1001 = _sample_card_detail(1001, "LR Goku")
        transport = FakeHTTPTransport()
        transport.add_sequence(
            "code=1001",
            [
                FakeHTTPResponse(429, headers={"Retry-After": "1"}),
                FakeHTTPResponse(200, json_data=[detail_1001]),
            ],
        )

        with transport.patch_requests(monkeypatch):
            fetched = syncer.fetch_card_detail_sync(1001)

        assert fetched is not None
        assert fetched["name"] == "LR Goku"
        card_file = cache_dir / "cards" / "card_1001_glb.json"
        assert card_file.exists()
        assert len(transport.urls) == 2

        # Force refresh hitting HTTP 500 smoothly falls back to persisted disk cache
        fallback_transport = FakeHTTPTransport(default=FakeHTTPResponse(500, text="server error"))
        with fallback_transport.patch_requests(monkeypatch):
            fallback = syncer.fetch_card_detail_sync(1001, force=True)
        assert fallback is not None
        assert fallback["id"] == 1001

    def test_sync_box_details_enriches_and_persists_user_box_atomically(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "sync_cache"
        client = DokkanDBClient(cache_dir=str(cache_dir))
        syncer = DokkanSyncer(cache_dir=str(cache_dir), client=client)

        box_path = tmp_path / "user_box.json"
        box_payload = {
            "cards": [
                {"id": 1001, "copies": 2, "is_rainbow": True},
                {
                    "id": 9001,
                    "name": "Offline Fallback Unit",
                    "rarity": 4,
                    "element": 10,
                    "category_ids": [1],
                    "copies": 1,
                },
            ]
        }
        box_path.write_text(json.dumps(box_payload), encoding="utf-8")

        transport = FakeHTTPTransport()
        transport.add_route(
            "/categories",
            FakeHTTPResponse(json_data=[{"id": 1, "name": "Pure Saiyans"}]),
        )
        transport.add_route(
            "code=1001",
            FakeHTTPResponse(json_data=[_sample_card_detail(1001, "LR Goku")]),
        )
        transport.add_route("code=9001", FakeHTTPResponse(404, json_data=[]))

        with transport.patch_requests(monkeypatch):
            enriched = syncer.sync_box_details(box_file=str(box_path), concurrency=2)

        assert {c.id for c in enriched} == {1001, 9001}
        _assert_no_temp_artifacts(tmp_path)

        saved_box = json.loads(box_path.read_text(encoding="utf-8"))
        assert saved_box["unique_cards"] == 2
        assert "updated_at" in saved_box
        by_id = {entry["id"]: entry for entry in saved_box["cards"]}
        assert by_id[1001]["copies"] == 2
        assert by_id[1001]["name"] == "LR Goku"
        assert by_id[9001]["name"] == "Offline Fallback Unit"

    def test_linking_partners_and_enrich_card_data_with_fake_dokkandb(self) -> None:
        fake_db = FakeDokkanDBClient()
        partners = find_best_linking_partners(fake_db, card_id=1001, top_n=3)
        assert partners
        assert all(p["card_id"] != 1001 for p in partners)
        assert partners[0]["shared_links_count"] >= partners[-1]["shared_links_count"]

        enriched = enrich_card_data(fake_db, {"id": 1001, "name": "Unknown"})
        assert enriched["name"] == "LR Goku"
        assert "Pure Saiyans" in enriched["categories"]
        assert "Super Saiyan" in enriched["links"]
        assert "leader_skill" in enriched
        assert "passive_skill" in enriched


class TestBossCatalogIntegration:
    """End-to-end integration tests for BossCatalog loading, resolution, and offline fallback."""

    def test_fixture_file_loading_and_stage_resolution_formats(self, tmp_path: Path) -> None:
        fixture_path = tmp_path / "boss_stages.json"
        stage_a = _sample_stage_payload(stage_id=60100765, event_id=601, stage_name="Broly")
        stage_a["slug"] = "red-zone-broly"
        stage_b = _sample_stage_payload(stage_id=60200105, event_id=602, stage_name="Cell Max")
        stage_b["slug"] = "cell-max"
        fixture_path.write_text(json.dumps({"stages": [stage_b, stage_a]}), encoding="utf-8")

        listed = list_boss_stages(file_path=fixture_path)
        assert [s.stage_id for s in listed] == [60100765, 60200105]

        catalog = load_boss_catalog(file_path=fixture_path)
        assert "red-zone-broly" in catalog
        assert "60100765" in catalog

        assert get_boss_stage("red-zone-broly", file_path=fixture_path).stage_id == 60100765
        assert get_boss_stage("601/60100765", file_path=fixture_path).stage_id == 60100765
        assert get_boss_stage("601:76", file_path=fixture_path).stage_id == 60100765
        assert (
            resolve_stage_input(
                "https://dokkandb.com/events/602/60200105", file_path=fixture_path
            ).stage_id
            == 60200105
        )
        with pytest.raises(KeyError):
            get_boss_stage("nonexistent-stage", file_path=fixture_path)

    def test_live_resolution_persists_to_disk_and_serves_offline(self, tmp_path: Path) -> None:
        cache_dir = tmp_path / "stages_cache"

        class _RichFakeDokkanDB(FakeDokkanDBClient):
            def get_event_details(
                self, event_id: int, region: str = "glb", force_refresh: bool = False
            ) -> dict[str, Any] | None:
                _ = (region, force_refresh)
                if event_id == 601:
                    return {
                        "id": 601,
                        "name": "Red Zone [Movie Edition]",
                        "quests": [
                            {
                                "quest_id": 76,
                                "quest_name": "Movie Boss Broly",
                                "stages": [{"stage_id": 60100765, "difficulty": 5}],
                            }
                        ],
                    }
                return None

            def get_stage_boss_info(
                self, event_id: int, stage_id: int, region: str = "glb", force_refresh: bool = False
            ) -> dict[str, Any] | None:
                _ = (region, force_refresh)
                if event_id == 601 and stage_id == 60100765:
                    return _sample_stage_payload(stage_id=60100765, event_id=601)
                return None

        class _OfflineFailingDokkanDB(FakeDokkanDBClient):
            def get_event_details(
                self, event_id: int, region: str = "glb", force_refresh: bool = False
            ) -> dict[str, Any] | None:
                _ = (event_id, region, force_refresh)
                raise OSError("network unreachable")

            def get_stage_boss_info(
                self, event_id: int, stage_id: int, region: str = "glb", force_refresh: bool = False
            ) -> dict[str, Any] | None:
                _ = (event_id, stage_id, region, force_refresh)
                raise OSError("network unreachable")

        stage = resolve_stage_input(
            "https://dokkandb.com/events/601/76",
            dokkandb=_RichFakeDokkanDB(),
            cache_dir=cache_dir,
        )
        assert stage.stage_id == 60100765
        assert len(stage.phases) == 2

        persisted_path = get_cached_stage_path(60100765, cache_dir=cache_dir)
        assert persisted_path.exists()
        _assert_no_temp_artifacts(cache_dir)
        raw_persisted = json.loads(persisted_path.read_text(encoding="utf-8"))
        assert "_cached_at" in raw_persisted
        assert len(raw_persisted["phases"]) == 2

        # Offline resolution hits persisted disk cache without touching DokkanDB
        offline_stage = resolve_stage_input(
            "601/76",
            dokkandb=_OfflineFailingDokkanDB(),
            cache_dir=cache_dir,
        )
        assert offline_stage.stage_id == 60100765
        assert offline_stage.stage_name == "Movie Boss Broly"

    def test_stage_cache_ttl_expiration_and_allow_stale_fallback(
        self, tmp_path: Path, virtual_clock: VirtualClock
    ) -> None:
        cache_dir = tmp_path / "stages_cache"
        stage = BossStage.from_dokkandb(_sample_stage_payload(stage_id=70100105, event_id=701))
        save_cached_stage(stage, cache_dir=cache_dir, aliases=["omega", "gt-boss"])

        # Calling save_cached_stage again merges aliases cleanly
        save_cached_stage(stage, cache_dir=cache_dir, aliases=["shadow-dragon", "omega"])
        raw = json.loads(get_cached_stage_path(70100105, cache_dir=cache_dir).read_text("utf-8"))
        assert raw["aliases"] == ["gt-boss", "omega", "shadow-dragon"]

        assert load_cached_stage(70100105, cache_dir=cache_dir) is not None
        assert get_boss_stage("shadow-dragon", cache_dir=cache_dir).stage_id == 70100105

        virtual_clock.advance(DEFAULT_STAGE_CACHE_TTL_SECONDS + 5)
        assert load_cached_stage(70100105, cache_dir=cache_dir, allow_stale=False) is None
        stale = load_cached_stage(70100105, cache_dir=cache_dir, allow_stale=True)
        assert stale is not None
        assert stale.stage_id == 70100105

    def test_corrupted_stage_cache_and_empty_phases_fallback(self, tmp_path: Path) -> None:
        cache_dir = tmp_path / "stages_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "stage_999999.json").write_text("{broken json", encoding="utf-8")

        assert load_cached_stage(999999, cache_dir=cache_dir) is None
        assert load_boss_catalog(cache_dir=cache_dir) == {}

        class _NoPhasesDokkanDB(FakeDokkanDBClient):
            def get_stage_boss_info(
                self, event_id: int, stage_id: int, region: str = "glb", force_refresh: bool = False
            ) -> dict[str, Any] | None:
                _ = (event_id, stage_id, region, force_refresh)
                return None

            def get_event_details(
                self, event_id: int, region: str = "glb", force_refresh: bool = False
            ) -> dict[str, Any] | None:
                _ = (region, force_refresh)
                return {
                    "id": event_id,
                    "name": "Fallback Event",
                    "quests": [
                        {
                            "quest_id": 1,
                            "quest_name": "Fallback Stage",
                            "stages": [{"stage_id": 88800105, "difficulty": 4}],
                        }
                    ],
                }

        fallback = get_boss_stage("88800105", dokkandb=_NoPhasesDokkanDB(), cache_dir=cache_dir)
        assert fallback.stage_id == 88800105
        assert fallback.stage_name == "Fallback Stage"
        assert fallback.event_name == "Fallback Event"
        assert fallback.phases == []


class TestUpdaterIntegration:
    """End-to-end integration tests for updater via FakeHTTPTransport."""

    def test_check_for_updates_returns_release_info_when_newer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        release_payload = {
            "tag_name": "v2.5.1",
            "html_url": "https://github.com/SolaneHub/Dokkan-Scouter/releases/tag/v2.5.1",
            "assets": [{"name": "DokkanScouter.exe", "browser_download_url": "https://example/dl"}],
            "body": "Bug fixes and improvements.",
        }
        transport = FakeHTTPTransport()
        transport.add_route(GITHUB_API_LATEST, FakeHTTPResponse(200, json_data=release_payload))

        with transport.patch_urlopen(monkeypatch):
            update = check_for_updates("2.4.0")

        assert update == {
            "tag": "v2.5.1",
            "version": "2.5.1",
            "html_url": release_payload["html_url"],
            "assets": release_payload["assets"],
            "body": release_payload["body"],
        }
        assert len(transport.requests) == 1
        req = transport.requests[0]
        assert req.url == GITHUB_API_LATEST
        assert req.headers.get("User-agent") == "Dokkan-Scouter/2.4.0"
        assert req.headers.get("Accept") == "application/vnd.github.v3+json"

    @pytest.mark.parametrize(
        ("current_version", "remote_tag"),
        [
            ("2.5.1", "v2.5.1"),
            ("v2.5.1", "2.5.1"),
            ("3.0.0", "v2.9.9"),
            ("1.0.0", "vnext"),
            ("1.0.0", ""),
        ],
    )
    def test_check_for_updates_returns_none_when_up_to_date_or_invalid_tag(
        self, monkeypatch: pytest.MonkeyPatch, current_version: str, remote_tag: str
    ) -> None:
        transport = FakeHTTPTransport()
        transport.add_route(
            GITHUB_API_LATEST,
            FakeHTTPResponse(200, json_data={"tag_name": remote_tag, "html_url": "https://x"}),
        )

        with transport.patch_urlopen(monkeypatch):
            assert check_for_updates(current_version) is None

    @pytest.mark.parametrize(
        "failure",
        [
            FakeHTTPResponse(403, text="rate limited"),
            FakeHTTPResponse(404, text="not found"),
            FakeHTTPResponse(500, text="internal error"),
            FakeHTTPResponse(200, text="not valid json{"),
            urllib.error.URLError("offline"),
            TimeoutError("request timed out"),
        ],
    )
    def test_check_for_updates_handles_http_and_network_errors(
        self, monkeypatch: pytest.MonkeyPatch, failure: FakeHTTPResponse | Exception
    ) -> None:
        transport = FakeHTTPTransport()
        transport.add_route(GITHUB_API_LATEST, failure)

        with transport.patch_urlopen(monkeypatch):
            assert check_for_updates("1.0.0") is None

    def test_sha256_computation_and_verification(self, tmp_path: Path) -> None:
        artifact = tmp_path / "release.bin"
        content = b"dokkan-scouter-release-payload"
        artifact.write_bytes(content)
        expected = hashlib.sha256(content).hexdigest()

        assert compute_file_sha256(str(artifact)) == expected
        assert verify_sha256(str(artifact), f"  {expected.upper()}  ") is True
        assert verify_sha256(str(artifact), "0" * 64) is False
        assert verify_sha256(str(tmp_path / "missing.bin"), expected) is False
