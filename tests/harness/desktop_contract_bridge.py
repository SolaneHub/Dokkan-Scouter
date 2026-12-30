"""Zero-dependency contract bridge exposing real DesktopScouterApi and DokkanConstraintSolver.

Used by ``tests/js_harness/test_contract_parity.mjs`` to verify:
1. Real ``DesktopScouterApi`` response shapes match the Desktop Studio UI JS layer.
2. Real Python ``DokkanConstraintSolver`` outputs align with the JS client-side solver contract.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from tests.harness.fake_desktop_engine import FakeDesktopEngine  # noqa: E402

from dokkan_scouter import __version__  # noqa: E402
from dokkan_scouter.ai.models.boss_models import BossStage  # noqa: E402
from dokkan_scouter.ai.models.card_models import DokkanCard  # noqa: E402
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver  # noqa: E402
from dokkan_scouter.ai.solver.scoring import compute_combined_lead_boost  # noqa: E402
from dokkan_scouter.core.system_tools import AppPaths  # noqa: E402
from dokkan_scouter.ui.desktop_api import DesktopScouterApi  # noqa: E402

_ELEMENT_SHORT: dict[int, str] = {
    0: "AGL",
    1: "TEQ",
    2: "INT",
    3: "STR",
    4: "PHY",
}

_FIXTURES_DIR = _REPO_ROOT / "tests" / "fixtures"
_SAMPLE_BOX_PATH = _FIXTURES_DIR / "sample_user_box.json"
_BOSS_STAGES_PATH = _FIXTURES_DIR / "boss_stages_fixture.json"


def _load_real_fixtures() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load real card box and multi-phase boss stage fixtures from tests/fixtures/."""
    raw_box = json.loads(_SAMPLE_BOX_PATH.read_text(encoding="utf-8"))
    raw_stages = json.loads(_BOSS_STAGES_PATH.read_text(encoding="utf-8"))
    cards: list[dict[str, Any]] = list(raw_box["cards"])
    stages_by_slug: dict[str, dict[str, Any]] = {
        str(stage["slug"]): dict(stage) for stage in raw_stages["stages"]
    }
    return cards, stages_by_slug


def _to_js_card(raw: dict[str, Any]) -> dict[str, Any]:
    """Adapt a fixture DokkanCard dict into the shape expected by web/js/solver_engine.js."""
    elem_raw = raw.get("element", 3)
    if isinstance(elem_raw, int):
        elem_code = _ELEMENT_SHORT.get(elem_raw % 10, "STR")
    else:
        elem_code = str(elem_raw).upper().removeprefix("SUPER ").removeprefix("EXTREME ")
    rarity_raw = raw.get("rarity", 4)
    rarity_label = "LR" if rarity_raw == 5 or str(rarity_raw).upper() == "LR" else "UR"

    raw_base_form = raw.get("base_form")
    base_form: dict[str, Any] = raw_base_form if isinstance(raw_base_form, dict) else {}
    raw_passive_tags = base_form.get("passive_tags")
    passive_tags: dict[str, Any] = raw_passive_tags if isinstance(raw_passive_tags, dict) else {}
    raw_sa_tags = base_form.get("sa_tags")
    sa_tags: dict[str, Any] = raw_sa_tags if isinstance(raw_sa_tags, dict) else {}

    has_guard = bool(passive_tags.get("has_guard", False))
    dr_pct = int(passive_tags.get("dr_base_percent", 0) or 0)
    dodge_pct = int(passive_tags.get("dodge_chance_percent", 0) or 0)
    slot1_viable = bool(passive_tags.get("slot1_viable", False))
    has_support = bool(passive_tags.get("has_support", False))
    stacks_def = bool(sa_tags.get("stacks_def", False))

    kit_tags: list[str] = []
    if slot1_viable:
        kit_tags.append("Slot 1")
    if has_guard:
        kit_tags.append("Guard")
    if dr_pct > 0:
        kit_tags.append(f"DR {dr_pct}%")
    if dodge_pct > 0:
        kit_tags.append(f"Dodge {dodge_pct}%")
    if has_support:
        kit_tags.append("Support")
    if stacks_def:
        kit_tags.append("DEF Stack")

    base_score = 78 + (10 if rarity_label == "LR" else 0)
    if has_guard:
        base_score += 5
    if dr_pct >= 50:
        base_score += 4
    elif dr_pct > 0:
        base_score += 2
    if dodge_pct >= 50:
        base_score += 2
    if stacks_def:
        base_score += 1
    score = min(99, base_score)

    slot1_def = (
        520_000 + (320_000 if slot1_viable else 0) + (240_000 if has_guard else 0) + dr_pct * 4_500
    )
    slot2_def = slot1_def + 220_000 + (140_000 if stacks_def else 0)

    leader_spec = raw.get("leader_spec")
    return {
        "id": int(raw["id"]),
        "name": str(raw["name"]),
        "subname": str(raw.get("subname", "")),
        "element": elem_code,
        "rarity": rarity_label,
        "score": score,
        "slot1_def": slot1_def,
        "slot2_def": slot2_def,
        "defense": int(raw.get("defense", 14_000 if rarity_label == "LR" else 11_500)),
        "leader_skill": str(raw.get("leader_skill", "")),
        "leader_spec": leader_spec if isinstance(leader_spec, dict) else None,
        "passive_skill": str(raw.get("passive_skill", "")),
        "categories": [str(c) for c in raw.get("categories", [])],
        "category_ids": [int(cid) for cid in raw.get("category_ids", [])],
        "links": [str(lnk) for lnk in raw.get("links", [])],
        "kit_tags": kit_tags,
    }


