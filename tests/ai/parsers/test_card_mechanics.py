"""Unit tests for structured Active Skill, Domain, Standby, Exchange, and Multi-Form 55% simulation."""

from __future__ import annotations

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.combat.rotations import optimize_rotations_for_team
from dokkan_scouter.ai.combat.stats_engine import (
    compute_card_mechanics,
    compute_defense_profile,
    compute_multi_form_profiles,
    hydrate_defense_profiles,
)
from dokkan_scouter.ai.combat.synergy import calculate_link_synergy
from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.parsers.card_mechanics_parser import (
    infer_form_kind_and_turn,
    parse_active_skill_structured,
    parse_domain_structured,
    parse_standby_structured,
    score_structured_mechanics,
    unit_sa_partner_matches,
)
from dokkan_scouter.ai.parsers.passive_parser import parse_defense_mechanics
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver


def test_parse_active_skill_taunt_survive_ko_cleanse_giant() -> None:
    """Verifies structured Active Skill parsing across Taunt, Survive KO, Cleanse, and Giant Form."""
    frieza_raw = {
        "active_skill_name": "Golden Frieza's Pride",
        "active_skill_turn": 1,
        "active_skill_condition": "Can be activated (once only, be it before or after Reversible Exchange)",
        "active_skill_effect": "Ki +24, DEF +400% and directs enemy's attack towards the character for 1 turn",
        "active_skills_rows": [
            {"efficacy_type": 5, "calc_option": 0, "eff_val1": 24},
            {"efficacy_type": 2, "calc_option": 2, "eff_val1": 400},
            {"efficacy_type": 123, "calc_option": 0, "eff_val1": 0},
        ],
        "active_skill_causality_rows": [{"causality_type": 66, "cau_val1": 1}],
    }
    act_f = parse_active_skill_structured(frieza_raw)
    assert act_f is not None
    assert act_f.has_taunt is True
    assert act_f.def_boost_pct == 400
    assert act_f.is_reversible_exchange is True

    beast_raw = {
        "active_skill_name": "Special Beam Cannon",
        "active_skill_turn": 1,
        "active_skill_condition": "Can be activated starting from the 4th turn from the start of battle",
        "active_skill_effect": "DEF +100% for 1 turn; all allies survive K.O. attacks",
        "active_skills_rows": [
            {"efficacy_type": 2, "calc_option": 2, "eff_val1": 100},
            {"efficacy_type": 52, "calc_option": 0, "eff_val1": 0},
        ],
        "active_skill_causality_rows": [{"causality_type": 5, "cau_val1": 3}],
    }
    act_b = parse_active_skill_structured(beast_raw)
    assert act_b is not None
    assert act_b.min_turn == 4
    assert act_b.def_boost_pct == 100
    assert act_b.has_survive_ko is True

    piccolo_raw = {
        "active_skill_name": "Giant Form",
        "active_skill_turn": 1,
        "active_skill_condition": "Starting from the 3rd turn",
        "active_skill_effect": "Turns into Giant Form",
        "active_skills_rows": [{"efficacy_type": 79, "calc_option": 0, "eff_val1": 4025591}],
        "active_skill_causality_rows": [{"causality_type": 5, "cau_val1": 2}],
    }
    act_p = parse_active_skill_structured(piccolo_raw)
    assert act_p is not None
    assert act_p.is_giant_form is True
    assert act_p.transforms_to_card_id == 4025591
    assert act_p.min_turn == 3


