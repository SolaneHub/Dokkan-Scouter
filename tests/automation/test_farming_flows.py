"""Fast in-memory unit tests for farming automation flows.

Tests:
1. StateDetector transitions (Stage Select, Team Confirm, Filter Modal, Stamina Empty, etc.).
2. Friend Leader fallback selection logic (same ID, compatible category covering 5+ members, leader copy fallback).
3. Team Formation dry-run and in-memory execution.
4. ROI template matching benchmark limited to 10 iterations (no disk load overhead).
"""

from __future__ import annotations

import time
from unittest.mock import MagicMock

import cv2
import numpy as np
from tests.harness.fake_adb import FakeADBClient

from dokkan_scouter.ai.combat.rotations import select_best_friend_leader
from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec
from dokkan_scouter.automation.vision import Vision
from dokkan_scouter.automation.vision.game_state import GameState, StateDetector
from dokkan_scouter.core.bot_engine import BotEngine
from dokkan_scouter.integrations.adb_client import ADBClient


def _make_card(
    card_id: int,
    name: str,
    rarity: int = 4,
    element: int = 0,
    element_name: str = "Super AGL",
    card_class: str = "Super",
    category_ids: list[int] | None = None,
    main_cats: list[int] | None = None,
    base_boost: float = 170.0,
) -> DokkanCard:
    spec = None
    if main_cats:
        spec = LeaderSkillSpec(
            main_category_ids=list(main_cats),
            base_boost_pct=base_boost,
        )
    return DokkanCard(
        id=card_id,
        name=name,
        rarity=rarity,
        element=element,
        element_name=element_name,
        card_class=card_class,
        category_ids=category_ids or [10],
        leader_spec=spec,
    )


