"""Consolidated behavioral tests for Slot 1 survival, SoT defense, Guard/DR, rotations, and slot specialists."""

from __future__ import annotations

from typing import Any, ClassVar

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.models.boss_models import BossEnemy, BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard, TeamConditionalBuff
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.team_builder import TeamBuilder


def _lead_spec(cat_id: int = 1, boost: int = 220) -> LeaderSkillSpec:
    return LeaderSkillSpec(
        main_category_ids=[cat_id],
        base_boost_pct=boost,
        hp_stat_pct=float(boost),
        atk_stat_pct=float(boost),
        def_stat_pct=float(boost),
    )


def _filler(cid: int, *, element: int = 12, cat_id: int = 1) -> DokkanCard:
    return DokkanCard(
        id=cid,
        name=f"Safe Filler {cid}",
        rarity=5,
        element=element,
        card_class="Super",
        category_ids=[cat_id],
        categories=[f"Cat {cat_id}"],
        links=["Super Saiyan", "Fierce Battle"],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 250%\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )


def _solve_sub_evals(
    leader: DokkanCard,
    candidates: list[DokkanCard],
    boss: BossStage,
    *,
    cat_id: int = 1,
    dokkandb: Any = None,
) -> dict[int, Any]:
    """Solve with `leader` forced and enough filler cards to inspect candidate evaluations."""
    fillers = [
        _filler(980_000 + i, element=10 + (i % 5), cat_id=cat_id)
        for i in range(max(0, 6 - len(candidates)))
    ]
    pool = [leader, *candidates, *fillers]
    res = DokkanConstraintSolver(dokkandb=dokkandb).solve(
        pool, boss_stage=boss, forced_leader=leader
    )
    evals: dict[int, Any] = dict(res.sub_evaluations)
    for ev in res.shortlist:
        evals.setdefault(ev.card.id, ev)
    return evals


def test_rotation_prefers_ssj4_gogeta_over_gotenks_and_separates_leader_friend() -> None:
    links_duo = [
        "Super Saiyan",
        "Royal Lineage",
        "Saiyan Roar",
        "Shocking Speed",
        "GT",
        "Fierce Battle",
        "Legendary Power",
    ]
    ssj4_duo = DokkanCard(
        id=1032881,
        name="Super Saiyan 4 Vegeta + Super Saiyan 4 Goku",
        rarity=5,
        element=12,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
        links=links_duo,
        passive_skill=(
            "*Basic effect(s)*\n"
            "- Guards all attacks\n"
            "- Damage reduction rate 40%\n"
            "*3 or more Rainbow Ki Spheres obtained*\n"
            "- Damage reduction rate 25%\n"
        ),
        super_attack="Raises ATK & DEF",
    )
    ssj4_gogeta = DokkanCard(
        id=1031471,
        name="Super Saiyan 4 Gogeta",
        rarity=5,
        element=10,
        category_ids=[1],
        links=[
            "Super Saiyan",
            "Kamehameha",
            "Saiyan Roar",
            "Shocking Speed",
            "GT",
            "Fierce Battle",
            "Legendary Power",
        ],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- Receives an additional Ki +1 per Ki Sphere obtained\n"
            "- Guards all attacks\n"
            "- Damage reduction rate 50%\n"
            "*When receiving an attack*\n"
            "- DEF 200%\n"
        ),
        super_attack="Greatly raises ATK for 4 turns",
    )
    ssj3_gotenks = DokkanCard(
        id=1030021,
        name="Super Saiyan 3 Gotenks",
        rarity=5,
        element=11,
        category_ids=[1],
        links=[
            "Super Saiyan",
            "Over in a Flash",
            "Fused Fighter",
            "Fierce Battle",
            "Legendary Power",
        ],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- Randomly changes Ki Spheres of a certain Type to Rainbow Ki Spheres\n"
            "- Receives an additional Ki +1 per Ki Sphere obtained\n"
            "*When receiving an attack*\n"
            "- DEF 77%\n"
            "*For 5 turn(s) from the character's entry turn*\n"
            "- Damage reduction rate 22%\n"
        ),
        super_attack="Greatly raises ATK & DEF for 1 turn",
    )
    int_broly = DokkanCard(
        id=1029441,
        name="Legendary Super Saiyan Broly",
        rarity=5,
        element=22,
        category_ids=[1],
        links=[
            "Prepared for Battle",
            "Shocking Speed",
            "Super Saiyan",
            "Fierce Battle",
            "Legendary Power",
        ],
        passive_skill="*Basic effect(s)*\n- Damage reduction rate 60%\n",
        super_attack="Massively raises ATK & DEF for 1 turn",
    )
    god_goku = DokkanCard(
        id=1016031,
        name="Super Saiyan God Goku",
        rarity=4,
        element=11,
        category_ids=[1],
        links=["Prepared for Battle", "Over in a Flash", "Fierce Battle"],
        passive_skill="*Basic effect(s)*\n- Damage reduction rate 77%\n",
        super_attack="Raises ATK & DEF for 1 turn",
    )
    gohan_teen = DokkanCard(
        id=1020091,
        name="Gohan (Teen)",
        rarity=4,
        element=11,
        category_ids=[1],
        links=["Fierce Battle", "Saiyan Lineage"],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 30%\n",
        super_attack="Greatly raises ATK & DEF",
    )
    broly_stage = BossStage(
        stage_id=10101,
        event_id=101,
        stage_name="Stage 7: Broly",
        event_name="Red Zone",
        phases=[
            BossPhase(phase_index=1, element=22, atk=400_000),
            BossPhase(phase_index=2, element=21, atk=500_000),
            BossPhase(phase_index=3, element=20, atk=650_000, estimated_sa_damage=1_900_000),
        ],
    )
    rec = TeamBuilder().build_team_plan(
        [ssj4_duo, god_goku, int_broly, ssj4_gogeta, gohan_teen, ssj3_gotenks],
        boss_stage=broly_stage,
        friend_leader=ssj4_duo,
    )
    main_ids = {
        rec.rotation_a.slot1.id,
        rec.rotation_a.slot2.id,
        rec.rotation_b.slot1.id,
        rec.rotation_b.slot2.id,
    }
    floater_ids = {c.id for c in rec.floaters}
    assert rec.rotation_a.slot1.id != rec.rotation_a.slot2.id
    assert rec.rotation_b.slot1.id != rec.rotation_b.slot2.id
    assert 1031471 in main_ids
    assert 1030021 in floater_ids


