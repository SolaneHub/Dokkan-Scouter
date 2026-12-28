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
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec  # noqa: E402
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver  # noqa: E402
from dokkan_scouter.ai.solver.scoring import compute_combined_lead_boost  # noqa: E402
from dokkan_scouter.core.system_tools import AppPaths  # noqa: E402
from dokkan_scouter.ui.desktop_api import DesktopScouterApi  # noqa: E402

_ELEMENT_MAP: dict[str, int] = {
    "AGL": 0,
    "TEQ": 1,
    "INT": 2,
    "STR": 3,
    "PHY": 4,
}

_CATEGORY_ID_MAP: dict[str, int] = {
    "Pure Saiyans": 17,
    "Super Heroes": 88,
    "Bond of Parent and Child": 87,
}


def _default_solver_fixture() -> dict[str, Any]:
    """Deterministic card pool and BossStage fixture shared between Python and JS solvers."""
    leader_skill = (
        '"Pure Saiyans" or "Super Heroes" Category Ki +3 and HP, ATK & DEF +170%, '
        "plus an additional HP, ATK & DEF +30% for characters who also belong to "
        'the "Bond of Parent and Child" Category'
    )
    cards = [
        {
            "id": 1001,
            "name": "Super Saiyan God Goku",
            "subname": "Apex of Saiyan Power",
            "element": "PHY",
            "rarity": "LR",
            "score": 96,
            "slot1_def": 1_250_000,
            "slot2_def": 1_450_000,
            "defense": 14_200,
            "leader_skill": leader_skill,
            "passive_skill": (
                "ATK & DEF +200%; guards all attacks for 3 turns from start of turn; "
                "reduces damage received by 30%"
            ),
            "categories": ["Pure Saiyans", "Super Heroes", "Bond of Parent and Child"],
            "links": ["Prepared for Battle", "Fierce Battle", "Over in a Flash"],
            "kit_tags": ["Slot 1", "Guard", "DR 30%"],
        },
        {
            "id": 1002,
            "name": "Beast Gohan",
            "subname": "Unleashed Ultimate Power",
            "element": "STR",
            "rarity": "LR",
            "score": 98,
            "slot1_def": 1_380_000,
            "slot2_def": 1_620_000,
            "defense": 15_100,
            "leader_skill": leader_skill,
            "passive_skill": (
                "ATK & DEF +250%; guards all attacks; reduces damage received by 40% "
                "for 5 turns from start of turn"
            ),
            "categories": ["Super Heroes", "Bond of Parent and Child"],
            "links": ["Prepared for Battle", "Fierce Battle", "Shocking Speed"],
            "kit_tags": ["Slot 1", "Guard", "DR 40%"],
        },
        {
            "id": 1003,
            "name": "Super Saiyan Vegeta",
            "subname": "Royal Pride Unleashed",
            "element": "TEQ",
            "rarity": "UR",
            "score": 91,
            "slot1_def": 980_000,
            "slot2_def": 1_320_000,
            "defense": 13_400,
            "leader_skill": '"Pure Saiyans" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill": "ATK & DEF +180%; reduces damage received by 25%; guards all attacks",
            "categories": ["Pure Saiyans", "Bond of Parent and Child"],
            "links": ["Prepared for Battle", "Fierce Battle", "Royal Lineage"],
            "kit_tags": ["Guard", "DR 25%"],
        },
        {
            "id": 1004,
            "name": "Orange Piccolo",
            "subname": "Awakened Namekian Might",
            "element": "TEQ",
            "rarity": "LR",
            "score": 94,
            "slot1_def": 1_190_000,
            "slot2_def": 1_410_000,
            "defense": 14_500,
            "leader_skill": '"Super Heroes" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill": (
                "ATK & DEF +190%; guards all attacks for 3 turns from start of turn; "
                "reduces damage received by 20%"
            ),
            "categories": ["Super Heroes"],
            "links": ["Fierce Battle", "Shocking Speed", "Brainiacs"],
            "kit_tags": ["Slot 1", "Guard", "DR 20%"],
        },
        {
            "id": 1005,
            "name": "Future Trunks",
            "subname": "Blade of Hope",
            "element": "AGL",
            "rarity": "UR",
            "score": 87,
            "slot1_def": 720_000,
            "slot2_def": 1_120_000,
            "defense": 12_100,
            "leader_skill": '"Super Heroes" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill": "ATK & DEF +150%; high chance of evading enemy's attack",
            "categories": ["Super Heroes", "Bond of Parent and Child"],
            "links": ["Prepared for Battle", "Fierce Battle", "Dismal Future"],
            "kit_tags": ["Dodge 50%"],
        },
        {
            "id": 1006,
            "name": "Super Saiyan Gogeta",
            "subname": "Fusion of Radiance",
            "element": "PHY",
            "rarity": "LR",
            "score": 93,
            "slot1_def": 890_000,
            "slot2_def": 1_480_000,
            "defense": 14_000,
            "leader_skill": '"Super Heroes" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill": "ATK & DEF +200%; great chance of evading enemy's attack",
            "categories": ["Super Heroes", "Pure Saiyans"],
            "links": ["Prepared for Battle", "Fierce Battle", "Over in a Flash"],
            "kit_tags": ["Dodge 70%"],
        },
        {
            "id": 1007,
            "name": "Ultra Instinct Goku",
            "subname": "Sign of Awakening",
            "element": "AGL",
            "rarity": "LR",
            "score": 95,
            "slot1_def": 950_000,
            "slot2_def": 1_390_000,
            "defense": 14_300,
            "leader_skill": '"Pure Saiyans" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill": "ATK & DEF +180%; great chance of evading enemy's attack",
            "categories": ["Pure Saiyans", "Super Heroes"],
            "links": ["Prepared for Battle", "Fierce Battle", "Over in a Flash"],
            "kit_tags": ["Slot 1", "Dodge 70%"],
        },
        {
            "id": 1008,
            "name": "Krillin",
            "subname": "Earthling Veteran",
            "element": "INT",
            "rarity": "UR",
            "score": 82,
            "slot1_def": 620_000,
            "slot2_def": 960_000,
            "defense": 10_800,
            "leader_skill": '"Super Heroes" Category Ki +3 and HP, ATK & DEF +170%',
            "passive_skill": "ATK & DEF +120%; reduces damage received by 20%",
            "categories": ["Super Heroes"],
            "links": ["Fierce Battle", "Shocking Speed"],
            "kit_tags": ["DR 20%"],
        },
    ]
    stage = {
        "stage_id": 700101,
        "event_id": 7001,
        "stage_name": "Parity Test Stage",
        "event_name": "Contract Parity Event",
        "phases": [{"atk": 1_200_000, "def": 180_000, "hp": 120_000_000}],
    }
    return {"stage": stage, "cards": cards}


