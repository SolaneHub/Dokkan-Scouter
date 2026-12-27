from __future__ import annotations

import base64
import json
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


def test_desktop_api_bootstrap_and_diagnose_environment(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    boot = api.bootstrap()
    assert len(boot["events"]) == 1
    assert boot["events"][0]["id"] == 7001
    assert boot["events"][0]["banner_url"].endswith("event/7001_banner.png")
    assert len(boot["devices"]) == 1
    assert boot["user_box_count"] == 0
    assert boot["bot_running"] is False

    diag = api.diagnose_environment()
    assert diag["ok"] is True
    assert diag["report"]["adb_ok"] is True
    assert diag["report"]["scrcpy_ok"] is True


def test_desktop_api_missions_and_solve_stage(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    missions = api.get_stage_missions(7001, "Supreme Magnificent Battle: Beast", 2)
    assert "missions" in missions
    assert "batches" in missions

    solved = api.solve_stage(
        7001,
        700102,
        3,
        "Stage 2",
        "Supreme Magnificent Battle: Beast",
        mode="lazy",
        forced_leader_id=100,
        stage_num=2,
    )
    assert solved["ok"] is True
    assert len(solved["rot1"]) == 2
    assert len(solved["rot2"]) == 2
    assert len(solved["floaters"]) == 2
    assert solved["tactical_analysis"] == "Solid coverage"

    engine.team_builder.solve_error = ValueError("No valid team")
    failed = api.solve_stage(7001, 700101, 3, "Stage 1", "SMB: Beast", mode="lazy")
    assert failed["ok"] is False
    assert "No valid team" in failed["error"]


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

    assert api.start_bot("stage", runs=5, auto_swap_links=True, filter_ur=True)["ok"] is True
    assert api.start_bot("scan", fresh=True)["ok"] is True

    bad = api.start_bot("unknown")
    assert bad["ok"] is False
    assert "Unknown task type" in bad["error"]


def test_desktop_api_adb_qr_scrcpy_and_screenshot(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, _ = desktop_api

    conn = api.connect_device("emulator-5554")
    assert conn["ok"] is True
    assert conn["serial"] == "emulator-5554"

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

    assert api.toggle_scrcpy(True)["ok"] is True
    assert api.toggle_scrcpy(False)["ok"] is True

    inspected = api.inspect_screen_state()
    assert inspected == {"ok": True, "state": "HOME_SCREEN"}

    shot = api.capture_screenshot()
    assert shot["ok"] is True
    prefix = "data:image/png;base64,"
    assert shot["data_url"].startswith(prefix)
    assert base64.b64decode(shot["data_url"][len(prefix) :]).startswith(b"\x89PNG")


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
