from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Any, cast

import numpy as np

from dokkan_scouter.automation.stamina_meat import (
    AgedMeatPlanner,
    inspect_restore_sta_screen,
    parse_confirm_sta_requirements,
)
from dokkan_scouter.automation.tasks import task_recovery
from dokkan_scouter.automation.vision import VisionProtocol, screen_finders
from dokkan_scouter.automation.vision.game_state import GameState, StateDetector

if TYPE_CHECKING:
    from collections.abc import Callable

    from dokkan_scouter.integrations.adb_client import ADBProtocol


class BaseTask:
    """Base class for all Dokkan Battle automation tasks."""

    def __init__(
        self,
        adb: ADBProtocol,
        vision: VisionProtocol,
        config: dict[str, Any],
        on_status: Callable[[str], None] | None = None,
        on_run_complete: Callable[[int, int], None] | None = None,
        use_meat: bool | None = None,
    ) -> None:
        self.adb = adb
        self.vision = vision
        self.config = config
        self.detector = StateDetector(vision)
        on_status_cb: Callable[[str], None] = on_status or (lambda _msg: None)
        on_complete_cb: Callable[[int, int], None] = on_run_complete or (lambda _curr, _tot: None)
        self.on_status = on_status_cb
        self.on_run_complete = on_complete_cb
        self.use_meat: bool | None = use_meat
        self.meat_planner = AgedMeatPlanner()

        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Unpaused by default
        set_interrupt = getattr(adb, "set_interrupt_event", None)
        if callable(set_interrupt):
            set_interrupt(self._stop_event)

        self.runs_completed = 0
        self.runs_failed = 0
        self.runs_target = 0
        self.win_streak = 0
        self.stamina_spent = 0
        self.started_at: float | None = None
        self.auto_recover = True
        self.friend_fallback = False
        self.stone_guard = True
        self.watchdog_timeout_s = 180
        self.stop_on_box_full = True
        self.auto_pause_on_disconnect = True
        self.last_error: str | None = None
        self.current_state = GameState.UNKNOWN
        self._watchdog_state = GameState.UNKNOWN
        self._state_entered_at = time.monotonic()
        self.is_running = False
        self._last_auto_map_tap_ts = 0.0
        self._last_auto_battle_tap_ts = 0.0
        self._auto_toggle_cooldown_s = 3.0
        self._missing_auto_controls_count = 0
        self._attempt_again_tapped_ts = 0.0
        self._attempt_again_confirmed_ts = 0.0
        self._last_sta_required: int | None = None
        self._last_sta_current: int | None = None
        self._last_sta_max: int | None = None

    @property
    def last_sta_required(self) -> int | None:
        return self._last_sta_required

    @last_sta_required.setter
    def last_sta_required(self, value: int | None) -> None:
        self._last_sta_required = value

    @property
    def last_sta_current(self) -> int | None:
        return self._last_sta_current

    @property
    def last_sta_max(self) -> int | None:
        return self._last_sta_max

    def record_stage_sta_from_row(
        self, screen: np.ndarray, row_y: int, screen_w: int, screen_h: int
    ) -> None:
        self._record_stage_sta_from_row(screen, row_y, screen_w, screen_h)

    def _record_stage_sta_from_row(
        self, screen: np.ndarray, row_y: int, screen_w: int, screen_h: int
    ) -> None:
        """Reads STA cost from the selected difficulty banner (avoiding double-counting when Boost is already ON)."""
        if not np.any(screen):
            return
        try:
            import re

            from dokkan_scouter.automation.vision import get_shared_ocr

            y1 = max(0, row_y - int(screen_h * 0.025))
            y2 = min(screen_h, row_y + int(screen_h * 0.025))
            x1 = int(screen_w * 0.65)
            strip = screen[y1:y2, x1:]
            ocr_engine = get_shared_ocr(getattr(self.vision, "ocr_engine", None))
            if ocr_engine is None:
                return
            res: Any
            res, _ = ocr_engine(strip)
            ocr_items: list[Any] = cast("list[Any]", res) if isinstance(res, list) else []
            text_parts: list[str] = []
            for item in ocr_items:
                if isinstance(item, (list, tuple)):
                    item_seq = cast("list[Any] | tuple[Any, ...]", item)
                    if len(item_seq) >= 2:
                        text_parts.append(str(item_seq[1]))
            texts = " ".join(text_parts)
            m = re.search(r"(?:STA\s*)?(\d{1,3})", texts, re.IGNORECASE)
            if m:
                cost = int(m.group(1))
                had_boost_off = bool(self.vision.find_template(screen, "button_boost_off"))
                # Banner in `screen` showed unboosted cost only when button_boost_off was visible;
                # if Boost was already ON, banner already includes the 2x multiplier.
                if had_boost_off and getattr(self, "use_boost", None) is True:
                    cost *= 2
                elif not had_boost_off and getattr(self, "use_boost", None) is False:
                    cost = max(1, cost // 2)
                if 5 <= cost <= 200:
                    self._last_sta_required = cost
        except Exception as exc:
            logging.getLogger(__name__).debug("Failed to parse stamina requirement: %s", exc)

    def log(self, message: str) -> None:
        """Emits a log message to the registered callback."""
        self.on_status(message)

    def stop(self) -> None:
        """Requests the task loop to terminate."""
        self._stop_event.set()
        self._pause_event.set()
        self.is_running = False
        self.log("Task stop requested...")

    def pause(self) -> None:
        """Pauses the task loop."""
        self._pause_event.clear()
        self.log("Task paused.")

    def resume(self) -> None:
        """Resumes the task loop."""
        self._state_entered_at = time.monotonic()
        self._pause_event.set()
        self.log("Task resumed.")

    def is_paused(self) -> bool:
        """Returns True if the task is currently paused."""
        return not self._pause_event.is_set()

    def reset_watchdog(self, state: GameState = GameState.UNKNOWN) -> None:
        """Resets the watchdog timer for a fresh run or state."""
        self._watchdog_state = state
        self._state_entered_at = time.monotonic()

    def check_watchdog(self, state: GameState) -> bool:
        """Stops the task with an error if ``state`` stays unchanged beyond ``watchdog_timeout_s``."""
        now = time.monotonic()
        if state != self._watchdog_state:
            self._watchdog_state = state
            self._state_entered_at = now
            return False
        if self.watchdog_timeout_s > 0 and (now - self._state_entered_at) > self.watchdog_timeout_s:
            msg = (
                f"Watchdog timeout: stuck in state {state.value} for "
                f">{self.watchdog_timeout_s}s. Stopping task with error."
            )
            self.last_error = msg
            self.log(f"⚠️ {msg}")
            self.stop()
            return True
        return False

    def handle_disconnect(self, reason: str) -> bool:
        """Pauses the task on ADB disconnect when ``auto_pause_on_disconnect`` is enabled."""
        if not self.auto_pause_on_disconnect:
            return False
        self.log(f"⚠️ ADB connection lost ({reason}): auto-pausing task.")
        self.pause()
        return True

    def is_stopped(self) -> bool:
        """Returns True if the task has been asked to stop."""
        return self._stop_event.is_set()

    def run(self) -> None:
        """Main task loop to be overridden by subclasses."""
        raise NotImplementedError

    def wait_check(self, seconds: float) -> None:
        """Waits for specified duration while waking up immediately on stop."""
        start = time.time()
        is_mocked_sleep = getattr(time.sleep, "__module__", "") != "time"
        while (elapsed := time.time() - start) < seconds:
            if self._stop_event.is_set():
                return
            if not self._pause_event.is_set():
                self._pause_event.wait()
                continue
            if is_mocked_sleep:
                time.sleep(0.1)
            elif self._stop_event.wait(timeout=seconds - elapsed):
                return

    def handle_friend_select(
        self, screen_w: int, screen_h: int, meta: dict[str, Any] | None = None
    ) -> None:
        """
        When landing on FRIEND_SELECT, selects the first card available
        to proceed immediately to TEAM_CONFIRM.
        """
        mode = self.config.get("farming", {}).get("friend_selection_mode", "reset_on_confirm")
        if mode == "refresh" and meta and "friend_refresh_button" in meta:
            x, y = meta["friend_refresh_button"]
            self.log(f"Auto-assigning Friend supporter via Refresh button ({x}, {y})...")
            self.adb.tap(x, y, delay_after=0.8)
            return

        # Pick first card in Friend Select list (~50% X, ~32% Y)
        first_card_x = int(screen_w * 0.50)
        first_card_y = int(screen_h * 0.32)
        self.log(
            f"Selecting first supporter card in Friend Select list ({first_card_x}, {first_card_y})..."
        )
        self.adb.tap(first_card_x, first_card_y, delay_after=0.8)

    def handle_team_confirm_friend_reset(
        self,
        screen_w: int,
        screen_h: int,
        meta: dict[str, Any] | None = None,
        screen: np.ndarray | None = None,
    ) -> None:
        """
        In the screen before start (TEAM_CONFIRM), taps the friend reset button
        to auto-assign a friend supporter directly from the game.
        """
        refresh_coord = None
        if meta and "friend_refresh_button" in meta:
            refresh_coord = meta["friend_refresh_button"]
        elif screen is not None:
            match = self.vision.find_template(screen, "button_friend_refresh", threshold=0.80)
            if match:
                refresh_coord = (match[0], match[1])

        if refresh_coord:
            rx, ry = refresh_coord
            self.log(f"Friend reset: tapping auto-assign supporter on TEAM_CONFIRM ({rx}, {ry})...")
            self.adb.tap(rx, ry, delay_after=0.8)
        else:
            # Fallback coordinate for friend reset button on TEAM_CONFIRM (~85% X, ~58.5% Y)
            rx = int(screen_w * 0.85)
            ry = int(screen_h * 0.585)
            self.log(f"Friend reset: tapping auto-assign supporter on TEAM_CONFIRM ({rx}, {ry})...")
            self.adb.tap(rx, ry, delay_after=0.8)

    def _are_boost_bars_empty(self, screen: np.ndarray, boost_x: int, boost_y: int) -> bool:
        """Returns True if the 3 boost charge bars to the left of BOOST OFF are grey/empty (0/3)."""
        return screen_finders.are_boost_bars_empty(screen, boost_x, boost_y)

    def handle_boost_toggle(self, screen: np.ndarray, w: int, h: int, meta: dict[str, Any]) -> None:
        """Controls the Boost feature according to self.use_boost flag and handles 0/3 depletion."""
        if getattr(self, "use_boost", None) is None:
            return

        boost_off_coord = meta.get("boost_off") or self.vision.find_template(
            screen, "button_boost_off"
        )
        had_modal_ok = "ok_button" in meta
        had_cancel = "cancel_button" in meta
        is_stage_or_modal = (
            "diff_super" in meta or "diff_z_hard" in meta or "diff_super2" in meta or had_cancel
        )

        if self.use_boost:
            if boost_off_coord:
                boost_btn_x, boost_btn_y = boost_off_coord[0], boost_off_coord[1]
                self.log("🚀 Boost flag enabled: activating Boost (tapping BOOST OFF)...")
                self.adb.tap(boost_btn_x, boost_btn_y, delay_after=0.5)
                # Check if 0/3 charges depleted popup dialog appears (or boost remained 0/3 OFF)
                try:
                    chk_screen = self.adb.screencap()
                    ok_match = screen_finders.find_ok_button(self.vision, chk_screen)
                    # Depletion modal only appeared if:
                    # 1) There was no OK button previously (e.g. stage select) and now an OK button appeared
                    # 2) Or there was a cancel button previously (e.g. Attempt Again modal) and now the cancel button is gone
                    depleted = False
                    if ok_match:
                        if not had_modal_ok:
                            depleted = True
                        elif had_cancel:
                            cancel_match = self.vision.find_template(chk_screen, "button_cancel")
                            if not cancel_match:
                                depleted = True

                    if depleted and ok_match:
                        self.log(
                            "Boost charges depleted (0/3). Popup dismissed, continuing farming without boost."
                        )
                        self.adb.tap(ok_match[0], ok_match[1], delay_after=0.5)
                        self.use_boost = False
                    else:
                        still_off = self.vision.find_template(chk_screen, "button_boost_off")
                        if (
                            still_off
                            and abs(still_off[0] - boost_btn_x) <= 40
                            and abs(still_off[1] - boost_btn_y) <= 40
                            and self._are_boost_bars_empty(chk_screen, still_off[0], still_off[1])
                        ):
                            self.log(
                                "Boost charges depleted (0/3). Continuing farming without boost."
                            )
                            self.use_boost = False
                except Exception as exc:
                    logging.getLogger(__name__).debug(
                        "Failed to dismiss boost depleted dialog: %s", exc
                    )
            elif is_stage_or_modal:
                self.log("Boost already active.")
        elif not boost_off_coord:
            # Only tap to disable if we are on a screen known to contain a boost button (STAGE_SELECT or modal)
            if is_stage_or_modal:
                boost_btn_x = int(w * 0.64)
                boost_btn_y = int(h * 0.777)
                self.log("Boost flag disabled: turning Boost OFF if active...")
                self.adb.tap(boost_btn_x, boost_btn_y, delay_after=0.4)
        else:
            self.log("Boost already OFF.")

    def tap_friend_first(
        self, screen_w: int, screen_h: int, meta: dict[str, Any] | None = None
    ) -> None:
        """Backwards-compatible alias for handle_friend_select."""
        self.handle_friend_select(screen_w, screen_h, meta)

    def tap_start_team(self, screen_w: int, screen_h: int, meta: dict[str, Any]) -> None:
        """Taps the START button on the team preview screen."""
        self._last_auto_map_tap_ts = 0.0
        self._last_auto_battle_tap_ts = 0.0
        self._attempt_again_tapped_ts = 0.0
        self._attempt_again_confirmed_ts = 0.0
        if "start_button" in meta:
            x, y = meta["start_button"]
        else:
            # Fallback coordinate for START button: bottom right (~75% X, ~88% Y)
            x, y = int(screen_w * 0.75), int(screen_h * 0.88)
        self.log(f"Starting mission (START at {x}, {y})...")
        self.adb.tap(x, y, delay_after=0.4)

    def handle_rank_up(self, screen_w: int, screen_h: int) -> None:
        """Advances past the post-battle Rank Up / Level Progression banner."""
        self.log("🎖️ Rank Up screen detected! Advancing...")
        self.adb.tap(int(screen_w * 0.50), int(screen_h * 0.50), delay_after=0.6)

    def dismiss_results_and_popups(
        self,
        screen_w: int,
        screen_h: int,
        meta: dict[str, Any],
        prefer_again: bool = False,
        screen: np.ndarray | None = None,
    ) -> None:
        """
        Taps to dismiss result screens, rank up, rewards, or OK popups.
        If prefer_again is True and 'Attempt Again' button is available on final results screen,
        taps 'Attempt Again' to restart the stage directly via team management.
        """
        if "dont_send_button" in meta:
            x, y = meta["dont_send_button"]
            self.log(f"Declining friend request at ({x}, {y})...")
            self.adb.tap(x, y, delay_after=0.4)
            return

        if "close_button" in meta:
            x, y = meta["close_button"]
            self.log(f"Tapped Close at ({x}, {y})...")
            self.adb.tap(x, y, delay_after=0.4)
            return

        if screen is None:
            screen = self.adb.screencap()

        # If a modal confirmation dialog is open (e.g. 'Please Confirm' STA dialog after tapping Attempt Again),
        # prioritize confirming the modal dialog instead of looking for Attempt Again in the background!
        is_modal_confirm = "ok_button" in meta and (
            "cancel_button" in meta or (0.40 <= meta["ok_button"][1] / screen_h <= 0.75)
        )
        if is_modal_confirm:
            if getattr(self, "use_boost", None) is not None:
                before_boost_off = meta.get("boost_off") or self.vision.find_template(
                    screen, "button_boost_off"
                )
                self.handle_boost_toggle(screen, screen_w, screen_h, meta)
                toggled_boost = (bool(before_boost_off) and self.use_boost is True) or (
                    not before_boost_off and self.use_boost is False
                )
                if toggled_boost:
                    screen = self.adb.screencap()
            if self.get_stamina_refill_mode() == "meat":
                req_sta, cur_sta, max_sta = parse_confirm_sta_requirements(
                    screen, ocr_engine=getattr(self.vision, "ocr_engine", None)
                )
                if req_sta is not None:
                    self._last_sta_required = req_sta
                if cur_sta is not None:
                    self._last_sta_current = cur_sta
                if max_sta is not None:
                    self._last_sta_max = max_sta
            x, y = meta["ok_button"]
            self.log(f"Tapped OK at ({x}, {y})...")
            self.adb.tap(x, y, delay_after=1.2)
            if self._attempt_again_tapped_ts > 0.0:
                self._attempt_again_confirmed_ts = time.monotonic()
            return

        # Check for 'Attempt Again' on results screen if requested
        if prefer_again:
            now = time.monotonic()
            if (now - self._attempt_again_confirmed_ts) < 4.0 or (
                now - self._attempt_again_tapped_ts
            ) < 1.0:
                return
            again_pos = meta.get(
                "attempt_again_button"
            ) or screen_finders.find_attempt_again_button(self.vision, screen)
            if again_pos:
                self.log(
                    f"🔄 'Attempt Again' detected at ({again_pos[0]}, {again_pos[1]}): restarting stage directly via team management..."
                )
                self._attempt_again_tapped_ts = time.monotonic()
                self.adb.tap(again_pos[0], again_pos[1], delay_after=0.5)
                return
            # Guard: if bottom OK is right-shifted (side-by-side with Attempt Again), never tap OK
            if "ok_button" in meta:
                ok_x, ok_y = meta["ok_button"]
                if (ok_y / screen_h) > 0.75 and (ok_x / screen_w) > 0.55:
                    fallback_again = (int(screen_w * 0.28), ok_y)
                    self.log(
                        f"🔄 'Attempt Again' detected at ({fallback_again[0]}, {fallback_again[1]}): restarting stage directly via team management..."
                    )
                    self._attempt_again_tapped_ts = time.monotonic()
                    self.adb.tap(fallback_again[0], fallback_again[1], delay_after=0.5)
                    return

        if "ok_button" in meta:
            x, y = meta["ok_button"]
            self.log(f"Tapped OK at ({x}, {y})...")
            self.adb.tap_burst(
                [(int(screen_w * 0.50), int(screen_h * 0.50)), (x, y)], interval_ms=80
            )
        else:
            # Tap center to skip counting animations, then tap OK button (50% X, 85% Y)
            ok_x = int(screen_w * 0.50)
            ok_y = int(screen_h * 0.85)
            self.log(f"Advancing results: skip tap and OK press at ({ok_x}, {ok_y})...")
            self.adb.tap_burst([(ok_x, int(screen_h * 0.50)), (ok_x, ok_y)], interval_ms=80)

    def advance_post_results_popup(
        self,
        screen_w: int,
        screen_h: int,
        meta: dict[str, Any],
        unknown_counter: int,
        *,
        post_results: bool = False,
    ) -> bool:
        """Dismisses post-stage Rank Up / Level Up / mission popups after Attempt Again."""
        return task_recovery.advance_post_results_popup(
            self.adb,
            self.log,
            screen_w,
            screen_h,
            meta,
            unknown_counter,
            post_results=post_results,
        )

    def get_stamina_refill_mode(self) -> str:
        """Returns effective stamina refill mode ('meat' or 'none'), honoring the explicit meat flag."""
        if self.use_meat is True:
            return "meat"
        if self.use_meat is False:
            return "none"
        return str(self.config.get("farming", {}).get("stamina_refill_mode", "none")).lower()

    def _consume_meat_from_inspection(self, inspection: Any, cancel_pos: tuple[int, int]) -> bool:
        """Selects Aged Meat (S/M/L) homogeneously from a single-list modal and confirms OK."""
        runs_remaining = (
            max(1, self.runs_target - self.runs_completed)
            if getattr(self, "runs_target", None)
            else None
        )
        return task_recovery.consume_meat_from_inspection(
            self.adb,
            self.vision,
            self.meat_planner,
            self.log,
            inspection,
            cancel_pos,
            runs_remaining=runs_remaining,
            last_sta_required=self._last_sta_required,
            last_sta_current=self._last_sta_current,
            last_sta_max=self._last_sta_max,
        )

    def handle_stamina_refill(self, screen_w: int, screen_h: int, meta: dict[str, Any]) -> bool:
        """
        Handles stamina empty screens cleanly across Dokkan's Restore STA flow:
        1. 'choice': 'Restore STA with Dragon Stone' vs 'Restore STA with Item' -> taps Item 'Select'.
        2. 'select_item': 'Select STA-Restoring Item' (S/M/L icons & counts) -> chooses homogeneously.
        3. 'confirm_item': 'Restore STA' with selected meat, 'Change', '-/+', 'STA After Restoration'
           -> enforces zero overflow (`after_sta <= max_sta`) before tapping OK.
        4. 'list': legacy single-list Aged Meat modal.
        NEVER uses Dragon Stones.
        """
        runs_remaining = (
            max(1, self.runs_target - self.runs_completed)
            if getattr(self, "runs_target", None)
            else None
        )
        ok, sta_current, sta_max = task_recovery.run_stamina_refill_flow(
            self.adb,
            self.vision,
            self.meat_planner,
            self.log,
            self.wait_check,
            mode=self.get_stamina_refill_mode(),
            screen_w=screen_w,
            screen_h=screen_h,
            meta=meta,
            runs_remaining=runs_remaining,
            last_sta_required=self._last_sta_required,
            last_sta_current=self._last_sta_current,
            last_sta_max=self._last_sta_max,
            inspect_screen=inspect_restore_sta_screen,
            stop_event=self._stop_event,
            stone_guard=self.stone_guard,
        )
        self._last_sta_current = sta_current
        self._last_sta_max = sta_max
        return ok

    def ensure_stage_auto_controls(self, screen: np.ndarray) -> bool:
        """
        Always verifies that Auto Map and Auto Battle are active whenever they appear in stage.
        If either appears and is currently OFF (grey), taps it to activate, with a short
        cooldown to prevent double-toggling while the UI updates during animations.
        Returns True if an inactive auto toggle was pressed, False otherwise.
        """
        now = time.monotonic()

        if now - self._last_auto_map_tap_ts >= self._auto_toggle_cooldown_s:
            map_off = screen_finders.find_auto_map_off(self.vision, screen)
            if map_off:
                self.log(f"🗺️ Auto Map is inactive: turning ON at ({map_off[0]}, {map_off[1]})...")
                self.adb.tap(map_off[0], map_off[1], delay_after=0.3)
                self._last_auto_map_tap_ts = time.monotonic()
                return True

        if now - self._last_auto_battle_tap_ts >= self._auto_toggle_cooldown_s:
            battle_off = screen_finders.find_auto_battle_off(self.vision, screen)
            if battle_off:
                self.log(
                    f"⚔️ Auto Battle is inactive: turning ON at ({battle_off[0]}, {battle_off[1]})..."
                )
                self.adb.tap(battle_off[0], battle_off[1], delay_after=0.3)
                self._last_auto_battle_tap_ts = time.monotonic()
                return True

        return False

    def handle_battle(
        self,
        screen_w: int,
        screen_h: int,
        meta: dict[str, Any],
        screen: np.ndarray | None = None,
    ) -> None:
        """Ensures Auto-Battle and Auto-Map are enabled; does not touch screen while auto is active."""
        if "back_green_button" in meta:
            # If a character details sheet was opened, tap the green 3-arrows button at bottom left to close it
            self.adb.tap(*meta["back_green_button"], delay_after=0.4)
            return

        if screen is None:
            screen = self.adb.screencap()
        if self.ensure_stage_auto_controls(screen):
            self._missing_auto_controls_count = 0
            return

        if screen_finders.has_auto_controls(self.vision, screen):
            self._missing_auto_controls_count = 0
            return

        # Ignore brief SA/cut-in frames where Auto controls hide temporarily
        self._missing_auto_controls_count += 1
        if self._missing_auto_controls_count < 4:
            return
        self.log("ℹ️ Auto controls not present on screen: proceeding with manual advance...")
        self.adb.tap(int(screen_w * 0.50), int(screen_h * 0.52), delay_after=0.5)

    def handle_map(
        self,
        screen_w: int,
        screen_h: int,
        _meta: dict[str, Any],
        screen: np.ndarray | None = None,
    ) -> None:
        """Ensures Auto-Map and Auto-Battle are enabled; does not touch screen while Auto Map is active."""
        if screen is None:
            screen = self.adb.screencap()
        if self.ensure_stage_auto_controls(screen):
            self._missing_auto_controls_count = 0
            return

        if screen_finders.has_auto_controls(self.vision, screen):
            self._missing_auto_controls_count = 0
            return

        # Ignore brief map transition frames where Auto controls hide temporarily
        self._missing_auto_controls_count += 1
        if self._missing_auto_controls_count < 4:
            return
        self.adb.tap(int(screen_w * 0.50), int(screen_h * 0.80), delay_after=0.6)

    def navigate_to_zbattle_list(self, max_steps: int = 15) -> bool:
        """
        Universally navigates to the Z-Battle event list screen from any game screen:
        1. If already on Z_BATTLE_LIST -> done!
        2. If on EVENT_SELECT -> taps Z-Battle tab.
        3. If on MODE_SELECT -> taps Event button.
        4. If on HOME_SCREEN -> taps START button.
        5. If on TITLE_SCREEN -> taps to start.
        6. If on RESULTS_SCREEN -> taps to skip and confirms OK.
        7. If on FRIEND_REQUEST -> rejects or dismisses friend popup.
        8. If popups (Close, OK, Cancel) -> dismisses them.
        9. Anywhere else (EZA screen, Team, Box, Shop, etc.) -> taps bottom bar HOME icon to reset to Home.
        """
        self.log("🌐 Navigating to Z-Battle event list...")

        for _step in range(1, max_steps + 1):
            if self._stop_event.is_set():
                return False

            try:
                screen = self.adb.screencap()
            except Exception as e:
                self.log(f"Screencap error during navigation: {e}")
                self.wait_check(1.5)
                continue

            h, w = screen.shape[:2]
            state, meta = self.detector.detect(
                screen,
                expected_states=(
                    GameState.Z_BATTLE_LIST,
                    GameState.EVENT_SELECT,
                    GameState.MODE_SELECT,
                    GameState.HOME_SCREEN,
                ),
                prev_state=self.current_state,
            )

            if state == GameState.Z_BATTLE_LIST:
                self.log("✅ Arrived at Z-Battle event list!")
                return True

            if state == GameState.EVENT_SELECT:
                self.log("📑 At Event Select -> selecting Z-Battle tab...")
                if "zbattle_tab" in meta:
                    self.adb.tap(*meta["zbattle_tab"], delay_after=2.0)
                else:
                    self.adb.tap(int(w * 0.83), int(h * 0.21), delay_after=2.0)

            elif state == GameState.MODE_SELECT:
                self.log("📋 At Mode Select -> tapping Event...")
                if "event_button" in meta:
                    self.adb.tap(*meta["event_button"], delay_after=2.5)
                else:
                    self.adb.tap(int(w * 0.50), int(h * 0.32), delay_after=2.5)

            elif state == GameState.HOME_SCREEN:
                self.log("🏠 At Home Screen -> tapping START...")
                if "start_button" in meta:
                    self.adb.tap(*meta["start_button"], delay_after=2.0)
                else:
                    self.adb.tap(int(w * 0.50), int(h * 0.64), delay_after=2.0)

            elif state == GameState.TITLE_SCREEN:
                self.log("Tapping Title Screen to start...")
                if "touch_start" in meta:
                    self.adb.tap(*meta["touch_start"], delay_after=3.0)
                else:
                    self.adb.tap(int(w * 0.50), int(h * 0.70), delay_after=3.0)

            elif state == GameState.RESULTS_SCREEN:
                self.log("Results screen: pressed OK...")
                self.adb.tap(int(w * 0.50), int(h * 0.50), delay_after=0.3)
                if "ok_button" in meta:
                    self.adb.tap(*meta["ok_button"], delay_after=1.5)
                else:
                    self.adb.tap(int(w * 0.50), int(h * 0.85), delay_after=1.5)

            elif state == GameState.FRIEND_REQUEST:
                self.dismiss_results_and_popups(w, h, meta)

            elif "dont_send_button" in meta:
                self.log(
                    f"Declining friend request at ({meta['dont_send_button'][0]}, {meta['dont_send_button'][1]})..."
                )
                self.adb.tap(*meta["dont_send_button"], delay_after=1.5)

            elif "close_button" in meta:
                self.log("Dismissing Close popup...")
                self.adb.tap(*meta["close_button"], delay_after=1.5)

            elif "ok_button" in meta:
                self.log("Dismissing OK popup...")
                self.adb.tap(int(w * 0.50), int(h * 0.50), delay_after=0.2)
                self.adb.tap(*meta["ok_button"], delay_after=1.5)

            elif "cancel_button" in meta:
                self.log("Dismissing Cancel popup...")
                self.adb.tap(*meta["cancel_button"], delay_after=1.5)

            else:
                # Any other screen: tap bottom bar HOME button
                home_x = int(w * 0.095)
                home_y = int(h * 0.854)
                self.log(f"Resetting to HOME via bottom navigation bar ({home_x}, {home_y})...")
                self.adb.tap(home_x, home_y, delay_after=2.5)

            self.wait_check(1.0)

        self.log("⚠️ Could not reach Z-Battle event list automatically.")
        return False