def _to_dokkan_card(raw: dict[str, Any]) -> DokkanCard:
    elem_str = str(raw.get("element", "STR")).upper()
    rarity_raw = raw.get("rarity", "LR")
    rarity_int = 5 if str(rarity_raw).upper() == "LR" or rarity_raw == 5 else 4
    categories = [str(c) for c in raw.get("categories", [])]
    category_ids = [_CATEGORY_ID_MAP[c] for c in categories if c in _CATEGORY_ID_MAP]
    leader_skill = str(raw.get("leader_skill", ""))
    leader_spec: LeaderSkillSpec | None = None
    if leader_skill:
        leader_spec = LeaderSkillSpec(
            main_category_ids=[17, 88],
            extra_category_ids=[87],
            base_boost_pct=170.0,
            extra_boost_pct=30.0,
        )
    return DokkanCard(
        id=int(raw["id"]),
        name=str(raw["name"]),
        subname=str(raw.get("subname", "")),
        element=_ELEMENT_MAP.get(elem_str, 3),
        element_name=elem_str,
        rarity=rarity_int,
        card_class="Super",
        leader_skill=leader_skill,
        leader_spec=leader_spec,
        passive_skill=str(raw.get("passive_skill", "")),
        categories=categories,
        category_ids=category_ids,
        links=[str(lnk) for lnk in raw.get("links", [])],
        defense=int(raw.get("defense", 12_000)),
        potential_percent=100,
        is_rainbow=True,
    )


def run_desktop_contract() -> dict[str, Any]:
    """Invoke real DesktopScouterApi public methods backed by in-memory FakeDesktopEngine."""
    with (
        tempfile.TemporaryDirectory(prefix="dokkan_contract_") as tmp_dir,
        patch.object(AppPaths, "get_base_dir", return_value=tmp_dir),
    ):
        engine = FakeDesktopEngine()
        api = DesktopScouterApi(engine)

        platform = api.get_platform_info()
        bootstrap = api.bootstrap()
        telemetry = api.get_device_telemetry()
        diagnose = api.diagnose_environment()
        queue_initial = api.get_queue_state()
        safety_initial = api.get_safety_config()
        queue_after_add = api.add_queue_job("eza", "EZA 999 Climb", {"target": "999"})
        queue_after_start = api.start_queue()
        bot_status = api.get_bot_status()
        safety_updated = api.update_safety_config(
            {
                "stone_guard": True,
                "max_runs": 10,
                "watchdog_timeout_s": 180,
                "refill_policy": "meat_only",
            }
        )
        diagnostics_bundle = api.export_diagnostics_bundle()

    return {
        "version": __version__,
        "platform": platform,
        "bootstrap": bootstrap,
        "telemetry": telemetry,
        "diagnose": diagnose,
        "queue_initial": queue_initial,
        "safety_initial": safety_initial,
        "queue_after_add": queue_after_add,
        "queue_after_start": queue_after_start,
        "bot_status": bot_status,
        "safety_updated": safety_updated,
        "diagnostics_bundle": diagnostics_bundle,
    }


def run_solver_parity(fixture_override: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run real DokkanConstraintSolver on a deterministic card pool and BossStage fixture."""
    fixture = fixture_override if fixture_override is not None else _default_solver_fixture()
    raw_stage = dict(fixture["stage"])
    cards = [_to_dokkan_card(c) for c in fixture["cards"]]
    stage = BossStage(
        stage_id=int(raw_stage["stage_id"]),
        event_id=int(raw_stage["event_id"]),
        stage_name=str(raw_stage["stage_name"]),
        event_name=str(raw_stage["event_name"]),
    )

    solver = DokkanConstraintSolver()
    result = solver.solve(cards, boss_stage=stage, friend_pool=cards)
    friend = result.effective_friend_leader
    team_ids = [c.id for c in result.team_cards]
    boosts = [compute_combined_lead_boost(c, result.leader, friend) for c in result.team_cards]
    leader_boost_pct = min(min(b) for b in boosts) if boosts else 0.0

    return {
        "fixture": fixture,
        "python_result": {
            "leader_id": result.leader.id,
            "friend_leader_id": friend.id,
            "leader_boost_pct": leader_boost_pct,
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
