"""Unit tests for generalized card mechanics extraction, parsing, and heuristic scoring."""

from __future__ import annotations

from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.combat.card_heuristics import evaluate_kit_power
from dokkan_scouter.ai.combat.damage_engine import (
    estimate_unit_turn_damage,
    simulate_team_vs_stage,
)
from dokkan_scouter.ai.combat.rotations import evaluate_rotation_pair
from dokkan_scouter.ai.combat.stats_engine import compute_defense_profile
from dokkan_scouter.ai.models.boss_models import BossEnemy, BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.parsers.card_mechanics_parser import (
    infer_form_kind_and_turn,
    parse_active_skill_structured,
    score_structured_mechanics,
)
from dokkan_scouter.ai.parsers.mechanics_extractor import extract_generalized_mechanics
from dokkan_scouter.ai.parsers.passive_parser import compute_incoming_ally_support
from dokkan_scouter.ai.parsers.skill_parser import is_entrance_active, parse_entrance_condition
from dokkan_scouter.ai.parsers.skill_tag_parser import parse_team_conditional_buff_data
from dokkan_scouter.ai.solver.gimmicks import build_stage_context, evaluate_boss_gimmicks


def test_survival_split_regular_passive_and_comma_dr() -> None:
    """Regular-mode passives and comma-chained DR clauses must be fully parsed."""
    ginyu_raw = {
        "id": 1034691,
        "name": "Ginyu (Goku)",
        "rarity": 4,
        "element": 10,
        "passive_skill_description": (
            "*Basic effect(s)*\n- Ki +2 and ATK & DEF 250%\n- High chance of evading enemy's attack"
        ),
        "passive_skill_description_regular": (
            "*When facing only 1 enemy, or when there is a Super Class enemy*\n"
            "- Guards all attacks\n"
            "- Chance of evading enemy's attack 20%\n"
            "- Damage reduction rate 40%"
        ),
        "special_descriptions": ["Causes immense damage to enemy"],
    }
    card = DokkanCard.from_dokkandb(ginyu_raw)
    assert card is not None
    assert card.defense_profile.has_guard is True
    assert card.defense_profile.max_dr >= 40

    cell_card = DokkanCard(
        id=4024391,
        name="Cell (2nd Form)",
        element=22,
        card_class="Extreme",
        passive_skill=(
            "*Basic effect(s)*\n"
            "- Guards all attacks\n"
            "- Damage reduction rate, chance of performing a critical hit & "
            "chance of evading enemy's attack 17%"
        ),
    )
    assert cell_card.defense_profile.max_dr == 17
    assert cell_card.defense_profile.has_guard is True
    assert cell_card.defense_profile.mechanics.crit_chance_percent == 17


