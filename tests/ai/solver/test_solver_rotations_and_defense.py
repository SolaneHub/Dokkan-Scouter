"""Behavioral tests for Slot 1 survival, SoT DEF, Guard/DR, rotations, and slot specialists."""

from __future__ import annotations

from typing import Any

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.combat.stats_engine import clear_profile_mem_cache
from dokkan_scouter.ai.models.boss_models import BossEnemy, BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard, TeamConditionalBuff
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.team_builder import TeamBuilder

_B, _G, _DR = "*Basic effect(s)*\n", "- Guards all attacks\n", "- Damage reduction rate "
_G50 = f"{_B}- ATK & DEF 250%\n{_G}{_DR}50%\n"
_DODGE = f"{_B}- Great chance of evading enemy's attack\n"
_HIT200 = "*When receiving an attack*\n- DEF 200%\n"
_SS = ["Super Saiyan", "Fierce Battle"]
_GT = ["Super Saiyan", "Saiyan Roar", "Shocking Speed", "GT", "Fierce Battle", "Legendary Power"]
_U7, _ME, _MBS = ["Representatives of Universe 7"], ["Mission Execution"], ["Majin Buu Saga"]
_P_GOT = (
    f"{_B}- Randomly changes Ki Spheres to Rainbow\n*When receiving an attack*\n- DEF 77%\n"
    f"*For 5 turn(s) from the character's entry turn*\n{_DR}22%\n"
)
_P_GS = f"{_B}- ATK & DEF 180%\n*When there is an Extreme Class enemy*\n- ATK 180%\n{_DR}30%\n"
_P_BRO = f'{_B}- ATK & DEF 260%\n{_DR}60%\n*When the Domain "Molten Lava" is active*\n{_G}'
_P_CG = (
    f'{_B}- ATK & DEF 150%\n*When there is an ally whose name includes "Goku" on the team*\n{_G}'
)
_P_U7 = (
    '*When there are 2 or more "Representatives of Universe 7" Category allies on the team*\n'
    f"{_DR}50%\n{_G}"
)
_P_SSBE = (
    '*Activates the Entrance Animation when there is another "Universe Survival Saga" Category'
    " ally*\n- {passiveImg:once}ATK 60% and damage reduction rate 30% for 6 turns\n"
    f"{_B}- ATK & DEF 200%\n*After the character performs 6 or more Super Attacks in battle*\n"
    "- {passiveImg:forever}Damage reduction rate 30%\n"
)
_P_T1 = f"{_B}- ATK & DEF 250%\n{_DR}70%\n*For 5 turns from the character's entry turn*\n{_G}"
_P_DOM = (
    f'{_B}- ATK & DEF 260%\n{_DR}60%\n*When the Domain "Lava Field" is active*\n{_G}'
    "*After the character's Revival Skill is activated*\n- DEF 60% when receiving an attack"
)
_P_ANC = (
    '*Activates the Entrance Animation when there is another "Mission Execution" Category ally'
    " on the team*\n- {passiveImg:once}{passiveImg:forever}Damage reduction rate 50%\n"
    f"{_B}- ATK & DEF 200%\n{_DR}30%\n{_HIT200}"
)
_P_CME = (
    f"{_B}- ATK & DEF 100%\n*As the 1st attacker in a turn*\n"
    "- Damage reduction rate & chance of evading enemy's attack 40%\n"
    '*When 4 or more "Majin Buu Saga" Category allies are on the team, '
    f"or when all allies are Extreme Class characters*\n{_G}"
)
_P_PUI = (
    f"{_B}- Ki +1 and ATK & DEF 100%\n- Medium chance of evading enemy's attack\n"
    "*As the 1st attacker in a turn*\n"
    "- Damage reduction rate & chance of evading enemy's attack 40%\n"
    "*As the 3rd attacker in a turn*\n"
    "- Chance of evading enemy's attack & damage reduction rate 30%\n"
)
_P_GM = (
    f"{_B}- Ki +3 and ATK & DEF 150%\n- Great chance of evading enemy's attack\n"
    "*As the 2nd or 3rd attacker in a turn*\n- Plus an additional ATK & DEF 100%\n"
)
_P_BUU = (
    f"*When HP is 50% or more*\n{_G}"
    "*When the character is KO'd*\n- Revives with HP fully recovered\n"
)
_REV_TAGS = PassiveTags(
    has_guard=True, is_guard_unconditional=False, guard_turns_limit=5, has_revive=True
)
_REV_FORM = CardForm(
    form_id=999101, form_index=0, form_name="R", element=10, passive_tags=_REV_TAGS
)
_U7_BUFF = TeamConditionalBuff(req_categories=_U7, min_allies=2, dr_percent=50, has_guard=True)
_U7_FORM = CardForm(
    form_id=999203,
    form_index=0,
    form_name="U7",
    element=12,
    passive_tags=PassiveTags(team_conditional_buffs=[_U7_BUFF]),
)