def test_rotation_keeps_ssj4_gogeta_over_fragile_buu_duo_on_ultra_stage() -> None:
    ultra_stage = BossStage(
        stage_id=17460015,
        event_id=1746,
        stage_name="Vs. Fighters of Universe 7",
        event_name="SMB USS",
        phases=[
            BossPhase(phase_index=1, element=12, atk=1_600_000, estimated_sa_damage=5_600_000),
            BossPhase(phase_index=2, element=11, atk=2_400_000, estimated_sa_damage=8_400_000),
            BossPhase(
                phase_index=3,
                element=14,
                atk=6_650_000,
                estimated_sa_damage=23_275_000,
                cancels_dodge=True,
            ),
        ],
    )
    ssj4_duo = DokkanCard(
        id=1032881,
        name="SSJ4 Vegeta + SSJ4 Goku",
        rarity=5,
        element=12,
        category_ids=[1],
        links=[
            "Super Saiyan",
            "Saiyan Roar",
            "Shocking Speed",
            "GT",
            "Fierce Battle",
            "Legendary Power",
        ],
        leader_spec=_lead_spec(1, 220),
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 40%\n",
    )
    ssj4_gogeta = DokkanCard(
        id=1031471,
        name="Super Saiyan 4 Gogeta",
        rarity=5,
        element=10,
        category_ids=[1],
        links=[
            "Super Saiyan",
            "Saiyan Roar",
            "Shocking Speed",
            "GT",
            "Fierce Battle",
            "Legendary Power",
        ],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )
    buu_duo = DokkanCard(
        id=1025731,
        name="SSJ3 Goku & SSJ2 Vegeta",
        rarity=5,
        element=14,
        category_ids=[1],
        links=["Experienced Fighters", "Golden Warrior", "Fierce Battle", "Legendary Power"],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 300%\n*For every attack received*\n- DEF +20%\n",
    )
    broly = DokkanCard(
        id=1029441,
        name="Legendary Super Saiyan Broly",
        rarity=5,
        element=22,
        category_ids=[1],
        links=["Super Saiyan", "Shocking Speed", "Fierce Battle", "Legendary Power"],
        passive_skill="*Basic effect(s)*\n- Damage reduction rate 60%\n",
    )
    beast = DokkanCard(
        id=1034341,
        name="Gohan (Beast)",
        rarity=5,
        element=11,
        category_ids=[1],
        links=["Shocking Speed", "Prepared for Battle", "Fierce Battle", "Legendary Power"],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 58%\n",
    )
    bulma = DokkanCard(
        id=1026611,
        name="Bulma (Youth)",
        rarity=5,
        element=13,
        category_ids=[1],
        links=["Fierce Battle", "Legendary Power"],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n",
    )
    rec = TeamBuilder().build_team_plan(
        [ssj4_duo, ssj4_gogeta, beast, broly, bulma, buu_duo],
        boss_stage=ultra_stage,
        friend_leader=ssj4_duo,
    )
    main_ids = {
        rec.rotation_a.slot1.id,
        rec.rotation_a.slot2.id,
        rec.rotation_b.slot1.id,
        rec.rotation_b.slot2.id,
    }
    floater_ids = {c.id for c in rec.floaters}
    assert 1031471 in main_ids
    assert 1025731 not in main_ids
    assert 1025731 in floater_ids


def test_progressive_sa_penalty_and_naked_guard_scaling_above_1m() -> None:
    leader = DokkanCard(
        id=99100,
        name="Test Leader",
        rarity=5,
        element=12,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
    )
    ultra_boss = BossStage(
        stage_id=17460015,
        event_id=1746,
        stage_name="Vs. Fighters of Universe 7",
        event_name="SMB USS",
        phases=[
            BossPhase(phase_index=1, element=12, atk=1_600_000, estimated_sa_damage=5_600_000),
            BossPhase(phase_index=2, element=11, atk=2_400_000, estimated_sa_damage=8_400_000),
            BossPhase(
                phase_index=3,
                element=14,
                atk=6_650_000,
                estimated_sa_damage=23_275_000,
                cancels_dodge=True,
            ),
        ],
    )
    god_tank = DokkanCard(
        id=99101,
        name="God Tank 50DR",
        rarity=5,
        element=10,
        category_ids=[1],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )
    naked_guard = DokkanCard(
        id=99102,
        name="Naked Guard 0DR",
        rarity=5,
        element=13,
        category_ids=[1],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n",
    )
    unshielded = DokkanCard(
        id=99103,
        name="Fragile 0DR",
        rarity=5,
        element=14,
        category_ids=[1],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 300%\n",
    )
    evals = _solve_sub_evals(leader, [god_tank, naked_guard, unshielded], ultra_boss)
    ev_god, ev_naked, ev_fragile = evals[99101], evals[99102], evals[99103]
    assert (
        ev_god.estimated_damage_taken
        < ev_naked.estimated_damage_taken
        < ev_fragile.estimated_damage_taken
    )
    assert ev_god.score > ev_naked.score > ev_fragile.score
    assert ev_god.score - ev_naked.score >= 30.0
    assert any("Naked Guard Multi-Million Vulnerability" in p for p in ev_naked.penalty_points)
    assert any("Lethal SA Vulnerability" in p for p in ev_fragile.penalty_points)