def test_extract_generalized_mechanics_all_archetypes() -> None:
    """Verifies extraction across defensive, offensive, support, debuff, and decay mechanics."""
    passive = (
        "*Basic effect(s)*\n"
        "- Foresees enemy's Super Attack for 5 turns\n"
        "- Temporarily covers and takes damage for that ally\n"
        "- Counters with tremendous power\n"
        "- Nullifies Ki Blast Super Attack and absorbs it and recovers 20% HP\n"
        "- Survives K.O. attacks\n"
        "- Disables enemy's action once\n"
        "- Turns into Giant Form when conditions are met\n"
        "- Attacks guaranteed to hit and cancels the enemy's evasion\n"
        "- Disables the enemy's guard\n"
        "- Attacks are effective against all Types\n"
        "- Launches 2 additional Super Attacks\n"
        "- Great chance of performing a critical hit\n"
        "- All allies' Ki +3, ATK & DEF +50%, damage reduction rate +10%, and "
        "chance of performing a critical hit +20% for 2 turns\n"
        "*For every attack received*\n"
        "- ATK & DEF +30%\n"
        "*For every turn passed*\n"
        "- ATK & DEF 60% down\n"
    )
    sa = "Raises ATK & DEF, seals Super Attack, stuns the attacked enemy, and lowers DEF"
    m = extract_generalized_mechanics(passive, sa)

    assert m.has_scouter is True
    assert m.scouter_turns == 5
    assert m.has_ally_cover is True
    assert m.has_counter is True
    assert m.has_sa_nullify is True
    assert m.has_ki_blast_absorb is True
    assert m.has_survive_ko is True
    assert m.has_action_break is True
    assert m.has_heal is True
    assert m.heal_hp_pct == 20
    assert m.has_giant_form is True
    assert m.has_guaranteed_hit is True
    assert m.cancels_enemy_evasion is True
    assert m.disables_enemy_guard is True
    assert m.is_effective_all_types is True
    assert m.additional_sa_count == 2
    assert m.crit_chance_percent == 70
    assert m.ally_support_ki == 3
    assert m.ally_support_atk_pct == 50
    assert m.ally_support_def_pct == 50
    assert m.ally_support_dr_pct == 10
    assert m.ally_support_crit_pct == 20
    assert m.ally_support_turns == 2
    assert m.stacks_on_hit is True
    assert m.has_turn_decay is True
    assert m.seals_sa is True
    assert m.stuns_enemy is True
    assert m.lowers_enemy_def is True

    card = DokkanCard(
        id=910099,
        name="All-Archetype Unit",
        element=10,
        card_class="Super",
        passive_skill=passive,
        super_attack=sa,
    )
    kit_score, breakdown = evaluate_kit_power(card)
    assert kit_score > 0.0
    assert {"scouter", "ally_cover", "sa_nullify", "survive_ko", "action_break"}.issubset(breakdown)


def test_active_skill_new_fields_and_eff_131() -> None:
    """Verifies new Active Skill fields and 2026 Reversible Exchange efficacy_type=131."""
    raw = {
        "active_skill_name": "Ultimate Support",
        "active_skill_turn": 1,
        "active_skill_condition": "Can be activated starting from the 3rd turn",
        "active_skill_effect": (
            "Disables an action of every enemy once; changes all Ki Spheres to TEQ; "
            "all attacks become critical hits; all allies' ATK & DEF +40% for 2 turns"
        ),
        "active_skills_rows": [{"efficacy_type": 131, "calc_option": 0, "eff_val1": 0}],
        "active_skill_causality_rows": [],
    }
    act = parse_active_skill_structured(raw)
    assert act is not None
    assert act.has_action_break is True
    assert act.changes_ki_spheres is True
    assert act.guaranteed_crit is True
    assert act.ally_support_pct == 40
    assert act.ally_support_turns == 2
    assert act.is_reversible_exchange is True
    assert infer_form_kind_and_turn(
        form_id=4099991,
        form_index=1,
        form_name="Ultimate Form",
        base_card_name="Base Form",
        active=act,
        domain=None,
        standby=None,
    ) == ("exchange", 3)


def test_heuristic_solver_rewards_generalized_mechanics_and_penalizes_decay() -> None:
    """Verifies evaluate_boss_gimmicks and evaluate_kit_power use generalized mechanics."""
    long_stage = BossStage(
        stage_id=1,
        event_id=1,
        event_name="Long Red Zone",
        stage_name="Stage 1",
        phases=[
            BossPhase(
                phase_index=i,
                element=12,
                estimated_sa_damage=2_500_000,
                atk=700_000,
                locks_slots=True,
                nullifies_stun_seal=(i > 1),
                damage_reduction_pct=60,
                special_skills=["High chance of evading enemy's attack"] if i == 1 else [],
                bosses=[BossEnemy(card_id=1, name="Boss", element=12)],
            )
            for i in range(1, 5)
        ],
    )
    ctx = build_stage_context(long_stage)
    assert ctx is not None

    utility_card = DokkanCard(
        id=910001,
        name="Utility God",
        element=11,
        card_class="Super",
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 250%\n"
            "- Guards all attacks\n"
            "- Damage reduction rate 50%\n"
            "- Foresees enemy's Super Attack\n"
            "- Temporarily covers and takes damage for that ally\n"
            "- Attacks guaranteed to hit\n"
            "- All allies' damage reduction rate 10% and ATK & DEF 50% for 2 turns"
        ),
        super_attack="Raises DEF and seals Super Attack",
    )
    decay_card = DokkanCard(
        id=910002,
        name="Decay Unit",
        element=11,
        card_class="Super",
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 400%\n"
            "- Guards all attacks\n"
            "- Damage reduction rate 50%\n"
            "*For every turn passed*\n"
            "- ATK & DEF 60% down\n"
            "- Damage reduction rate 10% down"
        ),
        super_attack="Raises DEF",
    )

    u_delta, u_counters, _ = evaluate_boss_gimmicks(utility_card, long_stage, stage_ctx=ctx)
    d_delta, _, d_penalties = evaluate_boss_gimmicks(decay_card, long_stage, stage_ctx=ctx)

    assert u_delta > d_delta
    assert any("Scouter" in c for c in u_counters)
    assert any("Ally Cover" in c for c in u_counters)
    assert any("Ally DR Support" in c for c in u_counters)
    assert any("Turn Decay" in p for p in d_penalties)

    u_kit, u_bd = evaluate_kit_power(utility_card)
    d_kit, _ = evaluate_kit_power(decay_card)
    assert u_kit > d_kit
    assert "scouter" in u_bd
    assert "ally_cover" in u_bd