def _make_synthetic_pattern(h: int, w: int, base_val: int = 150) -> np.ndarray:
    """Creates a non-zero-variance patterned synthetic template for cross-platform template matching."""
    pat = np.full((h, w, 3), base_val, dtype=np.uint8)
    pat[max(1, h // 4) : max(2, 3 * h // 4), max(1, w // 4) : max(2, 3 * w // 4)] = (
        base_val + 50
    ) % 255
    return pat


class TestStateDetectorTransitions:
    """Tests StateDetector recognition using clean synthetic patterns without disk loading."""

    def test_state_detector_stage_select(self) -> None:
        templates: dict[str, np.ndarray | None] = {
            "diff_super": _make_synthetic_pattern(50, 100, 200),
            "diff_z_hard": _make_synthetic_pattern(50, 100, 150),
        }
        vision = Vision(template_loader=templates.get)
        detector = StateDetector(vision)
        canvas = np.zeros((2400, 1080, 3), dtype=np.uint8)

        assert templates["diff_super"] is not None
        assert templates["diff_z_hard"] is not None
        canvas[800:850, 490:590] = templates["diff_super"]
        canvas[1000:1050, 490:590] = templates["diff_z_hard"]

        state, meta = detector.detect(canvas)
        assert state == GameState.STAGE_SELECT
        assert "diff_super" in meta
        assert "diff_z_hard" in meta

    def test_state_detector_team_confirm(self) -> None:
        templates: dict[str, np.ndarray | None] = {
            "button_start": _make_synthetic_pattern(60, 120, 220),
            "button_team_formation": _make_synthetic_pattern(50, 100, 170),
        }
        vision = Vision(template_loader=templates.get)
        detector = StateDetector(vision)
        canvas = np.zeros((2400, 1080, 3), dtype=np.uint8)

        assert templates["button_start"] is not None
        assert templates["button_team_formation"] is not None
        canvas[1900:1960, 750:870] = templates["button_start"]
        canvas[1150:1200, 750:850] = templates["button_team_formation"]

        state, meta = detector.detect(canvas)
        assert state == GameState.TEAM_CONFIRM
        assert "start_button" in meta
        assert "team_formation_button" in meta

    def test_state_detector_stamina_empty(self) -> None:
        templates: dict[str, np.ndarray | None] = {
            "header_restore_sta": _make_synthetic_pattern(60, 200, 180),
            "button_cancel": _make_synthetic_pattern(40, 100, 130),
        }
        vision = Vision(template_loader=templates.get)
        detector = StateDetector(vision)
        canvas = np.zeros((2400, 1080, 3), dtype=np.uint8)

        assert templates["header_restore_sta"] is not None
        assert templates["button_cancel"] is not None
        canvas[350:410, 440:640] = templates["header_restore_sta"]
        canvas[1480:1520, 490:590] = templates["button_cancel"]

        state, meta = detector.detect(canvas)
        assert state == GameState.STAMINA_EMPTY
        assert "cancel_button" in meta

    def test_state_detector_filter_modal(self) -> None:
        templates: dict[str, np.ndarray | None] = {
            "button_remove_all": _make_synthetic_pattern(50, 150, 150),
        }
        vision = Vision(template_loader=templates.get)
        detector = StateDetector(vision)
        canvas = np.zeros((2400, 1080, 3), dtype=np.uint8)

        assert templates["button_remove_all"] is not None
        canvas[1575:1625, 465:615] = templates["button_remove_all"]

        state, _ = detector.detect(canvas)
        assert state == GameState.FILTER_MODAL


class TestFriendLeaderFallback:
    """Tests the Friend Leader resolution hierarchy and fallback logic."""

    def test_identical_card_highest_priority(self) -> None:
        leader = _make_card(1001, "SSJ Goku", main_cats=[10])
        cand1 = _make_card(1002, "SSJ Vegeta", main_cats=[10])
        cand2 = _make_card(1001, "SSJ Goku Dupe", main_cats=[10])

        friend = select_best_friend_leader([leader], [cand1, cand2])
        assert friend.id == 1001
        assert friend.is_friend_leader is True

    def test_compatible_candidate_selection_when_covering_five_members(self) -> None:
        leader = _make_card(1001, "SSJ Goku", category_ids=[10, 20], main_cats=[10])
        team = [leader] + [
            _make_card(2000 + i, f"Member {i}", category_ids=[10, 20]) for i in range(5)
        ]
        cand = _make_card(
            9001, "Compatible Leader", category_ids=[10], main_cats=[10], base_boost=200.0
        )

        friend = select_best_friend_leader(team, [cand])
        assert friend.id == 9001
        assert friend.is_friend_leader is True

    def test_fallback_to_exact_copy_of_leader_when_pool_incompatible_or_empty(self) -> None:
        leader = _make_card(1001, "SSJ Goku", category_ids=[10], main_cats=[10])
        team = [leader] + [_make_card(2000 + i, f"Member {i}", category_ids=[10]) for i in range(5)]

        # Case 1: Empty candidate pool
        friend_empty = select_best_friend_leader(team, [])
        assert friend_empty.id == leader.id
        assert friend_empty.is_friend_leader is True

        # Case 2: Incompatible pool (does not cover leader category)
        cand_incompat = _make_card(9999, "Incompatible", category_ids=[99], main_cats=[99])
        friend_incompat = select_best_friend_leader(team, [cand_incompat])
        assert friend_incompat.id == leader.id
        assert friend_incompat.is_friend_leader is True


class TestStageFarmLifecycle:
    """Tests BotEngine stage farm task lifecycle."""

    def test_bot_engine_start_stage_farm_lifecycle(self) -> None:
        engine = BotEngine()
        engine.adb = ADBClient()
        engine.adb.is_connected = lambda: True
        engine.adb.screencap = lambda: np.zeros((2400, 1080, 3), dtype=np.uint8)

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


class TestVisionROIBenchmark:
    """Benchmark ROI template matching limited to 10 iterations to prevent latency regressions."""

    def test_vision_roi_match_benchmark_10_iterations(self) -> None:
        screen = np.zeros((2400, 1080, 3), dtype=np.uint8)
        tmpl = np.zeros((60, 120, 3), dtype=np.uint8)
        cv2.circle(tmpl, (60, 30), 20, (255, 200, 50), -1)

        y1, y2 = 1800, 2000
        x1, x2 = 500, 900
        screen[1850:1910, 600:720] = tmpl

        roi = screen[y1:y2, x1:x2]
        c_roi = np.ascontiguousarray(roi) if not roi.flags.c_contiguous else roi

        # Warm-up
        res = cv2.matchTemplate(c_roi, tmpl, cv2.TM_CCOEFF_NORMED)
        _ = cv2.minMaxLoc(res)

        import os
        import statistics

        samples_ms: list[float] = []
        max_val = 0.0
        max_loc = (0, 0)
        for _ in range(10):
            t0 = time.perf_counter()
            res = cv2.matchTemplate(c_roi, tmpl, cv2.TM_CCOEFF_NORMED)
            _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(res)
            samples_ms.append((time.perf_counter() - t0) * 1000.0)

        median_ms = statistics.median(samples_ms)
        budget_ms = 35.0 if os.environ.get("CI") else 15.0
        assert max_val >= 0.99
        assert max_loc == (100, 50)
        assert median_ms < budget_ms, (
            f"Median ROI matching took too long: {median_ms:.2f}ms (budget {budget_ms:.1f}ms)"
        )


class TestPostStageRankUpRecovery:
    """Verify Rank Up / Level Up popup dismissal after Attempt Again."""

    def test_post_results_unknown_taps_burst_to_advance_rank_up(self) -> None:
        from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask

        adb = FakeADBClient()
        vision = MagicMock()
        task = StageFarmTask(adb=adb, vision=vision, config={"bot": {"loop_delay": 0.0}})

        # Cycle 1 after Attempt Again: waits briefly before blind advance
        assert task.advance_post_results_popup(1080, 2400, {}, 1, post_results=True) is False
        assert adb.tap_history == []

        # Cycle 2: taps center + lower OK + modal OK to clear Rank Up / Level Up screen
        assert task.advance_post_results_popup(1080, 2400, {}, 2, post_results=True) is True
        coords = [(t["x"], t["y"]) for t in adb.tap_history]
        assert (540, 1200) in coords
        assert (540, 2040) in coords
        assert (540, 1728) in coords

    def test_post_results_with_ok_button_taps_ok_immediately(self) -> None:
        from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask

        adb = FakeADBClient()
        vision = MagicMock()
        task = StageFarmTask(adb=adb, vision=vision, config={"bot": {"loop_delay": 0.0}})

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
        coords = [(t["x"], t["y"]) for t in adb.tap_history]
        assert coords == [(540, 1200), (540, 1850)]

    def test_unknown_screen_without_post_results_never_blind_taps(self) -> None:
        from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask

        adb = FakeADBClient()
        vision = MagicMock()
        task = StageFarmTask(adb=adb, vision=vision, config={"bot": {"loop_delay": 0.0}})

        for cycle in (1, 2, 3, 6, 9):
            assert (
                task.advance_post_results_popup(1080, 2400, {}, cycle, post_results=False) is False
            )
        assert adb.tap_history == []

    def test_stop_interrupts_wait_check_and_adb_delay_immediately(self) -> None:
        import threading

        from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask

        adb = ADBClient(serial="fake-serial")
        vision = MagicMock()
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

    def test_detects_rank_up_banner_and_advances_stage_farm(self) -> None:
        from contextlib import nullcontext

        from dokkan_scouter.automation.tasks.stage_farm import StageFarmTask
        from dokkan_scouter.automation.vision import screen_finders

        # Synthetic 1080x2400 Rank Up screen (BGR): green RANK header, dark modal, cyan top border
        rank_up_frame = np.full((2400, 1080, 3), (60, 20, 20), dtype=np.uint8)
        rank_up_frame[int(2400 * 0.22) : int(2400 * 0.32), int(1080 * 0.05) : int(1080 * 0.95)] = (
            20,
            130,
            30,
        )
        rank_up_frame[int(2400 * 0.36) : int(2400 * 0.56), :] = (5, 5, 5)
        rank_up_frame[int(2400 * 0.340) : int(2400 * 0.350), :] = (255, 220, 0)

        assert screen_finders.is_rank_up_screen(rank_up_frame) is True

        # Now Loading frame (dark band without green RANK panel or cyan border) must not match
        loading_frame = np.full((2400, 1080, 3), (60, 20, 20), dtype=np.uint8)
        loading_frame[int(2400 * 0.42) : int(2400 * 0.58), :] = (5, 5, 5)
        assert screen_finders.is_rank_up_screen(loading_frame) is False

        vision = MagicMock()
        vision.frame_context = MagicMock(return_value=nullcontext())
        vision.find_template.return_value = None
        detector = StateDetector(vision)
        state, _ = detector.detect(
            rank_up_frame,
            expected_states=(GameState.BATTLE_SCREEN, GameState.RANK_UP, GameState.RESULTS_SCREEN),
        )
        assert state == GameState.RANK_UP

        # Verify StageFarmTask advances past RANK_UP and still counts the run on RESULTS_SCREEN
        adb = FakeADBClient()
        frames = [
            np.zeros((2400, 1080, 3), dtype=np.uint8),
            rank_up_frame,
            np.zeros((2400, 1080, 3), dtype=np.uint8),
        ]
        adb.screencap = MagicMock(side_effect=frames)
        task = StageFarmTask(
            adb=adb, vision=vision, config={"bot": {"loop_delay": 0.0}}, runs=1, use_meat=False
        )
        task.detector = MagicMock()
        task.detector.detect.side_effect = [
            (GameState.BATTLE_SCREEN, {"auto_button": (900, 1800)}),
            (GameState.RANK_UP, {}),
            (GameState.RESULTS_SCREEN, {"ok_button": (776, 2045)}),
        ]
        task.run()
        assert task.runs_completed == 1
        assert (540, 1200) in [(t["x"], t["y"]) for t in adb.tap_history]

    def test_eza_repeat_current_infinite_never_navigates_home(self) -> None:
        from dokkan_scouter.automation.tasks.eza_farm import EZAFarmTask

        adb = FakeADBClient()
        vision = MagicMock()
        vision.find_template.return_value = None
        frame = np.zeros((2400, 1080, 3), dtype=np.uint8)
        adb.screencap = MagicMock(return_value=frame)

        task = EZAFarmTask(
            adb=adb,
            vision=vision,
            config={"bot": {"loop_delay": 0.0}},
            target_level=None,
        )
        detector_mock = MagicMock()
        task.detector = detector_mock
        seq: list[tuple[GameState, dict[str, object]]] = [
            (GameState.EZA_SELECT, {"eza_button": (540, 1656)}),
            (GameState.FRIEND_SELECT, {"friend_card": (540, 900)}),
            (GameState.TEAM_CONFIRM, {"start_button": (540, 1900)}),
            (GameState.BATTLE_SCREEN, {"auto_button": (900, 1800)}),
            (GameState.RESULTS_SCREEN, {"ok_button": (540, 2045)}),
            (GameState.UNKNOWN, {}),
            (GameState.UNKNOWN, {}),
            (GameState.EZA_SELECT, {"eza_button": (540, 1656)}),
            (GameState.HOME_SCREEN, {}),
        ]
        call_idx = 0

        def _detect_seq(*_args: object, **_kwargs: object) -> tuple[GameState, dict[str, object]]:
            nonlocal call_idx
            idx = call_idx
            call_idx += 1
            if idx >= len(seq) - 1:
                task.stop()
                return seq[-1]
            return seq[idx]

        detector_mock.detect.side_effect = _detect_seq
        task.run()

        assert task.runs_completed == 1
        assert task.target_level is None
        coords = [(t["x"], t["y"]) for t in adb.tap_history]
        # Never taps HOME (102, 2049) or bottom nav bar (540, 2040) on UNKNOWN post-results
        assert (int(1080 * 0.095), int(2400 * 0.854)) not in coords
        assert (540, 2040) not in coords
        assert (540, 1656) in coords

    def test_detects_eza_clear_bonus_banner_as_rank_up(self) -> None:
        from contextlib import nullcontext

        from dokkan_scouter.automation.vision import screen_finders

        # Synthetic 1080x2400 EZA Clear Bonus screen (BGR): green RANK header, dark modal, yellow bottom border
        bonus_frame = np.full((2400, 1080, 3), (60, 20, 20), dtype=np.uint8)
        bonus_frame[int(2400 * 0.22) : int(2400 * 0.32), int(1080 * 0.05) : int(1080 * 0.95)] = (
            20,
            130,
            30,
        )
        bonus_frame[int(2400 * 0.44) : int(2400 * 0.56), :] = (5, 5, 5)
        bonus_frame[int(2400 * 0.575) : int(2400 * 0.595), :] = (0, 220, 220)

        assert screen_finders.is_rank_up_screen(bonus_frame) is True

        vision = MagicMock()
        vision.frame_context = MagicMock(return_value=nullcontext())
        vision.find_template.return_value = None
        detector = StateDetector(vision)
        state, _ = detector.detect(
            bonus_frame,
            expected_states=(GameState.BATTLE_SCREEN, GameState.RANK_UP, GameState.RESULTS_SCREEN),
        )
        assert state == GameState.RANK_UP