def _to_dokkan_card(raw: dict[str, Any]) -> DokkanCard:
    return DokkanCard.from_dict(raw)


def _solve_case(
    *,
    case_id: str,
    description: str,
    raw_cards: list[dict[str, Any]],
    raw_stage: dict[str, Any],
    excluded_ids: list[int] | None = None,
    required_category: str | None = None,
) -> dict[str, Any]:
    """Execute one deterministic parity scenario on DokkanConstraintSolver."""
    excluded = [int(cid) for cid in (excluded_ids or [])]
    excluded_set = set(excluded)

    filtered_raw: list[dict[str, Any]] = []
    for card in raw_cards:
        cid = int(card["id"])
        if cid in excluded_set:
            continue
        if required_category is not None:
            cats = {str(c) for c in card.get("categories", [])}
            if required_category not in cats:
                continue
        filtered_raw.append(card)

    cards = [_to_dokkan_card(c) for c in filtered_raw]
    stage = BossStage.from_dict(raw_stage)
    solver = DokkanConstraintSolver()
    result = solver.solve(cards, boss_stage=stage, friend_pool=cards)
    friend = result.effective_friend_leader
    team_ids = [c.id for c in result.team_cards]
    boosts = [compute_combined_lead_boost(c, result.leader, friend) for c in result.team_cards]
    min_leader_boost_pct = min(min(b) for b in boosts) if boosts else 0.0
    avg_leader_boost_pct = sum((b[0] + b[1]) / 2.0 for b in boosts) / len(boosts) if boosts else 0.0

    phases = list(raw_stage.get("phases", []))
    gimmicks = {
        "cancels_dodge": any(bool(p.get("cancels_dodge", False)) for p in phases),
        "locks_slots": any(bool(p.get("locks_slots", False)) for p in phases),
        "has_aoe": any(bool(p.get("has_aoe", False)) for p in phases),
    }

    return {
        "case_id": case_id,
        "description": description,
        "excluded_ids": excluded,
        "required_category": required_category,
        "gimmicks": gimmicks,
        "fixture": {
            "stage": raw_stage,
            "cards": [_to_js_card(c) for c in raw_cards],
        },
        "python_result": {
            "leader_id": result.leader.id,
            "friend_leader_id": friend.id,
            "leader_boost_pct": round(float(min_leader_boost_pct), 2),
            "avg_leader_boost_pct": round(float(avg_leader_boost_pct), 2),
            "team_card_ids": team_ids,
            "base_slot1_count": result.base_slot1_count,
            "rotations": {
                "rotation_1": team_ids[0:2],
                "rotation_2": team_ids[2:4],
                "floaters": team_ids[4:6],
                "friend": friend.id,
            },
            "shortlist_count": len(result.shortlist),
            "solver_logs": list(result.solver_logs),
        },
    }