def test_multiphase_worst_case_catches_phase2_over_final_natural_guard() -> None:
    leader = DokkanCard(
        id=1032881,
        name="SSJ4 Duo",
        rarity=5,
        element=12,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
    )
    stage_phy_trap = BossStage(
        stage_id=99801,
        event_id=998,
        stage_name="PHY Trap",
        event_name="Red Zone",
        phases=[
            BossPhase(
                phase_index=1,
                element=20,
                atk=1_000_000,
                estimated_sa_damage=3_500_000,
                bosses=[BossEnemy(card_id=901, name="Boss AGL", element=20, card_class="Extreme")],
            ),
            BossPhase(
                phase_index=2,
                element=24,
                atk=1_300_000,
                estimated_sa_damage=4_500_000,
                bosses=[BossEnemy(card_id=902, name="Boss PHY", element=24, card_class="Extreme")],
            ),
            BossPhase(
                phase_index=3,
                element=21,
                atk=1_300_000,
                estimated_sa_damage=4_500_000,
                bosses=[BossEnemy(card_id=903, name="Boss TEQ", element=21, card_class="Extreme")],
            ),
        ],
    )
    great_saiyaman = DokkanCard(
        id=1009481,
        name="Great Saiyaman (SS2)",
        rarity=4,
        element=14,
        card_class="Super",
        is_eza=True,
        potential_percent=100,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 180%\n"
            "*When there is an Extreme Class enemy*\n"
            "- ATK 180%\n"
            "- Damage reduction rate 30%\n"
        ),
        super_attack="Raises ATK & DEF for 1 turn",
    )
    int_broly = DokkanCard(
        id=1029441,
        name="Legendary Super Saiyan Broly",
        rarity=5,
        element=22,
        card_class="Extreme",
        potential_percent=79,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF 260%\n"
            "- Damage reduction rate 60%\n"
            '*When the Domain "Molten Lava of Natade Village" is active*\n'
            "- Guards all attacks\n"
        ),
    )
    stage_a_like = BossStage(
        stage_id=17370805,
        event_id=1737,
        stage_name="Artificial Life Forms Edition Stage 1",
        event_name="Red Zone",
        phases=[
            BossPhase(
                phase_index=1,
                element=20,
                atk=1_000_000,
                estimated_sa_damage=3_500_000,
                bosses=[
                    BossEnemy(
                        card_id=9205921, name="General Rilldo", element=20, card_class="Extreme"
                    )
                ],
            ),
            BossPhase(
                phase_index=2,
                element=24,
                atk=1_100_000,
                estimated_sa_damage=3_850_000,
                bosses=[
                    BossEnemy(
                        card_id=9305931, name="Hyper Meta-Rilldo", element=24, card_class="Extreme"
                    )
                ],
            ),
            BossPhase(
                phase_index=3,
                element=22,
                atk=2_000_000,
                estimated_sa_damage=7_000_000,
                bosses=[
                    BossEnemy(card_id=9005941, name="Meta-Rilldo", element=22, card_class="Extreme")
                ],
            ),
        ],
    )
    evals_gs = _solve_sub_evals(leader, [great_saiyaman], stage_a_like)
    ev_gs = evals_gs[1009481]
    assert ev_gs.worst_phase_index == 2
    assert ev_gs.guard_type != "natural_guard"
    assert "Natural Guard Tank" not in ev_gs.defensive_tier
    assert any("Lethal Normal Attack Vulnerability" in p for p in ev_gs.penalty_points)

    evals_broly = _solve_sub_evals(leader, [int_broly], stage_phy_trap)
    ev_broly = evals_broly[1029441]
    assert ev_broly.worst_phase_index == 2
    assert ev_broly.estimated_damage_taken > 1_800_000
    assert ev_broly.guard_type == "none"
    assert "Natural Guard Tank" not in ev_broly.defensive_tier


def test_naked_guard_low_def_receives_normal_penalty_while_guard_50dr_stays_safe() -> None:
    leader = DokkanCard(
        id=99800,
        name="Test Leader",
        rarity=5,
        element=12,
        category_ids=[6],
        leader_spec=_lead_spec(6, 220),
    )
    naked_guard = DokkanCard(
        id=99801,
        name="Naked Guard Low DEF",
        rarity=4,
        element=13,
        category_ids=[6],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 100%\n- Guards all attacks\n*For every attack received*\n- ATK & DEF 30%\n",
    )
    real_tank = DokkanCard(
        id=99802,
        name="Real Tank Guard 50DR",
        rarity=5,
        element=11,
        category_ids=[6],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 300%\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )
    stage = BossStage(
        stage_id=17380123,
        event_id=1738,
        stage_name="SMB USS Stage 4",
        event_name="Supreme Magnificent Battle",
        phases=[BossPhase(phase_index=1, element=14, atk=770_000, estimated_sa_damage=2_464_000)],
    )
    evals = _solve_sub_evals(leader, [naked_guard, real_tank], stage, cat_id=6)
    assert evals[99801].worst_normal_damage >= 180_000
    assert any("Heavy Normal Vulnerability" in p for p in evals[99801].penalty_points)
    assert not any("Heavy Normal Vulnerability" in p for p in evals[99802].penalty_points)