def test_parse_domain_friendly_fire_and_conflict_scoring() -> None:
    """Infinite Zamasu domain penalizes Super Class teams and Domain conflicts."""
    zamasu_raw = {
        "active_skill_name": "Omnipresence",
        "active_skill_turn": 5,
        "active_skill_effect": "Creates the Domain 'Infinite Zamasu' for 5 turns",
        "active_skills_rows": [{"efficacy_type": 103, "calc_option": 0, "eff_val1": 4027231}],
        "active_skill_causality_rows": [
            {"causality_type": 58, "cau_val1": 0},
            {"causality_type": 2, "cau_val1": 70},
            {"causality_type": 55, "cau_val1": 4},
        ],
        "dokkan_field_id": 2,
        "dokkan_field_name": "Infinite Zamasu",
        "dokkan_field_description": "Increases damage received by Super Class enemies and allies by 30%",
    }
    act = parse_active_skill_structured(zamasu_raw)
    dom = parse_domain_structured(zamasu_raw)
    assert act is not None
    assert act.requires_no_domain is True
    assert act.min_turn == 5
    assert act.transforms_to_card_id == 4027231
    assert dom is not None
    assert dom.field_id == 2
    assert dom.duration_turns == 5
    assert dom.enemy_dmg_taken_pct == 30
    assert dom.ally_dmg_taken_pct == 30
    assert dom.affected_ally_class == "Super"

    # Friendly fire on Super Class leader + team Domain conflict
    delta_super, _, pens_super = score_structured_mechanics(
        active=act,
        domain=dom,
        standby=None,
        leader_class="Super",
        has_team_domain_conflict=True,
    )
    assert delta_super == -30.0
    assert any("Domain Friendly Fire" in p for p in pens_super)
    assert any("Domain Conflict" in p for p in pens_super)

    # Pure amplifier on Extreme Class leader without conflict
    delta_ext, cnts_ext, pens_ext = score_structured_mechanics(
        active=act,
        domain=dom,
        standby=None,
        leader_class="Extreme",
        has_team_domain_conflict=False,
    )
    assert delta_ext == 8.0
    assert any("Domain Amplifier" in c for c in cnts_ext)
    assert not pens_ext


