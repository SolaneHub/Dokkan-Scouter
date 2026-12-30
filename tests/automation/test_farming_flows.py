"""Fast in-memory unit tests for farming automation flows.

Tests:
1. StateDetector transitions (Stage Select, Team Confirm, Filter Modal, Stamina Empty, etc.).
2. Stage farm task lifecycle on BotEngine.
3. Post-stage Rank Up / EZA bonus popup recovery.
"""

from __future__ import annotations

import threading
import time
from typing import Any, cast

import numpy as np
import pytest
from tests.harness.fake_adb import FakeADBClient
from tests.harness.scenario_runner import AutomatedScenarioRunner, FakeVision

from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask
from dokkan_scouter.automation.vision import Vision, screen_finders
from dokkan_scouter.automation.vision.game_state import GameState, StateDetector
from dokkan_scouter.core.bot_engine import BotEngine
from dokkan_scouter.integrations.adb_client import ADBClient


def _make_synthetic_pattern(h: int, w: int, base_val: int = 150) -> np.ndarray:
    """Creates a non-zero-variance patterned synthetic template for cross-platform template matching."""
    pat = np.full((h, w, 3), base_val, dtype=np.uint8)
    pat[max(1, h // 4) : max(2, 3 * h // 4), max(1, w // 4) : max(2, 3 * w // 4)] = (
        base_val + 50
    ) % 255
    return pat


def _make_rank_up_frame(
    *,
    modal_y_range: tuple[float, float],
    border_y_range: tuple[float, float],
    border_bgr: tuple[int, int, int],
) -> np.ndarray:
    """Builds a synthetic 1080x2400 Rank Up / EZA Clear Bonus frame (BGR)."""
    frame = np.full((2400, 1080, 3), (60, 20, 20), dtype=np.uint8)
    frame[int(2400 * 0.22) : int(2400 * 0.32), int(1080 * 0.05) : int(1080 * 0.95)] = (20, 130, 30)
    frame[int(2400 * modal_y_range[0]) : int(2400 * modal_y_range[1]), :] = (5, 5, 5)
    frame[int(2400 * border_y_range[0]) : int(2400 * border_y_range[1]), :] = border_bgr
    return frame


class TestStateDetectorTransitions:
    """Tests StateDetector recognition using clean synthetic patterns without disk loading."""

    @pytest.mark.parametrize(
        ("placements", "expected_state", "expected_meta_keys"),
        [
            (
                [
                    ("diff_super", (50, 100, 200), (800, 490)),
                    ("diff_z_hard", (50, 100, 150), (1000, 490)),
                ],
                GameState.STAGE_SELECT,
                ("diff_super", "diff_z_hard"),
            ),
            (
                [
                    ("button_start", (60, 120, 220), (1900, 750)),
                    ("button_team_formation", (50, 100, 170), (1150, 750)),
                ],
                GameState.TEAM_CONFIRM,
                ("start_button", "team_formation_button"),
            ),
            (
                [
                    ("header_restore_sta", (60, 200, 180), (350, 440)),
                    ("button_cancel", (40, 100, 130), (1480, 490)),
                ],
                GameState.STAMINA_EMPTY,
                ("cancel_button",),
            ),
            (
                [
                    ("button_remove_all", (50, 150, 150), (1575, 465)),
                ],
                GameState.FILTER_MODAL,
                (),
            ),
        ],
    )
    def test_state_detector_transitions(
        self,
        placements: list[tuple[str, tuple[int, int, int], tuple[int, int]]],
        expected_state: GameState,
        expected_meta_keys: tuple[str, ...],
    ) -> None:
        templates: dict[str, np.ndarray | None] = {}
        canvas = np.zeros((2400, 1080, 3), dtype=np.uint8)
        for name, (h, w, val), (y, x) in placements:
            pat = _make_synthetic_pattern(h, w, val)
            templates[name] = pat
            canvas[y : y + h, x : x + w] = pat

        detector = StateDetector(Vision(template_loader=templates.get))
        state, meta = detector.detect(canvas)
        assert state == expected_state
        for key in expected_meta_keys:
            assert key in meta


class TestStageFarmLifecycle:
    """Tests BotEngine stage farm task lifecycle."""

    def test_bot_engine_start_stage_farm_lifecycle(self) -> None:
        engine = BotEngine()
        engine.adb = cast("Any", FakeADBClient(screen_size=(1080, 2400)))

        assert not engine.is_task_running()
        ok = engine.start_stage_farm(runs=3, use_boost=False, preferred_difficulty="super")
        assert ok is True
        assert engine.is_task_running()
        assert engine.current_task is not None
        assert getattr(engine.current_task, "runs_target", None) == 3

        # Second launch prevented while running
        assert engine.start_stage_farm() is False
        engine.stop_task()
        assert engine.wait_for_task(timeout=5.0) is True
        assert not engine.is_task_running()


class TestPostStageRankUpRecovery:
    """Verify Rank Up / Level Up popup dismissal after Attempt Again."""

    def test_post_results_unknown_taps_burst_to_advance_rank_up(self) -> None:
        runner = AutomatedScenarioRunner()
        task = StageFarmTask(
            adb=runner.adb, vision=runner.vision, config=runner.create_default_config()
        )

        # Cycle 1 after Attempt Again: waits briefly before blind advance
        assert task.advance_post_results_popup(1080, 2400, {}, 1, post_results=True) is False
        assert runner.adb.tap_history == []

        # Cycle 2: taps center + lower OK + modal OK to clear Rank Up / Level Up screen
        assert task.advance_post_results_popup(1080, 2400, {}, 2, post_results=True) is True
        coords = [(t["x"], t["y"]) for t in runner.adb.tap_history]
        assert (540, 1200) in coords
        assert (540, 2040) in coords
        assert (540, 1728) in coords

    def test_post_results_with_ok_button_taps_ok_immediately(self) -> None:
        runner = AutomatedScenarioRunner()
        task = StageFarmTask(
            adb=runner.adb, vision=runner.vision, config=runner.create_default_config()
        )

        assert (
            task.advance_post_results_popup(
                1080,
                2400,
                {"ok_button": (540, 1850)},
                1,
                post_results=True,
            )
            is True
        )
        assert [(t["x"], t["y"]) for t in runner.adb.tap_history] == [(540, 1200), (540, 1850)]

    def test_unknown_screen_without_post_results_never_blind_taps(self) -> None:
        runner = AutomatedScenarioRunner()
        task = StageFarmTask(
            adb=runner.adb, vision=runner.vision, config=runner.create_default_config()
        )

        for cycle in (1, 2, 3, 6, 9):
            assert (
                task.advance_post_results_popup(1080, 2400, {}, cycle, post_results=False) is False
            )
        assert runner.adb.tap_history == []

    def test_stop_interrupts_wait_check_and_adb_delay_immediately(self) -> None:
        adb = ADBClient(serial="fake-serial")
        vision = FakeVision()
        task = StageFarmTask(adb=adb, vision=vision, config={"bot": {"loop_delay": 0.0}})

        timer = threading.Timer(0.03, task.stop)
        t0 = time.perf_counter()
        timer.start()
        task.wait_check(5.0)
        elapsed_wait = time.perf_counter() - t0
        assert elapsed_wait < 0.35

        # Also verify ADBClient interruptible delay wakes immediately when stop is already set
        t1 = time.perf_counter()
        adb.sleep_interruptible(5.0)
        elapsed_adb = time.perf_counter() - t1
        assert elapsed_adb < 0.25

    @pytest.mark.parametrize(
        ("modal_y_range", "border_y_range", "border_bgr", "advance_stage"),
        [
            ((0.36, 0.56), (0.340, 0.350), (255, 220, 0), True),
            ((0.44, 0.56), (0.575, 0.595), (0, 220, 220), False),
        ],
    )
    def test_detects_rank_up_and_eza_bonus_banners(
        self,
        modal_y_range: tuple[float, float],
        border_y_range: tuple[float, float],
        border_bgr: tuple[int, int, int],
        advance_stage: bool,
    ) -> None:
        banner_frame = _make_rank_up_frame(
            modal_y_range=modal_y_range,
            border_y_range=border_y_range,
            border_bgr=border_bgr,
        )
        assert screen_finders.is_rank_up_screen(banner_frame) is True

        detector = StateDetector(Vision(template_loader=lambda _name: None))
        state, _ = detector.detect(
            banner_frame,
            expected_states=(GameState.BATTLE_SCREEN, GameState.RANK_UP, GameState.RESULTS_SCREEN),
        )
        assert state == GameState.RANK_UP

        if not advance_stage:
            return

        # Now Loading frame (dark band without green RANK panel or cyan border) must not match
        loading_frame = np.full((2400, 1080, 3), (60, 20, 20), dtype=np.uint8)
        loading_frame[int(2400 * 0.42) : int(2400 * 0.58), :] = (5, 5, 5)
        assert screen_finders.is_rank_up_screen(loading_frame) is False

        runner = AutomatedScenarioRunner()
        runner.set_initial_state(GameState.BATTLE_SCREEN)
        runner.adb.queue_frames(
            [
                banner_frame,
                runner.get_frame_for_state(GameState.RESULTS_SCREEN),
            ]
        )
        task = StageFarmTask(
            adb=runner.adb,
            vision=runner.vision,
            config=runner.create_default_config(),
            runs=1,
            use_meat=False,
        )
        runner.run_task_until_complete(task)
        assert task.runs_completed == 1
        assert (540, 1200) in [(t["x"], t["y"]) for t in runner.adb.tap_history]
