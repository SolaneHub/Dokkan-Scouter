from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tests.harness.fake_desktop_engine import (
    ConfigurableDokkanDB,
    FakeDesktopEngine,
    RealSolverAdapter,
    make_test_card,
)

from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.core.storage.ownership_store import OwnershipStore
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.ui.desktop_api import DesktopScouterApi

_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
_SAMPLE_BOX_PATH = _FIXTURES_DIR / "sample_user_box.json"
_BOSS_STAGES_PATH = _FIXTURES_DIR / "boss_stages_fixture.json"

_EXPECTED_SOLVE_OK_KEYS: frozenset[str] = frozenset(
    {
        "ok",
        "stage_name",
        "event_name",
        "mission_summary",
        "stage_meta",
        "phases",
        "threats",
        "covered_threats",
        "rot1",
        "rot2",
        "floaters",
        "rot1_shared_links",
        "rot1_shared_ki_links",
        "rot2_shared_links",
        "rot2_shared_ki_links",
        "recommended_items",
        "loadout",
        "tactical_notes",
        "bench",
        "tactical_analysis",
        "unconfirmed_cards",
        "owned_count",
        "excluded_cards",
    }
)

_EXPECTED_SOLVE_ERROR_KEYS: frozenset[str] = frozenset(
    {"ok", "error", "threats", "covered_threats", "stage_meta", "phases", "excluded_cards"}
)

_EXPECTED_SLOT_KEYS: frozenset[str] = frozenset(
    {
        "card_id",
        "name",
        "subtitle",
        "card_type",
        "color",
        "rarity",
        "is_eza",
        "is_seza",
        "is_rainbow",
        "potential_percent",
        "leader_skill",
        "passive_summary",
        "links",
        "kit_tags",
        "slot1_def",
        "slot2_def",
        "worst_sa_dmg",
        "post_sa_dmg",
        "worst_phase",
        "slot1_viable",
        "lead_boost",
        "score",
        "is_friend",
        "slot_badge",
        "thumb_url",
        "art_url",
        "bg_url",
        "effect_url",
        "cutin_url",
    }
)


def _load_fixture_cards() -> list[DokkanCard]:
    raw_box = json.loads(_SAMPLE_BOX_PATH.read_text(encoding="utf-8"))
    return [DokkanCard.from_dict(dict(c)) for c in raw_box["cards"]]


def _load_fixture_stage(slug: str) -> dict[str, Any]:
    raw_stages = json.loads(_BOSS_STAGES_PATH.read_text(encoding="utf-8"))
    for stage in raw_stages["stages"]:
        if stage["slug"] == slug:
            return dict(stage)
    msg = f"Stage fixture not found: {slug}"
    raise AssertionError(msg)


def _assert_solve_ok_schema(payload: dict[str, Any]) -> None:
    assert payload["ok"] is True
    assert _EXPECTED_SOLVE_OK_KEYS.issubset(payload.keys())
    assert len(payload["rot1"]) == 2
    assert len(payload["rot2"]) == 2
    assert len(payload["floaters"]) == 2

    meta = payload["stage_meta"]
    assert {
        "total_battles",
        "is_multi_battle",
        "max_item_slots",
        "allow_support_memory",
        "worst_sa",
        "restrictions",
        "mechanics",
    }.issubset(meta.keys())

    loadout = payload["loadout"]
    assert {
        "items_allowed",
        "max_item_slots",
        "items",
        "memory_allowed",
        "support_memory",
    }.issubset(loadout.keys())

    for slot_key in ("rot1", "rot2", "floaters"):
        for slot in payload[slot_key]:
            assert _EXPECTED_SLOT_KEYS.issubset(slot.keys())
            assert isinstance(slot["card_id"], int)
            assert isinstance(slot["kit_tags"], list)
            assert isinstance(slot["links"], list)
            assert isinstance(slot["slot1_viable"], bool)
            assert isinstance(slot["score"], (int, float))

    for phase in payload["phases"]:
        assert {
            "phase",
            "battle_index",
            "round_index",
            "is_new_battle",
            "boss_name",
            "element",
            "element_color",
            "hp",
            "atk",
            "sa",
            "sa_range",
            "actions",
            "gimmicks",
            "is_multi_enemy",
            "enemy_count",
        }.issubset(phase.keys())

    # Contract parity requires strict JSON round-trip serializability.
    roundtrip = json.loads(json.dumps(payload))
    assert roundtrip["ok"] is True