def test_ki_gain_ki_thresholds_and_category_ally_conditionals() -> None:
    """Verifies Ki gain, Ki threshold requirements, and Category/Name ally conditionals."""
    passive_ki = (
        "*Basic effect(s)*\n"
        "- Ki +4 and ATK & DEF 250%\n"
        "- Receives an additional Ki +2 per Ki Sphere obtained\n"
        "- Receives an additional Ki +3 per Rainbow Ki Sphere obtained\n"
        "*When attacking with 24 Ki*\n"
        "- ATK 150% and performs a critical hit\n"
        "*When receiving an attack with 12 or more Ki*\n"
        "- DEF 200%\n"
        "*5 or more Ki Spheres obtained*\n"
        "- Damage reduction rate 20%"
    )
    m = extract_generalized_mechanics(passive_ki)
    assert m.ki_sot == 4
    assert m.ki_per_sphere == 2
    assert m.ki_per_rainbow_sphere == 3
    assert m.max_ki_requirement == 24
    assert m.receive_ki_requirement == 12
    assert m.min_spheres_required == 5
    assert m.is_ki_self_sufficient is True

    passive_cats = (
        '*When there is an ally whose name includes "Piccolo" attacking in the same turn*\n'
        "- Guards all attacks\n"
        "- ATK & DEF 150%\n"
        '*Per "Planet Namek Saga" Category ally on the team*\n'
        "- ATK & DEF 100% (up to 300%)\n"
        '*Activates the Entrance Animation when there is another "Demonic Power" Category ally on the team upon the character\'s entry*\n'
        "- {passiveImg:once}{passiveImg:forever}ATK & DEF 200%"
    )
    buffs = parse_team_conditional_buff_data(passive_cats)
    assert len(buffs) == 3
    assert buffs[0].name_substr == "Piccolo"
    assert buffs[0].has_guard is True
    assert buffs[0].same_turn is True
    assert buffs[1].req_categories == ("Planet Namek Saga",)
    assert buffs[1].def_percent == 100
    assert buffs[2].req_categories == ("Demonic Power",)
    assert buffs[2].def_percent == 200

    # Verify audit-discovered variants: Interrupts attacked enemy, countering with, nullifying it, sweet treats
    variants_passive = (
        "*When receiving a Ki Blast Super Attack*\n"
        "- Great chance of nullifying it and countering with tremendous power\n"
        "*When attacking with 12 or more Ki*\n"
        "- Interrupts the attacked enemy\n"
        "- Recovers HP with sweet treats\n"
        "- High chance of stunning all enemies"
    )
    mv = extract_generalized_mechanics(variants_passive)
    assert mv.has_sa_nullify is True
    assert mv.has_counter is True
    assert mv.has_action_break is True
    assert mv.has_heal is True
    assert mv.stuns_enemy is True


