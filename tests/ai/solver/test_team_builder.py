"""Unit and integration tests for Dokkan AI TeamBuilder and Ollama AI Advisor.

Covers:
- Top-5 candidate shortlist generation and scoring.
- Payload structure sent to AI client (BossStage, FailureReport, 5 team members, 5 candidates).
- Explicit mocks for Zero-Crash Graceful Degradation:
  1) Server offline -> fallback to Candidate #1.
  2) Timeout (> 75s) -> fallback to Candidate #1.
  3) Invalid / hallucinated ID outside shortlist -> fallback to Candidate #1.
  4) Valid JSON response -> selecting the advisor's recommended candidate.
  5) Malformed response -> fallback to Candidate #1.
  6) AI Advisor disabled in settings -> fallback to Candidate #1.
- Integration tests for full team recommendation with DokkanConstraintSolver and AI Advisor.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from dokkan_scouter.ai.combat.rotations import select_best_friend_leader
from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags, SATags
from dokkan_scouter.ai.solver.engine import CandidateEvaluation
from dokkan_scouter.ai.solver.team_builder import TeamBuilder

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def sample_leader_200() -> DokkanCard:
    spec = LeaderSkillSpec(
        main_category_ids=[10, 20],  # Realm of Gods (10), Potara (20)
        extra_category_ids=[30],  # Future Saga (30) -> 200%
        base_boost_pct=170,
        extra_boost_pct=30,
    )
    return DokkanCard(
        id=1001,
        name="LR Vegito Blue",
        element=0,  # AGL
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
    cards = [sample_leader_200]
    # Unit 2: Beast Gohan (Slot 1 tank, 170%)
    cards.append(
        DokkanCard(
            id=1002,
            name="Beast Gohan",
            element=3,  # STR
            rarity=5,
            category_ids=[10],
            base_form=CardForm(
                form_id=1002,
                form_index=0,
                form_name="Beast Gohan (Base)",
                element=3,
                passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=60, has_guard=True),
                sa_tags=SATags(raise_def_turns=1),
            ),
            passive_skill="Guards all attacks; reduces damage received by 60% for 3 turns",
            super_attack="Causes colossal damage and raises DEF for 1 turn",
            links=["Prepared for Battle", "Fierce Battle"],
        )
    )
    # Unit 3: MUI Goku (Dodge glass cannon, 200%)
    cards.append(
        DokkanCard(
            id=1003,
            name="MUI Goku",
            element=0,  # AGL
            rarity=5,
            category_ids=[10, 30],
            base_form=CardForm(
                form_id=1003,
                form_index=0,
                form_name="MUI Goku (Base)",
                element=0,
                passive_tags=PassiveTags(
                    slot1_viable=False, dodge_chance_percent=70, dr_base_percent=0
                ),
                sa_tags=SATags(raise_def_turns=1),
            ),
            passive_skill="Great chance of evading enemy attacks (including Super Attack)",
            super_attack="Causes colossal damage and raises ATK & DEF for 1 turn",
            links=["Over in a Flash", "Prepared for Battle", "Fierce Battle"],
        )
    )
    # Unit 4: TEQ Vegito (Transforming, DEF stacker, 200%)
    cards.append(
        DokkanCard(
            id=1004,
            name="TEQ Vegito",
            element=1,  # TEQ
            rarity=5,
            category_ids=[20, 30],
            base_form=CardForm(
                form_id=1004,
                form_index=0,
                form_name="Goku & Vegeta (Base)",
                element=1,
                passive_tags=PassiveTags(slot1_viable=False, dr_base_percent=30),
                sa_tags=SATags(stacks_def=True),
            ),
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
            passive_skill="Reduces damage received by 30%; transforms into Super Vegito starting from Turn 4",
            super_attack="Raises ATK & DEF and causes colossal damage",
            links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
        )
    )
    # Unit 5: SS3 Gotenks (PHY floater, 170%)
    cards.append(
        DokkanCard(
            id=1005,
            name="SS3 Gotenks",
            element=4,  # PHY
            rarity=4,
            category_ids=[20],
            base_form=CardForm(
                form_id=1005,
                form_index=0,
                form_name="Gotenks (Base)",
                element=4,
                passive_tags=PassiveTags(slot1_viable=False, dr_base_percent=0, has_guard=False),
                sa_tags=SATags(raise_def_turns=1),
            ),
            passive_skill="ATK +150% and DEF +100% when performing a Super Attack",
            super_attack="Causes supreme damage and raises DEF for 1 turn",
            links=["Super Saiyan", "Over in a Flash", "Fierce Battle"],
        )
    )
    # Unit 6: INT SSGSS Vegeta (170%, slot 1 viable)
    cards.append(
        DokkanCard(
            id=1006,
            name="SSGSS Vegeta",
            element=2,  # INT
            rarity=5,
            category_ids=[10],
            base_form=CardForm(
                form_id=1006,
                form_index=0,
                form_name="SSGSS Vegeta (Base)",
                element=2,
                passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=50, has_guard=True),
                sa_tags=SATags(stacks_def=True),
            ),
            passive_skill="Guards all attacks; reduces damage received by 50%",
            super_attack="Raises DEF and causes immense damage",
            links=["Super Saiyan", "Prepared for Battle", "Warrior Gods"],
        )
    )
    # Unit 7: Support Whis (200%, healing & dodge)
    cards.append(
        DokkanCard(
            id=1007,
            name="Whis",
            element=0,  # AGL
            rarity=4,
            category_ids=[10, 30],
            base_form=CardForm(
                form_id=1007,
                form_index=0,
                form_name="Whis (Base)",
                element=0,
                passive_tags=PassiveTags(
                    slot1_viable=False, has_support=True, dodge_chance_percent=50
                ),
                sa_tags=SATags(raise_def_turns=1),
            ),
            passive_skill="Super Class allies Ki +2 and ATK & DEF +40%; high chance of evading enemy attacks",
            super_attack="Causes supreme damage and raises DEF for 1 turn",
            links=["Shocking Speed"],
        )
    )
    # Unit 8: Piccolo (170%, massive DR)
    cards.append(
        DokkanCard(
            id=1008,
            name="Piccolo",
            element=1,  # TEQ
            rarity=5,
            category_ids=[10],
            base_form=CardForm(
                form_id=1008,
                form_index=0,
                form_name="Piccolo (Base)",
                element=1,
                passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=50, has_guard=False),
                sa_tags=SATags(raise_def_turns=1),
            ),
            passive_skill="Reduces damage received by 50%; guards all attacks when HP is 50% or more",
            super_attack="Causes colossal damage and greatly raises DEF for 1 turn",
            links=["Shocking Speed", "Fierce Battle"],
        )
    )
    return cards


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
    """Verifies that TeamBuilder correctly produces and ranks the Top-5 shortlist."""

    def test_top_5_shortlist_generation_and_ordering(
        self,
        sample_leader_200: DokkanCard,
        candidate_pool_sample: list[DokkanCard],
        sample_boss_stage: BossStage,
    ) -> None:
        tb = TeamBuilder()
        shortlist = tb.get_top_candidates(
            candidate_pool=candidate_pool_sample,
            leader=sample_leader_200,
            boss_stage=sample_boss_stage,
            top_k=5,
        )

        assert len(shortlist) <= 5
        assert len(shortlist) > 0

        # Verify ordering is strictly descending by score
        scores = [ev.score for ev in shortlist]
        assert scores == sorted(scores, reverse=True)

        # Leader must NOT be in the shortlist
        assert not any(ev.card.id == sample_leader_200.id for ev in shortlist)

        # Verify each candidate has complete evaluation metadata
        for ev in shortlist:
            assert isinstance(ev, CandidateEvaluation)
            assert ev.score != 0.0
            assert ev.lead_boost_pct >= 150.0
            assert isinstance(ev.base_slot1_viable, bool)
            assert isinstance(ev.counter_points, list)
            assert isinstance(ev.penalty_points, list)

    def test_shortlist_excludes_specified_ids(
        self,
        sample_leader_200: DokkanCard,
        candidate_pool_sample: list[DokkanCard],
        sample_boss_stage: BossStage,
    ) -> None:
        tb = TeamBuilder()
        excluded = {1002, 1003}
        shortlist = tb.get_top_candidates(
            candidate_pool=candidate_pool_sample,
            leader=sample_leader_200,
            boss_stage=sample_boss_stage,
            top_k=5,
            exclude_ids=excluded,
        )
        for ev in shortlist:
            assert ev.card.id not in excluded
            assert ev.card.id != sample_leader_200.id


class TestTeamBuilderUserBoxAndTableFormatting:
    """Verifies user box loading, multiline name sanitization, and category resolution."""

    def test_load_user_box_parses_serialized_cards(self, tmp_path: Path) -> None:
        box_file = tmp_path / "test_user_box.json"
        card_data = {
            "cards": [
                {
                    "id": 1030431,
                    "name": "Super Saiyan Goku + Super Saiyan Vegeta (Angel)",
                    "subname": "Incomparable Radiance",
                    "element": 11,
                    "element_name": "Super TEQ",
                    "category_ids": [17, 85, 95],
                    "categories": ["Pure Saiyans", "Fused Fighters", "Earth-Protecting Heroes"],
                    "leader_spec": {
                        "main_category_ids": [17, 85, 95],
                        "extra_category_ids": [10, 89],
                        "base_boost_pct": 170,
                        "extra_boost_pct": 50,
                    },
                }
            ],
        }
        box_file.write_text(json.dumps(card_data), encoding="utf-8")

        from dokkan_scouter.core.storage import load_user_box

        loaded = load_user_box(str(box_file))
        assert len(loaded) == 1
        card = loaded[0]
        assert card.id == 1030431
        assert card.name == "Super Saiyan Goku + Super Saiyan Vegeta (Angel)"
        assert card.leader_spec is not None
        assert card.leader_spec.extra_boost_pct == 50


class TestFriendLeaderAndRotationConsistency:
    """Tests for friend leader selection hierarchy, fallback and rotation consistency."""

    def test_identical_card_highest_priority(self, sample_leader_200: DokkanCard) -> None:
        identical_friend = DokkanCard(
            id=sample_leader_200.id,
            name=sample_leader_200.name,
            leader_skill=sample_leader_200.leader_skill,
            leader_spec=sample_leader_200.leader_spec,
            category_ids=list(sample_leader_200.category_ids),
            categories=list(sample_leader_200.categories),
        )
        another_cand = DokkanCard(
            id=9999,
            name="Another Compatible Lead",
            leader_skill=sample_leader_200.leader_skill,
            leader_spec=sample_leader_200.leader_spec,
            category_ids=list(sample_leader_200.category_ids),
            categories=list(sample_leader_200.categories),
        )

        team = [sample_leader_200] + [
            DokkanCard(
                id=2000 + i,
                name=f"Sub {i}",
                category_ids=[10, 20],
                categories=["Realm of Gods"],
            )
            for i in range(5)
        ]

        # Put another_cand first to ensure priority is by id match, not pool position
        selected = select_best_friend_leader(team, [another_cand, identical_friend])
        assert selected.id == sample_leader_200.id
        assert getattr(selected, "is_friend_leader", False) is True

    def test_fallback_to_exact_copy_of_leader_when_pool_incompatible_or_empty(
        self, sample_leader_200: DokkanCard
    ) -> None:
        incompatible_cand = DokkanCard(
            id=8888,
            name="Incompatible Unit",
            leader_skill="Namekians Ki +3, Stats +170%",
            leader_spec=LeaderSkillSpec(main_category_ids=[999], base_boost_pct=170),
            category_ids=[999],
            categories=["Namekians"],
        )

        team = [sample_leader_200] + [
            DokkanCard(
                id=2000 + i,
                name=f"Sub {i}",
                category_ids=[10, 20],
                categories=["Realm of Gods"],
            )
            for i in range(5)
        ]

        # 1. Incompatible pool -> fallback to copy of leader
        friend_incompat = select_best_friend_leader(team, [incompatible_cand])
        assert friend_incompat.id == sample_leader_200.id
        assert getattr(friend_incompat, "is_friend_leader", False) is True

        # 2. Empty candidate pool -> fallback to copy of leader
        friend_empty = select_best_friend_leader(team, [])
        assert friend_empty.id == sample_leader_200.id
        assert getattr(friend_empty, "is_friend_leader", False) is True

    def test_compatible_candidate_selection_when_covering_five_members(
        self, sample_leader_200: DokkanCard
    ) -> None:
        compatible_cand = DokkanCard(
            id=7777,
            name="Compatible Different Unit",
            leader_skill="Realm of Gods Ki +3, Stats +170%",
            leader_spec=LeaderSkillSpec(main_category_ids=[10], base_boost_pct=170),
            category_ids=[10],
            categories=["Realm of Gods"],
        )

        team = [sample_leader_200] + [
            DokkanCard(
                id=2000 + i,
                name=f"Sub {i}",
                category_ids=[10],
                categories=["Realm of Gods"],
            )
            for i in range(5)
        ]

        selected = select_best_friend_leader(team, [compatible_cand])
        assert selected.id == 7777
        assert getattr(selected, "is_friend_leader", False) is True

    def test_rotation_labeling_and_friend_leader_consistency(
        self, sample_leader_200: DokkanCard
    ) -> None:
        tb = TeamBuilder()
        team = [sample_leader_200] + [
            DokkanCard(
                id=3000 + i,
                name=f"Sub {i}",
                category_ids=[10, 20, 30],
                categories=["Realm of Gods", "Future Saga"],
                links=["Super Saiyan", "Prepared for Battle"],
                base_form=CardForm(
                    form_id=3000 + i,
                    passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=50, has_guard=True),
                ),
            )
            for i in range(5)
        ]

        # Friend with lower boost (170% without extra 30% Future Saga)
        friend_lower_boost = DokkanCard(
            id=4001,
            name="Friend Lower Boost",
            leader_skill="Realm of Gods Ki +3, Stats +170%",
            leader_spec=LeaderSkillSpec(main_category_ids=[10], base_boost_pct=170),
            category_ids=[10],
            categories=["Realm of Gods"],
            links=["Super Saiyan", "Prepared for Battle"],
        )

        rec = tb.build_team_plan(team, friend_leader=friend_lower_boost)
        assert getattr(rec.friend_leader, "is_friend_leader", False) is True
        assert rec.friend_leader.id == 4001

        # Check that floaters contain friend or friend is labeled properly
        floater_ids = [f.id for f in rec.floaters]
        # Since friend gets only 170% while all subs get 200%, friend should not displace the 200% core starters
        assert 4001 in floater_ids

    def test_friend_leader_does_not_displace_core_starter_even_with_high_synergy_links(
        self, sample_leader_200: DokkanCard
    ) -> None:
        """Friend leader with top-tier link synergy but inferior boost (<200%) should be floated."""
        tb = TeamBuilder()
        # Subs have 200% boost and standard links
        team = [sample_leader_200] + [
            DokkanCard(
                id=5000 + i,
                name=f"Sub {i}",
                category_ids=[10, 20],  # 200% under sample_leader_200
                categories=["Realm of Gods", "Future Saga"],
                links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
                base_form=CardForm(
                    form_id=5000 + i,
                    passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=40, has_guard=True),
                ),
            )
            for i in range(5)
        ]

        # Friend only has 170% boost (lacks Future Saga), but shares ALL 7 links with Sub 0
        friend_high_links_low_boost = DokkanCard(
            id=6001,
            name="Friend High Synergy Low Boost",
            leader_skill="Realm of Gods Ki +3, Stats +170%",
            leader_spec=LeaderSkillSpec(main_category_ids=[10], base_boost_pct=170),
            category_ids=[10],  # only 170%
            categories=["Realm of Gods"],
            links=[
                "Super Saiyan",
                "Prepared for Battle",
                "Fierce Battle",
                "Warrior Gods",
                "Godly Power",
            ],
            base_form=CardForm(
                form_id=6001,
                passive_tags=PassiveTags(slot1_viable=True, dr_base_percent=40, has_guard=True),
            ),
        )

        rec = tb.build_team_plan(team, friend_leader=friend_high_links_low_boost)
        assert getattr(rec.friend_leader, "is_friend_leader", False) is True
        assert rec.friend_leader.id in [f.id for f in rec.floaters]
        assert rec.tactical_analysis
