"""Stateless recovery, popup-dismissal, and stamina-refill helpers for BaseTask."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from dokkan_scouter.automation.stamina_meat import (
    AGED_MEAT_STA_VALUES,
    AgedMeatPlanner,
    inspect_restore_sta_screen,
)
from dokkan_scouter.automation.vision import VisionProtocol, screen_finders

if TYPE_CHECKING:
    from collections.abc import Callable
    from threading import Event

    from dokkan_scouter.integrations.adb_client import ADBProtocol


def advance_post_results_popup(
    adb: ADBProtocol,
    log: Callable[[str], None],
    screen_w: int,
    screen_h: int,
    meta: dict[str, Any],
    unknown_counter: int,
    *,
    post_results: bool = False,
) -> bool:
    """Dismisses post-stage Rank Up / Level Up / mission popups after Attempt Again."""
    if "ok_button" in meta:
        x, y = meta["ok_button"]
        log(f"Detected confirmation/level-up popup: tapping OK at ({x}, {y})...")
        adb.tap_burst([(int(screen_w * 0.50), int(screen_h * 0.50)), (x, y)], interval_ms=80)
        return True
    if "close_button" in meta:
        x, y = meta["close_button"]
        log(f"Tapped Close at ({x}, {y})...")
        adb.tap(x, y, delay_after=1.2)
        return True
    if "cancel_button" in meta:
        adb.tap(*meta["cancel_button"], delay_after=1.2)
        return True
    if post_results and unknown_counter >= 2:
        log(f"Advancing post-stage / rank-up screen (cycle {unknown_counter})...")
        adb.tap_burst(
            [
                (int(screen_w * 0.50), int(screen_h * 0.50)),
                (int(screen_w * 0.50), int(screen_h * 0.85)),
                (int(screen_w * 0.50), int(screen_h * 0.72)),
            ],
            interval_ms=110,
        )
        return True
    return False


def consume_meat_from_inspection(
    adb: ADBProtocol,
    vision: VisionProtocol,
    meat_planner: AgedMeatPlanner,
    log: Callable[[str], None],
    inspection: Any,
    cancel_pos: tuple[int, int],
    *,
    runs_remaining: int | None,
    last_sta_required: int | None,
    last_sta_current: int | None,
    last_sta_max: int | None,
) -> bool:
    """Selects Aged Meat (S/M/L) homogeneously from a single-list modal and confirms OK."""
    cur_sta = inspection.current_sta if inspection.current_sta is not None else last_sta_current
    max_sta = inspection.max_sta if inspection.max_sta is not None else last_sta_max
    needed_sta = inspection.needed_sta
    if (
        needed_sta is None
        and last_sta_required is not None
        and cur_sta is not None
        and last_sta_required > cur_sta
    ):
        needed_sta = last_sta_required - cur_sta

    plan = meat_planner.choose_refill_plan(
        counts=inspection.counts,
        needed_sta=needed_sta,
        runs_remaining=runs_remaining,
        available_sizes=list(inspection.items.keys()),
        current_sta=cur_sta,
        max_sta=max_sta,
    )
    if not plan:
        log("Out of Aged Meat! Cancelled dialog to prevent Dragon Stone usage. Stopping bot.")
        adb.tap(*cancel_pos, delay_after=0.5)
        return False

    plan_desc = ", ".join(f"{sz}(+{AGED_MEAT_STA_VALUES[sz]})" for sz in plan)
    log(
        f"🥩 Homogeneous Aged Meat refill: {plan_desc} [Session used -> S:{meat_planner.session_used['S'] + plan.count('S')}, M:{meat_planner.session_used['M'] + plan.count('M')}, L:{meat_planner.session_used['L'] + plan.count('L')}]"
    )
    for sz in plan:
        item = inspection.items[sz]
        adb.tap(item.tap_coords[0], item.tap_coords[1], delay_after=0.35)

    meat_planner.record_usage(plan)
    conf_screen = adb.screencap()
    ok_match = inspection.ok_button or screen_finders.find_ok_button(vision, conf_screen)
    if ok_match:
        adb.tap(ok_match[0], ok_match[1], delay_after=0.6)
        return True

    adb.tap(*cancel_pos, delay_after=0.5)
    return False


def run_stamina_refill_flow(
    adb: ADBProtocol,
    vision: VisionProtocol,
    meat_planner: AgedMeatPlanner,
    log: Callable[[str], None],
    wait_check: Callable[[float], None],
    *,
    mode: str,
    screen_w: int,
    screen_h: int,
    meta: dict[str, Any],
    runs_remaining: int | None,
    last_sta_required: int | None,
    last_sta_current: int | None,
    last_sta_max: int | None,
    inspect_screen: Callable[..., Any] = inspect_restore_sta_screen,
    stop_event: Event | None = None,
    stone_guard: bool = True,
) -> tuple[bool, int | None, int | None]:
    """Handles Dokkan's multi-screen Restore STA flow using Aged Meat (never Dragon Stones).

    Returns ``(refilled, updated_sta_current, updated_sta_max)``.
    """
    default_cancel = (int(screen_w * 0.30), int(screen_h * 0.60))
    cancel_pos = meta.get("cancel_button") or default_cancel

    if mode != "meat":
        if mode == "stones" and not stone_guard:
            stone_btn = meta.get("stone_button")
            if stone_btn:
                log("Stamina depleted: stone_guard disabled, using configured Dragon Stone branch.")
                adb.tap(stone_btn[0], stone_btn[1], delay_after=0.6)
                return True, last_sta_current, last_sta_max
            log("Stamina depleted: stone_guard disabled, but no Dragon Stone target available.")
            adb.tap(*cancel_pos, delay_after=0.5)
            return False, last_sta_current, last_sta_max
        if mode == "stones" and stone_guard:
            log("Stamina depleted! Dragon Stone guard active: blocking stone refill. Stopping bot.")
        else:
            log("Stamina depleted! Refill mode is disabled. Stopping bot.")
        adb.tap(*cancel_pos, delay_after=0.5)
        return False, last_sta_current, last_sta_max

    log("Stamina depleted: using Aged Meat...")
    checked_item_stocks = False
    chosen_size: str | None = None
    pending_usage: tuple[str, int, int] | None = None
    confirmed_use = False
    usage_recorded = False
    sta_current = last_sta_current
    sta_max = last_sta_max

    def _commit_pending_usage() -> None:
        nonlocal usage_recorded
        if usage_recorded or pending_usage is None:
            return
        p_sz, p_qty, p_val = pending_usage
        meat_planner.record_usage([p_sz] * p_qty)
        log(
            f"🥩 Homogeneous Aged Meat refill: {f'{p_qty}x {p_sz}(+{p_qty * p_val} STA)'} [Session used -> S:{meat_planner.session_used['S']}, M:{meat_planner.session_used['M']}, L:{meat_planner.session_used['L']}]"
        )
        usage_recorded = True

    for _step in range(20):
        if stop_event is not None and stop_event.is_set():
            return False, sta_current, sta_max
        screen = adb.screencap()
        insp = inspect_screen(screen, vision)

        if insp.cancel_button:
            cancel_pos = insp.cancel_button

        if insp.current_sta is not None:
            sta_current = insp.current_sta
        if insp.max_sta is not None:
            sta_max = insp.max_sta

        cur_sta = insp.current_sta if insp.current_sta is not None else sta_current
        max_sta = insp.max_sta if insp.max_sta is not None else sta_max
        needed_sta = insp.needed_sta
        if (
            needed_sta is None
            and last_sta_required is not None
            and cur_sta is not None
            and last_sta_required > cur_sta
        ):
            needed_sta = last_sta_required - cur_sta

        # Screen 5: "STA has been restored." final acknowledgment popup
        if insp.modal_kind == "restored":
            _commit_pending_usage()
            if insp.ok_button:
                adb.tap(insp.ok_button[0], insp.ok_button[1], delay_after=0.8)
            return True, sta_current, sta_max

        # Screen 4: "Use item(s) to restore STA?" confirmation dialog after Confirm Item OK
        if insp.modal_kind == "confirm_use":
            if insp.after_sta is not None and max_sta is not None and insp.after_sta > max_sta:
                adb.tap(*cancel_pos, delay_after=0.5)
                pending_usage = None
                meta = {}
                continue
            ok_btn = insp.ok_button or meta.get("ok_button")
            if ok_btn:
                _commit_pending_usage()
                confirmed_use = True
                adb.tap(ok_btn[0], ok_btn[1], delay_after=0.9)
                meta = {}
                continue
            adb.tap(*cancel_pos, delay_after=0.5)
            return False, sta_current, sta_max

        if confirmed_use and insp.modal_kind == "unknown":
            return True, sta_current, sta_max

        # Screen 1: "Restore STA" choice (Dragon Stone vs Item)
        if insp.modal_kind == "choice" or (
            insp.modal_kind == "unknown" and (meta.get("meat_button") or insp.generic_meat_button)
        ):
            if (
                cur_sta is not None
                and max_sta is not None
                and (max_sta - cur_sta) < AGED_MEAT_STA_VALUES["S"]
            ):
                log(
                    "⚠️ Skipping Aged Meat refill: any item would exceed max STA (no extra allowed). Stopping bot."
                )
                adb.tap(*cancel_pos, delay_after=0.5)
                return False, sta_current, sta_max

            meat_select = insp.generic_meat_button
            if meat_select is None and meta.get("meat_button"):
                mb = meta["meat_button"]
                meat_select = (
                    int(screen_w * 0.785),
                    min(int(screen_h * 0.65), mb[1] + int(screen_h * 0.056)),
                )
            if not meat_select:
                log(
                    "Out of Aged Meat! Cancelled dialog to prevent Dragon Stone usage. Stopping bot."
                )
                adb.tap(*cancel_pos, delay_after=0.5)
                return False, sta_current, sta_max

            adb.tap(meat_select[0], meat_select[1], delay_after=0.7)
            meta = {}
            continue

        # Screen 3: "Select STA-Restoring Item" (S / M / L icons & ×counts)
        if insp.modal_kind == "select_item":
            chosen = meat_planner.choose_next_size(
                counts=insp.counts,
                needed_sta=needed_sta,
                runs_remaining=runs_remaining,
                available_sizes=list(insp.items.keys()),
                current_sta=cur_sta,
                max_sta=max_sta,
            )
            if not chosen or chosen not in insp.items:
                log(
                    "Out of Aged Meat! Cancelled dialog to prevent Dragon Stone usage. Stopping bot."
                )
                exit_btn = insp.back_button or cancel_pos
                adb.tap(exit_btn[0], exit_btn[1], delay_after=0.5)
                return False, sta_current, sta_max

            chosen_size = chosen
            checked_item_stocks = True
            tap_xy = insp.items[chosen].tap_coords
            adb.tap(tap_xy[0], tap_xy[1], delay_after=0.45)

            # In Dokkan, tapping an S/M/L icon moves the green checkmark onto it;
            # tapping the modal's green back button ('<<<') confirms and returns to Screen 2.
            chk_screen = adb.screencap()
            if vision.find_template(chk_screen, "header_select_sta_item"):
                back_btn = insp.back_button or (int(screen_w * 0.142), int(screen_h * 0.705))
                adb.tap(back_btn[0], back_btn[1], delay_after=0.7)

            meta = {}
            continue

        # Screen 2: "Restore STA" item confirmation (- / + / Change / STA After Restoration)
        if insp.modal_kind == "confirm_item":
            sel_sz = insp.selected_size or chosen_size
            if not sel_sz:
                adb.tap(*cancel_pos, delay_after=0.5)
                return False, sta_current, sta_max

            # First inspect all 3 S/M/L stocks via 'Change' so consumption is truly homogeneous
            if not checked_item_stocks and insp.change_button:
                adb.tap(insp.change_button[0], insp.change_button[1], delay_after=0.7)
                meta = {}
                continue

            item_val = AGED_MEAT_STA_VALUES[sel_sz]
            if cur_sta is not None and max_sta is not None and (cur_sta + item_val) > max_sta:
                # Selected item exceeds max_sta even at qty=1 -> switch via Change or abort
                if insp.change_button:
                    meat_planner.mark_exhausted(sel_sz)
                    checked_item_stocks = True
                    adb.tap(insp.change_button[0], insp.change_button[1], delay_after=0.7)
                    meta = {}
                    continue
                log(
                    "⚠️ Skipping Aged Meat refill: any item would exceed max STA (no extra allowed). Stopping bot."
                )
                adb.tap(*cancel_pos, delay_after=0.5)
                return False, sta_current, sta_max

            owned_cnt = insp.items[sel_sz].owned_count if sel_sz in insp.items else None
            target_qty = meat_planner.compute_safe_quantity(
                sel_sz,
                current_sta=cur_sta,
                max_sta=max_sta,
                needed_sta=needed_sta,
                owned_count=owned_cnt,
            )
            if target_qty <= 0:
                log(
                    "⚠️ Skipping Aged Meat refill: any item would exceed max STA (no extra allowed). Stopping bot."
                )
                adb.tap(*cancel_pos, delay_after=0.5)
                return False, sta_current, sta_max

            cur_qty = insp.qty_to_use
            if cur_qty is None and insp.after_sta is not None and cur_sta is not None:
                diff = insp.after_sta - cur_sta
                est = round(diff / item_val) if diff > 0 else 0
                if 1 <= est <= 99 and abs(diff - est * item_val) <= 2:
                    cur_qty = est

            if cur_qty is None:
                wait_check(0.35)
                meta = {}
                continue

            # Adjust - / + buttons until current quantity strictly matches exact target_qty
            if cur_qty != target_qty:
                btn = insp.minus_button if cur_qty > target_qty else insp.plus_button
                steps_needed = min(20, abs(cur_qty - target_qty))
                if btn:
                    for _ in range(steps_needed):
                        if stop_event is not None and stop_event.is_set():
                            return False, sta_current, sta_max
                        adb.tap(btn[0], btn[1], delay_after=0.08)
                    wait_check(0.35)
                    # Re-inspect after adjusting count before confirming OK
                    meta = {}
                    continue

            # Strict final zero-overflow check on STA After Restoration before pressing OK
            if insp.after_sta is not None and max_sta is not None and insp.after_sta > max_sta:
                if insp.minus_button and cur_qty > 1:
                    adb.tap(insp.minus_button[0], insp.minus_button[1], delay_after=0.3)
                    meta = {}
                    continue
                log(
                    "⚠️ Skipping Aged Meat refill: any item would exceed max STA (no extra allowed). Stopping bot."
                )
                adb.tap(*cancel_pos, delay_after=0.5)
                return False, sta_current, sta_max

            ok_btn = insp.ok_button or meta.get("ok_button")
            if ok_btn:
                pending_usage = (sel_sz, cur_qty, item_val)
                adb.tap(ok_btn[0], ok_btn[1], delay_after=0.8)
                meta = {}
                continue

            adb.tap(*cancel_pos, delay_after=0.5)
            return False, sta_current, sta_max

        # Legacy single-list layout
        if insp.modal_kind == "list" and insp.items:
            ok = consume_meat_from_inspection(
                adb,
                vision,
                meat_planner,
                log,
                insp,
                cancel_pos,
                runs_remaining=runs_remaining,
                last_sta_required=last_sta_required,
                last_sta_current=sta_current,
                last_sta_max=sta_max,
            )
            return ok, sta_current, sta_max

        # Unknown / no Aged Meat detected -> Cancel safely, NEVER touch Dragon Stones
        log("Out of Aged Meat! Cancelled dialog to prevent Dragon Stone usage. Stopping bot.")
        adb.tap(*cancel_pos, delay_after=0.5)
        return False, sta_current, sta_max

    log("Out of Aged Meat! Cancelled dialog to prevent Dragon Stone usage. Stopping bot.")
    adb.tap(*cancel_pos, delay_after=0.5)
    return False, sta_current, sta_max
