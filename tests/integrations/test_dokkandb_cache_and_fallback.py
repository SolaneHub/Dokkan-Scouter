from __future__ import annotations

import html
import json
import os
import time
from typing import TYPE_CHECKING, Any, cast

import pytest
import requests
from tests.harness.fake_http import FakeHTTPResponse, FakeHTTPTransport

from dokkan_scouter.ai.combat.card_heuristics import get_defense_profile
from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.core.catalogs import load_catalog_pool
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient
from dokkan_scouter.integrations.dokkandb.dokkaninfo_fallback import parse_dokkaninfo_datajson

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.real_time


def _make_dokkaninfo_html(payload: dict[str, Any]) -> str:
    encoded = html.escape(json.dumps(payload), quote=True)
    return f'<html><body><card-view :datajson="{encoded}"></card-view></body></html>'


class TestDokkanDBCacheAndFallback:
    """Integration tests for DokkanDBClient disk cache, TTL, and DokkanInfo fallback."""

    def test_ttl_cache_lifecycle_miss_hit_expiry_and_stale_fallback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events_v1_payload = [
            {
                "id": 901,
                "name": "Growth Event v1",
                "category": 4,
                "is_currently_open": True,
            }
        ]
        events_v2_payload = [
            {
                "id": 902,
                "name": "Growth Event v2",
                "category": 4,
                "is_currently_open": True,
            }
        ]
        transport = FakeHTTPTransport().add_sequence(
            "api/events-all",
            [
                FakeHTTPResponse(200, json_data=events_v1_payload),
                FakeHTTPResponse(200, json_data=events_v2_payload),
                FakeHTTPResponse(500, json_data={"error": "down"}),
            ],
        )
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            # 1. Cache miss -> HTTP fetch -> persisted to disk
            events_v1 = client.get_events()
            assert len(events_v1) == 1
            assert events_v1[0]["name"] == "Growth Event v1"
            assert transport.urls == ["https://api.dokkandb.com/api/events-all"]

            cache_file = tmp_path / "dokkandb_events_glb.json"
            assert cache_file.is_file()
            assert json.loads(cache_file.read_text(encoding="utf-8"))[0]["id"] == 901

            # 2. Cache hit offline (0 additional HTTP requests)
            transport.reset_requests()
            offline_hit = client.get_events()
            assert offline_hit == events_v1
            assert transport.urls == []

            # 3. TTL expiration -> re-fetches v2 and updates disk cache
            expired_ts = time.time() - 120.0
            os.utime(cache_file, (expired_ts, expired_ts))

            events_v2 = client.get_events()
            assert len(events_v2) == 1
            assert events_v2[0]["name"] == "Growth Event v2"
            assert transport.urls == ["https://api.dokkandb.com/api/events-all"]
            assert json.loads(cache_file.read_text(encoding="utf-8"))[0]["id"] == 902

            # 4. TTL expiration + HTTP 500 -> falls back to stale disk cache
            os.utime(cache_file, (expired_ts, expired_ts))
            transport.reset_requests()

            stale_events = client.get_events()
            assert transport.urls == ["https://api.dokkandb.com/api/events-all"]
            assert stale_events == events_v2

    def test_get_card_403_falls_back_to_dokkaninfo_and_persists_offline_cache(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base_datajson: dict[str, Any] = {
            "card": {
                "id": 1001,
                "name": "Super Saiyan Goku",
                "element": 10,
                "rarity": 5,
                "hp_max": 18000,
                "atk_max": 16000,
                "def_max": 11000,
            },
            "rarity": 5,
            "max_eza_step": 7,
            "leader_skill": {"name": "Miracle", "description": "Super AGL Ki +3 and stats +170%"},
            "passive_skill": {"itemized_description": "ATK & DEF +150%; guards all attacks"},
            "super_attacks": [{"attack": {"description": "Raises ATK & DEF"}}],
            "links": [{"id": 29, "name": "Super Saiyan"}],
            "categories": [{"id": 17, "name": "Pure Saiyans"}],
        }
        eza_datajson: dict[str, Any] = {
            "card": {"id": 1001, "hp_max": 20000, "atk_max": 19500, "def_max": 13000},
            "leader_skill": {"description": "Super AGL Ki +3 and stats +200%"},
            "passive_skill": {"itemized_description": "ATK & DEF +200%; guards all attacks"},
            "super_attacks": [{"attack": {"description": "Greatly raises ATK & DEF"}}],
        }

        transport = (
            FakeHTTPTransport()
            .add_route(
                "api.dokkandb.com/api/card?code=1001",
                FakeHTTPResponse(403, json_data={"error": "forbidden"}),
            )
            .add_route(
                "dokkaninfo.com/cards/1001?eza=true",
                FakeHTTPResponse(
                    200,
                    text=_make_dokkaninfo_html(eza_datajson),
                    headers={"Content-Type": "text/html"},
                ),
            )
            .add_route(
                "dokkaninfo.com/cards/1001",
                FakeHTTPResponse(
                    200,
                    text=_make_dokkaninfo_html(base_datajson),
                    headers={"Content-Type": "text/html"},
                ),
            )
        )
        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)

        with transport.patch_requests(monkeypatch):
            card = client.get_card(1001)
            assert card is not None
            assert card["id"] == 1001
            assert card["name"] == "Super Saiyan Goku"
            assert card["source"] == "dokkaninfo"
            assert card["has_eza"] is True
            assert card["atk_max"] == 19500
            assert "ATK & DEF +200%" in card["eza_passive_skill_description"]
            assert transport.urls == [
                "https://api.dokkandb.com/api/card?code=1001",
                "https://dokkaninfo.com/cards/1001",
                "https://dokkaninfo.com/cards/1001?eza=true",
            ]

            card_cache_file = tmp_path / "cards" / "card_1001_glb.json"
            assert card_cache_file.is_file()

            # Offline cache hit: 0 additional HTTP requests
            transport.reset_requests()
            cached_card = client.get_card(1001)
            assert cached_card == card
            assert transport.urls == []

    def test_get_card_429_fallback_and_timeout_resilience(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        rate_limited_payload: dict[str, Any] = {
            "card": {"id": 2002, "name": "Vegeta", "element": 11, "rarity": 4},
            "rarity": 4,
            "max_eza_step": 0,
            "leader_skill": {"description": "Super TEQ Ki +3"},
            "passive_skill": {"description": "ATK & DEF +120%"},
            "super_attacks": [],
            "links": [],
            "categories": [],
        }

        transport = (
            FakeHTTPTransport()
            .add_route(
                "api.dokkandb.com/api/card?code=2002",
                FakeHTTPResponse(
                    429,
                    json_data={"error": "rate_limited"},
                    headers={"Content-Type": "application/json", "Retry-After": "1"},
                ),
            )
            .add_route(
                "dokkaninfo.com/cards/2002",
                FakeHTTPResponse(
                    200,
                    text=_make_dokkaninfo_html(rate_limited_payload),
                    headers={"Content-Type": "text/html"},
                ),
            )
            .add_route(
                "api.dokkandb.com/api/card?code=3003",
                FakeHTTPResponse(403, json_data={"error": "forbidden"}),
            )
            .add_route(
                "dokkaninfo.com/cards/3003",
                requests.Timeout("Simulated DokkanInfo timeout"),
            )
        )

        def _noop_sleep(_seconds: float) -> None:
            return None

        DokkanDBClient.reset_rate_limit_state()
        monkeypatch.setattr(time, "sleep", _noop_sleep)

        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)
        with transport.patch_requests(monkeypatch):
            card_2002 = client.get_card(2002)
            card_3003 = client.get_card(3003)

        assert card_2002 is not None
        assert card_2002["name"] == "Vegeta"
        assert card_2002["source"] == "dokkaninfo"
        assert (tmp_path / "cards" / "card_2002_glb.json").is_file()

        assert card_3003 is None
        assert not (tmp_path / "cards" / "card_3003_glb.json").exists()

    def test_in_memory_json_cache_invalidates_on_write_and_copies_links(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import json as json_mod

        client = DokkanDBClient(cache_dir=str(tmp_path), cache_ttl_seconds=60)
        target = client.cache.path_for("sample.json")
        client.cache.write_json(target, {"v": 1})

        load_calls = 0
        orig_load = json_mod.load

        def _counting_load(*args: Any, **kwargs: Any) -> Any:
            nonlocal load_calls
            load_calls += 1
            return orig_load(*args, **kwargs)

        monkeypatch.setattr(json_mod, "load", _counting_load)

        assert client.cache.read_json(target, ignore_ttl=True) == {"v": 1}
        assert client.cache.read_json(target, ignore_ttl=True) == {"v": 1}
        assert load_calls == 1

        client.cache.write_json(target, {"v": 2})
        assert client.cache.read_json(target, ignore_ttl=True) == {"v": 2}
        assert load_calls == 2

        client.cache.write_link_skills("glb", {"1": {"id": 1, "name": "Test"}})
        links = client.cache.read_link_skills("glb")
        links["2"] = {"id": 2, "name": "Mutated"}
        assert "2" not in client.cache.read_link_skills("glb")

    def test_load_catalog_pool_aborts_early_on_consecutive_403(self, tmp_path: Path) -> None:
        class _BlockedCatalogDB:
            def __init__(self, cache_dir: str) -> None:
                self.cache_dir = cache_dir
                self.calls = 0
                self.last_http_status: int | None = None

            def get_playable_catalog(self, **_k: object) -> list[dict[str, object]]:
                return [{"id": 1000 + i, "name": f"S{i}"} for i in range(20)]

            def resolve_category_ids(self, *_a: object, **_k: object) -> set[int]:
                return set()

            def get_card(self, _cid: int, **_k: object) -> dict[str, Any] | None:
                self.calls += 1
                self.last_http_status = 403
                return None

        assert AppPaths.get_base_dir() != os.path.join(os.path.expanduser("~"), ".dokkan-scouter")
        db = _BlockedCatalogDB(str(tmp_path))
        with pytest.raises(RuntimeError, match="HTTP 403"):
            load_catalog_pool(cast("Any", db))
        assert db.calls == 5

    def test_dokkaninfo_fallback_parses_datajson_into_dokkancard(self) -> None:
        raw: dict[str, Any] = json.loads(
            '{"rarity":5,"max_eza_step":0,"transformations":[{"id":1029051,"name":"Goku (UI -Sign-)",'
            '"element":"11","def_max":8913}],"leader_skill":{"name":"T","description":"\\"Realm of Gods\\"'
            ' Category Ki +3 and HP, ATK & DEF +170%"},"passive_skill":{"itemized_description":'
            '"*Basic effect(s)*\\n- ATK & DEF 200%\\n- Damage reduction rate 15%\\n"},"active_skill":'
            '{"name":"A","effect_description":"Awakens; creates the Domain \\"Void\\" for 3 turns",'
            '"condition_description":"T5"},"links":[{"id":47,"name":"Kamehameha"},'
            '{"id":109,"name":"Fierce Battle"}],"categories":[{"id":6,"name":"Universe Survival Saga"},'
            '{"id":91,"name":"Tournament Participants"}],"super_attacks":[{"attack":{"description":'
            '"Raises DEF for 1 turn"}}]}'
        )
        parsed = parse_dokkaninfo_datajson(1029051, raw)
        assert parsed is not None
        card = DokkanCard.from_dokkandb(parsed)
        pr = get_defense_profile(card)
        assert (card.name, card.element, pr.has_domain, pr.permanent_dr) == (
            "Goku (UI -Sign-)",
            11,
            True,
            15,
        )
        assert card.links == ["Kamehameha", "Fierce Battle"]
        assert "Tournament Participants" in card.categories
