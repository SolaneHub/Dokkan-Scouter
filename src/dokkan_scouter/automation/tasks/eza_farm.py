from __future__ import annotations

from typing import TYPE_CHECKING, Any

from dokkan_scouter.automation.tasks.base_task import BaseTask
from dokkan_scouter.automation.vision.game_state import GameState

if TYPE_CHECKING:
    from collections.abc import Callable

    from dokkan_scouter.automation.vision import VisionProtocol
    from dokkan_scouter.integrations.adb_client import ADBProtocol


class EZAFarmTask(BaseTask):
    """
    Automates repeated clearing of the currently open Extreme Z-Battle (EZA):
    - User opens the desired EZA screen manually in Dokkan Battle.
    - Bot takes over from current screen (EZA Select, Friend Select, Team Confirm, Battle, Results).
    - Automatically selects friend supporter and confirms team.
    - Ensures 2x speed and Auto-Battle during combat.
    - Advances through K.O., Rank Up, Results, and popups, then taps Challenge/Fight to repeat.
    - Supports infinite clearing (target_level=None) or a target clear count.
    - Stops safely if defeated (Game Over) or if character box is full.
    """

    def __init__(
        self,
        adb: ADBProtocol,
        vision: VisionProtocol,
        config: dict[str, Any],
        target_level: int | None = None,
        on_status: Callable[[str], None] | None = None,
        on_run_complete: Callable[[int, int], None] | None = None,
    ) -> None:
        super().__init__(adb, vision, config, on_status, on_run_complete)
        self.target_level: int | None = (
            target_level if (target_level is not None and target_level > 0) else None
        )
        self.platinum_statues_earned = 0

    def _record_victory(self) -> None:
        """Records cleared stage and calculates estimated Zeni earnings."""
        self.runs_completed += 1
        self.win_streak += 1
        self.platinum_statues_earned += 1
        est_zeni = self.platinum_statues_earned * 1.5
        target_display = str(self.target_level) if self.target_level is not None else "∞"
        self.log(
            f"🏆 EZA stage cleared! [{self.runs_completed}/{target_display} | Platinum Statues: +{self.platinum_statues_earned} (~{f'{est_zeni:.1f}'}M Zeni)]"
        )
        self.on_run_complete(self.runs_completed, self.target_level or 0)

    def run(self) -> None:
        """Main EZA repeat-clear loop."""
        self.is_running = True
        self.runs_completed = 0
        self.win_streak = 0
        self.platinum_statues_earned = 0
        self.reset_watchdog()
        target_display = (
            f"up to {self.target_level} clears" if self.target_level is not None else "infinite (∞)"
        )
        self.log(f"🔥 EZA Farm started ({target_display})!")

        unknown_counter = 0
        in_battle = False
        post_results = False
        battle_poll_delay = min(float(self.config.get("bot", {}).get("loop_delay", 0.4)), 0.35)
        fast_poll_delay = 0.08

        while not self._stop_event.is_set():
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
                    self.wait_check(0.5)
                    continue
            except Exception as e:
                if self.handle_disconnect(str(e)):
                    continue
                self.log(f"⚠️ Screencap error: {e!s}")
                self.wait_check(0.5)
                continue
            if self._stop_event.is_set():
                break

            h, w = screen.shape[:2]
            with self.vision.frame_context(screen):
                state, meta = self.detector.detect(
                    screen,
                    expected_states=(
                        GameState.BATTLE_SCREEN,
                        GameState.RESULTS_SCREEN,
                        GameState.RANK_UP,
                        GameState.EZA_SELECT,
                        GameState.TEAM_CONFIRM,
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

                # 1. EZA Level Select Screen (Challenge / Next Level)
                if state == GameState.EZA_SELECT:
                    unknown_counter = 0
                    if in_battle:
                        in_battle = False
                        self._record_victory()
                        if (
                            self.target_level is not None
                            and self.runs_completed >= self.target_level
                        ):
                            self.log(
                                f"🎉 REACHED TARGET LEVEL {self.target_level}! EZA climb completed!"
                            )
                            self.stop()
                            break

                    if "eza_button" in meta:
                        x, y = meta["eza_button"]
                    else:
                        x, y = int(w * 0.50), int(h * 0.69)
                    self.log(f"Starting next EZA level (tap at {x}, {y})...")
                    self.adb.tap(x, y, delay_after=0.65)
                    continue

                # 2. Friend Supporter Selection
                if state == GameState.FRIEND_SELECT:
                    unknown_counter = 0
                    if in_battle:
                        in_battle = False
                        self._record_victory()
                        if (
                            self.target_level is not None
                            and self.runs_completed >= self.target_level
                        ):
                            self.log(
                                f"🎉 REACHED TARGET LEVEL {self.target_level}! EZA climb completed!"
                            )
                            self.stop()
                            break

                    self.handle_friend_select(w, h, meta)
                    self.wait_check(0.25)
                    continue

                # 3. Team Confirmation Screen
                if state == GameState.TEAM_CONFIRM:
                    unknown_counter = 0
                    self.tap_start_team(w, h, meta)
                    in_battle = True
                    self.wait_check(0.55)
                    continue

                # 4. Boss Battle Active
                if state == GameState.BATTLE_SCREEN:
                    unknown_counter = 0
                    in_battle = True
                    self.handle_battle(w, h, meta, screen=screen)
                    self.wait_check(battle_poll_delay)
                    continue

                # 5. K.O. Screen
                if state == GameState.KO_SCREEN:
                    unknown_counter = 0
                    post_results = True
                    self.log("💥 Boss defeated! Advancing past K.O...")
                    self.adb.tap_burst(
                        [(int(w * 0.50), int(h * 0.50)), (int(w * 0.50), int(h * 0.85))],
                        interval_ms=50,
                    )
                    self.wait_check(0.2)
                    continue

                # 5b. Rank Up / Level Progression Screen
                if state == GameState.RANK_UP:
                    unknown_counter = 0
                    post_results = True
                    self.log("🎖️ Rank Up / Clear Bonus detected! Advancing...")
                    self.adb.tap(int(w * 0.50), int(h * 0.50), delay_after=0.25)
                    continue

                # 6. Results / Clear / Rewards Screen
                if state == GameState.RESULTS_SCREEN:
                    unknown_counter = 0
                    post_results = True
                    self.log("Results screen: pressed OK...")
                    ok_pos = (
                        meta["ok_button"] if "ok_button" in meta else (int(w * 0.50), int(h * 0.85))
                    )
                    self.adb.tap_burst([(int(w * 0.50), int(h * 0.50)), ok_pos], interval_ms=50)
                    self.wait_check(0.55)
                    continue

                # 7. Friend Request Popup
                if state == GameState.FRIEND_REQUEST:
                    unknown_counter = 0
                    post_results = True
                    self.dismiss_results_and_popups(w, h, meta, prefer_again=False, screen=screen)
                    self.wait_check(0.25)
                    continue

                # 8. Game Over Safety Check
                if state == GameState.GAME_OVER:
                    self.runs_failed += 1
                    self.win_streak = 0
                    self.log("⚠️ EZA defeat! Boss is too strong for current team.")
                    self.log(
                        "Battle defeated. Cancelling continuation (no Dragon Stones used). Stopping bot."
                    )
                    if "cancel_button" in meta:
                        self.adb.tap(*meta["cancel_button"], delay_after=0.5)
                    else:
                        self.adb.tap(int(w * 0.35), int(h * 0.60), delay_after=0.5)
                    self.stop()
                    break

                # 9. Home Screen notice (never auto-navigate away)
                if state == GameState.HOME_SCREEN:
                    unknown_counter = 0
                    self.log("Home screen detected: please enter the desired EZA manually.")
                    self.wait_check(1.0)
                    continue

                # 10. Unknown / Post-Battle Transition Screen
                unknown_counter += 1
                if "ok_button" in meta or "close_button" in meta or "cancel_button" in meta:
                    self.advance_post_results_popup(
                        w, h, meta, unknown_counter, post_results=post_results
                    )
                elif (
                    (post_results or not in_battle)
                    and unknown_counter >= 4
                    and unknown_counter % 2 == 0
                ):
                    # Tap only safe upper-center (never bottom nav bar y=0.85 where Summon/Home sit)
                    self.log(f"Advancing post-battle screen safely (cycle {unknown_counter})...")
                    self.adb.tap(int(w * 0.50), int(h * 0.45), delay_after=0.2)

            self.wait_check(
                battle_poll_delay if in_battle and not post_results else fast_poll_delay
            )

        self.is_running = False
        tot_zeni = self.platinum_statues_earned * 1.5
        self.log(
            f"🏁 EZA session finished: {self.runs_completed} stages cleared. Estimated Zeni: ~{f'{tot_zeni:.1f}'}M."
        )
