"""Unit and integration tests for Dokkan AI TeamBuilder shortlist, friend leader, and rotations."""

from __future__ import annotations

import pytest

from dokkan_scouter.ai.combat.rotations import select_best_friend_leader
from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags, SATags
from dokkan_scouter.ai.solver.engine import CandidateEvaluation
from dokkan_scouter.ai.solver.team_builder import TeamBuilder


def _unit(
    cid: int,
    name: str,
    element: int,
    rarity: int,
    cids: list[int],
    *,
    slot1: bool = False,
    dr: int = 0,
    guard: bool = False,
    dodge: int = 0,
    support: bool = False,
    stacks_def: bool = False,
    links: list[str],
    passive: str,
    sa: str,
    transformations: list[CardForm] | None = None,
) -> DokkanCard:
    return DokkanCard(
        id=cid,
        name=name,
        element=element,
        rarity=rarity,
        category_ids=cids,
        base_form=CardForm(
            form_id=cid,
            form_index=0,
            form_name=f"{name} (Base)",
            element=element,
            passive_tags=PassiveTags(
                slot1_viable=slot1,
                dr_base_percent=dr,
                has_guard=guard,
                dodge_chance_percent=dodge,
                has_support=support,
            ),
            sa_tags=SATags(stacks_def=stacks_def, raise_def_turns=0 if stacks_def else 1),
        ),
        transformations=transformations or [],
        passive_skill=passive,
        super_attack=sa,
        links=links,
    )


@pytest.fixture
def sample_leader_200() -> DokkanCard:
    spec = LeaderSkillSpec(
        main_category_ids=[10, 20],
        extra_category_ids=[30],
        base_boost_pct=170,
        extra_boost_pct=30,
    )
    return DokkanCard(
        id=1001,
        name="LR Vegito Blue",
        element=0,
        rarity=5,
        category_ids=[10, 20, 30],
        leader_skill="Realm of Gods or Potara Ki +3, Stats +170%; plus extra +30% for Future Saga",
        leader_spec=spec,
        base_form=CardForm(
            form_id=1001,
            form_index=0,
            form_name="Vegito Blue (Base)",
            element=0,
            passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=50, has_guard=True),
            sa_tags=SATags(stacks_def=True),
        ),
        links=["Super Saiyan", "Prepared for Battle", "Fierce Battle", "Over in a Flash"],
    )


@pytest.fixture
def candidate_pool_sample(sample_leader_200: DokkanCard) -> list[DokkanCard]:
    return [
        sample_leader_200,
        _unit(
            1002,
            "Beast Gohan",
            3,
            5,
            [10],
            slot1=True,
            dr=60,
            guard=True,
            links=["Prepared for Battle", "Fierce Battle"],
            passive="Guards all attacks; reduces damage received by 60% for 3 turns",
            sa="Causes colossal damage and raises DEF for 1 turn",
        ),
        _unit(
            1003,
            "MUI Goku",
            0,
            5,
            [10, 30],
            dodge=70,
            links=["Over in a Flash", "Prepared for Battle", "Fierce Battle"],
            passive="Great chance of evading enemy attacks (including Super Attack)",
            sa="Causes colossal damage and raises ATK & DEF for 1 turn",
        ),
        _unit(
            1004,
            "TEQ Vegito",
            1,
            5,
            [20, 30],
            dr=30,
            stacks_def=True,
            links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
            passive="Reduces damage received by 30%; transforms into Super Vegito starting from Turn 4",
            sa="Raises ATK & DEF and causes colossal damage",
            transformations=[
                CardForm(
                    form_id=4004,
                    form_index=1,
                    form_name="Super Vegito",
                    element=1,
                    passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=50, has_guard=True),
                    sa_tags=SATags(stacks_def=True),
                    min_turn=4,
                )
            ],
        ),
        _unit(
            1005,
            "SS3 Gotenks",
            4,
            4,
            [20],
            links=["Super Saiyan", "Over in a Flash", "Fierce Battle"],
            passive="ATK +150% and DEF +100% when performing a Super Attack",
            sa="Causes supreme damage and raises DEF for 1 turn",
        ),
        _unit(
            1006,
            "SSGSS Vegeta",
            2,
            5,
            [10],
            slot1=True,
            dr=50,
            guard=True,
            stacks_def=True,
            links=["Super Saiyan", "Prepared for Battle", "Warrior Gods"],
            passive="Guards all attacks; reduces damage received by 50%",
            sa="Raises DEF and causes immense damage",
        ),
        _unit(
            1007,
            "Whis",
            0,
            4,
            [10, 30],
            support=True,
            dodge=50,
            links=["Shocking Speed"],
            passive="Super Class allies Ki +2 and ATK & DEF +40%; high chance of evading enemy attacks",
            sa="Causes supreme damage and raises DEF for 1 turn",
        ),
        _unit(
            1008,
            "Piccolo",
            1,
            5,
            [10],
            slot1=True,
            dr=50,
            links=["Shocking Speed", "Fierce Battle"],
            passive="Reduces damage received by 50%; guards all attacks when HP is 50% or more",
            sa="Causes colossal damage and greatly raises DEF for 1 turn",
        ),
    ]


@pytest.fixture
def sample_boss_stage() -> BossStage:
    return BossStage(
        stage_id=101,
        event_id=10,
        event_name="Red Zone: Movie Bosses",
        stage_name="Stage 8: Broly",
        difficulty=10,
        phases=[
            BossPhase(phase_index=1, element=0, element_name="AGL"),
            BossPhase(phase_index=2, element=1, element_name="TEQ", has_aoe=True),
            BossPhase(
                phase_index=3, element=3, element_name="STR", cancels_dodge=True, locks_slots=True
            ),
        ],
    )