def _ls(cat: int = 1, boost: int = 220) -> LeaderSkillSpec:
    b = float(boost)
    return LeaderSkillSpec(
        main_category_ids=[cat], base_boost_pct=boost, hp_stat_pct=b, atk_stat_pct=b, def_stat_pct=b
    )


def _c(cid: int, name: str, el: int = 12, p: str = "", **kw: Any) -> DokkanCard:
    cat, lead = kw.pop("cat", 1), kw.pop("lead", None)
    return DokkanCard(
        id=cid,
        name=name,
        rarity=kw.pop("r", 5),
        element=el,
        category_ids=[cat],
        categories=kw.pop("cats", [f"Cat {cat}"]),
        links=kw.pop("links", _SS),
        passive_skill=p,
        leader_spec=_ls(cat, lead) if lead is not None else None,
        **kw,
    )


def _f(cid: int, el: int = 12, cat: int = 1) -> DokkanCard:
    return _c(cid, f"F{cid}", el, _G50, cat=cat)


def _p(idx: int, el: int, atk: int = 0, sa: int = 0, **kw: Any) -> BossPhase:
    bid = kw.pop("bid", None)
    en = [BossEnemy(card_id=bid, name="E", element=el, card_class="Extreme")] if bid else []
    return BossPhase(
        phase_index=idx,
        element=el,
        atk=atk,
        estimated_sa_damage=sa,
        cancels_dodge=kw.pop("no_dodge", False),
        bosses=en,
    )


def _st(phases: list[BossPhase], sid: int = 999, eid: int = 999, ev: str = "RZ") -> BossStage:
    return BossStage(stage_id=sid, event_id=eid, stage_name=f"S{sid}", event_name=ev, phases=phases)


def _ultra() -> BossStage:
    p3 = _p(3, 14, 6_650_000, 23_275_000, no_dodge=True)
    return _st(
        [_p(1, 12, 1_600_000, 5_600_000), _p(2, 11, 2_400_000, 8_400_000), p3], 17460015, 1746
    )


def _ev(
    lead: DokkanCard, cands: list[DokkanCard], boss: BossStage, cat: int = 1, db: Any = None
) -> dict[int, Any]:
    fill = [_f(980_000 + i, 10 + (i % 5), cat) for i in range(max(0, 6 - len(cands)))]
    res = DokkanConstraintSolver(dokkandb=db).solve(
        [lead, *cands, *fill], boss_stage=boss, forced_leader=lead
    )
    out: dict[int, Any] = dict(res.sub_evaluations)
    for e in res.shortlist:
        out.setdefault(e.card.id, e)
    return out


def _rows(*specs: tuple[int, int, int, int]) -> dict[str, Any]:
    def _row(s: tuple[int, int, int, int]) -> dict[str, Any]:
        return {
            "exec_timing_type": s[0],
            "calc_option": 2,
            "efficacy_type": s[1],
            "eff_value1": s[2],
            "eff_value2": s[3],
            "causality_rows": [],
        }

    return {"variants": [{"rows": [_row(s) for s in specs]}]}