def _default_solver_cases() -> list[dict[str, Any]]:
    """Build deterministic multi-case parity scenarios from real repo fixtures."""
    cards, stages_by_slug = _load_real_fixtures()
    beast_stage = stages_by_slug["smb_beast_gohan"]
    broly_stage = stages_by_slug["rz_broly"]

    return [
        _solve_case(
            case_id="base_multi_phase_gimmicks",
            description=(
                "Full sample_user_box.json vs multi-phase Beast Gohan (cancels_dodge + locks_slots)"
            ),
            raw_cards=cards,
            raw_stage=beast_stage,
        ),
        _solve_case(
            case_id="excluded_ids_pivot",
            description=(
                "Exclude top Super Heroes leaders/tanks [10001, 10009, 10012] "
                "and verify clean pivot with zero excluded IDs"
            ),
            raw_cards=cards,
            raw_stage=beast_stage,
            excluded_ids=[10001, 10009, 10012],
        ),
        _solve_case(
            case_id="restricted_category_pool",
            description=(
                "Reduced Pure Saiyans category pool (8 cards) vs multi-phase "
                "Red Zone Broly (has_aoe + cancels_dodge)"
            ),
            raw_cards=cards,
            raw_stage=broly_stage,
            required_category="Pure Saiyans",
        ),
    ]


def run_desktop_contract() -> dict[str, Any]:
    """Invoke real DesktopScouterApi public methods backed by in-memory FakeDesktopEngine."""
    with (
        tempfile.TemporaryDirectory(prefix="dokkan_contract_") as tmp_dir,
        patch.object(AppPaths, "get_base_dir", return_value=tmp_dir),
    ):
        engine = FakeDesktopEngine()
        api = DesktopScouterApi(engine, studio_state_path=str(Path(tmp_dir) / "studio_state.json"))

        platform = api.get_platform_info()
        bootstrap = api.bootstrap()
        telemetry = api.get_device_telemetry()
        diagnose = api.diagnose_environment()
        pair_wireless = api.pair_wireless("192.168.1.50:37000", "123456")
        queue_initial = api.get_queue_state()
        safety_initial = api.get_safety_config()
        queue_after_add = api.add_queue_job("eza", "EZA 999 Climb", {"target": "999"})
        job_id = str(queue_after_add["job"]["id"])
        queue_after_start = api.start_queue()
        queue_after_start_job = api.start_queue_job(job_id)
        bot_status = api.get_bot_status()
        safety_updated = api.update_safety_config(
            {
                "stone_guard": True,
                "max_runs": 10,
                "watchdog_timeout_s": 180,
                "refill_policy": "meat_only",
                "stop_on_box_full": True,
                "auto_pause_on_disconnect": True,
                "video_profile": "60fps_8m",
            }
        )
        diagnostics_bundle = api.export_diagnostics_bundle()
        solve_error_empty_box = api.solve_stage(
            event_id=201,
            stage_id=20101,
            difficulty=1,
            stage_name="Stage 3: Beast Gohan",
            event_name="Supreme Magnificent Battle: Super Hero Edition",
            mode="scanned",
            owned_ids_override=set(),
        )
        start_bot_unknown_task = api.start_bot("unsupported_mode")

    return {
        "version": __version__,
        "platform": platform,
        "bootstrap": bootstrap,
        "telemetry": telemetry,
        "diagnose": diagnose,
        "pair_wireless": pair_wireless,
        "queue_initial": queue_initial,
        "safety_initial": safety_initial,
        "queue_after_add": queue_after_add,
        "queue_after_start": queue_after_start,
        "queue_after_start_job": queue_after_start_job,
        "bot_status": bot_status,
        "safety_updated": safety_updated,
        "diagnostics_bundle": diagnostics_bundle,
        "solve_error_empty_box": solve_error_empty_box,
        "start_bot_unknown_task": start_bot_unknown_task,
    }


def run_solver_parity(fixture_override: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run real DokkanConstraintSolver on deterministic multi-case fixture scenarios."""
    if fixture_override is not None:
        case = _solve_case(
            case_id="custom_override",
            description="Custom stdin fixture override",
            raw_cards=list(fixture_override["cards"]),
            raw_stage=dict(fixture_override["stage"]),
            excluded_ids=list(fixture_override.get("excluded_ids", [])),
            required_category=fixture_override.get("required_category"),
        )
        return {
            "cases": [case],
            "fixture": case["fixture"],
            "python_result": case["python_result"],
        }

    cases = _default_solver_cases()
    return {
        "cases": cases,
        "fixture": cases[0]["fixture"],
        "python_result": cases[0]["python_result"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        required=True,
        choices=["desktop-contract", "solver-parity"],
        help="Bridge mode to execute.",
    )
    args = parser.parse_args(argv)

    if args.mode == "desktop-contract":
        payload = run_desktop_contract()
    else:
        fixture_override: dict[str, Any] | None = None
        if not sys.stdin.isatty():
            raw_stdin = sys.stdin.read().strip()
            if raw_stdin:
                fixture_override = json.loads(raw_stdin)
        payload = run_solver_parity(fixture_override)

    sys.stdout.write(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
