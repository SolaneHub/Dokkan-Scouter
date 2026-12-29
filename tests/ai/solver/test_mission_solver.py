from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.mission_solver import (
    ChallengeMission,
    MissionBatch,
    MissionBundler,
    MissionParser,
)
from dokkan_scouter.ai.solver.team_builder import TeamBuilder


def make_card(
    cid: int,
    name: str,
    element: int = 10,
    card_class: str = "Super",
    categories: list[str] | None = None,
    cat_ids: list[int] | None = None,
    main_cats: list[int] | None = None,
    extra_cats: list[int] | None = None,
    base_boost: float = 170.0,
    extra_boost: float = 30.0,
    has_guard: bool = False,
    dr: int = 0,
    dodge: int = 0,
    passive_skill: str | None = None,
) -> DokkanCard:
    cats = categories or ["Time Travelers"]
    spec = (
        LeaderSkillSpec(
            main_category_ids=main_cats,
            extra_category_ids=extra_cats if extra_cats is not None else [],
            base_boost_pct=base_boost,
            extra_boost_pct=extra_boost,
        )
        if main_cats
        else None
    )
    resolved_passive = (
        passive_skill if passive_skill is not None else ("Guards all attacks" if has_guard else "")
    )
    return DokkanCard(
        id=cid,
        name=name,
        element=element,
        card_class=card_class,
        categories=cats,
        category_ids=cat_ids if cat_ids is not None else ([1, 2, 3] if main_cats else [1]),
        leader_skill="Lead Boost" if spec else "",
        leader_spec=spec,
        base_form=CardForm(
            form_id=cid,
            form_index=0,
            form_name=name,
            element=element,
            passive_tags=PassiveTags(
                has_guard=has_guard,
                dr_base_percent=dr,
                dodge_chance_percent=dodge,
            ),
        ),
        passive_skill=resolved_passive,
    )


class TestMissionParser:
    @pytest.mark.parametrize(
        ("mid", "name", "description", "expected_stage", "expected_cats"),
        [
            (
                101,
                "Clear Stage 77 with 6 characters of the specified Category.",
                (
                    'Clear Stage 77 of the Challenge Event "Ultimate Red Zone" once with 6 '
                    '"Time Travelers" Category characters on your team!\n* Friends do not count.'
                ),
                77,
                [(6, "Time Travelers")],
            ),
            (
                102,
                "Clear Stage 78 with at least 5 characters of the specified Category.",
                (
                    'Clear Stage 78 of the Challenge Event "Ultimate Red Zone" once with '
                    'at least 5 "Terrifying Conquerors" Category characters on your team!'
                ),
                78,
                [(5, "Terrifying Conquerors")],
            ),
            (
                103,
                "Clear Stage 62 with 6 characters of the specified Category.",
                (
                    'Clear Stage 62 of the Challenge Event "Ultimate Red Zone" once with 6 '
                    '"Goku\'s Family" Category characters on your team!'
                ),
                62,
                [(6, "Goku's Family")],
            ),
        ],
    )
    def test_parse_category_mission(
        self,
        mid: int,
        name: str,
        description: str,
        expected_stage: int,
        expected_cats: list[tuple[int, str]],
    ) -> None:
        mission = MissionParser.parse({"id": mid, "name": name, "description": description})
        assert mission.id == mid
        assert mission.stage_num == expected_stage
        assert mission.applicable_stages == [expected_stage]
        assert mission.categories == expected_cats
        assert not mission.rainbow_types
        assert mission.is_restricted

    @pytest.mark.parametrize(
        ("mid", "alignment", "article", "expect_super", "expect_extreme"),
        [
            (201, "Super", "a", True, False),
            (202, "Extreme", "an", False, True),
        ],
    )
    def test_parse_super_and_extreme_rainbow_missions(
        self,
        mid: int,
        alignment: str,
        article: str,
        expect_super: bool,
        expect_extreme: bool,
    ) -> None:
        raw = {
            "id": mid,
            "name": f"Clear Stage 79 once with a team that includes all five {alignment} Types.",
            "description": (
                f"Clear Stage 79 with {article} {alignment} AGL Type character, "
                f"{article} {alignment} TEQ Type character, {article} {alignment} INT Type "
                f"character, {article} {alignment} STR Type character and {article} {alignment} "
                "PHY Type character on your team!"
            ),
        }
        m = MissionParser.parse(raw)
        assert m.requires_all_super is expect_super
        assert m.requires_all_extreme is expect_extreme
        assert m.rainbow_types

    def test_parse_turns_and_no_items(self) -> None:
        raw = {
            "id": 301,
            "name": "Speedrun Challenge",
            "description": "Clear Stage 5 within 5 turns without using any support items!",
        }
        m = MissionParser.parse(raw)
        assert m.max_turns == 5
        assert m.no_items
        assert m.stage_num == 5


