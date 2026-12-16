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