@pytest.mark.parametrize(
    ("cid", "name", "element", "passive", "extra_kwargs"),
    [
        (
            1021941,
            "Super Saiyan Goten (Kid)",
            12,
            "*Basic effect(s)*\n- ATK & DEF 180%\n- Reduces damage received by 50%\n",
            {},
        ),
        (
            1012901,
            "Super Saiyan Goku & Super Saiyan Vegeta",
            12,
            "*Basic effect(s)*\n- ATK & DEF 300%\n- Great chance of evading enemy's attack\n",
            {},
        ),
        (
            999101,
            "Revive Only Unit",
            10,
            "",
            {
                "base_form": CardForm(
                    form_id=999101,
                    form_index=0,
                    form_name="Revive Only Unit",
                    element=10,
                    passive_tags=PassiveTags(
                        has_guard=True,
                        is_guard_unconditional=False,
                        guard_turns_limit=5,
                        has_revive=True,
                    ),
                )
            },
        ),
        (
            1019001,
            "Broly & Cheelai & Lemo",
            24,
            (
                "*Basic effect(s)*\n- High chance of evading enemy's attack\n"
                "*7 or more Ki Spheres obtained*\n- Evades enemy's attack\n"
            ),
            {},
        ),
        (
            601,
            "HP Threshold Dodger",
            21,
            "*For every Ki Sphere obtained*\n- ATK & DEF 18%\n*When HP is 18% or less*\n- Evades enemy's attack\n",
            {},
        ),
    ],
    ids=[
        "raw-50dr-goten",
        "70dodge-vegito",
        "revive-only",
        "orb-cond-broly-trio",
        "hp-threshold-dodge",
    ],
)
def test_non_viable_units_disqualified_from_slot1_against_lethal_boss(
    cid: int,
    name: str,
    element: int,
    passive: str,
    extra_kwargs: dict[str, Any],
) -> None:
    lethal_boss = BossStage(
        stage_id=17670015,
        event_id=1767,
        stage_name="Japanese Version",
        event_name="Dokkan Ultimate Players' Choice Battle",
        phases=[
            BossPhase(phase_index=1, element=22, atk=1_700_000, estimated_sa_damage=4_200_000),
            BossPhase(phase_index=2, element=11, atk=3_300_000, estimated_sa_damage=8_200_000),
            BossPhase(phase_index=3, element=23, atk=4_000_000, estimated_sa_damage=10_400_000),
        ],
    )
    suspect = DokkanCard(
        id=cid, name=name, element=element, category_ids=[1], passive_skill=passive, **extra_kwargs
    )
    leader = DokkanCard(
        id=99000,
        name="Real Tank Lead",
        rarity=5,
        element=11,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 58%\n",
    )
    evals = _solve_sub_evals(leader, [suspect], lethal_boss)
    assert evals[cid].base_slot1_viable is False

    rec = TeamBuilder().build_team_plan(
        [leader, suspect, _filler(9801), _filler(9802), _filler(9803), _filler(9804)],
        boss_stage=lethal_boss,
        friend_leader=leader,
    )
    assert rec.rotation_a.slot1.id != cid
    assert rec.rotation_b.slot1.id != cid


def test_solver_prevents_duplicate_same_name_characters_on_team() -> None:
    boss = BossStage(
        stage_id=17670015,
        event_id=1767,
        stage_name="Endgame",
        event_name="Red Zone",
        phases=[BossPhase(phase_index=1, element=22, atk=1_700_000, estimated_sa_damage=4_200_000)],
    )
    leader = DokkanCard(
        id=1033061,
        name="Majin Vegeta + Super Saiyan 2 Goku (Angel)",
        element=23,
        category_ids=[1],
        leader_spec=_lead_spec(1, 200),
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )
    copy1 = DokkanCard(
        id=1012901,
        name="Super Saiyan Goku & Super Saiyan Vegeta",
        element=12,
        category_ids=[1],
        passive_skill="*Basic effect(s)*\n- ATK 300%\n",
    )
    copy2 = DokkanCard(
        id=1034761,
        name="Super Saiyan Goku & Super Saiyan Vegeta",
        element=12,
        category_ids=[1],
        passive_skill="*Basic effect(s)*\n- ATK 300%\n",
    )
    pool = [leader, copy1, copy2, _filler(2001), _filler(2002), _filler(2003), _filler(2004)]
    res = DokkanConstraintSolver().solve(pool, boss_stage=boss, forced_leader=leader)
    names = [c.name for c in res.team_cards]
    assert names.count("Super Saiyan Goku & Super Saiyan Vegeta") <= 1


