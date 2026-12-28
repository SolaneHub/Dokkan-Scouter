"""Unit tests for asymmetric Friend Leader selection, Domain Clash, and defense rules."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any, cast

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.combat.card_heuristics import get_defense_profile, is_slot1_viable
from dokkan_scouter.ai.combat.rotations import optimize_rotations_for_team
from dokkan_scouter.ai.combat.stats_engine import compute_defense_profile
from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.parsers.skill_parser import parse_passive_snapshot
from dokkan_scouter.ai.solver.engine import ConstraintSolverResult, DokkanConstraintSolver
from dokkan_scouter.ai.solver.mission_solver import MissionBatch
from dokkan_scouter.core.catalogs import load_catalog_pool
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.integrations.dokkandb.dokkaninfo_fallback import parse_dokkaninfo_datajson

if TYPE_CHECKING:
    from pathlib import Path

_UI_P = "*Basic effect(s)*\n- ATK & DEF 200%\n- Damage reduction rate 15%\n*Before receiving an attack within the turn*\n- Damage reduction rate 35%\n*After receiving an attack*\n- Guards all attacks\n"
_EV = "{passiveImg:once}{passiveImg:forever}"
_FE_P = f"*Activates the Entrance Animation upon the character's entry*\n- {_EV}ATK & DEF 300%\n- {_EV}Damage reduction rate 30%\n- {_EV}Guards all attacks\n*Basic effect(s)*\n- ATK & DEF 258%\n"
_TP = ["Tournament Participants", "Shared Cat"]
_M = ["Shared Cat", "Mission Cat"]
_U11 = ["Universe 11", "Universe Survival Saga"]
_LK = ["Fierce Battle", "Super Saiyan", "Prepared for Battle", "Kamehameha"]
_DOM = 'Awakens; creates the Domain "Void" for 3 turns'
_RK = (
    "exec_timing_type",
    "efficacy_type",
    "calc_option",
    "eff_value1",
    "eff_value2",
    "probability",
    "causality_rows",
)


def _c(
    i: int,
    n: str = "U",
    *,
    cids: list[int] | None = None,
    lb: float = 0,
    dr: int = 40,
    g: bool = True,
    dom: bool = False,
    **k: Any,
) -> DokkanCard:
    ci = cids or [10]
    eids, elb = k.get("eids", []), float(k.get("elb", 0))
    ls = LeaderSkillSpec(k.get("lids", list(ci)), eids, [], lb, elb, 0, lb, lb, lb) if lb else None
    g_s = "; Guards all attacks" if g else ""
    d_s = "; Creates a Domain" if dom else ""
    p = k.get("p", f"DEF +200%; reduces damage received by {dr}%{g_s}{d_s}")
    t = PassiveTags(
        dr_base_percent=dr,
        permanent_dr_percent=dr,
        has_guard=g,
        is_guard_permanent=g,
        is_guard_unconditional=g,
        has_domain=dom,
    )
    bf = None if "p" in k else CardForm(i, 0, n, 10 + i % 5, passive_skill_text=p, passive_tags=t)
    kw: dict[str, Any] = {
        "rarity": 5,
        "element": k.get("el", 10 + i % 5),
        "card_class": "Super",
        "categories": k.get("cats", ["Shared Cat"]),
        "category_ids": ci,
        "links": k.get("lk", _LK[:3]),
        "defense": k.get("d", 13000),
        "leader_spec": ls,
        "passive_skill": p,
        "active_skill_effect": k.get("act", ""),
        "super_attack": k.get("sa", ""),
        "is_friend_leader": k.get("fr", False),
        "base_form": bf,
    }
    return DokkanCard(i, n, **kw)


def _ss(s: int, n: int, **k: Any) -> list[DokkanCard]:
    return [_c(s + i, f"S{i}", **k) for i in range(n)]


def _st(sid: int = 9001, sa: int | None = None, el: int = 23, lock: bool = False) -> BossStage:
    dmg = [(el, sa)] if sa else [(3, 1_400_000), (1, 2_000_000), (4, 2_500_000), (3, 2_800_000)]
    ps = [
        BossPhase(i + 1, e, estimated_sa_damage=d, locks_slots=lock) for i, (e, d) in enumerate(dmg)
    ]
    return BossStage(sid, 900, "T", "RZ", phases=ps)


def _solve(pool: list[DokkanCard], st: BossStage | None = None, **k: Any) -> ConstraintSolverResult:
    return DokkanConstraintSolver().solve(pool, st or _st(), **k)


class _CatalogDB:
    def __init__(self, cache_dir: str, *, blocked: bool = False) -> None:
        self.cache_dir = cache_dir
        self.blocked = blocked
        self.calls = 0
        self.last_http_status: int | None = None if blocked else 200

    def get_playable_catalog(self, **_k: object) -> list[dict[str, object]]:
        if self.blocked:
            return [{"id": 1000 + i, "name": f"S{i}"} for i in range(20)]
        return json.loads(
            '[{"id":1,"name":"U","category_ids":[62]},{"id":2,"name":"F","category_ids":[6]}]'
        )

    def resolve_category_ids(self, *_a: object, **_k: object) -> set[int]:
        return set()

    def get_card(self, cid: int, **_k: object) -> dict[str, Any] | None:
        self.calls += 1
        if self.blocked:
            self.last_http_status = 403
            return None
        return {
            "id": cid,
            "element": 11,
            "rarity": 5,
            "def_max": 8913,
            "category_ids": [62 if cid == 1 else 6],
        }

    def get_card_stats_with_hp(self, _cid: int, **_k: object) -> dict[str, Any] | None:
        return None

    def get_card_calculator_passive(self, _cid: int, **_k: object) -> Any:
        return None

    def get_link_skills_lv10(self, _ids: list[int], **_k: object) -> dict[int, dict[str, Any]]:
        return {}


@pytest.mark.parametrize(
    ("lp", "fp", "ok"),
    [(150, 200, True), (170, 220, True), (170, 170, True), (150, 150, False), (130, 220, False)],
)
def test_combined_lead_boost_and_coverage_threshold(lp: int, fp: int, ok: bool) -> None:
    lead, fr = _c(1, "L", cats=["A"], lb=lp), _c(2, "F", cats=["A"], lb=fp)
    sub, ext = _c(5, "S", cats=["A"]), _ss(10, 5, cats=["A"])
    if not ok:
        with pytest.raises(ValueError, match=">= 340% combined coverage"):
            _solve([lead, sub, *ext], friend_pool=[fr, sub, *ext])
        return
    ev = _solve([lead, sub, *ext], friend_pool=[fr, sub, *ext]).sub_evaluations[5]
    assert ev.score > -1000.0
    assert ev.lead_boost_l == float(lp)
    assert ev.lead_boost_l + ev.lead_boost_f >= 340.0


def test_asymmetric_unowned_friend_exempt_from_mission_and_allows_same_name() -> None:
    lead, fr = (
        _c(101, "L", cats=_M, cids=[10, 20], lb=150, lids=[10]),
        _c(900, "Hero Goku", lb=200, dr=65),
    )
    subs = [
        _c(102, "Hero Goku", cats=_M, cids=[10, 20], dr=55),
        *_ss(103, 4, cats=_M, cids=[10, 20], dr=55),
    ]
    mb = MissionBatch([], [(6, "Mission Cat")])
    r = _solve([lead, *subs], mission_batch=mb, friend_pool=[lead, *subs, fr])
    assert r.leader.id == 101
    assert r.friend_leader is not None
    assert r.friend_leader.id == 900
    assert len(r.team_cards) == 6
    assert all("Mission Cat" in c.categories for c in r.team_cards)
    assert any(c.name == "Hero Goku" for c in r.team_cards)


@pytest.mark.parametrize("s14", [False, True])
def test_domain_clash_penalty_prefers_non_domain_friend(s14: bool) -> None:
    if not s14:
        p = [
            _c(201, "D", lb=200, dr=55, dom=True),
            _c(202, "ND", lb=200, dr=55),
            *_ss(210, 5, dr=55),
        ]
        r = _solve(p, friend_pool=p)
        assert (r.leader.id, r.effective_friend_leader.id) != (201, 201)
        return
    lead = _c(901051, "UI", p=_UI_P, act=_DOM, cats=_TP, cids=[10, 91], lb=200, lids=[10])
    subs = _ss(902000, 5, cats=_TP, cids=[10, 91], dr=55)
    mb = MissionBatch([], [(6, "Tournament Participants")])
    r = _solve(
        [lead, *subs], mission_batch=mb, friend_pool=[lead, *subs, _c(904071, "F", lb=220, dr=50)]
    )
    assert (r.leader.id, r.effective_friend_leader.id) == (901051, 904071)


def test_mutually_exclusive_before_dr_and_after_guard_never_stack() -> None:
    raw = json.loads(
        "[[1,3,2,200,200,100,[]],[1,13,2,85,85,100,[]],"
        '[1,13,2,65,65,100,[]],[7,78,0,0,0,100,[{"causality_type":24}]]]'
    )
    rows = [dict(zip(_RK, v, strict=True)) for v in raw]
    calc = {"variants": [{"variant": "base", "rows": rows}]}
    fake_db = FakeDokkanDBClient(catalog=[])
    fake_db.register_card_bundle(
        999051,
        card={
            "id": 999051,
            "element": 11,
            "rarity": 5,
            "def_max": 8913,
            "category_ids": [6],
            "passive_skill_description": _UI_P,
        },
        stats={"potential_def_55": 2000},
        passive=calc,
    )
    sp = compute_defense_profile(999051, 200.0, client=fake_db)
    assert (sp.pre_hit_dr, sp.post_attack_dr) == (50.0, 15.0)
    assert not sp.pre_hit_guard
    assert sp.post_attack_guard
    ui, nd, subs = (
        _c(999051, "UI", p=_UI_P, act=_DOM, lb=200, lids=[10], d=10913),
        _c(999052, "ND", lb=200, dr=55),
        _ss(800, 5),
    )
    st, pr = _st(9002, 3_000_000), get_defense_profile(ui)
    assert (pr.has_domain, pr.permanent_dr, pr.is_once_only_dr, pr.has_on_hit_guard) == (
        True,
        15,
        True,
        True,
    )
    assert _solve([ui, *subs], st, friend_pool=[ui, nd, *subs]).effective_friend_leader.id == 999052
    ru = _solve([nd, ui, *subs], st, forced_leader=nd)
    rs = _solve([nd, _c(999053, "P50", dr=50, d=10913), *subs], st, forced_leader=nd)
    du = {**ru.sub_evaluations, **{e.card.id: e for e in ru.shortlist}}[
        999051
    ].estimated_damage_taken
    ds = {**rs.sub_evaluations, **{e.card.id: e for e in rs.shortlist}}[
        999053
    ].estimated_damage_taken
    assert du is not None
    assert ds is not None
    assert du > ds


def test_sub_link_bonus_cannot_promote_fragile_unit_over_safer_sub() -> None:
    lead = _c(700, "L", lb=200, dr=55, lk=_LK)
    pool = [
        lead,
        *_ss(701, 4, dr=55, lk=_LK),
        _c(710, "F", dr=0, g=False, lk=_LK),
        _c(711, "S", dr=40, lk=["Fierce Battle", "Shocking Speed"]),
    ]
    ids = {c.id for c in _solve(pool, forced_leader=lead, friend_pool=pool).team_cards}
    assert 711 in ids
    assert 710 not in ids


@pytest.mark.parametrize("once", [False, True])
def test_forever_entrance_tank_friend_is_slot1_and_stays_on_main_rotation(once: bool) -> None:
    ex = (
        "- {passiveImg:once}Damage reduction rate 20%\n*When receiving an attack*\n- DEF 258%\n"
        if once
        else ""
    )
    kw: dict[str, Any] = (
        {"lb": 220, "elb": 0, "eids": []} if once else {"lb": 170, "elb": 50, "eids": [20]}
    )
    fr = _c(
        801,
        "FE",
        p=_FE_P + ex,
        el=13,
        d=12081,
        cats=_M,
        cids=[10, 20],
        sa="Greatly raises DEF",
        lids=[10],
        fr=True,
        **kw,
    )
    st, pr = _st(), get_defense_profile(fr)
    assert (pr.pre_hit_guard, pr.pre_hit_dr, pr.slot1_viable_base) == (True, 30, True)
    assert is_slot1_viable(fr, st) is True
    team = [
        _c(800, "L", lb=200, dr=15 if once else 55, g=not once),
        *_ss(810, 5, dr=20 if once else 0, g=False),
    ]
    ra, rb, fl = optimize_rotations_for_team(team, boss_stage=st, friend_leader=fr)
    assert 801 in {ra.slot1.id, rb.slot1.id}
    assert 801 not in {c.id for c in fl}


@pytest.mark.parametrize("lock", [False, True])
def test_weakest_link_scoring_prefers_balanced_team(lock: bool) -> None:
    pool = [
        _c(9900, "BL", cats=["B"], cids=[31], lb=200, dr=50),
        *_ss(9901, 5, cats=["B"], cids=[31], dr=50),
        _c(9910, "TL", cats=["T"], cids=[32], lb=220, dr=65),
        _c(9911, "TG", cats=["T"], cids=[32], dr=65),
        *_ss(9912, 4, cats=["T"], cids=[32], dr=0, g=False, d=4000),
    ]
    assert (
        _solve(pool, _st(9900 + int(lock), 3_000_000, lock=lock), friend_pool=pool).leader.id
        == 9900
    )


@pytest.mark.parametrize(
    ("p", "exp"),
    [
        (
            f'*Activates the Entrance Animation when there is another "Androids" Category ally*\n- {_EV}Damage reduction rate 30%\n- {_EV}Guards all attacks\n',
            (0, 0, False, False, False, False),
        ),
        (_FE_P, (30, 30, True, True, False, False)),
        (
            "*Basic effect(s)*\n- Guards all attacks\n*Whenever guard is activated*\n- {passiveImg:forever}Damage reduction rate 16% (up to 48%)\n",
            (0, 0, True, True, True, False),
        ),
        (
            "*Basic effect(s)*\n- ATK & DEF 180%\n*When facing 2 or more enemies*\n- Guards all attacks\n",
            (0, 0, False, False, False, True),
        ),
    ],
)
def test_passive_snapshot_edge_cases(p: str, exp: tuple[int, int, bool, bool, bool, bool]) -> None:
    s = parse_passive_snapshot(p)
    got = (
        s.permanent_dr,
        s.pre_hit_dr,
        s.pre_hit_guard,
        s.is_guard_unconditional,
        s.has_on_hit_dr,
        s.enemy_conditional_guard,
    )
    assert got == exp


def test_no_selection_vs_result_score_divergence() -> None:
    tl, nl = (
        _c(980, "TP", cats=_TP, cids=[10, 91], lb=200, lids=[10], dr=50),
        _c(989, "SL", lb=200, dr=50),
    )
    co = _c(
        981,
        "C",
        p='*Basic effect(s)*\n- ATK & DEF 200%\n*When 4 or more "Tournament Participants" Category allies are on the team*\n- Damage reduction rate 50%\n',
        cats=_TP,
        cids=[10, 91],
        d=10500,
    )
    tp, np = [tl, co, *_ss(982, 4, cats=_TP, cids=[10, 91], dr=50)], [nl, co, *_ss(990, 4, dr=50)]
    rt = _solve(tp, forced_leader=tl, friend_pool=tp)
    assert set(rt.sub_evaluations) == {c.id for c in rt.team_cards[1:]}
    assert (
        rt.sub_evaluations[981].score
        > _solve(np, forced_leader=nl, friend_pool=np).sub_evaluations[981].score + 20.0
    )


def test_load_catalog_pool_aborts_early_on_consecutive_403(tmp_path: Path) -> None:
    assert AppPaths.get_base_dir() != os.path.join(os.path.expanduser("~"), ".dokkan-scouter")
    db = _CatalogDB(str(tmp_path), blocked=True)
    with pytest.raises(RuntimeError, match="HTTP 403"):
        load_catalog_pool(cast("Any", db))
    assert db.calls == 5


def test_dokkaninfo_fallback_parses_datajson_into_dokkancard() -> None:
    raw: dict[str, Any] = json.loads(
        '{"rarity":5,"max_eza_step":0,"transformations":[{"id":1029051,"name":"Goku (UI -Sign-)",'
        '"element":"11","def_max":8913}],"leader_skill":{"name":"T","description":"\\"Realm of Gods\\"'
        ' Category Ki +3 and HP, ATK & DEF +170%"},"passive_skill":{"itemized_description":'
        '"*Basic effect(s)*\\n- ATK & DEF 200%\\n- Damage reduction rate 15%\\n"},"active_skill":'
        '{"name":"A","effect_description":"Awakens; creates the Domain \\"Void\\" for 3 turns",'
        '"condition_description":"T5"},"links":[{"id":47,"name":"Kamehameha"},'
        '{"id":109,"name":"Fierce Battle"}],"categories":[{"id":6,"name":"Universe Survival Saga"},'
        '{"id":91,"name":"Tournament Participants"}],"super_attacks":[{"attack":{"description":'
        '"Raises DEF for 1 turn"}}]}'
    )
    parsed = parse_dokkaninfo_datajson(1029051, raw)
    assert parsed is not None
    card = DokkanCard.from_dokkandb(parsed)
    pr = get_defense_profile(card)
    assert (card.name, card.element, pr.has_domain, pr.permanent_dr) == (
        "Goku (UI -Sign-)",
        11,
        True,
        15,
    )
    assert card.links == ["Kamehameha", "Fierce Battle"]
    assert "Tournament Participants" in card.categories


def test_stats_engine_returns_empty_profile_when_calc_missing() -> None:
    fake_db = FakeDokkanDBClient(catalog=[])
    fake_db.seed_card(
        999501,
        {"id": 999501, "element": 11, "rarity": 5, "def_max": 8913, "category_ids": [6]},
    )
    sp = compute_defense_profile(999501, lead_pct=200.0, client=fake_db)
    assert (sp.base_def_55, sp.pre_attack_def, sp.post_attack_def) == (0, 0.0, 0.0)


def test_self_orb_changer_credits_orb_conditional_dr() -> None:
    cm = f"*Basic effect(s)*\n- Ki +3, ATK 259% and DEF 258%\n*10 or more Ki Spheres obtained*\n- {_EV}DEF 358%\n- {_EV}Damage reduction rate 58%\n"
    lead = _c(99500, "L", lb=200, dr=50)
    pool = [
        lead,
        _c(99501, "C", p=cm + "*Start of turn*\n- Changes Ki Spheres: All to TEQ & STR\n", d=8913),
        _c(99502, "N", p=cm, d=8913),
        *_ss(99510, 4, dr=50),
    ]
    res = _solve(pool, _st(9950, 2_940_000, el=24), forced_leader=lead, friend_pool=pool)
    ev = {**res.sub_evaluations, **{e.card.id: e for e in res.shortlist}}
    dc, dn = ev[99501].estimated_damage_taken, ev[99502].estimated_damage_taken
    assert dc is not None
    assert dn is not None
    assert dc < dn - 1_000_000
    assert ev[99501].score > ev[99502].score + 30.0


def test_partial_category_mission_uses_flex_slots_and_non_strict_catalog_pool(
    tmp_path: Path,
) -> None:
    lead = _c(99701, "FL", cats=_U11, cids=[62, 6], lb=220, lids=[6], dr=50)
    u11 = [
        _c(
            99702 + i,
            f"U{i}",
            cats=_U11,
            cids=[62, 6],
            dr=20 if i < 3 else 0,
            g=i < 3,
            d=11000 if i < 3 else 5000,
        )
        for i in range(5)
    ]
    flx = _ss(99720, 2, cats=["Universe Survival Saga"], cids=[6], dr=50, d=14000)
    res = _solve([lead, *u11, *flx], mission_batch=MissionBatch([], [(4, "Universe 11")]))
    assert sum("Universe 11" in c.categories for c in res.team_cards) == 4
    assert {99720, 99721}.issubset({c.id for c in res.team_cards})
    db = cast("Any", _CatalogDB(str(tmp_path)))
    assert {
        c.id for c in load_catalog_pool(db, category_ids=[62], strict_category_filter=True)
    } == {1}
    assert {
        c.id for c in load_catalog_pool(db, category_ids=[62], strict_category_filter=False)
    } == {1, 2}
