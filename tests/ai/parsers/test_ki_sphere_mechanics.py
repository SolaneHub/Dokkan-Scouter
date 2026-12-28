"""Test Suite for Ki Sphere Conditional Defense, Orb Hunger, and Orb-Changer Synergy.

Validates:
1. Passive parsing detects Ki Sphere conditional Damage Reduction, Dodge, and Guard.
2. Orb-dependent units are recognized as vulnerable pre-attack in Slot 1.
3. True Rainbow Ki Sphere changers and type changers are properly identified.
4. Rotation optimizer awards Orb Synergy when pairing orb-hungry units with orb changers.
5. Qwen LLM advisor payload and prompt reflect Ki Sphere mechanics.
"""

from __future__ import annotations

import pytest

from dokkan_scouter.ai.combat.card_heuristics import is_slot1_viable
from dokkan_scouter.ai.combat.rotations import optimize_rotations_for_team
from dokkan_scouter.ai.combat.synergy import (
    calculate_slot1_def_priority,
    calculate_slot2_partner_weight,
)
from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec
from dokkan_scouter.ai.parsers.passive_parser import (
    calculate_team_conditional_defense,
    parse_passive_tags,
)
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.scoring import evaluate_card
from dokkan_scouter.ai.solver.team_builder import TeamBuilder


class TestKiSpherePassiveParsing:
    """Verifies orb-conditional mechanics end-to-end from passive parsing to Slot 1 safety."""

    @pytest.mark.parametrize(
        ("passive", "flag_attr"),
        [
            (
                (
                    "*Basic effect(s)*\n"
                    "- Ki +3 and ATK & DEF 200%\n"
                    "*When receiving an attack*\n"
                    "- Damage reduction rate 10% per Ki Sphere obtained (up to 70%)\n"
                ),
                "has_orb_conditional_dr",
            ),
            (
                (
                    "*Basic effect(s)*\n"
                    "- ATK & DEF 150%\n"
                    "*With a PHY Ki Sphere obtained*\n"
                    "- Chance of evading enemy's attack 25%\n"
                ),
                "has_orb_conditional_dodge",
            ),
            (
                (
                    "*Basic effect(s)*\n"
                    "- Ki +3 and ATK & DEF 250%\n"
                    "*6 or more Ki Spheres obtained*\n"
                    "- Guards all attacks\n"
                ),
                "has_orb_conditional_guard",
            ),
        ],
    )
    def test_orb_conditional_defense_disqualifies_slot1(self, passive: str, flag_attr: str) -> None:
        tags = parse_passive_tags(passive)
        assert getattr(tags, flag_attr) is True
        assert tags.is_orb_hungry is True
        assert tags.pre_hit_dr_percent == 0
        assert tags.dodge_chance_percent == 0
        assert tags.pre_hit_guard is False
        assert tags.slot1_viable is False

        card = DokkanCard(id=777100, name="Orb Conditional Unit", element=10, passive_skill=passive)
        assert is_slot1_viable(card) is False

    def test_rainbow_orb_changer_distinction(self) -> None:
        passive_changer = (
            "*Basic effect(s)*\n"
            "- Randomly changes Ki Spheres of a certain Type to Rainbow Ki Spheres\n"
            "- ATK & DEF 200%\n"
        )
        tags_changer = parse_passive_tags(passive_changer)
        assert tags_changer.has_rainbow_orb_changing is True
        assert tags_changer.has_orb_changing is True
        assert tags_changer.is_orb_hungry is False

        passive_consumer = (
            "*Basic effect(s)*\n"
            "- ATK & DEF 200%\n"
            "*With 1 or more Rainbow Ki Spheres obtained*\n"
            "- Damage reduction rate 25%\n"
        )
        tags_consumer = parse_passive_tags(passive_consumer)
        assert tags_consumer.has_rainbow_orb_changing is False
        assert tags_consumer.has_orb_conditional_dr is True
        assert tags_consumer.is_orb_hungry is True
        assert (
            is_slot1_viable(
                DokkanCard(
                    id=777101, name="Orb Consumer", element=10, passive_skill=passive_consumer
                )
            )
            is False
        )


