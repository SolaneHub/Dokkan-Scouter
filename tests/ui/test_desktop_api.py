from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest
from tests.harness.fake_desktop_engine import FakeDesktopEngine

from dokkan_scouter.ui.desktop_api import DesktopScouterApi


@pytest.fixture
def desktop_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[DesktopScouterApi, FakeDesktopEngine]:
    monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(tmp_path))
    engine = FakeDesktopEngine()
    return DesktopScouterApi(engine, studio_state_path=str(tmp_path / "studio_state.json")), engine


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
        "stop_on_box_full": True,
        "auto_pause_on_disconnect": True,
        "video_profile": "60fps_8m",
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


def test_desktop_api_adb_quick_actions_and_error_resilience(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    api, engine = desktop_api

    assert api.adb_quick_action("restart_adb")["ok"] is True
    assert api.adb_quick_action("wake_screen")["ok"] is True
    assert api.adb_quick_action("tap_center")["ok"] is True
    snap = api.adb_quick_action("save_snapshot")
    assert snap["ok"] is True
    assert "dokkan_snap_" in snap["message"]
    assert any(Path(tmp_path / "snapshots").glob("dokkan_snap_*.png"))

    bad_action = api.adb_quick_action("invalid_action")
    assert bad_action["ok"] is False
    assert "Unknown ADB action" in bad_action["error"]

    # Disconnected device / failing ADB methods return clean {ok: False, error: ...}.
    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        msg = "device not found"
        raise RuntimeError(msg)

    engine.connect_error = RuntimeError("device not found")
    for target, attr in (
        (engine.adb, "connect_usb"),
        (engine.adb, "build_wireless_qr_payload"),
        (engine.adb, "pair_wireless_qr"),
        (engine.adb, "enable_wifi_from_usb"),
        (engine.adb, "get_device_telemetry"),
        (engine.adb, "restart_server"),
        (engine, "start_scrcpy"),
        (engine, "diagnose_environment"),
        (engine, "inspect_current_state"),
        (engine, "save_screenshot_to_file"),
    ):
        monkeypatch.setattr(target, attr, _boom)

    assert api.connect_device()["ok"] is False
    assert api.connect_device()["devices"] == []
    assert api.connect_usb()["ok"] is False
    assert api.connect_usb()["devices"] == []
    assert api.build_wireless_qr()["ok"] is False
    assert api.complete_wireless_qr("svc", "123456")["ok"] is False
    assert api.enable_wifi_adb()["ok"] is False
    assert api.get_device_telemetry() == {
        "ok": False,
        "error": "device not found",
        "telemetry": {},
    }
    assert api.adb_quick_action("restart_adb")["ok"] is False
    assert api.toggle_scrcpy(True)["ok"] is False
    assert api.diagnose_environment()["ok"] is False
    assert api.inspect_screen_state()["ok"] is False
    assert api.capture_screenshot()["ok"] is False
    assert api.start_bot("eza", target="30")["ok"] is False


def test_desktop_api_pair_wireless_validation_and_success(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api, engine = desktop_api

    paired = api.pair_wireless(" 192.168.1.50:37000 ", " 123456 ")
    assert paired["ok"] is True
    assert paired["message"] == "Paired 192.168.1.50:37000 (123456)"
    assert paired["serial"] == "emulator-5554"
    assert len(paired["devices"]) == 1

    # Invalid host_port / pairing_code inputs
    assert api.pair_wireless("", "123456")["ok"] is False
    assert api.pair_wireless("192.168.1.50", "123456")["ok"] is False
    assert api.pair_wireless(":37000", "123456")["ok"] is False
    assert api.pair_wireless("192.168.1.50:abc", "123456")["ok"] is False
    assert api.pair_wireless("192.168.1.50:99999", "123456")["ok"] is False
    assert api.pair_wireless("192.168.1.50:37000", "")["ok"] is False
    assert api.pair_wireless("192.168.1.50:37000", "12345")["ok"] is False
    assert api.pair_wireless("192.168.1.50:37000", "abcdef")["ok"] is False

    # Exception from adb.pair_wireless
    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        msg = "pairing refused"
        raise RuntimeError(msg)

    monkeypatch.setattr(engine.adb, "pair_wireless", _boom)
    failed = api.pair_wireless("192.168.1.50:37000", "123456")
    assert failed == {"ok": False, "error": "pairing refused"}


def test_desktop_api_start_queue_job(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    j1 = api.add_queue_job("eza", "EZA 30", {"target": "30"})
    j2 = api.add_queue_job("stage", "Link Level", {"runs": 3, "use_boost": True})
    assert j1["ok"] is True
    assert j2["ok"] is True

    started = api.start_queue_job(str(j2["job"]["id"]))
    assert started["ok"] is True
    assert started["started_job"]["id"] == j2["job"]["id"]
    assert started["active_job_id"] == j2["job"]["id"]
    assert engine.start_stage_calls[-1]["runs"] == 3
    assert engine.start_stage_calls[-1]["use_boost"] is True

    missing = api.start_queue_job("does-not-exist")
    assert missing["ok"] is False
    assert "not found" in missing["error"].lower()


def test_desktop_api_start_bot_propagates_safety_config(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    res = api.update_safety_config(
        {
            "stone_guard": False,
            "max_runs": 7,
            "watchdog_timeout_s": 95,
            "refill_policy": "no_refill",
            "stop_on_box_full": False,
            "auto_pause_on_disconnect": False,
            "video_profile": "60fps_16m",
        }
    )
    assert res["ok"] is True

    # Stage farm inherits safety defaults (refill_policy=no_refill overrides use_meat=True, runs=None -> max_runs=7)
    assert api.start_bot("stage", use_meat=True)["ok"] is True
    stage_call = engine.start_stage_calls[-1]
    assert stage_call["runs"] == 7
    assert stage_call["use_meat"] is False
    assert stage_call["stone_guard"] is False
    assert stage_call["watchdog_timeout_s"] == 95
    assert stage_call["stop_on_box_full"] is False
    assert stage_call["auto_pause_on_disconnect"] is False

    # Explicit overrides win over safety defaults
    assert (
        api.start_bot(
            "stage",
            runs=2,
            stone_guard=True,
            watchdog_timeout_s=300,
            stop_on_box_full=True,
            auto_pause_on_disconnect=True,
        )["ok"]
        is True
    )
    override_call = engine.start_stage_calls[-1]
    assert override_call["runs"] == 2
    assert override_call["stone_guard"] is True
    assert override_call["watchdog_timeout_s"] == 300
    assert override_call["stop_on_box_full"] is True
    assert override_call["auto_pause_on_disconnect"] is True

    # EZA and Box Scanner also receive propagated safety defaults
    assert api.start_bot("eza", target="30")["ok"] is True
    eza_call = engine.start_eza_calls[-1]
    assert eza_call["stone_guard"] is False
    assert eza_call["watchdog_timeout_s"] == 95
    assert eza_call["stop_on_box_full"] is False
    assert eza_call["auto_pause_on_disconnect"] is False

    assert api.start_bot("scan", max_cards=10)["ok"] is True
    scan_call = engine.start_scan_calls[-1]
    assert scan_call["stone_guard"] is False
    assert scan_call["watchdog_timeout_s"] == 95
    assert scan_call["stop_on_box_full"] is False
    assert scan_call["auto_pause_on_disconnect"] is False


def test_desktop_api_toggle_scrcpy_video_profile(
    desktop_api: tuple[DesktopScouterApi, FakeDesktopEngine],
) -> None:
    api, engine = desktop_api

    assert api.toggle_scrcpy(True)["ok"] is True
    assert engine.start_scrcpy_calls[-1] == "60fps_8m"

    assert api.update_safety_config({"video_profile": "30fps_4m"})["ok"] is True
    assert api.toggle_scrcpy(True)["ok"] is True
    assert engine.start_scrcpy_calls[-1] == "30fps_4m"

    assert api.toggle_scrcpy(True, video_profile="60fps_16m")["ok"] is True
    assert engine.start_scrcpy_calls[-1] == "60fps_16m"

    assert api.toggle_scrcpy(False)["ok"] is True