def _assert_solve_error_schema(payload: dict[str, Any]) -> None:
    assert payload["ok"] is False
    assert _EXPECTED_SOLVE_ERROR_KEYS.issubset(payload.keys())
    assert isinstance(payload["error"], str)
    assert payload["error"]
    assert payload["covered_threats"] == []
    assert isinstance(payload["threats"], list)
    assert isinstance(payload["stage_meta"], dict)
    assert isinstance(payload["phases"], list)
    assert isinstance(payload["excluded_cards"], list)
    json.loads(json.dumps(payload))


@pytest.fixture
def desktop_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[DesktopScouterApi, FakeDesktopEngine]:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))
    engine = FakeDesktopEngine()
    return DesktopScouterApi(engine), engine


def test_desktop_api_queue_pipeline_and_presets(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    empty_start = api.start_queue()
    assert empty_start["ok"] is False
    assert "empty" in empty_start["error"].lower()

    bad_mode = api.add_queue_job("invalid", "Bad Job", {})
    assert bad_mode["ok"] is False

    added_eza = api.add_queue_job("eza", "EZA Level 30", {"target": "30"})
    added_stage = api.add_queue_job(
        "stage", "Link Level 31-4", {"use_boost": True, "use_meat": True}
    )
    added_scan = api.add_queue_job("scan", "Full Box Scan", {"fresh": True})
    assert added_eza["ok"] is True
    assert added_stage["ok"] is True
    assert added_scan["ok"] is True

    j1 = added_eza["job"]["id"]
    j2 = added_stage["job"]["id"]
    j3 = added_scan["job"]["id"]

    reordered = api.reorder_queue_jobs([j3, j1, j2])
    assert [j["id"] for j in reordered["jobs"]] == [j3, j1, j2]

    # Starting queue launches first job in reordered list and tracks sequential state
    started = api.start_queue()
    assert started["ok"] is True
    assert started["running"] is True
    assert started["active_job_id"] == j3
    assert started["active_index"] == 0
    assert started["started_job"]["status"] == "running"
    assert api.get_bot_status()["running"] is True

    # Saving preset snapshots queue; overwriting updates same name
    bad_preset = api.save_queue_preset("   ")
    assert bad_preset["ok"] is False
    saved = api.save_queue_preset("Daily Routine")
    assert saved["ok"] is True
    assert len(saved["presets"]) == 1
    assert saved["presets"][0]["name"] == "Daily Routine"
    assert len(saved["presets"][0]["jobs"]) == 3

    removed_missing = api.remove_queue_job("does-not-exist")
    assert removed_missing["ok"] is False

    removed_active = api.remove_queue_job(j3)
    assert removed_active["ok"] is True
    assert removed_active["running"] is False
    assert removed_active["active_job_id"] is None
    assert [j["id"] for j in removed_active["jobs"]] == [j1, j2]

    cleared = api.clear_queue()
    assert cleared["ok"] is True
    assert cleared["jobs"] == []
    assert cleared["active_index"] is None
    assert cleared["running"] is False
    # Presets remain intact across clear
    assert len(cleared["presets"]) == 1


def test_desktop_api_queue_sequential_execution_reorder_and_stop(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    initial_state = api.get_queue_state()
    assert initial_state == {
        "jobs": [],
        "active_index": None,
        "active_job_id": None,
        "running": False,
        "presets": [],
    }

    j1 = api.add_queue_job("eza", "EZA 30", {"target": "30"})["job"]["id"]
    j2 = api.add_queue_job("stage", "Link Farm", {"use_boost": True, "use_meat": True})["job"]["id"]
    j3 = api.add_queue_job("scan", "Box Scan", {"fresh": True})["job"]["id"]

    # Safety policy no_refill must force use_meat=False and max_runs fills unset runs.
    assert api.update_safety_config({"refill_policy": "no_refill", "max_runs": 12})["ok"] is True

    started = api.start_queue()
    assert started["ok"] is True
    assert started["active_job_id"] == j1
    assert started["active_index"] == 0

    # Reordering while running must preserve active_job_id and track its new active_index.
    reordered = api.reorder_queue_jobs([j3, j1, j2, "unknown-id"])
    assert [j["id"] for j in reordered["jobs"]] == [j3, j1, j2]
    assert reordered["active_job_id"] == j1
    assert reordered["active_index"] == 1

    # Removing a job BEFORE active_index must decrement active_index without stopping.
    removed_before = api.remove_queue_job(j3)
    assert removed_before["ok"] is True
    assert removed_before["running"] is True
    assert removed_before["active_job_id"] == j1
    assert removed_before["active_index"] == 0

    # Advancing moves sequentially from j1 (done) -> j2 (running) with safety overrides applied.
    adv1 = api.advance_queue(success=True, auto_advance=True)
    assert adv1["ok"] is True
    assert adv1["advanced"] is True
    assert adv1["active_job_id"] == j2
    assert adv1["jobs"][0]["status"] == "done"
    assert adv1["jobs"][1]["status"] == "running"
    assert engine.start_stage_calls[-1]["use_meat"] is False
    assert engine.start_stage_calls[-1]["runs"] == 12

    # Advancing final job with success finishes the queue cleanly.
    adv_end = api.advance_queue(success=True, auto_advance=True)
    assert adv_end["ok"] is True
    assert adv_end["advanced"] is False
    assert adv_end["running"] is False
    assert adv_end["active_index"] is None
    assert [j["status"] for j in adv_end["jobs"]] == ["done", "done"]

    # Preset save/overwrite/load/delete lifecycle.
    assert api.save_queue_preset("FarmSet")["ok"] is True
    assert api.add_queue_job("scan", "Extra Scan", {})["ok"] is True
    overwritten = api.save_queue_preset("FarmSet")
    assert overwritten["ok"] is True
    assert len(overwritten["presets"]) == 1
    assert len(overwritten["presets"][0]["jobs"]) == 3

    assert api.load_queue_preset("Missing")["ok"] is False
    loaded = api.load_queue_preset("FarmSet")
    assert loaded["ok"] is True
    assert loaded["loaded_preset"] == "FarmSet"
    assert len(loaded["jobs"]) == 3
    assert all(j["status"] == "pending" for j in loaded["jobs"])
    assert loaded["running"] is False
    assert loaded["active_index"] is None

    assert api.delete_queue_preset("Missing")["ok"] is False
    deleted = api.delete_queue_preset("FarmSet")
    assert deleted["ok"] is True
    assert deleted["presets"] == []


def test_desktop_api_queue_failure_and_cancellation_paths(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    j1 = api.add_queue_job("eza", "EZA Fail", {"target": "10"})["job"]["id"]
    j2 = api.add_queue_job("scan", "Scan Next", {})["job"]["id"]

    # If connect fails during start_queue, job transitions to error and queue stays stopped.
    engine.connect_error = ConnectionError("ADB device offline")
    failed_start = api.start_queue()
    assert failed_start["ok"] is False
    assert failed_start["running"] is False
    assert failed_start["active_index"] is None
    assert "ADB device offline" in failed_start["error"]
    assert failed_start["jobs"][0]["status"] == "error"

    # Restore connect, start queue, then stop active job via advance(success=False).
    engine.connect_error = None
    started = api.start_queue()
    assert started["ok"] is True
    assert started["active_job_id"] == j1

    stopped = api.advance_queue(success=False, auto_advance=True)
    assert stopped["ok"] is True
    assert stopped["advanced"] is False
    assert stopped["running"] is False
    assert stopped["active_index"] is None
    assert stopped["jobs"][0]["status"] == "error"
    assert stopped["jobs"][1]["id"] == j2
    assert stopped["jobs"][1]["status"] == "pending"

    # auto_advance=False marks done without launching next job.
    restarted = api.start_queue()
    assert restarted["ok"] is True
    paused_q = api.advance_queue(success=True, auto_advance=False)
    assert paused_q["ok"] is True
    assert paused_q["advanced"] is False
    assert paused_q["running"] is False
    assert paused_q["jobs"][0]["status"] == "done"
    assert paused_q["jobs"][1]["status"] == "pending"

    # Re-starting skips already-done jobs and starts j2.
    resumed_q = api.start_queue()
    assert resumed_q["ok"] is True
    assert resumed_q["active_job_id"] == j2


def test_desktop_api_tactical_solve_end_to_end_schema(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))
    stage_payload = _load_fixture_stage("smb_beast_gohan")
    fixture_cards = _load_fixture_cards()

    dokkandb = ConfigurableDokkanDB(
        active_events=[
            {
                "id": 201,
                "name": "Supreme Magnificent Battle: Super Hero Edition",
                "listbutton_image_path": "event/201_banner.png",
                "is_currently_open": True,
            }
        ],
        boss_info=stage_payload,
    )
    engine = FakeDesktopEngine(
        dokkandb=dokkandb,
        team_builder=RealSolverAdapter(),
    )
    engine.pool = fixture_cards

    api = DesktopScouterApi(engine)
    assert api.catalog_status() == {"catalog_ready": False, "catalog_warming": False}
    warmed_count = api.warm_catalog_cache()
    assert warmed_count == len(fixture_cards)
    assert api.catalog_status() == {"catalog_ready": True, "catalog_warming": False}

    solved = api.solve_stage(
        event_id=int(stage_payload["event_id"]),
        stage_id=int(stage_payload["stage_id"]),
        difficulty=int(stage_payload["difficulty"]),
        stage_name=str(stage_payload["stage_name"]),
        event_name=str(stage_payload["event_name"]),
        mode="lazy",
    )
    _assert_solve_ok_schema(solved)
    assert solved["stage_name"] == stage_payload["stage_name"]
    assert solved["event_name"] == stage_payload["event_name"]
    assert len(solved["phases"]) == len(stage_payload["phases"])
    assert isinstance(solved["tactical_notes"], list)
    assert isinstance(solved["bench"], list)
    assert len(solved["unconfirmed_cards"]) > 0
    assert solved["owned_count"] == 0

    # Verify excluded_ids_override excludes specified units from the solved roster.
    excluded_ids = {10001, 10009, 10012}
    pivoted = api.solve_stage(
        event_id=int(stage_payload["event_id"]),
        stage_id=int(stage_payload["stage_id"]),
        difficulty=int(stage_payload["difficulty"]),
        stage_name=str(stage_payload["stage_name"]),
        event_name=str(stage_payload["event_name"]),
        mode="lazy",
        excluded_ids_override=excluded_ids,
    )
    _assert_solve_ok_schema(pivoted)
    picked_ids = {
        slot["card_id"] for slot in (*pivoted["rot1"], *pivoted["rot2"], *pivoted["floaters"])
    }
    assert picked_ids.isdisjoint(excluded_ids)


def test_desktop_api_missions_bootstrap_box_and_scanned_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))
    # Seed user_box.json and ownership.json in tmp_path.
    box_path = Path(AppPaths.get_user_box_path())
    box_path.write_text(json.dumps({"cards": []}), encoding="utf-8")

    store = OwnershipStore()
    store.mark_owned([100])
    store.mark_missing([105])
    store.set_potential(100, 100)
    store.save()

    engine = FakeDesktopEngine(
        dokkandb=ConfigurableDokkanDB(
            active_events=[],
            all_events=[
                {
                    "id": 8001,
                    "name": "Ultimate Red Zone: Movie Edition",
                    "event_image_path": "event/8001_hero.png",
                    "is_currently_open": False,
                    "active": "portal",
                }
            ],
            boss_info=_load_fixture_stage("rz_broly"),
            challenge_missions=[],
            event_missions=[
                {
                    "id": 501,
                    "name": "Pure Saiyans Clear",
                    "description": 'Clear Stage 7 with 6 "Pure Saiyans" Category characters.',
                }
            ],
        )
    )
    api = DesktopScouterApi(engine)
    api.warm_catalog_cache()

    boot = api.bootstrap()
    assert boot["dokkandb_synced"] is True
    assert boot["events"][0]["id"] == 8001
    assert boot["events"][0]["is_portal"] is True
    assert boot["has_user_box"] is True
    assert boot["owned_count"] == 1
    assert boot["excluded_cards"][0]["card_id"] == 105
    assert boot["excluded_cards"][0]["name"] == "Super Gogeta"
    assert boot["box_lr_count"] == len(engine.pool)
    assert boot["box_rainbow_count"] >= 1

    # Fallback from get_challenge_missions (empty) to get_event_missions.
    missions = api.get_stage_missions(8001, "Ultimate Red Zone: Movie Edition", 7)
    assert missions["event_id"] == 8001
    assert missions["stage_num"] == 7
    assert isinstance(missions["missions"], list)
    assert isinstance(missions["batches"], list)

    # Scanned mode with empty owned override matches contract error schema.
    empty_scan = api.solve_stage(
        event_id=8001,
        stage_id=10101,
        difficulty=1,
        stage_name="Stage 7: Broly",
        event_name="Ultimate Red Zone: Movie Edition",
        mode="scanned",
        owned_ids_override=set(),
    )
    _assert_solve_error_schema(empty_scan)
    assert "no scanned" in empty_scan["error"].lower()

    # Scanned mode with 6 valid IDs and potential override succeeds and validates schema.
    subset_ids = {100, 101, 102, 103, 104, 105}
    scanned = api.solve_stage(
        event_id=8001,
        stage_id=10101,
        difficulty=1,
        stage_name="Stage 7: Broly",
        event_name="Ultimate Red Zone: Movie Edition",
        mode="scanned",
        owned_ids_override=subset_ids,
        potential_map_override={100: 100, 101: 79},
    )
    _assert_solve_ok_schema(scanned)
    all_slots = (*scanned["rot1"], *scanned["rot2"], *scanned["floaters"])
    by_id = {s["card_id"]: s for s in all_slots}
    assert by_id[100]["is_rainbow"] is True
    assert by_id[100]["potential_percent"] == 100
    assert by_id[101]["potential_percent"] == 79

    # Scanned mode with too few cards after exclusions returns clean error schema.
    too_few = api.solve_stage(
        event_id=8001,
        stage_id=10101,
        difficulty=1,
        stage_name="Stage 7: Broly",
        event_name="Ultimate Red Zone: Movie Edition",
        mode="scanned",
        owned_ids_override={100, 101, 102, 103, 104, 105},
        excluded_ids_override={104, 105},
    )
    _assert_solve_error_schema(too_few)
    assert "fewer than 6" in too_few["error"].lower()