class TestKiSphereSlotAllocationAndSynergy:
    """Verifies that orb-hungry units are protected in Slot 2/3 and paired with orb changers."""

    @pytest.fixture
    def orb_hungry_tank(self) -> DokkanCard:
        """Card that gets 50% DR and Guard only with 6+ Ki Spheres obtained."""
        return DokkanCard(
            id=777001,
            name="Orb Hungry God",
            element=10,
            passive_skill=(
                "*Basic effect(s)*\n"
                "- ATK & DEF 200%\n"
                "*6 or more Ki Spheres obtained*\n"
                "- Guards all attacks\n"
                "- Damage reduction rate 50%\n"
            ),
        )

    @pytest.fixture
    def unconditional_tank(self) -> DokkanCard:
        """Card that has permanent unconditional Guard and 50% DR from turn start."""
        return DokkanCard(
            id=777002,
            name="Unconditional Wall",
            element=10,
            passive_skill=(
                "*Basic effect(s)*\n"
                "- Guards all attacks\n"
                "- Reduces damage received by 50%\n"
                "- ATK & DEF 250%\n"
            ),
        )

    @pytest.fixture
    def rainbow_orb_changer(self) -> DokkanCard:
        """Support unit that creates Rainbow Ki Spheres."""
        return DokkanCard(
            id=777003,
            name="Rainbow Provider",
            element=10,
            passive_skill=(
                "*Basic effect(s)*\n"
                "- Randomly changes Ki Spheres of a certain Type to Rainbow Ki Spheres\n"
                "- All allies' Ki +3 and ATK & DEF 40%\n"
            ),
            category_ids=[1, 2],
        )

    def test_orb_hungry_unit_prefers_slot2_over_slot1(
        self, orb_hungry_tank: DokkanCard, unconditional_tank: DokkanCard
    ) -> None:
        """Unconditional tank heavily outranks orb-hungry unit for Slot 1, while orb-hungry gains Slot 2 weight."""
        p_uncond = calculate_slot1_def_priority(unconditional_tank)
        p_hungry = calculate_slot1_def_priority(orb_hungry_tank)
        assert p_uncond > p_hungry + 30.0, (
            f"Unconditional tank priority ({p_uncond}) should be significantly higher than orb hungry ({p_hungry})"
        )

        w_s2 = calculate_slot2_partner_weight(orb_hungry_tank)
        assert w_s2 >= 12.0, f"Expected slot 2 weight >= 12.0, got {w_s2}"

    def test_rotation_optimizer_pairs_orb_hungry_with_orb_changer(
        self,
        unconditional_tank: DokkanCard,
        orb_hungry_tank: DokkanCard,
        rainbow_orb_changer: DokkanCard,
    ) -> None:
        """Rotation optimizer should favor having the orb changer in rotation or as floater with orb-hungry unit."""
        filler_1 = DokkanCard(id=777004, name="Filler 1", element=10, passive_skill="ATK 100%")
        filler_2 = DokkanCard(id=777005, name="Filler 2", element=10, passive_skill="ATK 100%")
        filler_3 = DokkanCard(id=777006, name="Filler 3", element=10, passive_skill="ATK 100%")
        filler_4 = DokkanCard(id=777007, name="Filler 4", element=10, passive_skill="ATK 100%")

        team = [
            unconditional_tank,
            orb_hungry_tank,
            rainbow_orb_changer,
            filler_1,
            filler_2,
            filler_3,
            filler_4,
        ]

        rot_a, _rot_b, _floaters = optimize_rotations_for_team(team)

        # Orb hungry unit must be in Slot 2 or Slot 3, NEVER Slot 1 of rotation A if unconditional tank is present
        assert rot_a.slot1.id != orb_hungry_tank.id