class TestMissionBundler:
    def test_compatibility_super_vs_extreme(self) -> None:
        m_sup = ChallengeMission(id=1, name="All Super", description="", requires_all_super=True)
        m_ext = ChallengeMission(
            id=2, name="All Extreme", description="", requires_all_extreme=True
        )
        assert not MissionBundler.are_compatible(m_sup, m_ext)

    def test_create_batch_from_selection(self) -> None:
        m1 = ChallengeMission(
            id=1, name="6x Time Travelers", description="", categories=[(6, "Time Travelers")]
        )
        m2 = ChallengeMission(id=2, name="No Items", description="", no_items=True)
        batch = MissionBundler.create_batch_from_selection([m1, m2])
        assert batch.required_categories == [(6, "Time Travelers")]
        assert batch.requires_no_items
        assert "Time Travelers" in batch.summary
        assert "No Support Items" in batch.summary

    def test_matches_team_verification(self) -> None:
        cards = [
            make_card(1, "Lead", 10, categories=["Time Travelers"]),
            *[
                make_card(2 + i, f"Sub{i + 1}", 11 + i, categories=["Time Travelers"])
                for i in range(4)
            ],
            make_card(6, "Sub5", 10, categories=["Pure Saiyans"]),
        ]
        batch = MissionBatch(missions=[], required_categories=[(6, "Time Travelers")])
        passed, reasons = batch.matches_team(cards)
        assert not passed
        assert any("5/6" in r for r in reasons)


class TestSolverMissionIntegration:
    def test_solve_with_6x_category_mission(self) -> None:
        pool = [
            make_card(
                1, "Lead TT", 10, categories=["Time Travelers"], main_cats=[1], has_guard=True
            ),
            make_card(2, "TT 1", 11, categories=["Time Travelers"], has_guard=True),
            make_card(3, "TT 2", 12, categories=["Time Travelers"], dr=50),
            *[
                make_card(4 + i, f"TT {3 + i}", 13 + (i - 3) % 5, categories=["Time Travelers"])
                for i in range(3)
            ],
            make_card(7, "Non TT 1", 11, categories=["Pure Saiyans"]),
            make_card(8, "Non TT 2", 12, categories=["Pure Saiyans"]),
        ]
        batch = MissionBatch(missions=[], required_categories=[(6, "Time Travelers")])
        res = DokkanConstraintSolver().solve(pool, mission_batch=batch)
        assert len(res.team_cards) == 6
        assert all("Time Travelers" in c.categories for c in res.team_cards)

    def test_solve_with_rainbow_mission(self) -> None:
        pool = [
            make_card(
                1, "Lead AGL", 10, categories=["Pure Saiyans"], main_cats=[1], has_guard=True
            ),
            make_card(2, "Sub TEQ", 11, categories=["Pure Saiyans"], has_guard=True),
            make_card(3, "Sub INT", 12, categories=["Pure Saiyans"]),
            make_card(4, "Sub STR", 13, categories=["Pure Saiyans"]),
            make_card(5, "Sub PHY", 14, categories=["Pure Saiyans"]),
            make_card(6, "Sub Extra AGL", 10, categories=["Pure Saiyans"]),
        ]
        batch = MissionBatch(missions=[], requires_rainbow=True)
        res = DokkanConstraintSolver().solve(pool, mission_batch=batch)
        assert {c.element % 10 for c in res.team_cards} == {0, 1, 2, 3, 4}

    def test_solve_with_partial_category_and_rainbow_mission(self) -> None:
        # Only a flex non-SF card covers INT; solver must reserve the flex slot for INT.
        cats = ["Storied Figures", "Pure Saiyans"]
        pool = [
            make_card(10, "Lead PHY SF", 14, categories=cats, main_cats=[1], has_guard=True, dr=50),
            make_card(11, "Sub AGL SF", 10, categories=cats, has_guard=True),
            make_card(12, "Sub TEQ SF", 11, categories=cats),
            make_card(13, "Sub STR SF", 13, categories=cats),
            make_card(14, "Sub PHY SF 2", 14, categories=cats),
            make_card(15, "Flex Op STR", 13, categories=["Pure Saiyans"], has_guard=True, dr=80),
            make_card(16, "Flex INT", 12, categories=["Pure Saiyans"]),
        ]
        batch = MissionBatch(
            missions=[],
            required_categories=[(5, "Storied Figures")],
            requires_rainbow=True,
            requires_all_super=True,
        )
        res = DokkanConstraintSolver().solve(pool, mission_batch=batch)
        assert len(res.team_cards) == 6
        assert {c.element % 10 for c in res.team_cards} == {0, 1, 2, 3, 4}
        assert sum(1 for c in res.team_cards if "Storied Figures" in c.categories) >= 5
        assert all(c.is_super for c in res.team_cards)


