"""Scenario integration tests for EZAFarmTask and LinkLevelFarmTask.

Validates multi-run battle progression, Attempt Again cycles, and clean limit exits
using AutomatedScenarioRunner in-memory without real ADB or emulator dependencies.
"""

from __future__ import annotations

import pytest
from tests.harness.scenario_runner import AutomatedScenarioRunner

from dokkan_scouter.automation.tasks.eza_farm import EZAFarmTask
from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask
from dokkan_scouter.automation.vision.game_state import GameState


class TestScenarioFarmingIntegration:
    """End-to-end integration scenarios for farming tasks."""

    @pytest.mark.fast
    def test_eza_stops_safely_on_stop_signal(self) -> None:
        """Verifies that an active EZA task terminates immediately and cleanly upon stop()."""
        runner = AutomatedScenarioRunner()
        config = runner.create_default_config()

        task = EZAFarmTask(
            adb=runner.adb,
            vision=runner.vision,
            config=config,
            target_level=999,
            on_status=runner.on_status_handler,
        )

        runner.set_initial_state(GameState.EZA_SELECT)
        sequence = [
            GameState.FRIEND_SELECT,
            GameState.TEAM_CONFIRM,
            GameState.BATTLE_SCREEN,
        ]
        runner.register_state_sequence(sequence)

        # Trigger stop when entering battle screen
        runner.adb.add_transition(
            x=540,
            y=1200,
            radius=2000,
            callback=lambda _x, _y: (
                task.stop() if task.current_state == GameState.TEAM_CONFIRM else None
            ),
        )

        runner.run_task_until_complete(task)

        assert task.is_stopped()
        assert not task.is_running
        assert any("Task stop requested" in log for log in runner.status_logs)

    @pytest.mark.fast
    def test_scenario_stamina_depletion_and_recovery_stop(self) -> None:
        """Simulates Stage Farm flow: Stage Select -> Fight -> Stamina Empty -> Safe Stop."""
        import time

        runner = AutomatedScenarioRunner()
        config = runner.create_default_config()
        config["link_leveling"]["stamina_refill_mode"] = "none"

        task = StageFarmTask(
            adb=runner.adb,
            vision=runner.vision,
            config=config,
            runs=None,
            on_status=runner.on_status_handler,
        )

        runner.set_initial_state(GameState.STAGE_SELECT)
        sequence = [
            GameState.FRIEND_SELECT,
            GameState.TEAM_CONFIRM,
            GameState.MAP_SCREEN,
            GameState.BATTLE_SCREEN,
            GameState.KO_SCREEN,
            GameState.RESULTS_SCREEN,
            GameState.STAMINA_EMPTY,
        ]
        runner.register_state_sequence(sequence)

        t0 = time.perf_counter()
        runner.run_task_until_complete(task)
        elapsed_sec = time.perf_counter() - t0

        # Invariant Assertions
        assert not task.is_running
        assert task.is_stopped()
        assert task.runs_completed == 1
        assert elapsed_sec < 0.3, f"Execution took too long: {elapsed_sec:.3f}s >= 0.300s"
        assert any("Stamina depleted" in log for log in runner.status_logs)

    @pytest.mark.fast
    def test_eza_repeat_current_infinite_never_navigates_home(self) -> None:
        """Infinite EZA repeat clears post-results popups without tapping HOME or bottom nav."""
        runner = AutomatedScenarioRunner()
        results_with_ok = runner.create_frame(
            GameState.RESULTS_SCREEN,
            {
                "header_clear": (540, 360, 1.0),
                "button_ok": (540, 2045, 1.0),
            },
        )
        runner.set_initial_state(GameState.EZA_SELECT)
        runner.adb.queue_frames(
            [
                runner.get_frame_for_state(GameState.FRIEND_SELECT),
                runner.get_frame_for_state(GameState.TEAM_CONFIRM),
                runner.get_frame_for_state(GameState.BATTLE_SCREEN),
                results_with_ok,
                runner.create_frame(GameState.UNKNOWN),
                runner.create_frame(GameState.UNKNOWN),
                runner.get_frame_for_state(GameState.EZA_SELECT),
            ]
        )

        task = EZAFarmTask(
            adb=runner.adb,
            vision=runner.vision,
            config=runner.create_default_config(),
            target_level=None,
        )
        runner.adb.add_transition(
            x=540,
            y=1800,
            radius=200,
            callback=lambda _x, _y: (
                task.stop()
                if task.runs_completed >= 1 and task.current_state == GameState.EZA_SELECT
                else None
            ),
        )
        runner.run_task_until_complete(task)

        assert task.runs_completed == 1
        assert task.target_level is None
        coords = [(t["x"], t["y"]) for t in runner.adb.tap_history]
        assert (int(1080 * 0.095), int(2400 * 0.854)) not in coords
        assert (540, 2040) not in coords
        assert (540, 1800) in coords
