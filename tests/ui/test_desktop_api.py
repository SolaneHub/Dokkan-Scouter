from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from tests.harness.fake_desktop_engine import FakeDesktopEngine

from dokkan_scouter.ui.desktop_api import DesktopScouterApi

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def desktop_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[DesktopScouterApi, FakeDesktopEngine]:
    monkeypatch.setattr(
        "dokkan_scouter.core.system_tools.AppPaths.get_base_dir",
        lambda: str(tmp_path),
    )
    engine = FakeDesktopEngine()
    return DesktopScouterApi(engine), engine


def test_desktop_api_bootstrap_and_event_stages(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    boot = api.bootstrap()
    assert len(boot["events"]) == 1
    assert boot["events"][0]["id"] == 7001
    assert len(boot["devices"]) == 1
    assert boot["bot_running"] is False

    stages = api.get_event_stages(7001)
    assert stages["event_id"] == 7001
    assert [s["stage_num"] for s in stages["stages"]] == [2, 1]
    assert stages["stages"][1]["difficulties"][0]["stage_id"] == 700101


def test_desktop_api_solve_stage_success_and_error(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    solved = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert solved["ok"] is True
    assert len(solved["rot1"]) == 2
    assert len(solved["rot2"]) == 2
    assert len(solved["floaters"]) == 2
    assert solved["tactical_analysis"] == "Solid coverage"

    engine.team_builder.solve_error = ValueError("No valid team")
    failed = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert failed["ok"] is False
    assert "No valid team" in failed["error"]


def test_desktop_api_exclude_restore_card_and_lazy_filter(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    excluded = api.exclude_card(100)
    assert any(c["card_id"] == 100 for c in excluded)

    solved = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert solved["ok"] is True
    team_ids = {slot["card_id"] for slot in (*solved["rot1"], *solved["rot2"], *solved["floaters"])}
    assert 100 not in team_ids

    # Excluding a second unit leaves only 5 candidates (< 6)
    api.exclude_card(101)
    too_few = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert too_few["ok"] is False
    assert "Fewer than 6 units" in too_few["error"]

    restored = api.restore_card(100)
    assert not any(c["card_id"] == 100 for c in restored)
    assert any(c["card_id"] == 101 for c in restored)


def test_desktop_api_bot_lifecycle_start_pause_resume_stop(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    started = api.start_bot("eza", target="30")
    assert started["ok"] is True
    assert started["status"]["state"] == "RUNNING"
    assert api.get_bot_status()["running"] is True

    paused = api.pause_bot()
    assert paused["ok"] is True
    assert paused["status"]["state"] == "PAUSED"

    resumed = api.resume_bot()
    assert resumed["ok"] is True
    assert resumed["status"]["state"] == "RUNNING"

    stopped = api.stop_bot()
    assert stopped["ok"] is True
    assert stopped["status"]["state"] == "IDLE"
    assert api.get_bot_status()["running"] is False

    bad = api.start_bot("unknown")
    assert bad["ok"] is False
    assert "Unknown task type" in bad["error"]


def test_desktop_api_build_wireless_qr_and_pairing(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    qr = api.build_wireless_qr()
    assert qr["ok"] is True
    assert qr["service_name"] == "adb-qr-svc"
    assert qr["password"].isdigit()
    assert len(qr["password"]) == 6
    assert qr["qr_text"].startswith("[QR:WIFI:T:ADB;")

    paired = api.complete_wireless_qr(qr["service_name"], qr["password"])
    assert paired["ok"] is True
    assert paired["message"] == f"QR-paired {qr['service_name']}:{qr['password']}"
    assert paired["serial"] == "emulator-5554"

    wifi = api.enable_wifi_adb()
    assert wifi["ok"] is True
    assert wifi["serial"] == "192.168.1.50:5555"

    usb = api.connect_usb()
    assert usb["ok"] is True
    assert usb["serial"] == "R5CT123456A"


def test_desktop_api_set_card_potential_updates_lazy_box_and_scanned_box(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
    tmp_path: Path,
) -> None:
    from dokkan_scouter.core.storage.box_store import load_user_box_data, save_box

    api, _ = desktop_api

    # 1. Invalid card ID rejected cleanly
    bad = api.set_card_potential(0, 79)
    assert bad["ok"] is False

    # 2. Confirm ownership -> automatically mirrors card into user_box.json
    api.confirm_owned([100])
    box_path = tmp_path / "user_box.json"
    assert box_path.exists()
    assert load_user_box_data(str(box_path))["cards"][0]["id"] == 100
    assert load_user_box_data(str(box_path))["cards"][0]["potential_percent"] == 55

    # Set non-canonical potential (snaps 72 -> 69)
    res = api.set_card_potential(100, 72)
    assert res["ok"] is True
    assert res["potential_percent"] == 69
    assert res["is_rainbow"] is False
    assert res["updated_box"] is True
    assert res["potential_map"]["100"] == 69

    # 3. Overview unifies scanned_cards and owned_cards with the saved potential
    overview = api.get_box_overview()
    owned_by_id = {c["card_id"]: c for c in overview["owned_cards"]}
    scanned_by_id = {c["card_id"]: c for c in overview["scanned_cards"]}
    assert owned_by_id[100]["potential_percent"] == 69
    assert scanned_by_id[100]["potential_percent"] == 69
    assert owned_by_id[100]["is_rainbow"] is False

    # 4. Lazy solve applies override without mutating catalog cache (bis stays 55%)
    solved_lazy = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    lazy_slots = {
        s["card_id"]: s
        for s in (*solved_lazy["rot1"], *solved_lazy["rot2"], *solved_lazy["floaters"])
    }
    assert lazy_slots[100]["potential_percent"] == 69

    solved_bis = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="bis")
    bis_slots = {
        s["card_id"]: s for s in (*solved_bis["rot1"], *solved_bis["rot2"], *solved_bis["floaters"])
    }
    assert bis_slots[100]["potential_percent"] == 55

    # 0% flag is removed: attempting to save 0% clamps to 55%
    zero_res = api.set_card_potential(100, 0)
    assert zero_res["ok"] is True
    assert zero_res["potential_percent"] == 55
    zero_overview = api.get_box_overview()
    zero_owned = {c["card_id"]: c for c in zero_overview["owned_cards"]}
    assert zero_owned[100]["potential_percent"] == 55
    solved_zero = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    zero_slots = {
        s["card_id"]: s
        for s in (*solved_zero["rot1"], *solved_zero["rot2"], *solved_zero["floaters"])
    }
    assert zero_slots[100]["potential_percent"] == 55

    # 5. Also persists rainbow to user_box.json
    save_box(
        str(box_path),
        {
            100: {
                "id": 100,
                "name": "Super Saiyan Goku",
                "potential_percent": 55,
                "is_rainbow": False,
            }
        },
        enrich=False,
    )
    rbw = api.set_card_potential(100, 100)
    assert rbw["ok"] is True
    assert rbw["updated_box"] is True
    assert rbw["is_rainbow"] is True
    box_data = load_user_box_data(str(box_path))
    assert box_data["cards"][0]["potential_percent"] == 100
    assert box_data["cards"][0]["is_rainbow"] is True


def test_desktop_api_card_lists_sorted_newest_first(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api
    api.confirm_owned([100, 105, 102])
    api.exclude_card(101)
    api.exclude_card(106)
    api.exclude_card(103)

    overview = api.get_box_overview()
    scanned_ids = [c["card_id"] for c in overview["scanned_cards"]]
    assert scanned_ids == sorted(scanned_ids, reverse=True)
    assert [c["card_id"] for c in overview["owned_cards"]] == [105, 102, 100]
    assert [c["card_id"] for c in overview["excluded_cards"]] == [106, 103, 101]
    catalog_ids = [c["card_id"] for c in overview["catalog_cards"]]
    assert overview["catalog_count"] == len(catalog_ids)
    assert all(cid not in {101, 103, 106} for cid in catalog_ids)
    assert all(cid in catalog_ids for cid in [100, 102, 105])

    hits = api.search_cards("super", limit=10)
    hit_ids = [c["card_id"] for c in hits]
    assert hit_ids == sorted(hit_ids, reverse=True)


def test_box_overview_filters_out_ssr_and_unawakened_ur(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Box catalog lists only TUR (lv_max>=120) and LR cards, excluding SSR and lv_max=100 UR."""
    from types import SimpleNamespace

    api, engine = desktop_api
    fake_cards = [
        SimpleNamespace(id=100, card_id=100, name="TUR Unit", rarity=4, element=13),
        SimpleNamespace(id=101, card_id=101, name="UR Unit", rarity=4, element=10),
        SimpleNamespace(id=102, card_id=102, name="LR Unit", rarity=5, element=11),
        SimpleNamespace(id=103, card_id=103, name="SSR Unit", rarity=3, element=12),
    ]
    raw_by_id: dict[int, dict[str, int]] = {
        100: {"id": 100, "rarity": 4, "lv_max": 120},  # TUR
        101: {"id": 101, "rarity": 4, "lv_max": 100},  # SSR->UR (must be excluded)
        102: {"id": 102, "rarity": 5, "lv_max": 150},  # LR
    }

    def _fake_get_card(
        cid: int,
        _region: str = "glb",
        _force_refresh: bool = False,
        *,
        cache_only: bool = False,
    ) -> dict[str, int] | None:
        _ = cache_only
        return raw_by_id.get(int(cid))

    monkeypatch.setattr(api, "_get_catalog_pool", lambda: fake_cards)
    monkeypatch.setattr(engine.dokkandb, "get_card", _fake_get_card, raising=False)
    overview = api.get_box_overview()
    by_id = {c["card_id"]: c for c in overview["catalog_cards"]}
    assert 101 not in by_id
    assert 103 not in by_id
    assert by_id[100]["rarity"] == "TUR"
    assert by_id[102]["rarity"] == "LR"


def test_desktop_api_window_controls_and_platform(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api, _ = desktop_api

    # Safe no-ops when window is detached (None)
    assert api.window_minimize() == {"ok": True}
    assert api.window_toggle_maximize() == {"ok": True, "maximized": False}
    assert api.window_close() == {"ok": True}

    calls: list[str] = []

    class _FakeWindow:
        def minimize(self) -> None:
            calls.append("minimize")

        def toggle_fullscreen(self) -> None:
            calls.append("toggle_fullscreen")

        def destroy(self) -> None:
            calls.append("destroy")

    api.attach_window(_FakeWindow())
    assert api.window_minimize() == {"ok": True}
    assert api.window_toggle_maximize() == {"ok": True, "maximized": True}
    assert api.window_toggle_maximize() == {"ok": True, "maximized": False}
    assert api.window_close() == {"ok": True}
    assert calls == ["minimize", "toggle_fullscreen", "toggle_fullscreen", "destroy"]

    monkeypatch.setattr("sys.platform", "darwin")
    assert api.get_platform_info() == {"os": "darwin"}
    monkeypatch.setattr("sys.platform", "win32")
    assert api.get_platform_info() == {"os": "win32"}
    monkeypatch.setattr("sys.platform", "linux")
    assert api.get_platform_info() == {"os": "linux"}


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


def test_desktop_api_safety_config_and_diagnostics_bundle(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    import json

    api, _ = desktop_api

    initial = api.get_safety_config()
    assert initial["ok"] is True
    assert initial["config"]["stone_guard"] is True
    assert initial["config"]["refill_policy"] == "meat_only"

    bad_policy = api.update_safety_config({"refill_policy": "stones_allowed"})
    assert bad_policy["ok"] is False
    assert api.update_safety_config({"max_runs": -1})["ok"] is False
    assert api.update_safety_config({"max_runs": "abc"})["ok"] is False
    assert api.update_safety_config({"watchdog_timeout_s": -5})["ok"] is False

    updated = api.update_safety_config(
        {
            "stone_guard": False,
            "max_runs": 15,
            "watchdog_timeout_s": 240,
            "refill_policy": "no_refill",
        }
    )
    assert updated["ok"] is True
    assert updated["config"] == {
        "stone_guard": False,
        "max_runs": 15,
        "watchdog_timeout_s": 240,
        "refill_policy": "no_refill",
    }

    bundle = api.export_diagnostics_bundle()
    assert bundle["ok"] is True
    assert bundle["environment"]["ok"] is True
    assert bundle["environment"]["report"]["adb_ok"] is True
    assert bundle["telemetry"]["ok"] is True
    assert bundle["safety"] == updated["config"]
    assert "os" in bundle["platform"]
    # Must be strictly JSON serializable
    roundtrip = json.loads(json.dumps(bundle))
    assert roundtrip["ok"] is True
    assert roundtrip["safety"]["refill_policy"] == "no_refill"
