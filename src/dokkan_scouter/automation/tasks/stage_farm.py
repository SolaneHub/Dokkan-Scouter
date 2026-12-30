from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from dokkan_scouter.automation.tasks import link_level_deck as _deck
from dokkan_scouter.automation.tasks.base_task import BaseTask
from dokkan_scouter.automation.vision.game_state import GameState

if TYPE_CHECKING:
    from collections.abc import Callable

    import numpy as np

    from dokkan_scouter.automation.vision import VisionProtocol
    from dokkan_scouter.integrations.adb_client import ADBProtocol

_DIFFICULTY_HIERARCHY: tuple[str, ...] = ("super2", "super", "z_hard")
_DIFFICULTY_RANK: dict[str, int] = {"super2": 3, "super": 2, "z_hard": 1}


class StageFarmTask(BaseTask):
    """
    Automates repeated clearing of a manually selected stage until stamina runs out:
    - User selects stage manually in Dokkan Battle.
    - Bot takes over from current screen (Stage Select, Friend Select, Team Confirm, Map, Battle, Results).
    - Automatically assigns friend supporter.
    - Confirms team and enters stage.
    - Automates Map traversal and 2x Auto-Battle.
    - Smoothly dismisses rewards and uses 'Attempt Again' to restart immediately.
    - Automatically stops cleanly when stamina is depleted (STAMINA_EMPTY).
    - Supports optional max runs target and optional boost toggle.
    """

    def __init__(
        self,
        adb: ADBProtocol,
        vision: VisionProtocol,
        config: dict[str, Any],
        runs: int | None = None,
        use_boost: bool | None = None,
        use_meat: bool | None = None,
        preferred_difficulty: str | None = None,
        auto_swap_links: bool = False,
        filter_ur: bool = False,
        filter_lr: bool = False,
        on_status: Callable[[str], None] | None = None,
        on_run_complete: Callable[[int, int], None] | None = None,
    ) -> None:
        super().__init__(adb, vision, config, on_status, on_run_complete, use_meat=use_meat)
        self.runs_target: int | None = runs if (runs is not None and runs > 0) else None
        self.use_boost: bool | None = use_boost
        self.preferred_difficulty: str | None = (
            preferred_difficulty.lower() if preferred_difficulty else None
        )
        self.auto_swap = auto_swap_links
        self.filter_ur = filter_ur
        self.filter_lr = filter_lr
        self.protected_slots: list[int] = list(
            self.config.get("link_leveling", {}).get("protected_slots", [])
        )
        self.box_filter_initialized = False
        self.ensure_filter_every_run = False
        self.box_confirm_coords: tuple[float, float] = (0.88, 0.88)
        self.cached_filter_screen: np.ndarray | None = None
        self._needs_team_link_check = self.auto_swap
        self._team_prepared_for_run = False
        self.pending_slot_replacement: int | None = None
        self.swapped_count = 0
        self.stamina_depleted = False
        self._last_selected_difficulty: str | None = None
        self._last_stage_tap_ts: float = 0.0
        self._last_team_confirm_tap_ts: float = 0.0

    def open_box_filter(
        self, screen_w: int, screen_h: int, meta: dict[str, Any] | None = None
    ) -> bool:
        """Opens the Character Box Filter / Sort modal from Team Formation screen."""
        return _deck.open_box_filter(self, screen_w, screen_h, meta)

    def set_box_link_filter(
        self,
        mode: str = "level_up_possible",
        screen_w: int | None = None,
        screen_h: int | None = None,
    ) -> bool:
        """Configures Display Order and Link Skill Level filter in the Filter / Sort modal."""
        return _deck.set_box_link_filter(self, mode=mode, screen_w=screen_w, screen_h=screen_h)

    def check_team_links_via_filter(self, screen_w: int, screen_h: int) -> dict[int, bool]:
        """Checks current team slots against Link Level filter and returns maxed slot map."""
        return _deck.check_team_links_via_filter(self, screen_w, screen_h)

    def rebuild_team_from_box(
        self,
        screen_w: int,
        screen_h: int,
        meta: dict[str, Any] | None = None,
        *,
        screen: np.ndarray | None = None,
    ) -> bool:
        """Rebuilds the team from the 'Level Up Possible' box when maxed units are detected."""
        return _deck.rebuild_team_from_box(self, screen_w, screen_h, meta, screen=screen)

    def check_and_swap_team_via_filter(
        self,
        screen_w: int,
        screen_h: int,
        meta: dict[str, Any] | None = None,
        *,
        screen: np.ndarray | None = None,
    ) -> bool:
        """Inspects and swaps maxed-link units on Team Formation if auto_swap is active."""
        return _deck.check_and_swap_team_via_filter(self, screen_w, screen_h, meta, screen=screen)

    def _record_run_completed(self) -> None:
        """Records a completed run and schedules link check for next run if auto_swap is active."""
        self.runs_completed += 1
        self.win_streak += 1
        if self._last_sta_required is not None:
            self.stamina_spent += self._last_sta_required
        if self.auto_swap:
            self._needs_team_link_check = True
        self._team_prepared_for_run = False
        tot_display = self.runs_target if self.runs_target is not None else "∞"
        self.log(f"Stage cleared! [{self.runs_completed}/{tot_display}]")
        self.on_run_complete(
            self.runs_completed, self.runs_target if self.runs_target is not None else 0
        )

    def handle_boost_toggle(self, screen: np.ndarray, w: int, h: int, meta: dict[str, Any]) -> None:
        """Controls the Boost feature according to self.use_boost flag and handles 0/3 depletion."""
        super().handle_boost_toggle(screen, w, h, meta)

    _DIFFICULTY_RETRY_COOLDOWN_S: float = 1.5
    _DIFFICULTY_DOWNGRADE_GUARD_S: float = 6.0

    def _tap_difficulty(
        self,
        diff: str,
        screen: np.ndarray,
        w: int,
        h: int,
        coord: tuple[int, int],
    ) -> None:
        """Records STA cost, taps a difficulty banner, and arms transition guards."""
        self._record_stage_sta_from_row(screen, coord[1], w, h)
        self.log(f"Selecting {diff.upper().replace('_', '-')} difficulty...")
        self.adb.tap(*coord, delay_after=0.6)
        self._last_selected_difficulty = diff
        self._last_stage_tap_ts = time.monotonic()

    def handle_stage_selection(
        self, screen: np.ndarray, w: int, h: int, meta: dict[str, Any]
    ) -> None:
        """Selects difficulty or stage card on the Stage Select screen."""
        self.handle_boost_toggle(screen, w, h, meta)
        now = time.monotonic()
        elapsed = now - self._last_stage_tap_ts

        # 1. Preferred difficulty if explicitly requested
        if self.preferred_difficulty:
            pref_key = f"diff_{self.preferred_difficulty}"
            if pref_key in meta:
                if (
                    self._last_selected_difficulty == self.preferred_difficulty
                    and elapsed < self._DIFFICULTY_RETRY_COOLDOWN_S
                ):
                    return
                self._tap_difficulty(self.preferred_difficulty, screen, w, h, meta[pref_key])
                return

        # 2. Check available difficulty templates in hierarchy
        for diff in _DIFFICULTY_HIERARCHY:
            diff_key = f"diff_{diff}"
            if diff_key not in meta:
                continue
            if (
                self._last_selected_difficulty is not None
                and elapsed < self._DIFFICULTY_DOWNGRADE_GUARD_S
                and _DIFFICULTY_RANK.get(diff, 0)
                < _DIFFICULTY_RANK.get(self._last_selected_difficulty, 0)
            ):
                # Higher difficulty banner often flashes/fades right after tap; wait for transition.
                return
            if (
                self._last_selected_difficulty == diff
                and elapsed < self._DIFFICULTY_RETRY_COOLDOWN_S
            ):
                return
            self._tap_difficulty(diff, screen, w, h, meta[diff_key])
            return

        if (
            self._last_selected_difficulty is not None
            and elapsed < self._DIFFICULTY_DOWNGRADE_GUARD_S
        ):
            return

        if "stage_saiyan_training" in meta:
            self.log("🥋 Selecting stage '1. Saiyan Training'...")
            self.adb.tap(*meta["stage_saiyan_training"], delay_after=0.6)
            return

        if "stage_area39_3" in meta:
            self.adb.tap(int(w * 0.50), meta["stage_area39_3"][1], delay_after=0.6)
            return

        if "stage_area35_1" in meta:
            self.adb.tap(int(w * 0.50), meta["stage_area35_1"][1], delay_after=0.6)
            return

        # 3. Fallback: tap center (~50% X, ~55% Y) where Dokkan stage/difficulty cards are located
        self.log("Tapping stage/difficulty card to enter...")
        self.adb.tap(int(w * 0.50), int(h * 0.55), delay_after=0.6)

    def run(self) -> None:
        """Main Stage Auto-Clear loop."""
        self.is_running = True
        self.runs_completed = 0
        self.win_streak = 0
        self.stamina_spent = 0
        self.stamina_depleted = False
        self.reset_watchdog()

        runs_display = (
            str(self.runs_target) if self.runs_target is not None else "until stamina is depleted"
        )
        boost_display = (
            "ON" if self.use_boost is True else ("OFF" if self.use_boost is False else "AUTO")
        )
        diff_display = self.preferred_difficulty.upper() if self.preferred_difficulty else "Auto"

        swap_display = "ON" if self.auto_swap else "OFF"
        self.log(
            f"Starting Stage Farm: {runs_display} runs scheduled "
            f"(Boost: {boost_display}, Diff: {diff_display}, Auto-Swap Links: {swap_display})."
        )

        unknown_counter = 0
        screencap_error_streak = 0
        in_run = False
        battle_seen = False
        post_results = False
        battle_poll_delay = min(float(self.config.get("bot", {}).get("loop_delay", 0.4)), 0.35)
        fast_poll_delay = 0.08

        while not self._stop_event.is_set() and (
            self.runs_target is None or self.runs_completed < self.runs_target
        ):
            self._pause_event.wait()
            if self._stop_event.is_set():
                break

            if not self.adb.is_connected():
                if self.handle_disconnect("device disconnected"):
                    continue
                self.wait_check(0.5)
                continue

            try:
                screen: Any = self.adb.screencap()
                if screen is None or not hasattr(screen, "shape") or len(screen.shape) < 2:
                    screencap_error_streak += 1
                    backoff = min(4.0, 0.5 * (2 ** min(screencap_error_streak - 1, 3)))
                    self.wait_check(backoff)
                    continue
            except Exception as e:
                if self.handle_disconnect(str(e)):
                    continue
                screencap_error_streak += 1
                backoff = min(4.0, 0.5 * (2 ** min(screencap_error_streak - 1, 3)))
                self.log(f"⚠️ Screencap error (retry in {backoff:.1f}s): {e!s}")
                self.wait_check(backoff)
                continue
            screencap_error_streak = 0
            if self._stop_event.is_set():
                break

            h, w = screen.shape[:2]
            with self.vision.frame_context(screen):
                state, meta = self.detector.detect(
                    screen,
                    expected_states=(
                        GameState.BATTLE_SCREEN,
                        GameState.MAP_SCREEN,
                        GameState.RESULTS_SCREEN,
                        GameState.RANK_UP,
                        GameState.TEAM_CONFIRM,
                        GameState.TEAM_EDIT,
                        GameState.STAGE_SELECT,
                        GameState.FRIEND_SELECT,
                        GameState.KO_SCREEN,
                        GameState.HOME_SCREEN,
                    ),
                    prev_state=self.current_state,
                    only_expected=True,
                )
                if self._stop_event.is_set():
                    break
                self.current_state = state
                if self.check_watchdog(state):
                    break
                if state not in (GameState.STAGE_SELECT, GameState.UNKNOWN):
                    self._last_selected_difficulty = None
                if state not in (
                    GameState.UNKNOWN,
                    GameState.RESULTS_SCREEN,
                    GameState.RANK_UP,
                    GameState.FRIEND_REQUEST,
                    GameState.KO_SCREEN,
                ):
                    post_results = False

                # Box full safety check (only possible on post-battle / unknown modal screens)
                if state in (
                    GameState.UNKNOWN,
                    GameState.RESULTS_SCREEN,
                ) and self.vision.find_template(screen, "popup_box_full"):
                    if self.stop_on_box_full:
                        self.log(
                            "📦 Character Box full! Sell or train Hercule statues and restart."
                        )
                        self.stop()
                        break
                    self.log("📦 Character Box full detected (stop_on_box_full=False): continuing.")

                # 1. Stamina Empty (Refill with Aged Meat if meat mode enabled, otherwise stop cleanly)
                if state == GameState.STAMINA_EMPTY:
                    unknown_counter = 0
                    if self.get_stamina_refill_mode() == "meat":
                        if self.handle_stamina_refill(w, h, meta):
                            self.wait_check(0.35)
                            continue
                        if self._stop_event.is_set():
                            break
                    elif "cancel_button" in meta:
                        self.adb.tap(*meta["cancel_button"], delay_after=0.6)
                    else:
                        self.adb.tap(int(w * 0.50), int(h * 0.785), delay_after=0.6)

                    self.stamina_depleted = True
                    self.log("⚡ Stamina depleted! Stage farming completed successfully.")
                    self.stop()
                    break

                # 2. Stage & Difficulty Selection
                if state == GameState.STAGE_SELECT:
                    unknown_counter = 0
                    if in_run and battle_seen:
                        in_run = False
                        battle_seen = False
                        self._record_run_completed()

                    if self.runs_target is not None and self.runs_completed >= self.runs_target:
                        self.log(f"Target of {self.runs_completed} runs reached!")
                        self.stop()
                        break

                    self.handle_stage_selection(screen, w, h, meta)
                    self.wait_check(0.25)
                    continue

                # 3. Friend Selection
                if state == GameState.FRIEND_SELECT:
                    unknown_counter = 0
                    if in_run and battle_seen:
                        in_run = False
                        battle_seen = False
                        self._record_run_completed()

                    if self.runs_target is not None and self.runs_completed >= self.runs_target:
                        self.log(f"Target of {self.runs_completed} runs reached!")
                        self.stop()
                        break

                    self.handle_friend_select(w, h, meta)
                    self.wait_check(0.25)
                    continue

                # 4. Team Confirmation Screen
                if state == GameState.TEAM_CONFIRM:
                    unknown_counter = 0
                    self.handle_boost_toggle(screen, w, h, meta)
                    if self.auto_swap and (
                        not self.box_filter_initialized or self._needs_team_link_check
                    ):
                        self.check_and_swap_team_via_filter(w, h, meta, screen=screen)
                        self._last_team_confirm_tap_ts = time.monotonic()
                        if self.box_filter_initialized:
                            self._needs_team_link_check = False
                            self._team_prepared_for_run = True
                        self.wait_check(0.25)
                        continue
                    self.handle_team_confirm_friend_reset(w, h, meta, screen=screen)
                    self.tap_start_team(w, h, meta)
                    in_run = True
                    battle_seen = False
                    self._team_prepared_for_run = False
                    self.wait_check(0.35)
                    continue

                # 4b. Team Edit Screen (confirm formation after swap)
                if state == GameState.TEAM_EDIT:
                    unknown_counter = 0
                    if (time.monotonic() - self._last_team_confirm_tap_ts) < 4.5:
                        self.wait_check(0.25)
                        continue
                    c_match = self.vision.find_template(screen, "button_confirm_formation")
                    if c_match:
                        cx, cy = c_match[0], c_match[1]
                        # Skip dimmed fade-out transition frames to avoid tapping Support Memory
                        if _deck.is_confirm_button_dimmed(screen, cx, cy):
                            self.wait_check(0.25)
                            continue
                        self.adb.tap(cx, cy, delay_after=0.5)
                        self._last_team_confirm_tap_ts = time.monotonic()
                    else:
                        self.adb.tap(int(w * 0.88), int(h * 0.88), delay_after=0.5)
                        self._last_team_confirm_tap_ts = time.monotonic()
                    continue

                # 5. Map Screen
                if state == GameState.MAP_SCREEN:
                    unknown_counter = 0
                    in_run = True
                    battle_seen = True
                    self.handle_map(w, h, meta, screen=screen)
                    self.wait_check(battle_poll_delay)
                    continue

                # 6. Battle Screen
                if state == GameState.BATTLE_SCREEN:
                    unknown_counter = 0
                    in_run = True
                    battle_seen = True
                    self.handle_battle(w, h, meta, screen=screen)
                    self.wait_check(battle_poll_delay)
                    continue

                # 7. KO Screen
                if state == GameState.KO_SCREEN:
                    unknown_counter = 0
                    post_results = True
                    battle_seen = True
                    self.adb.tap(int(w * 0.50), int(h * 0.50), delay_after=0.2)
                    continue

                # 7b. Rank Up / Level Progression Screen
                if state == GameState.RANK_UP:
                    unknown_counter = 0
                    post_results = True
                    battle_seen = True
                    self.handle_rank_up(w, h)
                    continue

                # 8. Results Screen & Rewards
                if state == GameState.RESULTS_SCREEN:
                    unknown_counter = 0
                    post_results = True
                    if in_run and battle_seen:
                        in_run = False
                        battle_seen = False
                        self._record_run_completed()

                        if self.runs_target is not None and self.runs_completed >= self.runs_target:
                            self.log(f"Target of {self.runs_completed} runs reached!")
                            self.dismiss_results_and_popups(
                                w, h, meta, prefer_again=False, screen=screen
                            )
                            self.stop()
                            break

                    prefer_again = (
                        self.runs_target is None or self.runs_completed < self.runs_target
                    )
                    self.dismiss_results_and_popups(
                        w, h, meta, prefer_again=prefer_again, screen=screen
                    )
                    self.wait_check(0.35)
                    continue

                # 9. Friend Request Popup
                if state == GameState.FRIEND_REQUEST:
                    unknown_counter = 0
                    post_results = True
                    self.dismiss_results_and_popups(w, h, meta, prefer_again=False, screen=screen)
                    if in_run and battle_seen:
                        in_run = False
                        battle_seen = False
                        self._record_run_completed()
                    self.wait_check(0.25)
                    continue

                # 10. Game Over Screen
                if state == GameState.GAME_OVER:
                    self.runs_failed += 1
                    self.win_streak = 0
                    self.log("Defeat detected (Game Over)! Cancelling revival and stopping task.")
                    if "cancel_button" in meta:
                        self.adb.tap(*meta["cancel_button"], delay_after=0.6)
                    else:
                        self.adb.tap(int(w * 0.35), int(h * 0.60), delay_after=0.6)
                    self.stop()
                    break

                # 11. Home Screen notice
                if state == GameState.HOME_SCREEN:
                    self.log("Home screen detected: please enter the desired stage manually.")
                    self.wait_check(1.0)
                    continue

                # 11b. Loading screen (wait cleanly without firing blind taps)
                if state == GameState.LOADING:
                    unknown_counter = 0
                    self.wait_check(0.35)
                    continue

                # 12. Modal dialogs or unknown screens
                unknown_counter += 1
                if (
                    "ok_button" in meta
                    or "close_button" in meta
                    or "cancel_button" in meta
                    or post_results
                ):
                    self.advance_post_results_popup(
                        w, h, meta, unknown_counter, post_results=post_results
                    )

            self.wait_check(battle_poll_delay if in_run and not post_results else fast_poll_delay)

        self.is_running = False
        self.log(f"Stage farming finished: {self.runs_completed} runs executed.")