def test_desktop_api_corrupt_box_and_dokkandb_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))
    corrupt_box = Path(AppPaths.get_user_box_path())
    corrupt_box.write_text("{not valid json", encoding="utf-8")

    engine = FakeDesktopEngine(
        dokkandb=ConfigurableDokkanDB(
            fail_events=True,
            fail_boss_info=True,
            fail_missions=True,
        ),
        load_user_box_error=ValueError("Corrupt user_box.json"),
        list_devices_error=RuntimeError("ADB server crashed"),
    )

    api = DesktopScouterApi(engine)

    # bootstrap must degrade gracefully with corrupt box, failing DokkanDB, and failing ADB.
    boot = api.bootstrap()
    assert boot["dokkandb_synced"] is False
    assert boot["events"] == []
    assert boot["devices"] == []
    assert boot["has_user_box"] is False
    assert boot["user_box_count"] == 0

    # get_stage_missions must return empty collections instead of raising.
    missions = api.get_stage_missions(999, "Broken Event", 1)
    assert missions == {"event_id": 999, "stage_num": 1, "missions": [], "batches": []}

    # solve_stage(mode="scanned") with corrupt box returns standardized error payload.
    scanned_err = api.solve_stage(999, 99901, 1, "Stage 1", "Broken Event", mode="scanned")
    _assert_solve_error_schema(scanned_err)

    # solve_stage(mode="lazy") still succeeds using fallback stage when boss_info fails.
    lazy_ok = api.solve_stage(
        999,
        99901,
        1,
        "Stage 1",
        "Broken Event",
        mode="lazy",
        forced_leader_id=make_test_card(100, "Super Saiyan Goku").id,
    )
    _assert_solve_ok_schema(lazy_ok)