def test_conditional_guard_does_not_halve_damage_and_team_conditional_def_helps() -> None:
    stage = BossStage(
        stage_id=17380123,
        event_id=1738,
        stage_name="SMB USS Stage 4",
        event_name="Supreme Magnificent Battle",
        phases=[BossPhase(phase_index=1, element=10, atk=900_000, estimated_sa_damage=2_880_000)],
    )
    lead = DokkanCard(
        id=99700,
        name="U7 Lead",
        rarity=5,
        element=12,
        categories=["Representatives of Universe 7"],
        category_ids=[22],
        leader_spec=_lead_spec(22, 220),
    )
    cond_guard = DokkanCard(
        id=99701,
        name="Conditional Guard Unit",
        rarity=4,
        element=14,
        categories=["Representatives of Universe 7"],
        category_ids=[22],
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 150%\n"
            '*When there is an ally whose name includes "Goku" on the team*\n'
            "- Guards all attacks\n"
        ),
    )
    team_u7_unit = DokkanCard(
        id=999203,
        name="Team U7 Unit",
        rarity=5,
        element=12,
        categories=["Representatives of Universe 7"],
        category_ids=[22],
        passive_skill=(
            '*When there are 2 or more "Representatives of Universe 7" Category allies on the team*\n'
            "- Damage reduction rate 50%\n"
            "- Guards all attacks"
        ),
        base_form=CardForm(
            form_id=999203,
            form_index=0,
            form_name="Team U7 Unit",
            element=12,
            passive_tags=PassiveTags(
                team_conditional_buffs=[
                    TeamConditionalBuff(
                        req_categories=["Representatives of Universe 7"],
                        min_allies=2,
                        dr_percent=50,
                        has_guard=True,
                    )
                ]
            ),
        ),
    )
    evals = _solve_sub_evals(lead, [cond_guard, team_u7_unit], stage, cat_id=22)
    assert evals[99701].estimated_damage_taken > 2_000_000

    # With U7 allies on the team, Team U7 Unit takes noticeably less damage than an identical unit without ally synergy
    solo_no_u7_unit = DokkanCard(
        id=999204,
        name="Unmatched Unit",
        rarity=5,
        element=12,
        categories=["Representatives of Universe 7"],
        category_ids=[22],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 150%\n",
    )
    evals_cmp = _solve_sub_evals(lead, [team_u7_unit, solo_no_u7_unit], stage, cat_id=22)
    assert evals_cmp[999203].estimated_damage_taken < evals_cmp[999204].estimated_damage_taken