class TestShortlistGenerationAndScoring:
    @pytest.mark.parametrize("excluded", [None, {1002, 1003}], ids=["default", "with-exclusions"])
    def test_top_5_shortlist_ordering_and_exclusions(
        self,
        sample_leader_200: DokkanCard,
        candidate_pool_sample: list[DokkanCard],
        sample_boss_stage: BossStage,
        excluded: set[int] | None,
    ) -> None:
        shortlist = TeamBuilder().get_top_candidates(
            candidate_pool=candidate_pool_sample,
            leader=sample_leader_200,
            boss_stage=sample_boss_stage,
            top_k=5,
            exclude_ids=excluded,
        )
        assert 0 < len(shortlist) <= 5
        scores = [ev.score for ev in shortlist]
        assert scores == sorted(scores, reverse=True)
        for ev in shortlist:
            assert isinstance(ev, CandidateEvaluation)
            assert ev.card.id != sample_leader_200.id
            if excluded:
                assert ev.card.id not in excluded
            assert ev.score != 0.0
            assert ev.lead_boost_pct >= 150.0
            assert isinstance(ev.base_slot1_viable, bool)
            assert isinstance(ev.counter_points, list)
            assert isinstance(ev.penalty_points, list)


class TestFriendLeaderAndRotationConsistency:
    @pytest.mark.parametrize(
        "mode",
        ["identical_priority", "compatible_other", "incompatible_fallback", "empty_fallback"],
    )
    def test_friend_leader_selection_hierarchy(
        self, sample_leader_200: DokkanCard, mode: str
    ) -> None:
        team = [sample_leader_200] + [
            DokkanCard(
                id=2000 + i,
                name=f"Sub {i}",
                category_ids=[10, 20],
                categories=["Realm of Gods"],
            )
            for i in range(5)
        ]
        if mode == "identical_priority":
            identical = DokkanCard(
                id=sample_leader_200.id,
                name=sample_leader_200.name,
                leader_skill=sample_leader_200.leader_skill,
                leader_spec=sample_leader_200.leader_spec,
                category_ids=list(sample_leader_200.category_ids),
                categories=list(sample_leader_200.categories),
            )
            other = DokkanCard(
                id=9999,
                name="Another Compatible Lead",
                leader_skill=sample_leader_200.leader_skill,
                leader_spec=sample_leader_200.leader_spec,
                category_ids=list(sample_leader_200.category_ids),
                categories=list(sample_leader_200.categories),
            )
            pool, expected_id = [other, identical], sample_leader_200.id
        elif mode == "compatible_other":
            pool = [
                DokkanCard(
                    id=7777,
                    name="Compatible Different Unit",
                    leader_skill="Realm of Gods Ki +3, Stats +170%",
                    leader_spec=LeaderSkillSpec(main_category_ids=[10], base_boost_pct=170),
                    category_ids=[10],
                    categories=["Realm of Gods"],
                )
            ]
            expected_id = 7777
        elif mode == "incompatible_fallback":
            pool = [
                DokkanCard(
                    id=8888,
                    name="Incompatible Unit",
                    leader_skill="Namekians Ki +3, Stats +170%",
                    leader_spec=LeaderSkillSpec(main_category_ids=[999], base_boost_pct=170),
                    category_ids=[999],
                    categories=["Namekians"],
                )
            ]
            expected_id = sample_leader_200.id
        else:
            pool, expected_id = [], sample_leader_200.id

        selected = select_best_friend_leader(team, pool)
        assert selected.id == expected_id
        assert getattr(selected, "is_friend_leader", False) is True

    @pytest.mark.parametrize(
        ("friend_id", "friend_links", "sub_dr"),
        [
            (4001, ["Super Saiyan", "Prepared for Battle"], 50),
            (
                6001,
                [
                    "Super Saiyan",
                    "Prepared for Battle",
                    "Fierce Battle",
                    "Warrior Gods",
                    "Godly Power",
                ],
                40,
            ),
        ],
        ids=["standard-links", "high-synergy-links"],
    )
    def test_lower_boost_friend_is_floated_behind_core_starters(
        self,
        sample_leader_200: DokkanCard,
        friend_id: int,
        friend_links: list[str],
        sub_dr: int,
    ) -> None:
        team = [sample_leader_200] + [
            DokkanCard(
                id=3000 + i,
                name=f"Sub {i}",
                category_ids=[10, 20, 30],
                categories=["Realm of Gods", "Future Saga"],
                links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
                base_form=CardForm(
                    form_id=3000 + i,
                    passive_tags=PassiveTags(
                        slot1_viable=True, dr_base_percent=sub_dr, has_guard=True
                    ),
                ),
            )
            for i in range(5)
        ]
        friend = DokkanCard(
            id=friend_id,
            name="Friend Lower Boost",
            leader_skill="Realm of Gods Ki +3, Stats +170%",
            leader_spec=LeaderSkillSpec(main_category_ids=[10], base_boost_pct=170),
            category_ids=[10],
            categories=["Realm of Gods"],
            links=friend_links,
            base_form=CardForm(
                form_id=friend_id,
                passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=sub_dr, has_guard=True),
            ),
        )
        rec = TeamBuilder().build_team_plan(team, friend_leader=friend)
        assert getattr(rec.friend_leader, "is_friend_leader", False) is True
        assert rec.friend_leader.id == friend_id
        assert friend_id in [f.id for f in rec.floaters]
        assert rec.tactical_analysis