def test_support_items_standby_conflict_and_tactical_notes() -> None:
    from types import SimpleNamespace

    from dokkan_scouter.ai.catalogs.support_catalog import get_recommended_support_items
    from dokkan_scouter.ai.parsers.card_mechanics_parser import (
        ParsedStandby,
        score_structured_mechanics,
    )
    from dokkan_scouter.ui.desktop_tactical import build_tactical_notes

    default_items = get_recommended_support_items(max_items=2)
    assert [it["name"] for it in default_items] == ["Whis", "Ghost Usher"]

    lock_stage = SimpleNamespace(
        max_item_slots=2,
        phases=[
            SimpleNamespace(
                phase_index=1,
                locks_slots=True,
                sa_guaranteed_slot0=False,
                cancels_dodge=False,
                has_aoe=False,
            )
        ],
        mechanics=SimpleNamespace(charge_or_turn_limit=True, damage_threshold_zero=False),
        is_multi_battle=False,
    )
    lock_items = get_recommended_support_items(boss_stage=lock_stage)
    assert [it["name"] for it in lock_items] == ["Ghost Usher", "Whis"]
    assert "Priority pick" in lock_items[0]["tactical_timing"]

    standby = ParsedStandby(name="Test Standby", min_turn=3)
    _, _, no_conflict_pen = score_structured_mechanics(
        active=None,
        domain=None,
        standby=standby,
        leader_class="Super",
        has_team_standby_conflict=False,
    )
    delta_c, _, conflict_pen = score_structured_mechanics(
        active=None,
        domain=None,
        standby=standby,
        leader_class="Super",
        has_team_standby_conflict=True,
    )
    assert not any("Standby Conflict" in p for p in no_conflict_pen)
    assert delta_c < 0
    assert any("Standby Conflict" in p for p in conflict_pen)

    c1 = DokkanCard.from_dict(
        {
            "id": 201,
            "name": "Standby Hero A",
            "rarity": "LR",
            "passive_skill": "ATK & DEF +150%; activates Standby Skill; directs enemy attacks for 1 turn",
        }
    )
    c2 = DokkanCard.from_dict(
        {
            "id": 202,
            "name": "Standby Hero B",
            "rarity": "LR",
            "passive_skill": "ATK & DEF +150%; revives when HP is 50% or less; Giant Form for 2 turns",
            "standby_skill_name": "Spirit Bomb",
        }
    )
    orb_u1 = DokkanCard.from_dict(
        {
            "id": 301,
            "name": "Hungry Hero A",
            "rarity": "LR",
            "passive_skill": "ATK & DEF +150%; reduces damage received by 30% with 3 or more Ki Spheres obtained",
        }
    )
    orb_u2 = DokkanCard.from_dict(
        {
            "id": 302,
            "name": "Hungry Hero B",
            "rarity": "LR",
            "passive_skill": "ATK & DEF +150%; guards all attacks with 2 or more Rainbow Ki Spheres obtained",
        }
    )
    rot_pair = SimpleNamespace(slot1=orb_u1, slot2=orb_u2)
    rec = SimpleNamespace(
        leader=None, friend_leader=None, rotation_a=rot_pair, rotation_b=rot_pair, floaters=[]
    )
    notes = build_tactical_notes(rec, lock_stage, [c1, c2], [c1, c2])
    cats = {n["category"] for n in notes}
    assert {
        "Items",
        "Item Timing",
        "Standby",
        "Taunt",
        "Revive",
        "Giant Form",
        "Ki / Orbs",
    }.issubset(cats)
    item_timings = {n.get("timing") for n in notes if n["category"] == "Item Timing"}
    assert "F1" in item_timings