def test_offensive_damage_and_stage_clear_simulation() -> None:
    """Verifies multiplicative offensive damage estimation and stage clear simulation."""
    lr_nuker = DokkanCard(
        id=910010,
        name="LR Striker",
        rarity=5,
        element=13,
        card_class="Super",
        potential_percent=55,
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 250%\n"
            "- Launches 2 additional Super Attacks\n"
            "- Performs a critical hit\n"
            "*When attacking with 18 or more Ki*\n"
            "- ATK 200%"
        ),
    )
    est = estimate_unit_turn_damage(lr_nuker, boss_dr_pct=60, boss_element=24)
    assert est.attack_stat > 2_000_000
    assert est.expected_turn_damage > 30_000_000
    assert est.expected_turn_damage > est.expected_sa_damage * 2

    stage = BossStage(
        stage_id=99,
        event_id=99,
        event_name="Test Red Zone",
        stage_name="Stage 1",
        phases=[
            BossPhase(
                phase_index=1,
                element=24,
                hp=200_000_000,
                damage_reduction_pct=60,
                estimated_sa_damage=3_000_000,
                atk=1_000_000,
                bosses=[BossEnemy(card_id=1, name="Boss", element=24)],
            )
        ],
    )
    sims = simulate_team_vs_stage(
        [lr_nuker] * 7,
        stage,
        worst_sa_by_member={lr_nuker.id: 350_000},
        worst_norm_by_member={lr_nuker.id: 50_000},
    )
    assert len(sims) == 1
    assert sims[0].survivable is True
    assert sims[0].estimated_turns >= 1
    assert sims[0].team_dps_per_turn > 20_000_000


def test_slot1_buff_and_on_hit_crit_tank_prefers_slot1_over_slot2_tank() -> None:
    """Units with Slot-1 DR/buff + on-hit DEF/Crit (like SS4 Goku DAIMA) must anchor Slot 1."""
    goku_daima = DokkanCard(
        id=910020,
        name="SS4 Goku (DAIMA)",
        rarity=5,
        element=13,
        card_class="Super",
        links=["Fierce Battle", "Legendary Power", "Saiyan Roar", "Shocking Speed"],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 400%\n"
            "- Damage reduction rate 40%\n"
            "- Guards all attacks\n"
            "*When receiving an attack*\n"
            "- DEF 200%\n"
            "- Chance of performing a critical hit 20%\n"
            "*As the 1st attacker in a turn*\n"
            "- Damage reduction rate 10% before attacking\n"
            "- All allies' ATK 40% (self excluded)"
        ),
    )
    gogeta_ss4 = DokkanCard(
        id=910021,
        name="SS4 Gogeta",
        rarity=5,
        element=10,
        card_class="Super",
        links=["Fierce Battle", "Legendary Power", "Saiyan Roar", "Shocking Speed"],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 300%\n"
            "- Damage reduction rate 50%\n"
            "- Guards all attacks\n"
            "*When receiving an attack*\n"
            "- DEF 200%"
        ),
    )
    pair = evaluate_rotation_pair(gogeta_ss4, goku_daima)
    assert pair.slot1.id == goku_daima.id
    assert pair.slot2.id == gogeta_ss4.id

    # Verify generalized positional & trigger flags
    assert goku_daima.defense_profile.mechanics.has_on_hit_offensive_or_support is True
    slot23_changer = DokkanCard(
        id=910022,
        name="Slot 2/3 Orb Changer",
        rarity=4,
        element=12,
        card_class="Super",
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 200%\n"
            "- Guards all attacks\n"
            "*As the 2nd or 3rd attacker in a turn at the start of turn*\n"
            "- Changes Ki Spheres: PHY to INT\n"
            "*After evading 3 or more attacks in battle*\n"
            "- All allies' ATK 50%"
        ),
    )
    assert slot23_changer.defense_profile.mechanics.has_slot_2_3_orb_or_support is True
    assert slot23_changer.defense_profile.mechanics.has_on_evade_buildup is True