def test_parse_standby_and_multi_form_hydration() -> None:
    """Standby + post-Standby transformation forms inherit 55% base stats and hydrate cleanly."""
    jiren_raw = {
        "id": 1029091,
        "name": "Jiren",
        "rarity": 5,
        "element": 10,
        "standby_skill_name": "Enters Standby Mode",
        "standby_skill_condition": "Can be activated starting from the 3rd turn from the character's entry turn",
        "standby_skill_effect": "Stands by for 5 turns, during which charge count increases by 1 per Ki Sphere",
        "transformation_ids": [4029101, 4029111],
    }
    st = parse_standby_structured(jiren_raw, [4029101, 4029111])
    assert st is not None
    assert st.min_turn == 3
    assert st.duration_turns == 5
    assert st.standby_form_id == 4029101
    assert st.has_charge_nuke is True

    kind1, turn1 = infer_form_kind_and_turn(
        form_id=4029101,
        form_index=1,
        form_name="Jiren",
        base_card_name="Jiren",
        active=None,
        domain=None,
        standby=st,
    )
    kind2, turn2 = infer_form_kind_and_turn(
        form_id=4029111,
        form_index=2,
        form_name="Jiren (Full Power)",
        base_card_name="Jiren",
        active=None,
        domain=None,
        standby=st,
    )
    assert (kind1, turn1) == ("standby", 3)
    assert (kind2, turn2) == ("transformation", 5)

    stub = FakeDokkanDBClient(catalog=[])
    stub.register_card_bundle(
        1029091,
        card=jiren_raw,
        stats={"card_id": 1029091, "def_table_max": {"55": 11_125}},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "eff_value1": 200,
                            "eff_value2": 200,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "eff_value1": 50,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    stub.register_card_bundle(
        4029101,
        card={"id": 4029101, "name": "Jiren", "rarity": 5, "element": 10},
        # Intentionally omit stats to verify fallback_base_def_55 inheritance
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "eff_value1": 200,
                            "eff_value2": 200,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "eff_value1": 30,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    stub.register_card_bundle(
        4029111,
        card={"id": 4029111, "name": "Jiren (Full Power)", "rarity": 5, "element": 10},
        stats={"card_id": 4029111, "def_table_max": {"55": 11_125}},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "eff_value1": 300,
                            "eff_value2": 300,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "eff_value1": 40,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    assert hydrate_defense_profiles([1029091], include_transformations=True, client=stub) == 3
    profs = compute_multi_form_profiles(1029091, lead_pct=200.0, client=stub, cache_only=True)
    assert set(profs.keys()) == {1029091, 4029101, 4029111}
    assert profs[4029101].base_def_55 == 11_125
    assert profs[4029101].pre_hit_dr == 70.0
    assert profs[4029111].pre_hit_dr == 60.0


def test_solver_uses_unlocked_transformed_form_in_late_phases() -> None:
    """In Phase 3+, solver simulates damage using the unlocked transformed form's 55% profile."""
    stub = FakeDokkanDBClient(catalog=[])
    stub.register_card_bundle(
        1099991,
        card={
            "id": 1099991,
            "name": "Transforming Hero",
            "rarity": 5,
            "element": 10,
            "transformation_ids": [4099991],
        },
        stats={"card_id": 1099991, "def_table_max": {"55": 12_000}},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "eff_value1": 200,
                            "eff_value2": 200,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "eff_value1": 80,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    stub.register_card_bundle(
        4099991,
        card={"id": 4099991, "name": "Transformed Hero", "rarity": 5, "element": 10},
        stats={"card_id": 4099991, "def_table_max": {"55": 12_000}},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "eff_value1": 400,
                            "eff_value2": 400,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "eff_value1": 30,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 78,
                            "calc_option": 0,
                            "eff_value1": 1,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    stub.register_card_bundle(
        1099992,
        card={"id": 1099992, "name": "Base Only Hero", "rarity": 5, "element": 10},
        stats={"card_id": 1099992, "def_table_max": {"55": 12_000}},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "eff_value1": 200,
                            "eff_value2": 200,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "eff_value1": 80,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    assert (
        hydrate_defense_profiles([1099991, 1099992], include_transformations=True, client=stub) == 3
    )

    card = DokkanCard(
        id=1099991,
        name="Transforming Hero",
        rarity=5,
        element=10,
        category_ids=[1],
        leader_spec=LeaderSkillSpec(main_category_ids=[1], base_boost_pct=200.0),
        passive_skill="ATK & DEF +200%; reduces damage received by 20%",
        transformations=[
            CardForm(form_id=4099991, form_index=1, form_name="Transformed Hero", min_turn=5)
        ],
    )
    base_only_card = DokkanCard(
        id=1099992,
        name="Base Only Hero",
        rarity=5,
        element=10,
        category_ids=[1],
        leader_spec=LeaderSkillSpec(main_category_ids=[1], base_boost_pct=200.0),
        passive_skill="ATK & DEF +200%; reduces damage received by 20%",
    )
    stage = BossStage.from_dict(
        {
            "stage_id": 1,
            "event_id": 1,
            "stage_name": "3-Phase Boss",
            "event_name": "SMB",
            "phases": [
                {"phase_index": 1, "element": 10, "atk": 300_000, "estimated_sa_damage": 800_000},
                {"phase_index": 2, "element": 10, "atk": 500_000, "estimated_sa_damage": 1_200_000},
                {
                    "phase_index": 3,
                    "element": 10,
                    "atk": 1_000_000,
                    "estimated_sa_damage": 4_000_000,
                },
            ],
        }
    )
    solver = DokkanConstraintSolver(dokkandb=stub)
    ev = solver.evaluate_card(card, card, boss_stage=stage)
    ev_base_only = solver.evaluate_card(base_only_card, base_only_card, boss_stage=stage)
    # In F3 (Turn ~5), transformed form (Guard + 70% DR + 55% DEF) takes far less damage than base form (20% DR, no Guard).
    assert ev.estimated_damage_taken is not None
    assert ev_base_only.estimated_damage_taken is not None
    assert ev.estimated_damage_taken < 800_000
    assert ev.estimated_damage_taken < ev_base_only.estimated_damage_taken


def test_finish_skill_parsed_and_scored_from_standby_form_json() -> None:
    """Finish Skill fields stored on the Standby 40xxxxx form JSON are hydrated and scored."""
    gt_duo_base = {
        "id": 1025771,
        "name": "Goku (GT) & Super Saiyan 4 Vegeta",
        "rarity": 5,
        "element": 13,
        "standby_skill_name": "Enters Standby Mode",
        "standby_skill_condition": "Starting from the 4th turn from the start of battle",
        "standby_skill_effect": "Stands by for 5 turns",
        "transformation_ids": [4025781],
    }
    standby_vegeta_form = {
        "id": 4025781,
        "name": "Super Saiyan Vegeta (GT)",
        "finish_skill_names": ["Super Ultra Spirit Bomb"],
        "finish_skill_conditions": [
            "Activated when the character's Revival Skill is activated (once only)"
        ],
        "finish_skill_effects": [
            (
                "Counters with super-intense power against the enemy who KO'd the character; "
                "raises allies' ATK & DEF by 30% for 2 turns"
            )
        ],
    }
    stub = FakeDokkanDBClient(catalog=[])
    stub.seed_card(1025771, gt_duo_base)
    stub.seed_card(4025781, standby_vegeta_form)
    mech = compute_card_mechanics(1025771, client=stub, cache_only=True)
    assert mech is not None
    assert mech.standby is not None
    assert mech.standby.finish_skill_names == ("Super Ultra Spirit Bomb",)
    assert mech.standby.has_revive_counter is True
    assert mech.standby.finish_support_pct == 30

    delta, counters, _ = score_structured_mechanics(
        active=None,
        domain=None,
        standby=mech.standby,
        leader_class="Super",
        standby_dr=50.0,
    )
    assert delta == 22.0
    assert any("Finish Skill Revive Counter" in c for c in counters)


def test_unit_super_attack_separated_from_base_sa_and_requires_partner() -> None:
    """Unit SA effects do not leak into unconditional base SATags and unlock only with valid partner."""
    raw_unit_card = {
        "id": 1028321,
        "name": "Gohan (Beast)",
        "rarity": 5,
        "element": 13,
        "category_names": ["Super Heroes"],
        "category_ids": [88],
        "link_skill_name_1": "Fierce Battle",
        "link_skill_name_2": "Shocking Speed",
        "passive_skill_description": "*Basic effect(s)*\n- ATK & DEF 250%\n- Guards all attacks",
        "special_styles": ["Normal", "Hyper", "Condition"],
        "special_names": ["Demon Flash", "Blast Wave", "Master and Disciple Special Beam Cannon"],
        "special_descriptions": [
            "Raises ATK for 1 turn and causes colossal damage to enemy",
            "Raises ATK for 1 turn and causes mega-colossal damage to enemy",
            "Raises DEF, causes mega-colossal damage to enemy and raises allies' ATK & DEF by 30% for 1 turn; disables enemy's action once within the turn",
        ],
        "causality_descriptions": [
            None,
            None,
            'Activated when Ki is 18 or more with an ally whose name includes "Piccolo" (Demon King and Majin Buu excluded) attacking in the same turn',
        ],
    }
    beast = DokkanCard.from_dokkandb(raw_unit_card)
    # Permanent DEF stack exists ONLY on the Unit SA, not on 12/18-Ki base SAs
    assert beast.has_stacking_def is False
    assert len(beast.unit_super_attacks) == 1
    usa = beast.unit_super_attacks[0]
    assert usa.stacks_def is True
    assert usa.has_action_break is True
    assert usa.ally_support_pct == 30

    piccolo = DokkanCard(
        id=1025591,
        name="Piccolo (Power Awakening)",
        element=11,
        categories=["Super Heroes"],
        category_ids=[88],
        links=["Fierce Battle", "Shocking Speed"],
    )
    dk_piccolo = DokkanCard(
        id=1017781,
        name="Demon King Piccolo (Elder)",
        element=21,
        categories=["Super Heroes"],
        category_ids=[88],
        links=["Fierce Battle", "Shocking Speed"],
    )
    assert unit_sa_partner_matches(usa, beast, piccolo) is True
    assert unit_sa_partner_matches(usa, beast, dk_piccolo) is False

    syn_valid, _, _ = calculate_link_synergy(beast, piccolo)
    syn_excluded, _, _ = calculate_link_synergy(beast, dk_piccolo)
    assert syn_valid > syn_excluded

    lead = DokkanCard(
        id=9991,
        name="Super Heroes Lead",
        element=10,
        categories=["Super Heroes"],
        category_ids=[88],
        leader_spec=LeaderSkillSpec(main_category_ids=[88], base_boost_pct=200.0),
    )
    solver = DokkanConstraintSolver()
    ev_with_piccolo = solver.evaluate_card(beast, lead, selected_team=[lead, beast, piccolo])
    ev_with_excluded = solver.evaluate_card(beast, lead, selected_team=[lead, beast, dk_piccolo])
    assert ev_with_piccolo.score > ev_with_excluded.score
    assert any("Unit Super Attack" in c for c in ev_with_piccolo.counter_points)


def test_ex_super_attack_separated_from_base_sa_and_scored_structurally() -> None:
    """EX Super Attack ('causes ultimate damage') is separated from base 12/18-Ki tags and scored."""
    raw_ex_card = {
        "id": 1032811,
        "name": "Tamagami Number One",
        "rarity": 4,
        "element": 14,
        "category_names": ["DAIMA"],
        "category_ids": [99],
        "passive_skill_description": "*Basic effect(s)*\n- ATK & DEF 250%\n- Damage reduction rate 40%",
        "special_names": ["Tamagami Strike", "Ultimate Tamagami Finisher"],
        "special_descriptions": [
            "Greatly raises ATK for 1 turn and causes supreme damage to enemy",
            "Greatly raises DEF, causes ultimate damage to all enemies; evades enemy's attack for 1 turn (including Super Attack)",
        ],
    }
    card = DokkanCard.from_dokkandb(raw_ex_card)
    assert card.has_stacking_def is False
    assert card.has_aoe is False
    stub = FakeDokkanDBClient(catalog=[])
    stub.register_card_bundle(
        1032811,
        card=raw_ex_card,
        stats={"def_table_max": {"55": 10_000}},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 2,
                            "calc_option": 2,
                            "eff_value1": 250,
                            "causality_rows": [],
                        }
                    ],
                }
            ]
        },
    )
    assert compute_defense_profile(1032811, lead_pct=200.0, client=stub).sa_def_raise_pct == 0.0
    assert card.ex_super_attack is not None
    assert card.ex_super_attack.stacks_def is True
    assert card.ex_super_attack.is_aoe is True
    assert card.ex_super_attack.has_guaranteed_dodge_turn is True

    lead = DokkanCard(
        id=9992,
        name="DAIMA Lead",
        element=14,
        categories=["DAIMA"],
        category_ids=[99],
        leader_spec=LeaderSkillSpec(main_category_ids=[99], base_boost_pct=200.0),
    )
    ev = DokkanConstraintSolver().evaluate_card(card, lead)
    assert any("EX Super Attack" in c for c in ev.counter_points)


@pytest.fixture
def ss3_goku_golden_fist() -> DokkanCard:
    """Card 1012721: SS3 Goku (Golden Fist).
    Passive: *Before attacking with 18 or more Ki* - Damage reduction rate 50% within the turn.
    """
    return DokkanCard(
        id=1012721,
        name="Super Saiyan 3 Goku (Golden Fist)",
        element=1,  # Super TEQ
        rarity=5,
        category_ids=[10, 20],
        categories=["Majin Buu Saga", "Pure Saiyans"],
        passive_skill=(
            "Ki +3 and ATK & DEF +150%; plus an additional ATK & DEF +50% when performing a Super Attack; "
            "*Before attacking with 18 or more Ki* - Damage reduction rate 50% within the turn"
        ),
        base_form=CardForm(
            form_id=1012721,
            form_index=0,
            form_name="SS3 Goku",
            element=1,
            passive_tags=PassiveTags(
                has_pre_attack_only_dr=True,
                pre_attack_dr_percent=50,
                pre_attack_dr_ki_req=18,
            ),
        ),
    )


@pytest.fixture
def goten_int() -> DokkanCard:
    """Card 1019461: Super Saiyan Goten (Kid).
    Passive: Reduces damage received by 50% (naked, no guard, ~200k DEF).
    """
    return DokkanCard(
        id=1019461,
        name="Super Saiyan Goten (Kid)",
        element=2,  # Super INT
        rarity=5,
        category_ids=[10],
        categories=["Majin Buu Saga"],
        passive_skill=(
            "ATK & DEF +150%; plus an additional ATK & DEF +50% when performing a Super Attack; "
            "reduces damage received by 50%"
        ),
        base_form=CardForm(
            form_id=1019461,
            form_index=0,
            form_name="Goten (Kid)",
            element=2,
            passive_tags=PassiveTags(
                dr_base_percent=50,
                has_guard=False,
            ),
        ),
    )


@pytest.fixture
def super_vegito_10th() -> DokkanCard:
    """Card 1030431: 10th Anniversary Goku & Vegeta (Angel) -> Super Vegito."""
    return DokkanCard(
        id=1030431,
        name="Super Saiyan Goku & Super Saiyan Vegeta (Angel)",
        element=1,  # Super TEQ
        rarity=5,
        category_ids=[10, 20],
        categories=["Majin Buu Saga", "Pure Saiyans"],
        passive_skill="Guards all attacks and reduces damage received by 50% for 3 turns from start of turn",
        base_form=CardForm(
            form_id=1030431,
            form_index=0,
            form_name="Goku & Vegeta (Angel)",
            element=1,
            passive_tags=PassiveTags(
                dr_base_percent=50,
                has_guard=True,
                slot1_viable=True,
            ),
        ),
        transformations=[
            CardForm(
                form_id=4030451,
                form_index=2,
                form_name="Super Vegito",
                element=1,
                min_turn=4,
                passive_tags=PassiveTags(
                    has_guard=True,
                    dr_base_percent=60,
                    permanent_dr_percent=60,
                    slot1_viable=True,
                ),
            )
        ],
    )


@pytest.fixture
def lethal_endgame_stage() -> BossStage:
    """Stage 17670015: Dokkan Ultimate Players' Choice Battle (Japanese Version).
    Final Phase (Majin Vegeta): 4.0M Normals, 10.0M Super Attack.
    """
    return BossStage(
        stage_id=17670015,
        event_id=1767,
        event_name="Dokkan Ultimate Players' Choice Battle",
        stage_name="Japanese Version",
        difficulty=10,
        phases=[
            BossPhase(
                phase_index=1,
                element=2,
                element_name="Extreme INT",
                atk=1_700_000,
                estimated_sa_damage=4_200_000,
            ),
            BossPhase(
                phase_index=2,
                element=1,
                element_name="Super TEQ",
                atk=3_300_000,
                estimated_sa_damage=8_200_000,
            ),
            BossPhase(
                phase_index=3,
                element=3,
                element_name="Extreme STR",
                atk=4_000_000,
                estimated_sa_damage=10_000_000,
            ),
        ],
    )


def test_ss3_goku_pre_attack_dr_slot1_disqualification_and_rotation(
    ss3_goku_golden_fist: DokkanCard,
    super_vegito_10th: DokkanCard,
    goten_int: DokkanCard,
    lethal_endgame_stage: BossStage,
) -> None:
    """Verifies SS3 Goku's pre-attack DR (Ki 18) disqualifies Slot 1 while keeping him in the rotation."""
    def_mech = parse_defense_mechanics(ss3_goku_golden_fist)
    assert def_mech["has_pre_attack_only_dr"] is True
    assert def_mech["pre_attack_dr"] == 50
    assert ss3_goku_golden_fist.pre_attack_dr_percent == 50
    assert ss3_goku_golden_fist.pre_attack_dr_ki_req == 18
    assert def_mech["is_dr_permanent"] is False

    solver = DokkanConstraintSolver()
    assert solver.is_slot1_viable(ss3_goku_golden_fist, boss_stage=lethal_endgame_stage) is False

    team = [
        super_vegito_10th,
        ss3_goku_golden_fist,
        goten_int,
        DokkanCard(id=2001, name="Filler 1", element=0),
        DokkanCard(id=2002, name="Filler 2", element=0),
        DokkanCard(id=2003, name="Filler 3", element=0),
    ]
    rot_a, rot_b, floaters = optimize_rotations_for_team(team, boss_stage=lethal_endgame_stage)
    assert rot_a is not None
    assert rot_b is not None
    assert len(floaters) == 2
    all_ids = {
        rot_a.slot1.id,
        rot_a.slot2.id,
        rot_b.slot1.id,
        rot_b.slot2.id,
        *(c.id for c in floaters),
    }
    assert ss3_goku_golden_fist.id in all_ids


def test_goten_elimination_via_lethal_normal_attack_vulnerability(
    goten_int: DokkanCard,
    lethal_endgame_stage: BossStage,
) -> None:
    """Verifies Goten INT (50% DR naked) receives lethal normal attack penalty against 4M normals."""
    leader = DokkanCard(
        id=9001,
        name="Buu Saga Lead",
        element=0,
        category_ids=[10],
        categories=["Majin Buu Saga"],
        leader_spec=LeaderSkillSpec(main_category_ids=[10], base_boost_pct=170),
    )
    solver = DokkanConstraintSolver()
    ev = solver.evaluate_card(goten_int, leader=leader, boss_stage=lethal_endgame_stage)

    assert any("Lethal Normal Attack Vulnerability" in p for p in ev.penalty_points)
    assert any("Lethal SA Vulnerability" in p for p in ev.penalty_points)
    assert ev.score < 0.0


def test_super_vegito_transformation_bridge_bonus(
    super_vegito_10th: DokkanCard,
    lethal_endgame_stage: BossStage,
) -> None:
    """Verifies 10th Anniv Super Vegito is rewarded for Turn 4 transformation bridge."""
    solver = DokkanConstraintSolver()
    gimmick_score, counter_points, penalty_points = solver.evaluate_boss_gimmicks(
        super_vegito_10th, lethal_endgame_stage
    )

    assert any("Transformation Bridge" in cp for cp in counter_points)
    assert not any("Intro Buff Expiration Vulnerability" in pp for pp in penalty_points)
    assert gimmick_score >= 0.0