def test_build_tactical_notes_emits_burst_active_skill_suggestion() -> None:
    from types import SimpleNamespace

    from dokkan_scouter.ai.models.card_models import DokkanCard
    from dokkan_scouter.ui.desktop_tactical import build_tactical_notes

    boujack = DokkanCard(
        id=1034991,
        name="Full Power Boujack",
        active_skill_name="Brutal Strike",
        active_skill_condition=(
            "Can be activated starting from the next attacking turn after the character "
            "receives an attack (once only)"
        ),
        active_skill_effect="Raises ATK by 600% temporarily and causes ultimate damage to the enemy",
    )
    stage = SimpleNamespace(
        max_item_slots=2,
        allow_support_memory=True,
        is_multi_battle=False,
        phases=[SimpleNamespace(phase_index=1, hp=100_000_000, peak_sa_damage=2_000_000)],
    )
    rot_pair = SimpleNamespace(slot1=boujack, slot2=boujack)
    rec = SimpleNamespace(
        leader=None, friend_leader=None, rotation_a=rot_pair, rotation_b=rot_pair, floaters=[]
    )
    notes = build_tactical_notes(rec, stage, [boujack], [boujack])
    active_notes = [n for n in notes if n["category"] == "Active"]
    assert active_notes, "Expected Active Skill suggestion for burst/ultimate damage active"
    assert "Brutal Strike" in active_notes[0]["title"]
    assert active_notes[0].get("timing", "").startswith("T3+")