def test_entrance_animation_conditions_and_stats_engine_gating() -> None:
    """Verifies generalized Entrance Animation condition parsing, team checks, and stats gating."""
    arinsu = DokkanCard(
        id=1034431,
        name="Dr. Arinsu",
        element=22,
        card_class="Extreme",
        categories=["Demonic Power", "Peppy Gals"],
        passive_skill=(
            '*Activates the Entrance Animation when there is another "Demonic Power" '
            'or "Battle of Wits" Category ally on the team upon the character\'s entry*\n'
            "- {passiveImg:once}{passiveImg:forever}ATK & DEF 250%\n"
            "- {passiveImg:once}{passiveImg:forever}Damage reduction rate 40%"
        ),
    )
    cond = parse_entrance_condition(arinsu.passive_skill)
    assert cond is not None
    assert len(cond.clauses) == 1
    assert cond.clauses[0].kind == "ally_category"
    assert cond.clauses[0].categories == ("demonic power", "battle of wits")
    assert cond.clauses[0].exclude_self is True

    peppy_ally = DokkanCard(
        id=910030, name="Mamba", element=20, card_class="Extreme", categories=["Peppy Gals"]
    )
    demonic_ally = DokkanCard(
        id=910031, name="Gomah", element=20, card_class="Extreme", categories=["Demonic Power"]
    )
    assert is_entrance_active(arinsu, [arinsu, peppy_ally]) is False
    assert is_entrance_active(arinsu, [arinsu, demonic_ally]) is True
    # Friend copy of Dr. Arinsu satisfies "another Demonic Power ally"
    arinsu_friend = DokkanCard(
        id=1034431,
        name="Dr. Arinsu",
        element=22,
        card_class="Extreme",
        categories=["Demonic Power", "Peppy Gals"],
    )
    assert is_entrance_active(arinsu, [arinsu, peppy_ally, arinsu_friend]) is True

    goku_excl = DokkanCard(
        id=910032,
        name="Goku Helper",
        element=10,
        card_class="Super",
        passive_skill=(
            '*Activates the Entrance Animation when there is an ally whose name includes "Goku" '
            "(Captain Ginyu, Jr., etc. excluded) on the team upon the character's entry*"
        ),
    )
    ginyu = DokkanCard(id=910033, name="Captain Ginyu", element=22, card_class="Extreme")
    goku = DokkanCard(id=910034, name="Super Saiyan Goku", element=13, card_class="Super")
    assert is_entrance_active(goku_excl, [goku_excl, ginyu]) is False
    assert is_entrance_active(goku_excl, [goku_excl, goku]) is True

    class_or_cat = DokkanCard(
        id=910035,
        name="SSJ4 Goku Mini",
        element=13,
        card_class="Super",
        categories=["Demonic Power"],
        passive_skill=(
            '*Activates the Entrance Animation when there is another "Demonic Power" Category ally '
            "on the team or when 5 or more Super Class allies are on the team upon the character's entry*"
        ),
    )
    super_unit = DokkanCard(id=910036, name="Super Ally", element=10, card_class="Super")
    assert is_entrance_active(class_or_cat, [class_or_cat, peppy_ally]) is False
    assert is_entrance_active(class_or_cat, [class_or_cat] + [super_unit] * 4) is True

    fake_client = FakeDokkanDBClient(catalog=[])
    fake_client.register_card_bundle(
        1034431,
        card={"id": 1034431, "element": 22, "rarity": 4},
        stats={"def": 7090},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 250,
                            "eff_value2": 250,
                            "turn": 999,
                            "is_once": 1,
                            "causality_rows": [{"causality_type": 34, "cau_val2": 93}],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 60,
                            "turn": 999,
                            "is_once": 1,
                            "causality_rows": [{"causality_type": 34, "cau_val2": 93}],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 250,
                            "eff_value2": 250,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                    ]
                }
            ]
        },
    )
    active_prof = compute_defense_profile(
        1034431,
        lead_pct=220.0,
        client=fake_client,
        fallback_base_def_55=7090,
        entrance_active=True,
    )
    inactive_prof = compute_defense_profile(
        1034431,
        lead_pct=220.0,
        client=fake_client,
        fallback_base_def_55=7090,
        entrance_active=False,
    )
    assert active_prof.pre_attack_def > inactive_prof.pre_attack_def
    assert active_prof.pre_hit_dr == 40.0
    assert inactive_prof.pre_hit_dr == 0.0