class TestTeamBuilderMissionIntegration:
    def test_team_builder_attaches_mission_summary(self) -> None:
        pool = [
            make_card(
                1, "Lead TT", 10, categories=["Time Travelers"], main_cats=[1], has_guard=True
            ),
            make_card(2, "TT 1", 11, categories=["Time Travelers"], has_guard=True),
            make_card(3, "TT 2", 12, categories=["Time Travelers"], dr=50),
            *[
                make_card(4 + i, f"TT {3 + i}", 13 + (i - 3) % 5, categories=["Time Travelers"])
                for i in range(3)
            ],
        ]
        m = ChallengeMission(
            id=77, name="Clear with TT", description="", categories=[(6, "Time Travelers")]
        )
        batch = MissionBatch(missions=[m], required_categories=[(6, "Time Travelers")])

        rec, _ = TeamBuilder().select_best_team_for_boss(candidate_pool=pool, mission_batch=batch)
        assert rec.mission_summary is not None
        assert "Time Travelers" in rec.mission_summary
        assert len(rec.target_missions) == 1


def _solve_with_mock_db(
    pool: list[DokkanCard],
    batch: MissionBatch,
    categories: list[dict[str, object]],
) -> list[DokkanCard]:
    mock_db = MagicMock()
    mock_db.get_category_leaders_map.return_value = {}
    mock_db.get_categories.return_value = categories
    boss = BossStage(
        stage_id=1,
        event_id=1,
        stage_name="Boss",
        event_name="Event",
        phases=[BossPhase(atk=100000, estimated_sa_damage=500000)],
    )
    return (
        DokkanConstraintSolver(dokkandb=mock_db)
        .solve(candidate_pool=pool, boss_stage=boss, mission_batch=batch)
        .team_cards
    )


class TestMissionLeaderSelection:
    def test_leader_selection_disqualifies_leader_unable_to_cover_mission_categories(self) -> None:
        passive = "Guards all attacks; damage reduction rate 50%"
        pool = [
            make_card(
                1001,
                "Unrelated 220% Leader",
                categories=["Pure Saiyans"],
                cat_ids=[1],
                main_cats=[1],
                extra_cats=[1],
                extra_boost=50.0,
                passive_skill=passive,
            ),
            *[
                make_card(
                    1010 + i,
                    f"Pure Saiyan Sub {i}",
                    categories=["Pure Saiyans"],
                    cat_ids=[1],
                    passive_skill=passive,
                )
                for i in range(5)
            ],
            make_card(
                2001,
                "Target Goku Leader",
                categories=["Target: Goku"],
                cat_ids=[2],
                main_cats=[2],
                extra_boost=0.0,
                passive_skill=passive,
            ),
            *[
                make_card(
                    2010 + i,
                    f"Target Goku Sub {i}",
                    categories=["Target: Goku"],
                    cat_ids=[2],
                    passive_skill=passive,
                )
                for i in range(5)
            ],
        ]
        mission = ChallengeMission(
            id=999,
            name="Target Goku Mission",
            description='Clear once with at least 3 "Target: Goku" Category characters on your team!',
            categories=[(3, "Target: Goku")],
        )
        batch = MissionBatch(missions=[mission], required_categories=[(3, "Target: Goku")])
        team = _solve_with_mock_db(
            pool,
            batch,
            [{"id": 1, "name": "Pure Saiyans"}, {"id": 2, "name": "Target: Goku"}],
        )
        assert team[0].id == 2001
        assert sum(1 for c in team if "Target: Goku" in c.categories) >= 3

    def test_leader_selection_prioritizes_200pct_category_lead_over_generic_220pct(self) -> None:
        passive = "Guards all attacks; damage reduction rate 50%"
        pool = [
            make_card(
                3001,
                "Generic 220 Lead",
                categories=["Category 10", "Androids/Cell Saga"],
                cat_ids=[10, 41],
                main_cats=[10],
                extra_boost=50.0,
                passive_skill=passive,
            ),
            make_card(
                4001,
                "Androids/Cell Saga 200 Lead",
                categories=["Androids/Cell Saga"],
                cat_ids=[41],
                main_cats=[41],
                extra_cats=[41],
                extra_boost=30.0,
                passive_skill=passive,
            ),
            *[
                make_card(
                    5010 + i,
                    f"Android Sub {i}",
                    categories=["Androids/Cell Saga", "Category 10"],
                    cat_ids=[41, 10],
                    passive_skill=passive,
                )
                for i in range(5)
            ],
        ]
        mission = ChallengeMission(
            id=998,
            name="Androids Mission",
            description='Clear with 6 "Androids/Cell Saga" Category characters on your team!',
            categories=[(6, "Androids/Cell Saga")],
        )
        batch = MissionBatch(missions=[mission], required_categories=[(6, "Androids/Cell Saga")])
        team = _solve_with_mock_db(
            pool,
            batch,
            [{"id": 41, "name": "Androids/Cell Saga"}, {"id": 10, "name": "Category 10"}],
        )
        assert team[0].id == 4001