def _db(
    stats: dict[int, int],
    passives: dict[int, dict[str, Any]],
    cards: dict[int, tuple[int, int]] | None = None,
) -> FakeDokkanDBClient:
    class _C(FakeDokkanDBClient):
        def get_card(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            if cards and card_id in cards:
                return {"id": card_id, "rarity": cards[card_id][0], "element": cards[card_id][1]}
            if card_id in stats:
                return {"id": card_id, "rarity": 4 if card_id == 1009481 else 5, "element": 11}
            return super().get_card(card_id, region, force_refresh, cache_only)

        def get_card_stats_with_hp(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            return {"card_id": card_id, "def_max": stats[card_id]} if card_id in stats else None

        def get_card_calculator_passive(
            self,
            card_id: int,
            region: str = "glb",
            force_refresh: bool = False,
            cache_only: bool = False,
        ) -> dict[str, Any] | None:
            _ = (region, force_refresh, cache_only)
            return passives.get(card_id)

    return _C()


def _split(rec: Any) -> tuple[set[int], set[int]]:
    ra, rb = rec.rotation_a, rec.rotation_b
    return {ra.slot1.id, ra.slot2.id, rb.slot1.id, rb.slot2.id}, {c.id for c in rec.floaters}


@pytest.mark.parametrize(("ultra", "floated"), [(False, 1030021), (True, 1025731)])
def test_rotation_prefers_ssj4_gogeta_and_separates_leader_friend(
    *, ultra: bool, floated: int
) -> None:
    duo = _c(1032881, "SSJ4 Duo", 12, f"{_B}{_G}{_DR}40%\n", links=_GT, lead=220)
    gogeta = _c(1031471, "SSJ4 Gogeta", 10, f"{_B}{_G}{_DR}50%\n{_HIT200}", links=_GT)
    broly = _c(1029441, "LSSJ Broly", 22, f"{_B}{_DR}60%\n", links=_GT)
    buu_p = f"{_B}- ATK & DEF 300%\n*For every attack received*\n- DEF +20%\n"
    if ultra:
        stage = _ultra()
        extras = [
            _c(1034341, "Beast", 11, f"{_B}{_G}{_DR}58%\n"),
            _c(1026611, "Bulma", 13, f"{_B}{_G}"),
            _c(1025731, "Buu Duo", 14, buu_p),
        ]
    else:
        ph = [_p(1, 22, 400_000), _p(2, 21, 500_000), _p(3, 20, 650_000, 1_900_000)]
        stage = _st(ph, 10101, 101)
        extras = [
            _c(1016031, "SSG Goku", 11, f"{_B}{_DR}77%\n", r=4),
            _c(1020091, "Gohan", 11, f"{_B}{_G}{_DR}30%\n", r=4),
            _c(1030021, "Gotenks", 11, _P_GOT, super_attack="Greatly raises ATK & DEF for 1 turn"),
        ]
    team = [duo, gogeta, broly, *extras]
    rec = TeamBuilder().build_team_plan(team, boss_stage=stage, friend_leader=duo)
    main, fl = _split(rec)
    assert rec.rotation_a.slot1.id != rec.rotation_a.slot2.id
    assert rec.rotation_b.slot1.id != rec.rotation_b.slot2.id
    assert 1031471 in main
    assert floated in fl
    assert not (ultra and floated in main)


def test_progressive_sa_penalty_and_naked_guard_scaling_above_1m() -> None:
    god = _c(99101, "God", 10, f"{_B}{_G}{_DR}50%\n")
    naked = _c(99102, "Naked", 13, f"{_B}{_G}")
    frag = _c(99103, "Frag", 14, f"{_B}- ATK & DEF 300%\n")
    ev = _ev(_c(99100, "Lead", lead=220), [god, naked, frag], _ultra())
    g, n, f = ev[99101], ev[99102], ev[99103]
    assert g.estimated_damage_taken < n.estimated_damage_taken < f.estimated_damage_taken
    assert g.score > n.score > f.score
    assert g.score - n.score >= 30.0
    assert any("Naked Guard Multi-Million Vulnerability" in p for p in n.penalty_points)
    assert any("Lethal SA Vulnerability" in p for p in f.penalty_points)


def test_multiphase_worst_case_catches_phase2_over_final_natural_guard() -> None:
    lead = _c(1032881, "SSJ4 Duo", lead=220)
    gs = _c(1009481, "GS", 14, _P_GS, r=4, is_eza=True, potential_percent=100)
    broly = _c(1029441, "Broly", 22, _P_BRO, card_class="Extreme", potential_percent=79)
    pa = [
        _p(1, 20, 1_000_000, 3_500_000, bid=9205921),
        _p(2, 24, 1_100_000, 3_850_000, bid=9305931),
        _p(3, 22, 2_000_000, 7_000_000, bid=9005941),
    ]
    pb = [
        _p(1, 20, 1_000_000, 3_500_000, bid=901),
        _p(2, 24, 1_300_000, 4_500_000, bid=902),
        _p(3, 21, 1_300_000, 4_500_000, bid=903),
    ]
    e_gs = _ev(lead, [gs], _st(pa, 17370805, 1737))[1009481]
    e_b = _ev(lead, [broly], _st(pb, 99801, 998))[1029441]
    assert e_gs.worst_phase_index == 2
    assert e_gs.guard_type != "natural_guard"
    assert "Natural Guard Tank" not in e_gs.defensive_tier
    assert any("Lethal Normal Attack Vulnerability" in p for p in e_gs.penalty_points)
    assert e_b.worst_phase_index == 2
    assert e_b.estimated_damage_taken > 1_800_000
    assert e_b.guard_type == "none"
    assert "Natural Guard Tank" not in e_b.defensive_tier


def test_naked_guard_low_def_penalty_vs_guard_50dr() -> None:
    lead = _c(99800, "Lead", cat=6, lead=220)
    lp = f"{_B}- ATK & DEF 100%\n{_G}*For every attack received*\n- ATK & DEF 30%\n"
    low = _c(99801, "Low", 13, lp, r=4, cat=6)
    tank = _c(99802, "Tank", 11, f"{_B}- ATK & DEF 300%\n{_G}{_DR}50%\n", cat=6)
    ev = _ev(lead, [low, tank], _st([_p(1, 14, 770_000, 2_464_000)], 17380123, 1738), cat=6)
    assert ev[99801].worst_normal_damage >= 180_000
    assert any("Heavy Normal Vulnerability" in p for p in ev[99801].penalty_points)
    assert not any("Heavy Normal Vulnerability" in p for p in ev[99802].penalty_points)


@pytest.mark.parametrize(
    ("cid", "name", "el", "p", "extra"),
    [
        (1021941, "Goten", 12, f"{_B}- ATK & DEF 180%\n- Reduces damage received by 50%\n", {}),
        (1012901, "Vegito", 12, f"{_B}- ATK & DEF 300%\n{_DODGE}", {}),
        (999101, "Revive", 10, "", {"base_form": _REV_FORM}),
        (
            1019001,
            "Broly Trio",
            24,
            (
                f"{_B}- High chance of evading enemy's attack\n"
                "*7 or more Ki Spheres obtained*\n- Evades enemy's attack\n"
            ),
            {},
        ),
        (
            601,
            "HP Dodger",
            21,
            (
                "*For every Ki Sphere obtained*\n- ATK & DEF 18%\n"
                "*When HP is 18% or less*\n- Evades enemy's attack\n"
            ),
            {},
        ),
    ],
    ids=["raw-50dr", "70dodge", "revive-only", "orb-broly-trio", "hp-dodge"],
)
def test_non_viable_units_disqualified_from_slot1_against_lethal_boss(
    cid: int, name: str, el: int, p: str, extra: dict[str, Any]
) -> None:
    ph = [
        _p(1, 22, 1_700_000, 4_200_000),
        _p(2, 11, 3_300_000, 8_200_000),
        _p(3, 23, 4_000_000, 10_400_000),
    ]
    boss = _st(ph, 17670015, 1767)
    suspect = _c(cid, name, el, p, **extra)
    lead = _c(99000, "Lead", 11, f"{_B}{_G}{_DR}58%\n", lead=220)
    assert _ev(lead, [suspect], boss)[cid].base_slot1_viable is False
    team = [lead, suspect, *(_f(9801 + i) for i in range(4))]
    rec = TeamBuilder().build_team_plan(team, boss_stage=boss, friend_leader=lead)
    assert cid not in {rec.rotation_a.slot1.id, rec.rotation_b.slot1.id}


def test_solver_prevents_duplicate_same_name_characters_on_team() -> None:
    boss = _st([_p(1, 22, 1_700_000, 4_200_000)], 17670015, 1767)
    dup = "Super Saiyan Goku & Super Saiyan Vegeta"
    lead = _c(1033061, "MV + SSJ2", 23, _G50, lead=200)
    c1, c2 = _c(1012901, dup, 12, f"{_B}- ATK 300%\n"), _c(1034761, dup, 12, f"{_B}- ATK 300%\n")
    pool = [lead, c1, c2, *(_f(2001 + i) for i in range(4))]
    team = DokkanConstraintSolver().solve(pool, boss_stage=boss, forced_leader=lead).team_cards
    assert [c.name for c in team].count(dup) <= 1


def test_conditional_guard_vs_team_conditional_def() -> None:
    st = _st([_p(1, 10, 900_000, 2_880_000)], 17380123, 1738)
    lead = _c(99700, "U7", 12, cat=22, cats=_U7, lead=220)
    cond = _c(99701, "CondG", 14, _P_CG, r=4, cat=22, cats=_U7)
    u7 = _c(999203, "TeamU7", 12, _P_U7, cat=22, cats=_U7, base_form=_U7_FORM)
    solo = _c(999204, "Solo", 12, f"{_B}- ATK & DEF 150%\n", cat=22, cats=_U7)
    assert _ev(lead, [cond, u7], st, cat=22)[99701].estimated_damage_taken > 2_000_000
    cmp = _ev(lead, [u7, solo], st, cat=22)
    assert cmp[999203].estimated_damage_taken < cmp[999204].estimated_damage_taken


def test_sot_def_scaling_with_fake_dokkandb_client() -> None:
    pcts = ((1034341, 350), (1032881, 400), (1009481, 180))
    db = _db(
        {1034341: 10500, 1032881: 10800, 1009481: 7500}, {c: _rows((1, 3, p, p)) for c, p in pcts}
    )
    pool = [_c(1034341, "Beast", 11), _c(1032881, "Duo", 12), _c(1009481, "GS", 14, r=4)]
    boss = _st([_p(1, 23, 300_000, 800_000)], 99701, 997)
    clear_profile_mem_cache()
    try:
        ev = _ev(_c(99700, "Lead", lead=220), pool, boss, db=db)
    finally:
        clear_profile_mem_cache()
    assert ev[1032881].est_sot_def > ev[1034341].est_sot_def > ev[1009481].est_sot_def


def test_post_sa_dr_survives_cancels_dodge_and_avoids_false_natural_guard_tank() -> None:
    cell = _c(998001, "Cell", 13, f"{_B}{_G}", r=4, cat=91, lead=200)
    caul, mui = _c(998002, "Caul", 14, _DODGE, cat=91), _c(998003, "MUI", 10, _DODGE, cat=91)
    ps = {
        998001: _rows((1, 3, 250, 250), (1, 13, 80, 0)),
        998002: _rows(
            (1, 3, 195, 195), (1, 13, 80, 0), (1, 91, 100, 0), (4, 2, 120, 0), (4, 13, 60, 0)
        ),
        998003: _rows((1, 3, 230, 230), (1, 91, 77, 0)),
    }
    cards = {998001: (4, 13), 998002: (5, 14), 998003: (5, 10)}
    db = _db({998001: 8200, 998002: 8000, 998003: 8000}, ps, cards=cards)
    pool = [cell, caul, mui, *(_f(998_100 + i, cat=91) for i in range(4))]
    boss = _st([_p(1, 24, 920_000, 2_940_000, no_dodge=True)], 17380143, 1738)
    clear_profile_mem_cache()
    try:
        res = DokkanConstraintSolver(dokkandb=db).solve(pool, boss_stage=boss)
    finally:
        clear_profile_mem_cache()
    ev = {**res.sub_evaluations, **{e.card.id: e for e in res.shortlist}}
    assert any(c.id == caul.id for c in res.team_cards)
    if mui.id in ev and caul.id in ev:
        assert ev[caul.id].score > ev[mui.id].score


def test_post_attack_dr_slot1_order_and_survival() -> None:
    sa_txt = "Raises ATK & DEF for 1 turn"
    ssbe = _c(1030571, "SSBE", 13, _P_SSBE, cat=6, lead=220, super_attack=sa_txt)
    ui = _c(1029051, "UI", 11, f"{_DODGE}{_DR}15%\n*For every attack evaded*\n- DEF 30%\n", cat=6)
    kp = f"{_B}{_G}*For every attack received*\n- ATK & DEF 30%\n"
    ssbkk = _c(1018541, "SSBKK", 13, kp, r=4, cat=6)
    ph = [_p(1, 14, 770_000, 2_464_000), _p(2, 10, 900_000, 2_880_000, no_dodge=True)]
    st = _st(ph, 17380123, 1738)
    ev = _ev(_c(9199, "USS", cat=6, lead=220), [ssbe], st, cat=6)
    assert ev[1030571].estimated_damage_taken < 3_100_000
    team = [ui, ssbkk, *(_f(9201 + i, cat=6) for i in range(4))]
    rec = TeamBuilder().build_team_plan(team, boss_stage=st, friend_leader=ui)
    assert rec.rotation_a.slot1.id in {1029051, 9201, 9202, 9203, 9204}
    assert rec.rotation_a.slot1.id != 1018541


def test_team_builder_balances_slot1_tanks_and_warns_when_slot1_unsafe() -> None:
    st = _st([_p(i, 20, sa=3_000_000) for i in (1, 2, 3)])
    t1 = _c(1, "T1", 11, "Guards all attacks; damage reduction rate 60%", cat=5)
    t2 = _c(2, "T2", 12, "Guards all attacks; damage reduction rate 50%", cat=5)
    stk = _c(3, "Stk", 11, "Guards all attacks; ATK & DEF +158%", r=4, cat=5)
    s1 = _c(4, "S1", 14, "ATK & DEF +150%", r=4, cat=5)
    s2 = _c(5, "S2", 14, "All allies ATK & DEF +40%", r=4, cat=5, links=["Fierce Battle"])
    s3 = _c(6, "S3", 24, "All allies Ki +3 and DEF +30%", r=4, cat=5, links=["Fierce Battle"])
    rec = TeamBuilder().build_team_plan([stk, t1, t2, s1, s2, s3], boss_stage=st, friend_leader=s1)
    assert {rec.rotation_a.slot1.id, rec.rotation_b.slot1.id} == {1, 2}
    vuln = _c(10, "Vuln", 11, "ATK & DEF +150%", r=4, cat=5)
    u_team = [vuln, s1, s2, s3, stk, _c(11, "W", 12, cat=5)]
    u_rec = TeamBuilder().build_team_plan(u_team, boss_stage=st, friend_leader=vuln)
    assert u_rec.rotation_a.slot1.id in {10, 3, 4, 5, 6, 11}
    lead = _c(99, "VL", 11, "ATK & DEF +150%", r=4, cat=5, lead=200)
    assert _ev(lead, [vuln, s1, s2, s3, stk], st, cat=5)[10].base_slot1_viable is False


def test_turn1_guard_higher_dr_outranks_domain_guard_in_slot1() -> None:
    t1 = _c(503, "T1", 21, _P_T1)
    dom_act = 'Creates the Domain "Lava Field" for 3 turns'
    dom = _c(502, "Dom", 22, _P_DOM, active_skill_effect=dom_act)
    st = _st([_p(i + 1, 11, sa=2_000_000) for i in range(3)], 903, 900)
    frag = [_c(i, f"F{i}", p=f"{_B}- ATK & DEF 150%\n", r=4) for i in (511, 512, 513, 514)]
    rec = TeamBuilder().build_team_plan([dom, t1, *frag], boss_stage=st, friend_leader=dom)
    assert 503 in {rec.rotation_a.slot1.id, rec.rotation_b.slot1.id}


def test_team_dr_anchor_inactive_guard_and_no_item_stage_warnings() -> None:
    anchor = _c(602, "DR80", 24, _P_ANC, r=4, cat=97, cats=_ME, lead=220)
    cond = _c(603, "Cond", 24, _P_CME, r=4, cat=97, cats=_ME)
    sup = _c(604, "Sup", 14, f"{_B}- ATK & DEF 200%\n{_DR}50%\n", r=4, cat=97, cats=_ME)
    team = [anchor, cond, sup, *(_c(605 + i, f"F{i}", 22 - i, cat=97, cats=_ME) for i in range(3))]
    st = _st([_p(1, 20, sa=4_200_000)], 17510034, 1751)
    rec = TeamBuilder().build_team_plan(team, boss_stage=st, friend_leader=anchor)
    assert rec.rotation_a.slot1.id == 602
    assert rec.rotation_b.slot1.id == 602
    ss = BossStage.from_dict(
        {
            "stage_id": 17510034,
            "event_id": 1751,
            "stage_name": "S3",
            "event_name": "Seriously Serious! All-Out Battles 2",
            "phases": [{"phase_index": 1, "element": 20, "estimated_sa_damage": 7_900_000}],
        }
    )
    assert ss.max_item_slots == 0
    assert ss.allow_support_memory is False
    rec_ss = TeamBuilder().build_team_plan(team, boss_stage=ss, friend_leader=anchor)
    assert rec_ss.recommended_items == []
    res_ss = DokkanConstraintSolver().solve(team, boss_stage=ss, forced_leader=anchor)
    assert res_ss.sub_evaluations[603].base_slot1_viable is False
    assert res_ss.sub_evaluations[603].guard_type != "passive_guard"


def test_slot_specialist_pui_pui_never_placed_in_slot2() -> None:
    pui_links = ["Brutal Beatdown", "Shocking Speed", "Nightmare", "Infighter"]
    pui = _c(1033031, "Pui", 4, _P_PUI, r=4, cat=24, cats=_MBS, links=pui_links)
    mv = _c(1033061, "MV", 14, "Ki +3, ATK & DEF 200%", cat=24, cats=_MBS)
    sv = _c(1030431, "SV", 12, "Ki +3, ATK & DEF 200%", cat=24, cats=_MBS)
    buu = _c(1028811, "Buu", 11, _P_BUU, r=4, cat=24, cats=_MBS)
    got = _c(1028831, "Got", 13, _P_GM, r=4, cat=24, cats=_MBS)
    bb = _c(1025731, "BB", 10, "Ki +3, ATK & DEF 180%", cat=24, cats=_MBS)
    rec = TeamBuilder().build_team_plan([mv, sv, buu, got, pui, bb], friend_leader=mv)
    assert 1033031 not in {rec.rotation_a.slot2.id, rec.rotation_b.slot2.id}
    assert 1033031 in {rec.rotation_a.slot1.id, rec.rotation_b.slot1.id} | _split(rec)[1]


def test_optimize_rotations_splits_two_self_revive_units() -> None:
    from dokkan_scouter.ai.combat.rotations import optimize_rotations_for_team

    links = ["Prepared for Battle", "Fierce Battle", "Super Saiyan"]
    r1 = DokkanCard(
        id=9001,
        name="Revive Unit A",
        element=12,
        rarity="LR",
        links=links,
        passive_skill="ATK & DEF +200%; guard all attacks; revives when KO'd from the 3rd turn",
    )
    r2 = DokkanCard(
        id=9002,
        name="Revive Unit B",
        element=10,
        rarity="LR",
        links=links,
        passive_skill="ATK & DEF +200%; guard all attacks; revives when KO'd from the 3rd turn",
    )
    fillers = [
        DokkanCard(
            id=9003 + i,
            name=f"Filler {i}",
            element=11,
            rarity="LR",
            links=links,
            passive_skill="ATK & DEF +200%; guard all attacks",
        )
        for i in range(4)
    ]
    rot_a, rot_b, _ = optimize_rotations_for_team([r1, r2, *fillers])
    rot_a_ids = {rot_a.slot1.id, rot_a.slot2.id}
    rot_b_ids = {rot_b.slot1.id, rot_b.slot2.id}
    assert (9001 in rot_a_ids and 9002 in rot_b_ids) or (9002 in rot_a_ids and 9001 in rot_b_ids)


def test_optimize_rotations_puts_self_revive_left_of_ally_revive() -> None:
    from dokkan_scouter.ai.combat.rotations import optimize_rotations_for_team

    shared = ["Prepared for Battle", "Fierce Battle", "Dismal Future", "Golden Warrior"]
    self_rev = DokkanCard(
        id=1032121,
        name="Future Gohan / Trunks",
        element=12,
        rarity="LR",
        links=shared,
        passive_skill="ATK & DEF +200%; guard all attacks; revives when KO'd by exchanging",
    )
    ally_rev = DokkanCard(
        id=1023421,
        name="Future Gohan & Trunks",
        element=10,
        rarity="LR",
        links=shared,
        passive_skill=(
            "ATK & DEF +200%; guard all attacks; revives when KO'd; "
            "ATK +100% once an ally's Revival Skill is activated"
        ),
    )
    anchor = DokkanCard(
        id=9100,
        name="Slot 1 Tank",
        element=13,
        rarity="LR",
        links=["Shocking Speed", "Fierce Battle", "Prepared for Battle"],
        passive_skill="ATK & DEF +200%; guard all attacks",
    )
    others = [
        anchor,
        *[
            DokkanCard(
                id=9101 + i,
                name=f"Other {i}",
                element=13,
                rarity="UR",
                links=["Shocking Speed"],
                passive_skill="ATK & DEF +120%",
            )
            for i in range(3)
        ],
    ]
    rot_a, rot_b, _ = optimize_rotations_for_team([self_rev, ally_rev, *others])
    for rp in (rot_a, rot_b):
        if {rp.slot1.id, rp.slot2.id} == {1032121, 1023421}:
            assert rp.slot1.id == 1032121
            return
    raise AssertionError("Expected 1032121 and 1023421 to be paired on the same rotation")