def test_slot1_timing11_dr_buildup_and_incoming_ally_support() -> None:
    """Verifies Slot 1 timing=11, Turn-1 temp DR/Guard, DR buildup, and incoming ally support."""
    fake_client = FakeDokkanDBClient(catalog=[])
    fake_client.register_card_bundle(
        999,
        card={"id": 999, "element": 13, "rarity": 4},
        stats={"def": 8000},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 3,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 100,
                            "eff_value2": 100,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 70,
                            "turn": 1,
                            "is_once": 1,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 11,
                            "efficacy_type": 13,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 80,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [{"causality_type": 19, "cau_val1": 0}],
                        },
                        {
                            "exec_timing_type": 5,
                            "efficacy_type": 98,
                            "calc_option": 2,
                            "probability": 100,
                            "eff_value1": 10,
                            "eff_value2": 50,
                            "eff_value3": 2,
                            "turn": 999,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                    ]
                }
            ]
        },
    )
    prof = compute_defense_profile(
        999,
        lead_pct=200.0,
        client=fake_client,
        fallback_base_def_55=8000,
        ally_support_def_pct=40.0,
    )
    assert prof.temp_dr_turns == 1
    assert prof.temp_pre_hit_dr == 30.0
    assert prof.slot1_dr == 20.0
    assert prof.per_attack_dr_step == 10.0
    assert prof.per_attack_dr_cap == 50.0
    assert prof.incoming_support_def_pct == 40.0

    main_card = DokkanCard(
        id=910050, name="Main Unit", element=13, card_class="Super", categories=["Peppy Gals"]
    )
    supp_card = DokkanCard(
        id=910051,
        name="Support Unit",
        element=10,
        card_class="Super",
        passive_skill="*Basic effect(s)*\n- All allies' Ki +2 and ATK & DEF 40%",
    )
    assert compute_incoming_ally_support(main_card, [main_card, supp_card]) == 20.0


def test_dr_decay_extraction_ssj3_goku_angel() -> None:
    """Verifies numeric DR decay rate and cap extraction for AGL SSJ3 Goku (Angel) style text."""
    m1 = extract_generalized_mechanics(
        "Reduces damage received by 90%; damage reduction rate -15% with each turn passed "
        "(no more than -90%)"
    )
    assert m1.has_turn_decay is True
    assert m1.dr_decay_per_turn_pct == 15
    assert m1.dr_decay_cap_pct == 90

    m2 = extract_generalized_mechanics(
        "*For every turn passed* - ATK & DEF 60% down - Damage reduction rate 10% down "
        "(no more than 50%)"
    )
    assert m2.has_turn_decay is True
    assert m2.dr_decay_per_turn_pct == 10
    assert m2.dr_decay_cap_pct == 50

    m3 = extract_generalized_mechanics(
        "- {passiveImg:once}{passiveImg:forever}Damage reduction rate 90%{passiveImg:up_g}\n"
        "- {passiveImg:forever}Damage reduction rate 15%{passiveImg:down_r} for every turn passed\n"
        "(no more than -90%)"
    )
    assert m3.has_turn_decay is True
    assert m3.dr_decay_per_turn_pct == 15
    assert m3.dr_decay_cap_pct == 90


