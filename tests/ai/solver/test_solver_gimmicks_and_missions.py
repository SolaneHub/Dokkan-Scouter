"""Consolidated behavioral tests for boss gimmicks, EZA/enrichment, leader selection, pool rules, and team mechanics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient
from tests.harness.fake_http import FakeHTTPResponse, FakeHTTPTransport

from dokkan_scouter.ai.models.boss_models import BossEnemy, BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.parsers.dokkandb_parser import infer_eza_seza_flags, parse_card_from_dokkandb
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.team_builder import TeamBuilder
from dokkan_scouter.core.catalogs.boss_catalog import get_boss_stage
from dokkan_scouter.core.catalogs.syncer import enrich_card_data, parse_leader_spec
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient

_BOSS_FIXTURE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "boss_stages_fixture.json"


def _lead_spec(cat_id: int = 1, boost: int = 220) -> LeaderSkillSpec:
    return LeaderSkillSpec(
        main_category_ids=[cat_id],
        base_boost_pct=boost,
        hp_stat_pct=float(boost),
        atk_stat_pct=float(boost),
        def_stat_pct=float(boost),
    )


def _safe_sub(cid: int, *, cat_id: int = 1, element: int = 12, dr: int = 50) -> DokkanCard:
    return DokkanCard(
        id=cid,
        name=f"Safe Sub {cid}",
        rarity=5,
        element=element,
        card_class="Super",
        category_ids=[cat_id],
        categories=[f"Cat {cat_id}"],
        links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
        passive_skill=f"*Basic effect(s)*\n- ATK & DEF 250%\n- Guards all attacks\n- Damage reduction rate {dr}%\n",
    )


def _solve_evals(
    leader: DokkanCard,
    candidates: list[DokkanCard],
    boss: BossStage,
    *,
    cat_id: int = 1,
    dokkandb: Any = None,
) -> dict[int, Any]:
    fillers = [
        _safe_sub(990_000 + i, cat_id=cat_id, element=10 + (i % 5))
        for i in range(max(0, 6 - len(candidates)))
    ]
    res = DokkanConstraintSolver(dokkandb=dokkandb).solve(
        [leader, *candidates, *fillers], boss_stage=boss, forced_leader=leader
    )
    evals: dict[int, Any] = dict(res.sub_evaluations)
    for ev in res.shortlist:
        evals.setdefault(ev.card.id, ev)
    return evals


@pytest.mark.parametrize(
    ("stage_id", "expect_active_dr"),
    [("10101", True), ("20103", True), ("10103", False)],
    ids=["rz-broly-match", "smb-evo-ui-match", "rz-zamasu-no-match"],
)
def test_teq_god_goku_enemy_conditional_dr_across_bosses(
    stage_id: str, expect_active_dr: bool
) -> None:
    god_goku = DokkanCard(
        id=1016031,
        name="Super Saiyan God Goku",
        rarity=4,
        element=11,
        card_class="Super",
        category_ids=[17, 29],
        categories=["Pure Saiyans", "Movie Heroes"],
        passive_skill=(
            "*Basic effect(s)*\n- Ki +3\n- ATK & DEF 150%\n"
            '*When there is a "Movie Bosses" or "Pure Saiyans" Category enemy*\n'
            "- Damage reduction rate 77%\n"
        ),
        super_attack="Raises ATK & DEF for 1 turn",
    )
    leader = DokkanCard(
        id=1032881,
        name="SSJ4 Duo",
        rarity=5,
        element=12,
        category_ids=[17],
        leader_spec=_lead_spec(17, 200),
    )
    boss = get_boss_stage(stage_id, file_path=_BOSS_FIXTURE_PATH)
    ev = _solve_evals(leader, [god_goku], boss, cat_id=17)[1016031]

    if expect_active_dr:
        assert "77% DR" in ev.defensive_tier
        assert not any("Lethal Normal Attack Vulnerability" in p for p in ev.penalty_points)
    else:
        assert "77% DR" not in ev.defensive_tier
        assert any("Conditional Defense Inactive" in p for p in ev.penalty_points)
        assert ev.estimated_damage_taken > 1_000_000


def test_team_conditional_does_not_bypass_endgame_cancels_dodge_and_phase1_intro_guard() -> None:
    endgame = BossStage(
        stage_id=20103,
        event_id=203,
        stage_name="SMB UI & Evo Vegeta",
        event_name="Supreme Magnificent Battle",
        phases=[
            BossPhase(phase_index=1, element=12, atk=500_000),  # INT beats TEQ
            BossPhase(phase_index=2, element=10, atk=750_000),
            BossPhase(
                phase_index=3, element=11, atk=1_250_000, cancels_dodge=True, locks_slots=True
            ),
        ],
    )
    leader = DokkanCard(
        id=99001,
        name="Lead",
        rarity=5,
        element=12,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
    )
    naked_60_dodge = DokkanCard(
        id=1032921,
        name="UI + SSBE",
        element=14,
        rarity=5,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n- Great chance of evading enemy's attack\n"
            "*Before receiving an attack within the turn*\n- Damage reduction rate 60%"
        ),
    )
    teq_intro_guard = DokkanCard(
        id=1032261,
        name="SSJ4 Goku Mini TEQ",
        element=11,
        rarity=5,
        category_ids=[1],
        passive_skill=(
            "*Activates the Entrance Animation*\n- Guards all attacks for 5 turns\n"
            "*Basic effect(s)*\n- Damage reduction rate 44%"
        ),
    )
    evals = _solve_evals(leader, [naked_60_dodge, teq_intro_guard], endgame)
    assert evals[1032921].base_slot1_viable is False
    assert not any("Type Disadvantage in Phase 1" in p for p in evals[1032261].penalty_points)
    assert any("Phase 1 mitigated" in c for c in evals[1032261].counter_points)
    assert any("Guard Expiration" in p for p in evals[1032261].penalty_points)


def test_ui_ssbe_remains_0_pre_hit_dr_with_conditional_client_data() -> None:
    from dokkan_scouter.ai.combat.stats_engine import clear_profile_mem_cache

    ui_ssbe = DokkanCard(
        id=1032921,
        name="Goku (UI -Sign-) + SSBE Vegeta",
        rarity=5,
        element=14,
        category_ids=[17],
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 300%\n- Great chance of evading enemy's attack\n"
            "*Before receiving an attack within the turn*\n- Damage reduction rate 60%\n"
        ),
    )
    leader = DokkanCard(
        id=1032881,
        name="SSJ4 Duo",
        rarity=5,
        element=12,
        category_ids=[17],
        leader_spec=_lead_spec(17, 200),
    )
    rz_broly = get_boss_stage("10101", file_path=_BOSS_FIXTURE_PATH)

    class _CondDRClient(FakeDokkanDBClient):
        def get_card(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            if card_id == 1032921:
                return {
                    "id": 1032921,
                    "rarity": 5,
                    "element": 14,
                    "passive_skill_description": ui_ssbe.passive_skill,
                }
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
            return {"card_id": 1032921, "def_max": 10081} if card_id == 1032921 else None

        def get_card_calculator_passive(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            if card_id != 1032921:
                return None
            return {
                "variants": [
                    {
                        "rows": [
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 3,
                                "eff_value1": 300,
                                "eff_value2": 300,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 91,
                                "eff_value1": 70,
                                "causality_rows": [],
                            },
                            {
                                "exec_timing_type": 1,
                                "calc_option": 2,
                                "efficacy_type": 13,
                                "eff_value1": 40,
                                "causality_rows": [{"causality_type": 40}],
                            },
                        ]
                    }
                ]
            }

    clear_profile_mem_cache()
    try:
        evals = _solve_evals(leader, [ui_ssbe], rz_broly, cat_id=17, dokkandb=_CondDRClient())
    finally:
        clear_profile_mem_cache()
    assert "60% DR" not in evals[1032921].defensive_tier


def test_coercion_locks_slots_floats_brittle_unit_and_penalizes_it() -> None:
    broly_enemy = [
        BossEnemy(
            card_id=9628021,
            name="Super Saiyan Broly",
            card_class="Extreme",
            categories=["Movie Bosses", "Pure Saiyans"],
        )
    ]
    stage = BossStage(
        stage_id=17370765,
        event_id=1737,
        stage_name="Stage 76: Broly",
        event_name="Red Zone",
        phases=[
            BossPhase(
                phase_index=1,
                element=21,
                atk=900_000,
                estimated_sa_damage=3_150_000,
                bosses=broly_enemy,
            ),
            BossPhase(
                phase_index=2,
                element=24,
                atk=1_050_000,
                estimated_sa_damage=3_675_000,
                locks_slots=True,
                bosses=broly_enemy,
            ),
            BossPhase(
                phase_index=3,
                element=20,
                atk=1_250_000,
                estimated_sa_damage=4_375_000,
                bosses=broly_enemy,
            ),
            BossPhase(
                phase_index=4,
                element=22,
                atk=1_200_000,
                estimated_sa_damage=4_200_000,
                cancels_dodge=True,
                bosses=broly_enemy,
            ),
        ],
    )
    links = [
        "Super Saiyan",
        "Prepared for Battle",
        "Fused Fighter",
        "Kamehameha",
        "Fierce Battle",
        "Legendary Power",
    ]
    leader = DokkanCard(
        id=1032881,
        name="SSJ4 Duo",
        rarity=5,
        element=12,
        category_ids=[1],
        links=links,
        leader_spec=_lead_spec(1, 200),
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )
    beast = DokkanCard(
        id=1034341,
        name="Gohan (Beast)",
        rarity=5,
        element=11,
        category_ids=[1],
        links=["Prepared for Battle", "Shocking Speed", "Fierce Battle", "Legendary Power"],
        passive_skill="*Basic effect(s)*\n- Damage reduction rate 58%\n- Guards all attacks\n",
    )
    frieza_gogeta = DokkanCard(
        id=1031721,
        name="Golden Frieza + Gogeta",
        rarity=5,
        element=21,
        category_ids=[1],
        links=[
            "Super Saiyan",
            "Fused Fighter",
            "Shocking Speed",
            "Fierce Battle",
            "Legendary Power",
        ],
        passive_skill="*Basic effect(s)*\n- Damage reduction rate 70%\n- Guards all attacks for 5 turn(s) from the character's entry turn\n",
    )
    ssg_goku = DokkanCard(
        id=1016031,
        name="Super Saiyan God Goku",
        rarity=4,
        element=11,
        category_ids=[1],
        links=["Prepared for Battle", "Super Saiyan", "Fierce Battle"],
        passive_skill='*When there is a "Movie Bosses" or "Pure Saiyans" Category enemy*\n- Damage reduction rate 77%\n',
    )
    teq_gods = DokkanCard(
        id=1022381,
        name="SSG Goku & SSG Vegeta",
        rarity=5,
        element=11,
        category_ids=[1],
        links=links,
        passive_skill=(
            "*For 1 turn from the character's entry turn*\n- {passiveImg:once}Damage reduction rate 77%\n"
            "*For 7 turn(s) from the character's entry turn*\n- {passiveImg:once}Guards all attacks\n"
        ),
    )
    filler = _safe_sub(1022191, cat_id=1, element=11, dr=40)

    evals = _solve_evals(leader, [beast, frieza_gogeta, ssg_goku, teq_gods, filler], stage)
    assert any("Slot Lock Vulnerability" in p for p in evals[1022381].penalty_points)
    assert not any("Slot Lock Vulnerability" in p for p in evals[1031721].penalty_points)
    assert evals[1022381].base_slot1_viable is False
    assert "77% DR" in evals[1016031].defensive_tier
    assert not any("Slot Lock Vulnerability" in p for p in evals[1016031].penalty_points)

    rec = TeamBuilder().build_team_plan(
        [leader, beast, frieza_gogeta, ssg_goku, teq_gods, filler],
        boss_stage=stage,
        friend_leader=leader,
    )
    main_ids = {
        rec.rotation_a.slot1.id,
        rec.rotation_a.slot2.id,
        rec.rotation_b.slot1.id,
        rec.rotation_b.slot2.id,
    }
    assert 1022381 not in main_ids
    assert 1022381 in {c.id for c in rec.floaters}


def test_cancels_dodge_monotonicity_in_solve() -> None:
    leader = DokkanCard(
        id=99600,
        name="Lead",
        rarity=5,
        element=12,
        category_ids=[6],
        leader_spec=_lead_spec(6, 220),
    )
    no_dodge = DokkanCard(
        id=99601,
        name="Base Unit",
        rarity=5,
        element=11,
        category_ids=[6],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 200%\n- Damage reduction rate 30%\n",
        super_attack="Raises ATK & DEF for 1 turn",
    )
    with_dodge = DokkanCard(
        id=99602,
        name="Base Unit Dodge",
        rarity=5,
        element=11,
        category_ids=[6],
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 200%\n- Damage reduction rate 30%\n"
            "- Great chance of evading enemy's attack\n"
        ),
        super_attack="Raises ATK & DEF for 1 turn",
    )
    stage = BossStage(
        stage_id=17380123,
        event_id=1738,
        stage_name="SMB USS Stage 4",
        event_name="Supreme Magnificent Battle",
        phases=[
            BossPhase(
                phase_index=1,
                element=12,
                atk=1_100_000,
                estimated_sa_damage=3_360_000,
                cancels_dodge=True,
            )
        ],
    )
    evals = _solve_evals(leader, [no_dodge, with_dodge], stage, cat_id=6)
    assert evals[99602].score >= evals[99601].score


def test_glorio_multi_branch_leader_excludes_demonic_power_and_rejects_non_stat_leader() -> None:
    cats = [
        {"id": 93, "name": "Demonic Power"},
        {"id": 58, "name": "Battle of Wits"},
        {"id": 80, "name": "Accelerated Battle"},
        {"id": 25, "name": "Dragon Ball Seekers"},
    ]
    glorio_ls = (
        '"Demonic Power" Category \nKi +3 and HP, ATK & DEF +200%; \n'
        '"Battle of Wits" or "Accelerated Battle" Category \nKi +3 and HP, ATK & DEF +170%, \n'
        "plus an additional HP, ATK & DEF +30% \nfor characters who also belong to \n"
        'the "Dragon Ball Seekers" Category \n("Demonic Power" Category characters excluded)'
    )
    spec = parse_leader_spec(glorio_ls, categories_catalog=cats)
    assert 93 not in spec.extra_category_ids
    assert spec.extra_category_ids == [25]

    glorio = DokkanCard(id=1030641, name="Glorio", category_ids=[93, 25], leader_spec=spec)
    demonic_dbs = DokkanCard(id=101, name="Demon + DBS", category_ids=[93, 25])
    wits_only = DokkanCard(id=102, name="Wits Only", category_ids=[58])
    wits_dbs = DokkanCard(id=103, name="Wits + DBS", category_ids=[58, 25])
    boss = BossStage(
        stage_id=1,
        event_id=1,
        stage_name="Test",
        event_name="Test",
        phases=[BossPhase(phase_index=1, element=20)],
    )
    evals = _solve_evals(glorio, [demonic_dbs, wits_only, wits_dbs], boss, cat_id=93)
    assert evals[101].lead_boost_pct == 200.0
    assert evals[102].lead_boost_pct == 170.0
    assert evals[103].lead_boost_pct == 200.0

    non_stat = parse_leader_spec(
        "Recovers 5555 HP per Ki Sphere of character's Type obtained", categories_catalog=[]
    )
    assert non_stat.base_boost_pct == 0
    assert non_stat.main_category_ids == []


def test_leader_selection_avoids_suicidal_s1_false_and_negative_sub_leaders() -> None:
    boss = BossStage(
        stage_id=10103,
        event_id=103,
        stage_name="Fusion Zamasu",
        event_name="Red Zone",
        phases=[
            BossPhase(phase_index=1, element=22, has_aoe=True, atk=550_000),
            BossPhase(phase_index=2, element=24, locks_slots=True, atk=900_000),
        ],
    )
    suicidal_lead = DokkanCard(
        id=1030641,
        name="Squishy Dodge Lead",
        element=14,
        category_ids=[93],
        passive_skill="Great chance of evading enemy's attack",
        leader_spec=_lead_spec(93, 200),
    )
    tank_lead = DokkanCard(
        id=1034341,
        name="Tanky Guard Lead",
        element=11,
        category_ids=[93],
        passive_skill="Guards all attacks; reduces damage received by 60%",
        leader_spec=_lead_spec(93, 200),
    )
    res1 = DokkanConstraintSolver().solve(
        [suicidal_lead, tank_lead, *[_safe_sub(7000 + i, cat_id=93) for i in range(5)]],
        boss_stage=boss,
    )
    assert res1.leader.id == 1034341

    # Solid 6+1 team beats high self-EV leader saddled with fragile subs
    lead_a = DokkanCard(
        id=99501,
        name="Selfish Lead A",
        rarity=5,
        element=11,
        category_ids=[101],
        leader_spec=_lead_spec(101, 220),
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 50%\n",
    )
    lead_b = DokkanCard(
        id=99502,
        name="Team Lead B",
        rarity=5,
        element=13,
        category_ids=[102],
        leader_spec=_lead_spec(102, 220),
        passive_skill="*Basic effect(s)*\n- Guards all attacks\n- Damage reduction rate 40%\n",
    )
    good_a = [_safe_sub(99510 + i, cat_id=101, dr=40) for i in range(2)]
    bad_a = [
        DokkanCard(
            id=99520 + i,
            name=f"Bad A {i}",
            rarity=4,
            element=14,
            category_ids=[101],
            passive_skill="ATK & DEF 50%",
        )
        for i in range(3)
    ]
    good_b = [_safe_sub(99530 + i, cat_id=102, dr=50) for i in range(5)]
    res2 = DokkanConstraintSolver().solve(
        [lead_a, lead_b, *good_a, *bad_a, *good_b], boss_stage=boss
    )
    assert res2.leader.id == 99502

    # Symmetric 220% team-conditional Slot 1 leader beats asymmetric 200% domain leader + 220% friend
    broly = DokkanCard(
        id=902,
        name="Tank Broly",
        element=22,
        card_class="Extreme",
        rarity=5,
        categories=["Movie Bosses"],
        category_ids=[16],
        links=["Shocking Speed", "Fierce Battle", "Legendary Power"],
        passive_skill="*Basic effect(s)*\n- ATK & DEF 250%\n- Guards all attacks\n- Damage reduction rate 60%",
        active_skill_effect='Creates the Domain "Volcano" for 4 turns',
        leader_spec=_lead_spec(16, 200),
    )
    cond_lead_220 = DokkanCard(
        id=950,
        name="MV + SSJ2 Goku",
        element=24,
        card_class="Extreme",
        rarity=5,
        categories=["Movie Bosses"],
        category_ids=[16],
        links=["Shocking Speed", "Fierce Battle", "Legendary Power"],
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 200%\n- Guards all attacks\n- Damage reduction rate 18%\n"
            "*3 or more Ki Spheres obtained, or when 3 or more Extreme Class allies are on the team*\n- Damage reduction rate 36%"
        ),
        leader_spec=_lead_spec(16, 220),
    )
    ext_subs = [
        DokkanCard(
            id=910 + i,
            name=f"Boss Sub {i}",
            element=24,
            card_class="Extreme",
            rarity=5,
            categories=["Movie Bosses"],
            category_ids=[16],
            links=["Fear and Faith", "Fierce Battle"],
            passive_skill="*Basic effect(s)*\n- ATK & DEF 220%\n- Guards all attacks\n- Damage reduction rate 50%",
        )
        for i in range(4)
    ]
    pool = [broly, cond_lead_220, *ext_subs]
    res3 = DokkanConstraintSolver().solve(pool, boss_stage=boss, friend_pool=pool)
    assert res3.leader.id == 950
    assert res3.effective_friend_leader.id == 950


def test_passive_hallucinations_and_domain_only_guard_never_qualify_as_god_tank() -> None:
    lead = DokkanCard(
        id=1032881,
        name="SSJ4 Duo",
        rarity=5,
        element=12,
        category_ids=[1],
        leader_spec=_lead_spec(1, 220),
    )
    saibaiman = DokkanCard(
        id=1034391,
        name="Saibaiman",
        element=23,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n"
            '- Chance of performing a critical hit 50% and guards all attacks for allies whose names include "Saibaiman"\n'
            "*When facing 3 or less enemies*\n"
            '- ATK & DEF 181%, chance of evading enemy\'s attack 70% and damage reduction rate 50% for "Saibaiman" when receiving an attack'
        ),
    )
    int_broly = DokkanCard(
        id=1029441,
        name="LSSJ Broly",
        rarity=5,
        element=22,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n- ATK & DEF 260%\n- Damage reduction rate 60%\n"
            '*When the Domain "Molten Lava of Natade Village" is active*\n- Guards all attacks\n'
        ),
    )
    boss = BossStage(
        stage_id=10101,
        event_id=101,
        stage_name="Broly",
        event_name="Red Zone",
        phases=[BossPhase(phase_index=1, element=20, atk=900_000, estimated_sa_damage=2_500_000)],
    )
    evals = _solve_evals(lead, [saibaiman, int_broly], boss)
    assert "God Tank" not in evals[1034391].defensive_tier
    assert evals[1034391].guard_type == "none"
    assert "God Tank" not in evals[1029441].defensive_tier
    assert evals[1029441].guard_type != "passive_guard"
    assert evals[1029441].base_slot1_viable is False


def test_reversible_exchange_switch_form_and_disjunctive_unlock_lower_damage() -> None:
    lead = DokkanCard(
        id=999301,
        name="RoG Lead",
        element=11,
        card_class="Super",
        categories=["Realm of Gods"],
        category_ids=[8],
        leader_spec=_lead_spec(8, 200),
    )
    rev_late = DokkanCard(
        id=999302,
        name="Rev Base + Switch",
        element=12,
        card_class="Super",
        categories=["Realm of Gods"],
        category_ids=[8],
        passive_skill="Reversible Exchange",
        base_form=CardForm(
            form_id=999302,
            form_index=0,
            form_name="Rev Base",
            element=12,
            passive_tags=PassiveTags(permanent_dr_percent=0, has_guard=False),
        ),
        transformations=[
            CardForm(
                form_id=999303,
                form_index=1,
                form_name="Rev Switch",
                element=12,
                min_turn=6,
                passive_tags=PassiveTags(permanent_dr_percent=70, has_guard=True),
            )
        ],
    )
    boss = BossStage(
        stage_id=1,
        event_id=1,
        stage_name="4-Phase",
        event_name="Red Zone",
        phases=[
            BossPhase(phase_index=1, element=4, estimated_sa_damage=1_000_000),
            BossPhase(phase_index=2, element=4, estimated_sa_damage=1_000_000),
            BossPhase(phase_index=3, element=4, estimated_sa_damage=3_000_000),
            BossPhase(phase_index=4, element=4, estimated_sa_damage=3_000_000),
        ],
    )
    evals = _solve_evals(lead, [rev_late], boss, cat_id=8)
    assert evals[999302].estimated_damage_taken < 1_500_000


@pytest.mark.parametrize(
    ("rarity", "step", "expected_eza", "expected_seza"),
    [
        (4, 7, True, False),
        (4, 8, True, True),
        (5, 3, True, False),
        (5, 4, True, True),
    ],
    ids=["ur-eza", "ur-seza", "lr-eza", "lr-seza"],
)
def test_eza_seza_step_classification(
    rarity: int, step: int, expected_eza: bool, expected_seza: bool
) -> None:
    raw = {
        "id": 1016031,
        "rarity": rarity,
        "step": step,
        "step_pre": step - 1,
        "eza_leader_skill": "Category +170%",
        "eza_leader_skill_set_id_pre": 1016031,
        "eza_passive_skill_description": "DR 77%",
        "eza_passive_skill_description_pre": "ATK 100%",
    }
    has_eza, has_seza = infer_eza_seza_flags(raw)
    assert has_eza is expected_eza
    assert has_seza is expected_seza


def test_dokkandb_enrichment_stage_parsing_and_item_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = DokkanDBClient(cache_dir=str(tmp_path))
    sample_api_card = {
        "id": 1016031,
        "name": "Super Saiyan God Goku",
        "rarity": 4,
        "element": 11,
        "category_names": ["Pure Saiyans"],
        "category_ids": [17],
        "link_ids": [1],
        "eza_leader_skill": "Super TEQ +130%",
        "eza_passive_skill_description": "DR 77%",
        "special_descriptions": ["Causes supreme damage"],
        "special_descriptions_eza": ["Raises DEF for 1 turn and causes supreme damage"],
    }
    stage_payload = [
        {
            "id": 17370765,
            "name": "Ultimate Red Zone",
            "quest_name": "Pure Saiyans Edition Stage 6",
            "difficulty": 5,
            "enemy_info": {
                "battles": [
                    {
                        "rounds": [
                            {
                                "round_no": 1,
                                "enemies": [
                                    {
                                        "card_id": 9116001,
                                        "hp": 25_000_000,
                                        "attack": 850_000,
                                        "defence": 100_000,
                                        "enemy_skill_ids": [19420],
                                    }
                                ],
                            }
                        ]
                    }
                ]
            },
        }
    ]
    transport = (
        FakeHTTPTransport()
        .add_route("card?code=1016031", FakeHTTPResponse(json_data=[sample_api_card]))
        .add_route("links", FakeHTTPResponse(json_data=[{"id": 1, "name": "Super Saiyan"}]))
        .add_route(
            "event-stats?code=1737&code2=17370765", FakeHTTPResponse(json_data=stage_payload)
        )
        .add_route(
            "cards-by-ids?ids=",
            FakeHTTPResponse(json_data=[{"id": 9116001, "name": "Broly", "element": 23}]),
        )
        .add_route(
            "card?code=9116001",
            FakeHTTPResponse(
                json_data=[
                    {
                        "id": 9116001,
                        "special_descriptions": ["Causes immense damage to all enemies"],
                    }
                ]
            ),
        )
        .add_route(
            "enemy-skills-by-ids?ids=",
            FakeHTTPResponse(
                json_data=[
                    {"id": 19420, "name": "Guaranteed Hit", "description": "Disables Evasion"}
                ]
            ),
        )
    )
    with transport.patch_requests(monkeypatch):
        enriched = enrich_card_data(client, {"id": 1016031, "is_eza": True})
    assert enriched["super_attack"] == "Raises DEF for 1 turn and causes supreme damage"

    # Transformation stub hydration
    raw_merged = {
        "id": 1031721,
        "name": "Golden Frieza + Gogeta",
        "rarity": 5,
        "element": 21,
        "passive_skill_description": "*Basic effect(s)*\n- Damage reduction rate 70%",
        "link_names": ["Shocking Speed", "Fierce Battle", "Legendary Power"],
        "link_ids": [60, 109, 125],
        "transformation_ids": [4031731],
        "transformation_data": [
            {
                "id": 4031731,
                "name": "Gogeta + Golden Frieza",
                "rarity": 5,
                "element": 21,
                "link_ids": [60, 97, 109],
            }
        ],
    }
    detail = {
        "id": 4031731,
        "name": "Gogeta + Golden Frieza",
        "passive_skill_description": "*Basic effect(s)*\n- High chance of evading enemy's attack\n",
        "link_skill_name_1": "Shocking Speed",
        "link_skill_name_2": "Prepared for Battle",
        "link_skill_name_3": "Fierce Battle",
    }
    parsed = parse_card_from_dokkandb(
        DokkanCard, raw_merged, cached_detail_loader=lambda fid: detail if fid == 4031731 else None
    )
    assert len(parsed.transformations) == 1
    assert "Prepared for Battle" in parsed.transformations[0].links
    assert parsed.transformations[0].passive_tags.dodge_chance_percent == 50

    # Stage AoE + cancels_dodge + high-diff multiplier
    with transport.patch_requests(monkeypatch):
        info = client.get_stage_boss_info(1737, 17370765, force_refresh=True)
    assert info is not None
    phase = BossStage.from_dokkandb(info).phases[0]
    assert phase.estimated_sa_damage == int(850_000 * 3.5)
    assert phase.has_aoe is True
    assert phase.cancels_dodge is True

    # Item slots reflected through TeamBuilder.build_team_plan
    smb = BossStage.from_dokkandb(
        {"stage_id": 17380143, "event_id": 1738, "event_name": "Supreme Magnificent Battle"}
    )
    sbr = BossStage.from_dokkandb({"stage_id": 2, "event_id": 2, "event_name": "Super Battle Road"})
    team = [_safe_sub(9500 + i) for i in range(6)]
    rec_smb = TeamBuilder().build_team_plan(team, boss_stage=smb)
    rec_sbr = TeamBuilder().build_team_plan(team, boss_stage=sbr)
    assert rec_smb.recommended_items == ["Whis"]
    assert len(rec_sbr.recommended_items) == 4


def test_team_wants_orb_support_boosts_orb_changer_without_stage_flag() -> None:
    """Team containing orb-DEF or orb-heal units prefers an orb changer via +12.0 synergy bonus."""
    from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver

    leader = DokkanCard(
        id=9601,
        name="Orb Leader",
        rarity=5,
        element=10,
        category_ids=[1],
        leader_spec=LeaderSkillSpec(main_category_ids=[1], base_boost_pct=200.0),
        passive_skill="ATK & DEF +200%; ATK & DEF +15% per Ki Sphere obtained",
    )
    plain_sub = DokkanCard(
        id=9602,
        name="Plain Sub",
        rarity=5,
        element=11,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF +200%\n"
            "- Guards all attacks\n"
            "- Damage reduction rate 50%"
        ),
    )
    orb_changer = DokkanCard(
        id=9603,
        name="Orb Changer Sub",
        rarity=5,
        element=12,
        category_ids=[1],
        passive_skill=(
            "*Basic effect(s)*\n"
            "- ATK & DEF +200%\n"
            "- Guards all attacks\n"
            "- Damage reduction rate 50%\n"
            "- Changes STR Ki Spheres to Rainbow Ki Spheres"
        ),
    )
    fillers = [
        DokkanCard(
            id=9610 + i,
            name=f"Filler Sub {i}",
            rarity=4,
            element=13,
            category_ids=[1],
            passive_skill="*Basic effect(s)*\n- ATK & DEF +100%",
        )
        for i in range(3)
    ]
    solver = DokkanConstraintSolver()
    res = solver.solve(
        candidate_pool=[leader, plain_sub, orb_changer, *fillers],
        boss_stage=None,
        forced_leader=leader,
    )
    team_ids = [c.id for c in res.team_cards]
    assert team_ids[0] == leader.id
    assert team_ids.index(orb_changer.id) < team_ids.index(plain_sub.id)