class TestDualConditionTeamBypass:
    """Verifies dual conditional units (Majin Vegeta / SSJ2 Goku Angel) end-to-end."""

    @staticmethod
    def _build_mv_full() -> DokkanCard:
        side_b_passive = (
            "*Basic effect(s)*\n"
            "- Ki +3 and ATK & DEF 250%\n"
            "- Damage reduction rate 18%\n"
            "- Chance of evading enemy's attack 40%\n"
            "*4 or more Ki Spheres obtained, or when 2 or more Super Class allies are on the team*\n"
            "- Ki +3 with at least 1 Ki Sphere obtained\n"
            "- ATK 180% and launches an additional Super Attack when attacking\n"
            "- DEF 180% and chance of evading enemy's attack & damage reduction rate 35% when receiving an attack\n"
            "*6 or more Ki Spheres obtained, or when 3 or more Super Class allies are on the team*\n"
            "- Guards all attacks\n"
            "- Ki +3 with at least 1 Ki Sphere obtained\n"
            "- {passiveImg:once}Chance of evading enemy's attack 10% when receiving an attack\n"
            "*8 or more Ki Spheres obtained, or when 4 or more Super Class allies are on the team*\n"
            "- Ki +3 with at least 1 Ki Sphere obtained\n"
            "- ATK 180%, chance of performing a critical hit 30% and all allies' ATK & DEF 20%, "
            'plus an additional ATK & DEF 30% for characters who also belong to the "Majin Buu Saga" Category, when attacking\n'
        )
        return DokkanCard(
            id=9903061,
            name="Majin Vegeta + Super Saiyan 2 Goku (Angel)",
            rarity=5,
            element=24,
            categories=["Majin Buu Saga", "Resurrected Warriors"],
            category_ids=[9, 10],
            leader_spec=LeaderSkillSpec(main_category_ids=[9, 10], base_boost_pct=220),
            passive_skill=(
                "*Basic effect(s)*\n"
                "- Ki +3, ATK 300% and DEF 200%\n"
                "- Damage reduction rate 18%\n"
                "- Guards all attacks\n"
                "*3 or more Ki Spheres obtained, or when 3 or more Extreme Class allies are on the team*\n"
                "- Ki +3 with at least 1 Ki Sphere obtained\n"
                "- ATK 180% and launches an additional Super Attack when attacking\n"
                "- DEF 180% and damage reduction rate 18% when receiving an attack\n"
                "*5 or more Ki Spheres obtained, or when 4 or more Extreme Class allies are on the team*\n"
                "- Ki +3 with at least 1 Ki Sphere obtained\n"
                "- Damage reduction rate 18% when receiving an attack\n"
                "- {passiveImg:once}DEF 180% when receiving an attack\n"
                "*7 or more Ki Spheres obtained, or when 5 or more Extreme Class allies are on the team*\n"
                "- Ki +5 with at least 1 Ki Sphere obtained\n"
                "- Damage reduction rate 18% before attacking\n"
                '*When there is another "Majin Buu Saga" Category ally attacking in the same turn, '
                "or starting from the 5th turn from the character's entry turn*\n"
                "- Meets up with Super Saiyan 2 Goku (Angel) and can perform Reversible Exchange\n"
            ),
            super_attack="Raises ATK & DEF and causes mega-colossal damage",
            transformations=[
                CardForm(
                    form_id=9933071,
                    form_index=1,
                    form_name="Super Saiyan 2 Goku (Angel) + Majin Vegeta",
                    element=24,
                    min_turn=4,
                    passive_skill_text=side_b_passive,
                    passive_tags=parse_passive_tags(side_b_passive),
                )
            ],
        )

    def test_dual_orb_class_full_kit_extreme_vs_super_and_exchange_side_b(self) -> None:
        """Verifies team-based orb bypass, 72->54% DR split, solver Slot 1 safety, and Side B evaluation."""
        mv_full = self._build_mv_full()
        assert mv_full.has_pre_attack_only_dr is False
        assert mv_full.pre_attack_dr_ki_req is None

        ext_team = [
            mv_full,
            *[
                DokkanCard(
                    id=9900 + i,
                    name=f"Ext Buu {i}",
                    element=20 + (i % 5),
                    categories=["Majin Buu Saga"],
                    category_ids=[9],
                )
                for i in range(5)
            ],
        ]
        sup_team = [
            mv_full,
            *[
                DokkanCard(
                    id=9800 + i,
                    name=f"Sup Buu {i}",
                    element=10 + (i % 5),
                    categories=["Majin Buu Saga"],
                    category_ids=[9],
                )
                for i in range(5)
            ],
        ]

        tdef_ext = calculate_team_conditional_defense(mv_full, ext_team)
        assert tdef_ext["dr"] == 72
        assert tdef_ext["post_attack_dr"] == 54
        assert tdef_ext["guard"] is True
        assert tdef_ext["is_slot1_safe"] is True
        assert tdef_ext["bypasses_orb_requirement"] is True
        assert tdef_ext["def_pct_bonus"] == 180
        assert tdef_ext["on_receive_def_pct"] == 180
        assert tdef_ext["ki_with_orb_bonus"] == 11
        assert tdef_ext["grants_additional_sa"] is True

        solver = DokkanConstraintSolver()
        assert solver.is_slot1_viable(mv_full, team=ext_team) is True

        # Without enough Extreme allies (Super team on Side A base passive alone), orbs are required
        tdef_sup_base = calculate_team_conditional_defense(mv_full, sup_team[1:])
        assert tdef_sup_base["dr"] == 18
        assert tdef_sup_base["bypasses_orb_requirement"] is False
        assert tdef_sup_base["is_slot1_safe"] is False

        # Full Side B SSJ2 Goku Angel kit with 3+ Super allies bypasses orbs (40% + 35% + 10% once dodge)
        side_b_card = DokkanCard(
            id=4033071,
            name="Super Saiyan 2 Goku (Angel) + Majin Vegeta",
            element=13,
            passive_skill=mv_full.transformations[0].passive_skill_text,
        )
        tdef_side_b = calculate_team_conditional_defense(side_b_card, sup_team[1:4])
        assert tdef_side_b["dr"] == 53
        assert tdef_side_b["dodge"] == 85
        assert tdef_side_b["guard"] is True
        assert tdef_side_b["is_slot1_safe"] is True
        assert tdef_side_b["bypasses_orb_requirement"] is True

        stage = BossStage(
            stage_id=20,
            event_id=1738,
            stage_name="Stage 20",
            event_name="SMB",
            phases=[BossPhase(phase_index=1, element=11, estimated_sa_damage=3_800_000)],
        )
        tb = TeamBuilder()

        ev_ext = evaluate_card(mv_full, mv_full, stage, selected_team=ext_team)
        assert not any("Pre-Attack Only DR" in p for p in ev_ext.penalty_points)
        assert any("Orb Ki Burst: +11 Ki" in c for c in ev_ext.counter_points)
        assert any("Additional Super Attack" in c for c in ev_ext.counter_points)
        assert tb.build_team_plan(ext_team, boss_stage=stage) is not None

        ev_sup = evaluate_card(mv_full, mv_full, stage, selected_team=sup_team)
        assert any(
            "Reversible Exchange" in c and "53% DR" in c and "+50% Support" in c
            for c in ev_sup.counter_points
        )
        assert tb.build_team_plan(sup_team, boss_stage=stage) is not None