def test_dokkandb_mechanics_and_skills_gap_fixes() -> None:
    """Verifies fixes for standby/domain flags, classic exchange, cleanse, orb heal/stats, and raise HP."""
    # 1. has_standby from structured standby_skill_name/effect even without passive text keyword
    standby_card = DokkanCard(
        id=920001,
        name="Standby Hero",
        rarity=5,
        element=10,
        passive_skill="ATK & DEF +200%",
        standby_skill_name="Spirit Bomb Prep",
        standby_skill_effect="Enters Standby Mode for 5 turns",
    )
    assert standby_card.has_standby is True

    # 2. has_domain from dokkan_field_* metadata in from_dokkandb even without 'domain' in text
    domain_card = DokkanCard.from_dokkandb(
        {
            "id": 920002,
            "name": "Field Leader",
            "rarity": 5,
            "element": 21,
            "passive_skill_description": "ATK & DEF +200%",
            "dokkan_field_id": 77,
            "dokkan_field_name": "Infinite Darkness",
            "dokkan_field_description": "Increases damage received by Super Class enemies by 30%",
        }
    )
    assert domain_card.has_domain is True

    # 3. Classic (non-reversible) Exchange active skill detection
    ex_act = parse_active_skill_structured(
        {
            "active_skill_name": "Tag Out",
            "active_skill_condition": "Starting from the 4th turn from the start of battle",
            "active_skill_effect": "Exchanges with Gohan (Youth)",
        }
    )
    assert ex_act is not None
    assert ex_act.is_exchange is True
    assert ex_act.is_reversible_exchange is False
    assert infer_form_kind_and_turn(
        form_id=4092003,
        form_index=1,
        form_name="Gohan (Youth)",
        base_card_name="Goku",
        active=ex_act,
        domain=None,
        standby=None,
    ) == ("exchange", 4)

    # 4. Pure cleanse Active Skill (no >=40% heal) receives +4.0
    cleanse_act = parse_active_skill_structured(
        {
            "active_skill_name": "Purify",
            "active_skill_condition": "Starting from the 3rd turn",
            "active_skill_effect": "Removes negative effects and recovers 20% HP",
        }
    )
    assert cleanse_act is not None
    assert cleanse_act.has_cleanse is True
    assert cleanse_act.hp_recovery_pct == 20
    c_delta, c_counters, _ = score_structured_mechanics(
        active=cleanse_act, domain=None, standby=None, leader_class="Super"
    )
    assert c_delta == 4.0
    assert any("Cleanse" in c for c in c_counters)

    # 5. Passive cleanse, Recovery per Ki Sphere, ATK/DEF per Ki Sphere, and Raise HP
    m_orb = extract_generalized_mechanics(
        "*Basic effect(s)*\n"
        "- Max HP +30%\n"
        "- Removes all negative effects\n"
        "- ATK & DEF +15% per Ki Sphere obtained\n"
        "- Recovers 8% HP per Ki Sphere obtained"
    )
    assert m_orb.has_hp_boost is True
    assert m_orb.has_cleanse is True
    assert m_orb.atk_per_orb_pct == 15
    assert m_orb.def_per_orb_pct == 15
    assert m_orb.heal_hp_per_orb_pct == 8
    assert m_orb.heal_hp_pct == 0
    assert m_orb.has_heal is True

    stage = BossStage(
        stage_id=202,
        event_id=202,
        event_name="Orb Test Stage",
        stage_name="Stage 1",
        phases=[
            BossPhase(
                phase_index=1,
                element=22,
                estimated_sa_damage=2_000_000,
                atk=600_000,
                locks_slots=True,
                bosses=[BossEnemy(card_id=1, name="Boss", element=22)],
            )
        ],
    )
    orb_card = DokkanCard(
        id=920004,
        name="Orb Sustain Unit",
        rarity=5,
        element=11,
        card_class="Super",
        passive_skill=(
            "*Basic effect(s)*\n"
            "- Max HP +30%\n"
            "- Changes AGL Ki Spheres to Rainbow Ki Spheres\n"
            "- Removes all negative effects\n"
            "- ATK & DEF +15% per Ki Sphere obtained\n"
            "- Recovers 8% HP per Ki Sphere obtained"
        ),
    )
    _, counters, _ = evaluate_boss_gimmicks(orb_card, stage, stage_ctx=build_stage_context(stage))
    assert any("Cleanse:" in c for c in counters)
    assert any("HP Recovery per Ki Sphere:" in c for c in counters)
    assert any("Self-Funded Orb DEF Scaling:" in c for c in counters)
    assert any("Raise HP:" in c for c in counters)
    assert any("Orb ATK Scaling:" in c for c in counters)