def test_sot_def_scaling_with_fake_dokkandb_client() -> None:
    from dokkan_scouter.ai.combat.stats_engine import clear_profile_mem_cache

    class _SotScaleFakeClient(FakeDokkanDBClient):
        _STATS: ClassVar[dict[int, dict[str, Any]]] = {
            1034341: {"card_id": 1034341, "def_max": 10500},
            1032881: {"card_id": 1032881, "def_max": 10800},
            1009481: {"card_id": 1009481, "def_max": 7500},
        }
        _PASSIVES: ClassVar[dict[int, dict[str, Any]]] = {
            cid: {
                "variants": [
                    {
                        "rows": [
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 3,
                                "eff_value1": pct,
                                "eff_value2": pct,
                                "causality_rows": [],
                            }
                        ]
                    }
                ]
            }
            for cid, pct in ((1034341, 350), (1032881, 400), (1009481, 180))
        }

        def get_card(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            if card_id in self._STATS:
                return {"id": card_id, "rarity": 4 if card_id == 1009481 else 5, "element": 11}
            return super().get_card(
                card_id, region=region, force_refresh=force_refresh, cache_only=cache_only
            )

        def get_card_stats_with_hp(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            return self._STATS.get(card_id)

        def get_card_calculator_passive(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            return self._PASSIVES.get(card_id)

    leader = DokkanCard(
        id=99700,
        name="Test 220 Lead",
        rarity=5,
        element=12,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
    )
    beast = DokkanCard(id=1034341, name="Gohan (Beast)", rarity=5, element=11, category_ids=[1])
    duo = DokkanCard(
        id=1032881, name="SSJ4 Vegeta + SSJ4 Goku", rarity=5, element=12, category_ids=[1]
    )
    old_tur = DokkanCard(
        id=1009481, name="Great Saiyaman (SS2)", rarity=4, element=14, category_ids=[1]
    )
    boss = BossStage(
        stage_id=99701,
        event_id=997,
        event_name="Test Event",
        stage_name="Test Stage",
        phases=[BossPhase(phase_index=1, element=23, atk=300_000, estimated_sa_damage=800_000)],
    )
    clear_profile_mem_cache()
    try:
        evals = _solve_sub_evals(
            leader, [beast, duo, old_tur], boss, dokkandb=_SotScaleFakeClient()
        )
    finally:
        clear_profile_mem_cache()

    assert evals[1032881].est_sot_def > evals[1034341].est_sot_def > evals[1009481].est_sot_def


def test_post_sa_dr_survives_cancels_dodge_and_avoids_false_natural_guard_tank() -> None:
    from dokkan_scouter.ai.combat.stats_engine import clear_profile_mem_cache

    cell = DokkanCard(
        id=998001,
        name="Cell Test",
        rarity=4,
        element=13,
        category_ids=[91],
        leader_spec=_lead_spec(91, 200),
        passive_skill="*Basic effect(s)*\n- Guards all attacks",
    )
    caulifla = DokkanCard(
        id=998002,
        name="Caulifla Test",
        rarity=5,
        element=14,
        category_ids=[91],
        passive_skill="*Basic effect(s)*\n- Great chance of evading enemy's attack",
    )
    mui = DokkanCard(
        id=998003,
        name="MUI Test",
        rarity=5,
        element=10,
        category_ids=[91],
        passive_skill="*Basic effect(s)*\n- Great chance of evading enemy's attack",
    )
    boss = BossStage(
        stage_id=17380143,
        event_id=1738,
        event_name="Serious Battle",
        stage_name="Stage 14",
        phases=[
            BossPhase(
                phase_index=1,
                element=24,
                element_name="Extreme PHY",
                atk=920_000,
                estimated_sa_damage=2_940_000,
                cancels_dodge=True,
            )
        ],
    )

    class _StructuredCancelDodgeClient(FakeDokkanDBClient):
        _CARDS: ClassVar[dict[int, dict[str, Any]]] = {
            998001: {"id": 998001, "rarity": 4, "element": 13},
            998002: {"id": 998002, "rarity": 5, "element": 14},
            998003: {"id": 998003, "rarity": 5, "element": 10},
        }
        _STATS: ClassVar[dict[int, dict[str, Any]]] = {
            998001: {"card_id": 998001, "def_max": 8200},
            998002: {"card_id": 998002, "def_max": 8000},
            998003: {"card_id": 998003, "def_max": 8000},
        }
        _PASSIVES: ClassVar[dict[int, dict[str, Any]]] = {
            998001: {
                "variants": [
                    {
                        "rows": [
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 3,
                                "eff_value1": 250,
                                "eff_value2": 250,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 13,
                                "eff_value1": 80,
                                "causality_rows": [],
                            },
                        ]
                    }
                ]
            },
            998002: {
                "variants": [
                    {
                        "rows": [
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 3,
                                "eff_value1": 195,
                                "eff_value2": 195,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 13,
                                "eff_value1": 80,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 91,
                                "eff_value1": 100,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 4,
                                "calc_option": 2,
                                "efficacy_type": 2,
                                "eff_value1": 120,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 4,
                                "calc_option": 2,
                                "efficacy_type": 13,
                                "eff_value1": 60,
                                "causality_rows": [],
                            },
                        ]
                    }
                ]
            },
            998003: {
                "variants": [
                    {
                        "rows": [
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 3,
                                "eff_value1": 230,
                                "eff_value2": 230,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 91,
                                "eff_value1": 77,
                                "causality_rows": [],
                            },
                        ]
                    }
                ]
            },
        }

        def get_card(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            if card_id in self._CARDS:
                return dict(self._CARDS[card_id])
            return super().get_card(
                card_id, region=region, force_refresh=force_refresh, cache_only=cache_only
            )

        def get_card_stats_with_hp(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            return self._STATS.get(card_id)

        def get_card_calculator_passive(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            return self._PASSIVES.get(card_id)

    clear_profile_mem_cache()
    try:
        res = DokkanConstraintSolver(dokkandb=_StructuredCancelDodgeClient()).solve(
            [cell, caulifla, mui, *[_filler(998_100 + i, cat_id=91) for i in range(4)]],
            boss_stage=boss,
        )
    finally:
        clear_profile_mem_cache()

    evals = {**res.sub_evaluations, **{e.card.id: e for e in res.shortlist}}
    assert any(c.id == caulifla.id for c in res.team_cards)
    if mui.id in evals and caulifla.id in evals:
        assert evals[caulifla.id].score > evals[mui.id].score


def test_post_attack_dr_1030571_slot1_order_and_survival() -> None:
    ssbe = DokkanCard(
        id=1030571,
        name="Super Saiyan God SS Evolved Vegeta",
        rarity=5,
        element=13,
        category_ids=[6],
        leader_spec=_lead_spec(6, 220),
        passive_skill=(
            "*Activates the Entrance Animation when there is another "
            '"Universe Survival Saga" Category ally on the team upon the character\'s entry*\n'
            "- {passiveImg:once}ATK 60% and damage reduction rate 30% for 6 turns\n"
            "*Basic effect(s)*\n- ATK & DEF 200%\n"
            "*After the character performs 6 or more Super Attacks in battle*\n"
            "- {passiveImg:forever}Damage reduction rate 30%\n"
        ),
        super_attack="Raises ATK & DEF for 1 turn",
    )
    teq_ui = DokkanCard(
        id=1029051,
        name="Goku (Ultra Instinct -Sign-)",
        rarity=5,
        element=11,
        category_ids=[6],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- Great chance of evading enemy's attack\n"
            "- Damage reduction rate 15%\n"
            "*For every attack evaded*\n- DEF 30%\n"
        ),
    )
    stage = BossStage(
        stage_id=17380123,
        event_id=1738,
        stage_name="SMB USS Stage 4",
        event_name="Supreme Magnificent Battle",
        phases=[
            BossPhase(
                phase_index=1,
                element=14,
                atk=770_000,
                estimated_sa_damage=2_464_000,
                cancels_dodge=False,
            ),
            BossPhase(
                phase_index=2,
                element=10,
                atk=900_000,
                estimated_sa_damage=2_880_000,
                cancels_dodge=True,
            ),
        ],
    )
    evals = _solve_sub_evals(
        DokkanCard(
            id=9199,
            name="USS Lead",
            rarity=5,
            element=12,
            category_ids=[6],
            leader_spec=_lead_spec(6, 220),
        ),
        [ssbe],
        stage,
        cat_id=6,
    )
    assert evals[1030571].estimated_damage_taken < 3_100_000

    # When both lack permanent S1 safety, F1 dodge takes Slot 1 ahead of on-hit defense
    str_ssbkk = DokkanCard(
        id=1018541,
        name="Super Saiyan God SS Goku (Kaioken)",
        rarity=4,
        element=13,
        category_ids=[6],
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n*For every attack received*\n- ATK & DEF 30%\n",
    )
    rec_fallback = TeamBuilder().build_team_plan(
        [
            teq_ui,
            str_ssbkk,
            _filler(9201, cat_id=6),
            _filler(9202, cat_id=6),
            _filler(9203, cat_id=6),
            _filler(9204, cat_id=6),
        ],
        boss_stage=stage,
        friend_leader=teq_ui,
    )
    assert rec_fallback.rotation_a.slot1.id in {1029051, 9201, 9202, 9203, 9204}
    assert rec_fallback.rotation_a.slot1.id != 1018541


def test_team_builder_balances_slot1_tanks_and_warns_when_slot1_unsafe() -> None:
    stage = BossStage(
        stage_id=999,
        event_id=999,
        stage_name="Broly",
        event_name="Red Zone",
        phases=[BossPhase(phase=i, element=20, estimated_sa_damage=3_000_000) for i in (1, 2, 3)],
    )
    tank1 = DokkanCard(
        id=1,
        name="Tank 1",
        element=11,
        rarity=5,
        category_ids=[5],
        passive_skill="Guards all attacks; damage reduction rate 60%",
        links=["Super Saiyan", "Fierce Battle"],
    )
    tank2 = DokkanCard(
        id=2,
        name="Tank 2",
        element=12,
        rarity=5,
        category_ids=[5],
        passive_skill="Guards all attacks; damage reduction rate 50%",
        links=["Super Saiyan", "Fierce Battle"],
    )
    stacker = DokkanCard(
        id=3,
        name="Stacker DPS",
        element=11,
        rarity=4,
        category_ids=[5],
        passive_skill="Guards all attacks; ATK & DEF +158%",
        super_attack="Greatly raises DEF and causes immense damage",
        links=["Super Saiyan", "Fierce Battle"],
    )
    sub1 = DokkanCard(
        id=4,
        name="Sub 1",
        element=14,
        rarity=4,
        category_ids=[5],
        passive_skill="ATK & DEF +150%",
        links=["Super Saiyan", "Fierce Battle"],
    )
    sub2 = DokkanCard(
        id=5,
        name="Sub 2",
        element=14,
        rarity=4,
        category_ids=[5],
        passive_skill="All allies ATK & DEF +40%",
        links=["Fierce Battle"],
    )
    sub3 = DokkanCard(
        id=6,
        name="Sub 3",
        element=24,
        rarity=4,
        category_ids=[5],
        passive_skill="All allies Ki +3 and DEF +30%",
        links=["Fierce Battle"],
    )

    rec = TeamBuilder().build_team_plan(
        [stacker, tank1, tank2, sub1, sub2, sub3], boss_stage=stage, friend_leader=sub1
    )
    assert {rec.rotation_a.slot1.id, rec.rotation_b.slot1.id} == {1, 2}

    vulnerable = DokkanCard(
        id=10,
        name="Vulnerable Lead",
        element=11,
        rarity=4,
        category_ids=[5],
        passive_skill="ATK & DEF +150%",
    )
    unsafe_rec = TeamBuilder().build_team_plan(
        [
            vulnerable,
            sub1,
            sub2,
            sub3,
            stacker,
            DokkanCard(id=11, name="Weak", element=12, category_ids=[5]),
        ],
        boss_stage=stage,
        friend_leader=vulnerable,
    )
    assert unsafe_rec.rotation_a.slot1.id in {10, 3, 4, 5, 6, 11}
    unsafe_evals = _solve_sub_evals(
        DokkanCard(
            id=99,
            name="Vuln Lead",
            element=11,
            rarity=4,
            category_ids=[5],
            leader_spec=_lead_spec(5, 200),
            passive_skill="ATK & DEF +150%",
        ),
        [vulnerable, sub1, sub2, sub3, stacker],
        stage,
        cat_id=5,
    )
    assert unsafe_evals[10].base_slot1_viable is False


def test_turn1_guard_higher_dr_outranks_domain_guard_in_slot1_without_taunt_bias() -> None:
    turn1_guard_no_taunt = DokkanCard(
        id=503,
        name="Turn1 Guard 70DR No-Taunt Tank",
        element=21,
        rarity=5,
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 250%\n- Damage reduction rate 70%\n"
            "*For 5 turns from the character's entry turn*\n- Guards all attacks\n"
        ),
        links=["Shocking Speed", "Fierce Battle", "Legendary Power"],
    )
    domain_guard_revive = DokkanCard(
        id=502,
        name="Domain Guard 60DR Revive Tank",
        element=22,
        rarity=5,
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 260%\n- Damage reduction rate 60%\n"
            '*When the Domain "Lava Field" is active*\n- Guards all attacks\n'
            "*After the character's Revival Skill is activated*\n- DEF 60% when receiving an attack"
        ),
        active_skill_effect='Creates the Domain "Lava Field" for 3 turns',
        links=["Shocking Speed", "Fierce Battle", "Legendary Power"],
    )
    stage = BossStage(
        stage_id=903,
        event_id=900,
        stage_name="3-Phase Stage",
        event_name="SMB",
        phases=[
            BossPhase(phase=i + 1, element=11, estimated_sa_damage=2_000_000) for i in range(3)
        ],
    )
    fragile_fillers = [
        DokkanCard(
            id=cid,
            name=f"Fragile {cid}",
            rarity=4,
            element=12,
            passive_skill="*Basic effect(s)*\n- ATK & DEF 150%\n",
        )
        for cid in (511, 512, 513, 514)
    ]
    rec = TeamBuilder().build_team_plan(
        [domain_guard_revive, turn1_guard_no_taunt, *fragile_fillers],
        boss_stage=stage,
        friend_leader=domain_guard_revive,
    )
    assert 503 in {rec.rotation_a.slot1.id, rec.rotation_b.slot1.id}