def test_app_paths_studio_state_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))
    assert Path(AppPaths.get_studio_state_path()) == tmp_path / "studio_state.json"


def test_queue_manager_studio_state_roundtrip_and_corrupt_handling(tmp_path: Path) -> None:
    from dokkan_scouter.ui.desktop_queue import QueueManager

    state_file = tmp_path / "studio_state.json"
    mgr = QueueManager(state_path=str(state_file))

    defaults = mgr.get_safety_config()["config"]
    assert defaults == {
        "stone_guard": True,
        "max_runs": 0,
        "watchdog_timeout_s": 180,
        "refill_policy": "meat_only",
        "stop_on_box_full": True,
        "auto_pause_on_disconnect": True,
        "video_profile": "60fps_8m",
    }

    updated = mgr.update_safety_config(
        {
            "stone_guard": False,
            "max_runs": 15,
            "watchdog_timeout_s": 240,
            "refill_policy": "no_refill",
            "stop_on_box_full": False,
            "auto_pause_on_disconnect": False,
            "video_profile": "60fps_16m",
        }
    )
    assert updated["ok"] is True
    assert state_file.is_file()

    assert mgr.add_job("eza", "EZA 30", {"target": "30"})["ok"] is True
    assert mgr.save_preset("Daily")["ok"] is True

    reloaded = QueueManager(state_path=str(state_file))
    assert reloaded.get_safety_config()["config"] == updated["config"]
    assert len(reloaded.get_state()["presets"]) == 1
    assert reloaded.get_state()["presets"][0]["name"] == "Daily"

    assert reloaded.delete_preset("Daily")["ok"] is True
    reloaded_after_delete = QueueManager(state_path=str(state_file))
    assert reloaded_after_delete.get_state()["presets"] == []

    # Missing file and corrupt JSON must not raise.
    missing_mgr = QueueManager(state_path=str(tmp_path / "missing_state.json"))
    assert missing_mgr.get_safety_config()["config"] == defaults
    assert missing_mgr.get_state()["presets"] == []

    state_file.write_text("{corrupt json", encoding="utf-8")
    corrupt_mgr = QueueManager(state_path=str(state_file))
    assert corrupt_mgr.get_safety_config()["config"] == defaults
    assert corrupt_mgr.get_state()["presets"] == []

    state_file.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    non_dict_mgr = QueueManager(state_path=str(state_file))
    assert non_dict_mgr.get_safety_config()["config"] == defaults