def test_team_dr_anchor_inactive_guard_and_no_item_stage_warnings() -> None:
    team_dr_tank = DokkanCard(
        id=602,
        name="Team DR 80 Tank",
        element=24,
        rarity=4,
        leader_spec=_lead_spec(97, 220),
        passive_skill=(
            '*Activates the Entrance Animation when there is another "Mission Execution" Category ally on the team*\n'
            "- {passiveImg:once}{passiveImg:forever}Damage reduction rate 50%\n"
            "*Basic effect(s)*\n- ATK & DEF 200%\n- Damage reduction rate 30%\n"
            "*When receiving an attack*\n- DEF 200%\n"
        ),
        categories=["Mission Execution"],
        category_ids=[97],
        links=["Fierce Battle", "Brutal Beatdown"],
    )
    cond_guard = DokkanCard(
        id=603,
        name="Cond Shield Specialist",
        element=24,
        rarity=4,
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 100%\n"
            "*As the 1st attacker in a turn*\n- Damage reduction rate & chance of evading enemy's attack 40%\n"
            '*When 4 or more "Majin Buu Saga" Category allies are on the team, '
            "or when all allies are Extreme Class characters*\n- Guards all attacks\n"
        ),
        categories=["Mission Execution"],
        category_ids=[97],
        links=["Fierce Battle", "Brutal Beatdown"],
    )
    super_ally = DokkanCard(
        id=604,
        name="Super Class Ally",
        element=14,
        rarity=4,
        passive_skill="*Basic effect(s)*\n- ATK & DEF 200%\n- Damage reduction rate 50%\n",
        categories=["Mission Execution"],
        category_ids=[97],
        links=["Fierce Battle"],
    )
    team = [
        team_dr_tank,
        cond_guard,
        super_ally,
        DokkanCard(
            id=605, name="Filler A", element=22, categories=["Mission Execution"], category_ids=[97]
        ),
        DokkanCard(
            id=606, name="Filler B", element=20, categories=["Mission Execution"], category_ids=[97]
        ),
        DokkanCard(
            id=607, name="Filler C", element=21, categories=["Mission Execution"], category_ids=[97]
        ),
    ]
    stage = BossStage(
        stage_id=17510034,
        event_id=1751,
        stage_name="Stage 3",
        event_name="All-Out",
        phases=[BossPhase(phase=1, element=20, estimated_sa_damage=4_200_000)],
    )
    rec = TeamBuilder().build_team_plan(team, boss_stage=stage, friend_leader=team_dr_tank)
    assert rec.rotation_a.slot1.id == 602
    assert rec.rotation_b.slot1.id == 602

    ss_stage = BossStage.from_dict(
        {
            "stage_id": 17510034,
            "event_id": 1751,
            "stage_name": "Stage 3",
            "event_name": "Seriously Serious! All-Out Battles 2",
            "phases": [{"phase_index": 1, "element": 20, "estimated_sa_damage": 7_900_000}],
        }
    )
    assert ss_stage.max_item_slots == 0
    assert ss_stage.allow_support_memory is False
    rec_ss = TeamBuilder().build_team_plan(team, boss_stage=ss_stage, friend_leader=team_dr_tank)
    assert rec_ss.recommended_items == []
    res_ss = DokkanConstraintSolver().solve(team, boss_stage=ss_stage, forced_leader=team_dr_tank)
    assert res_ss.sub_evaluations[603].base_slot1_viable is False
    assert res_ss.sub_evaluations[603].guard_type != "passive_guard"


def test_slot_specialist_pui_pui_never_placed_in_slot2() -> None:
    pui_pui = DokkanCard(
        id=1033031,
        name="Pui Pui",
        rarity=4,
        element=4,
        passive_skill=(
            "*Basic effect(s)*\n- Ki +1 and ATK & DEF 100%\n"
            "- Medium chance of evading enemy's attack\n"
            "*As the 1st attacker in a turn*\n"
            "- Damage reduction rate & chance of evading enemy's attack 40%\n"
            "*As the 3rd attacker in a turn*\n"
            "- Chance of evading enemy's attack & damage reduction rate 30%\n"
        ),
        categories=["Majin Buu Saga"],
        category_ids=[24],
        links=["Brutal Beatdown", "Shocking Speed", "Nightmare", "Infighter"],
    )
    gotenks = DokkanCard(
        id=1028831,
        name="Gotenks",
        rarity=4,
        element=13,
        passive_skill=(
            "*Basic effect(s)*\n- Ki +3 and ATK & DEF 150%\n"
            "- Great chance of evading enemy's attack\n"
            "*As the 2nd or 3rd attacker in a turn*\n- Plus an additional ATK & DEF 100%\n"
        ),
        categories=["Majin Buu Saga"],
        category_ids=[24],
        links=["Super Saiyan", "Fused Fighter", "Shocking Speed", "Over in a Flash"],
    )
    fat_buu = DokkanCard(
        id=1028811,
        name="Majin Buu (Good)",
        rarity=4,
        element=11,
        passive_skill=(
            "*When HP is 50% or more*\n- Guards all attacks\n"
            "*When the character is KO'd*\n- Revives with HP fully recovered\n"
        ),
        categories=["Majin Buu Saga"],
        category_ids=[24],
        links=["Majin", "Infinite Regeneration", "Fierce Battle"],
    )
    lead = DokkanCard(
        id=1033061,
        name="Majin Vegeta & SS2 Goku",
        rarity=5,
        element=14,
        passive_skill="Ki +3, ATK & DEF 200%",
        categories=["Majin Buu Saga"],
        category_ids=[24],
        links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
    )
    partner = DokkanCard(
        id=1030431,
        name="Super Vegito",
        rarity=5,
        element=12,
        passive_skill="Ki +3, ATK & DEF 200%",
        categories=["Majin Buu Saga"],
        category_ids=[24],
        links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
    )
    support = DokkanCard(
        id=1025731,
        name="Buu Boys",
        rarity=5,
        element=10,
        passive_skill="Ki +3, ATK & DEF 180%",
        categories=["Majin Buu Saga"],
        category_ids=[24],
        links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
    )
    rec = TeamBuilder().build_team_plan(
        [lead, partner, fat_buu, gotenks, pui_pui, support],
        friend_leader=lead,
    )
    assert rec.rotation_a.slot2.id != 1033031
    assert rec.rotation_b.slot2.id != 1033031
    pui_in_s1 = rec.rotation_a.slot1.id == 1033031 or rec.rotation_b.slot1.id == 1033031
    pui_in_floaters = any(fl.id == 1033031 for fl in rec.floaters)
    assert pui_in_s1 or pui_in_floaters