def test_queue_manager_safety_validation_atomic_reject(tmp_path: Path) -> None:
    from dokkan_scouter.ui.desktop_queue import QueueManager

    state_file = tmp_path / "studio_state.json"
    mgr = QueueManager(state_path=str(state_file))

    bad_profile = mgr.update_safety_config(
        {"stop_on_box_full": False, "video_profile": "120fps_99m"}
    )
    assert bad_profile["ok"] is False
    # Failed validation must not leave partial mutations in memory or on disk.
    assert mgr.get_safety_config()["config"]["stop_on_box_full"] is True
    assert mgr.get_safety_config()["config"]["video_profile"] == "60fps_8m"
    assert not state_file.exists()

    assert mgr.update_safety_config({"max_runs": -1})["ok"] is False
    assert mgr.update_safety_config({"watchdog_timeout_s": -5})["ok"] is False
    assert mgr.update_safety_config({"refill_policy": "stones"})["ok"] is False
    assert mgr.update_safety_config({"video_profile": "30fps_4m"})["ok"] is True
    assert mgr.get_safety_config()["config"]["video_profile"] == "30fps_4m"


def test_build_start_kwargs_and_start_job(tmp_path: Path) -> None:
    from dokkan_scouter.ui.desktop_queue import (
        QueueJob,
        QueueManager,
        SafetyConfig,
        build_start_kwargs,
    )

    safety = SafetyConfig(
        stone_guard=False,
        max_runs=10,
        watchdog_timeout_s=300,
        refill_policy="no_refill",
        stop_on_box_full=False,
        auto_pause_on_disconnect=True,
        video_profile="30fps_4m",
    )
    eza_job = QueueJob(
        id="eza1",
        mode="eza",
        label="EZA Defeat",
        config={"target": "30", "auto_recover": True, "stop_condition": "defeat"},
    )
    eza_kwargs = build_start_kwargs(eza_job, safety)
    assert eza_kwargs["auto_recover"] is False
    assert eza_kwargs["stone_guard"] is False
    assert eza_kwargs["watchdog_timeout_s"] == 300
    assert eza_kwargs["stop_on_box_full"] is False
    assert eza_kwargs["auto_pause_on_disconnect"] is True
    assert eza_kwargs["runs"] == 10

    scan_job = QueueJob(
        id="scan1",
        mode="scan",
        label="Scan All",
        config={"max_cards": 50, "stop_condition": "end_of_box"},
    )
    scan_kwargs = build_start_kwargs(scan_job, safety)
    assert scan_kwargs["max_cards"] == 0

    mgr = QueueManager(state_path=str(tmp_path / "studio_state.json"))
    assert mgr.update_safety_config(safety.to_dict())["ok"] is True
    j1 = mgr.add_job("stage", "Stage 1", {"use_meat": True})["job"]["id"]
    j2 = mgr.add_job("eza", "EZA Now", {"target": "20", "stop_condition": "defeat"})["job"]["id"]

    captured: list[dict[str, Any]] = []

    def ok_starter(**kwargs: Any) -> dict[str, Any]:
        captured.append(kwargs)
        return {"ok": True, "started": True}

    missing = mgr.start_job("nonexistent", ok_starter)
    assert missing["ok"] is False

    started = mgr.start_job(j2, ok_starter)
    assert started["ok"] is True
    assert started["running"] is True
    assert started["active_index"] == 1
    assert started["active_job_id"] == j2
    assert started["started_job"]["id"] == j2
    assert started["started_job"]["status"] == "running"
    assert started["bot_result"] == {"ok": True, "started": True}
    assert captured[-1]["stone_guard"] is False
    assert captured[-1]["watchdog_timeout_s"] == 300
    assert captured[-1]["stop_on_box_full"] is False
    assert captured[-1]["auto_pause_on_disconnect"] is True
    assert captured[-1]["auto_recover"] is False

    def fail_starter(**_kwargs: Any) -> dict[str, Any]:
        return {"ok": False, "error": "Device busy"}

    failed = mgr.start_job(j1, fail_starter)
    assert failed["ok"] is False
    assert failed["running"] is False
    assert failed["active_index"] is None
    assert failed["started_job"]["id"] == j1
    assert failed["started_job"]["status"] == "error"
    assert failed["error"] == "Device busy"


def test_serialize_card_strips_raw_passive_img_tags() -> None:
    """Serialized desktop passive_desc must not expose raw {passiveImg:...} literals."""
    from dokkan_scouter.ui.desktop_serializers import serialize_card

    card = DokkanCard(
        id=1032921,
        name="Goku (UI Sign) + SSBE Vegeta",
        rarity=5,
        element=10,
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 300%{passiveImg:up_g}\n"
            "*With a Ki Sphere obtained*\n"
            "- {passiveImg:once}Evades enemy's attack\n"
            "*For every attack received*\n"
            "- {passiveImg:once}{passiveImg:forever}Damage reduction rate 10%{passiveImg:down_r}"
        ),
    )
    payload = serialize_card(card)
    desc = payload["passive_summary"]
    assert "{passiveImg:" not in desc
    assert "ATK & DEF 300%" in desc
    assert "[Once] Evades enemy's attack" in desc
    assert "[Once, Permanent] Damage reduction rate 10% down" in desc
