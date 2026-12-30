"""Data-driven behavioral tests for DokkanConstraintSolver."""

from __future__ import annotations

from typing import Any

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.combat.leader_coverage import is_covered_by_leader
from dokkan_scouter.ai.combat.stats_engine import clear_profile_mem_cache
from dokkan_scouter.ai.models.boss_models import BossEnemy, BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags, SATags
from dokkan_scouter.ai.parsers.dokkandb_parser import parse_category_leader
from dokkan_scouter.ai.solver.engine import (
    CandidateEvaluation,
    DokkanConstraintSolver,
    get_base_form_name,
)
from dokkan_scouter.ai.solver.mission_solver import MissionBatch
from dokkan_scouter.ai.solver.scoring import evaluate_card

_ROG, _PS, _FS, _MBS = ["Realm of Gods"], ["Pure Saiyans"], ["Future Saga"], ["Majin Buu Saga"]
_AB = ["Cat A", "Cat B"]


def _spec(m: list[int], x: list[int] | None = None, b: int = 170, e: int = 0) -> LeaderSkillSpec:
    return LeaderSkillSpec(m, x or [], base_boost_pct=b, extra_boost_pct=e)


def _card(cid: int, name: str = "", **kw: Any) -> DokkanCard:
    lbl, el, auto = name or f"C{cid}", kw.pop("el", 0), kw.pop("auto", False)
    pt, st = kw.pop("pt", None) or PassiveTags(), kw.pop("st", None) or SATags()
    fn = kw.pop("form", lbl)
    bf = None if auto else CardForm(cid, 0, fn, el, passive_tags=pt, sa_tags=st)
    return DokkanCard(
        cid,
        lbl,
        element=el,
        rarity=kw.pop("r", 4),
        category_ids=kw.pop("cids", None) or [],
        categories=kw.pop("cats", None) or [],
        leader_skill=kw.pop("ls", ""),
        leader_spec=kw.pop("spec", None),
        passive_skill=kw.pop("p", ""),
        super_attack=kw.pop("sa", ""),
        base_form=bf,
        transformations=kw.pop("tx", None) or [],
    )


def _stage(phases: list[BossPhase], sid: int = 1, n: int = 1) -> BossStage:
    return BossStage(sid, 1, "Stage", "Event", total_battles=n, phases=phases)


def _phase(idx: int, el: int = 0, **kw: Any) -> BossPhase:
    return BossPhase(phase_index=idx, element=el, **kw)


def _ev(c: DokkanCard, st: BossStage) -> tuple[float, list[str], list[str]]:
    return DokkanConstraintSolver().evaluate_boss_gimmicks(c, st)


def _l200() -> DokkanCard:
    sp = LeaderSkillSpec([10, 20], [30], [0], 170, 30, 150)
    return _card(1001, "Vegito", cids=[10, 20, 30], cats=[*_ROG, "Potara", *_FS], spec=sp)


def _l220() -> DokkanCard:
    sp = _spec([17, 85, 95], [10, 89], 170, 50)
    cats = [
        *_MBS,
        *_PS,
        "Fused Fighters",
        "Earth-Protecting Heroes",
        "Potara",
        "Earth-Bred Fighters",
    ]
    return _card(1030431, "SSG+SSV", el=11, cids=[9, 17, 85, 95, 10, 89], cats=cats, spec=sp)


def _ms(*, no_dodge: bool = False) -> BossStage:
    p = [
        _phase(1, 21, battle_index=1, round_index=1, is_new_battle=True),
        _phase(2, 20, battle_index=2, round_index=1, is_new_battle=True),
        _phase(3, 10, battle_index=3, round_index=1, is_new_battle=True),
        _phase(4, 10, battle_index=3, round_index=2, cancels_dodge=no_dodge),
    ]
    return _stage(p, sid=17280164, n=3)


def _pay(cid: int, cat: int, boost: int, extra: int = 0) -> dict[str, Any]:
    t = [{"target_value": cat}]
    s = [
        {"efficacy_type": 5, "efficacy_values": "[3,0,0]", "sub_target_types": t},
        {"efficacy_type": 82, "efficacy_values": f"[31,{boost},0]", "sub_target_types": t},
    ]
    if extra:
        s.append({"efficacy_type": 82, "efficacy_values": f"[64,{extra},0]", "sub_target_types": t})
    return {"id": cid, "name": f"L{cid}", "leader_skills": s}


def _mb(reqs: list[tuple[int, str]]) -> MissionBatch:
    return MissionBatch(missions=[], required_categories=reqs)


def _db(cats: list[dict[str, Any]], mp: dict[int, list[dict[str, Any]]]) -> FakeDokkanDBClient:
    db = FakeDokkanDBClient()
    db.categories.extend(cats)

    def _get(
        category_id: int, region: str = "glb", force_refresh: bool = False
    ) -> list[dict[str, Any]]:
        _ = (region, force_refresh)
        return mp.get(category_id, [])

    db.get_category_leaders = _get
    return db


class TestTypeMatrix:
    """Cyclic type wheel (AGL>STR>PHY>INT>TEQ>AGL) and Super/Extreme modulo."""

    @pytest.mark.parametrize(("a", "d", "exp"), [(10, 23, 1), (23, 10, -1), (11, 20, 1)])
    def test_super_extreme_modulo(self, a: int, d: int, exp: int) -> None:
        assert DokkanConstraintSolver().check_type_matchup(a, d) == exp

    def test_full_cyclic_wheel(self) -> None:
        s, wheel = DokkanConstraintSolver(), (0, 3, 4, 2, 1)
        for i, a in enumerate(wheel):
            for j, d in enumerate(wheel):
                exp = 1 if (i + 1) % 5 == j else -1 if (j + 1) % 5 == i else 0
                assert s.check_type_matchup(a, d) == exp


class TestLeaderSkillFilter:
    """Set-based and regex-fallback leader skill filtering."""

    @pytest.mark.parametrize(
        ("lf", "el", "cids", "cats", "mp", "cov", "boost", "kept"),
        [
            (_l200, 1, [10, 30], [*_ROG, *_FS], 170.0, True, 200.0, True),
            (_l220, 11, [17, 89], [*_PS, "Earth-Bred Fighters"], 170.0, True, 220.0, True),
            (_l200, 3, [20], ["Potara"], 170.0, True, 170.0, True),
            (_l200, 3, [30], _FS, 170.0, False, 0.0, False),
            (_l200, 0, [99], [], 150.0, True, 150.0, True),
            (_l200, 3, [88, 99], [], 150.0, False, 0.0, False),
            (_l200, 0, [30], _FS, 170.0, True, 150.0, False),
        ],
    )
    def test_coverage_and_filter(
        self,
        lf: Any,
        el: int,
        cids: list[int],
        cats: list[str],
        mp: float,
        cov: bool,
        boost: float,
        kept: bool,
    ) -> None:
        lead, cand = lf(), _card(1002, el=el, cids=cids, cats=cats)
        assert is_covered_by_leader(cand, lead)[:2] == (cov, boost)
        res = DokkanConstraintSolver().filter_by_leader_skill([cand], lead, min_pct=mp)
        assert bool(res) is kept
        if kept:
            assert res[0][1] == boost

    @pytest.mark.parametrize("el", [3, 0])
    def test_extra_only_rejected_by_solve(self, el: int) -> None:
        lead, cand = _l200(), _card(1006, el=el, cids=[30], cats=_FS)
        fil = [_card(1100 + i, el=i % 5, cids=[10], cats=_ROG) for i in range(6)]
        res = DokkanConstraintSolver().solve([lead, cand, *fil], forced_leader=lead)
        assert cand.id not in {c.id for c in res.team_cards} | {e.card.id for e in res.shortlist}

    def test_flat_200_and_regex_220_fallback(self) -> None:
        flat = _card(1010, cids=[10], cats=_ROG, spec=_spec([10], b=200))
        goku = _card(1011, cids=[10], cats=_ROG)
        assert is_covered_by_leader(goku, flat)[:2] == (True, 200.0)
        assert DokkanConstraintSolver().filter_by_leader_skill([goku], flat)[0][1] == 200.0
        ls = (
            '"Pure Saiyans" Category Ki +3 and HP, ATK & DEF +170%, plus an additional '
            'HP, ATK & DEF +50% for characters who also belong to the "Earth-Bred Fighters" Category'
        )
        rx = _card(1020, ls=ls, cats=[*_PS, "Earth-Bred Fighters"])
        c1, c2 = (
            _card(1021, cats=[*_PS, "Earth-Bred Fighters"]),
            _card(1022, cats=["Earth-Bred Fighters"]),
        )
        assert is_covered_by_leader(c1, rx)[:2] == (True, 220.0)
        assert is_covered_by_leader(c2, rx)[:2] == (False, 0.0)


class TestBossGimmickOverrides:
    """Boss gimmick overrides: type mitigation, dodge cancel, AoE, slot lock, multi-phase."""

    @pytest.mark.parametrize(
        ("bel", "el", "g", "dr", "exp", "msg"),
        [
            (3, 4, True, 0, -5.0, "mitigated by Guard/DR"),
            (3, 4, False, 0, -25.0, "Severe Type Disadvantage"),
            (2, 1, False, 60, -5.0, "mitigated by Guard/DR (60%)"),
            (3, 0, False, 0, 5.0, "Type Advantage"),
        ],
    )
    def test_type_gimmicks(self, bel: int, el: int, g: bool, dr: int, exp: float, msg: str) -> None:
        u = _card(2001, el=el, pt=PassiveTags(has_guard=g, dr_base_percent=dr))
        d, c, p = _ev(u, _stage([_phase(1, bel)]))
        assert d == exp
        assert any(msg in t for t in (*c, *p))

    @pytest.mark.parametrize(
        ("dg", "g", "dr", "pas", "auto", "msg"),
        [
            (70, False, 0, "", False, "neutralized by Boss (Cancels Dodge)"),
            (70, True, 40, "", False, "neutralized by Boss (Cancels Dodge)"),
            (
                0,
                False,
                0,
                "Great chance of evading enemy attacks",
                False,
                "Dodge (70%) neutralized",
            ),
            (0, False, 0, "Great chance of evading enemy attacks", True, "Dodge (70%) neutralized"),
        ],
    )
    def test_cancels_dodge(self, dg: int, g: bool, dr: int, pas: str, auto: bool, msg: str) -> None:
        pt = PassiveTags(dodge_chance_percent=dg, has_guard=g, dr_base_percent=dr)
        d, _, pen = _ev(
            _card(2005, p=pas, pt=pt, auto=auto), _stage([_phase(1, cancels_dodge=True)])
        )
        assert d == pytest.approx(0.0, abs=0.1)
        assert any(msg in t for t in pen)
        assert not any("Severe Glass Cannon Vulnerability" in t for t in pen)

    @pytest.mark.parametrize(
        ("kw", "pt", "exp", "msg"),
        [
            ({"has_aoe": True}, PassiveTags(), -22.0, "AoE Vulnerability"),
            (
                {"has_aoe": True},
                PassiveTags(has_guard=True, dr_base_percent=50),
                15.0,
                "mitigates Boss AoE",
            ),
            ({"locks_slots": True}, PassiveTags(), -15.0, "Slot Lock Vulnerability"),
            (
                {"locks_slots": True},
                PassiveTags(slot1_viable=True, has_guard=True, dr_base_percent=50),
                15.0,
                "Slot locking immunity",
            ),
        ],
    )
    def test_aoe_and_locks_slots(
        self, kw: dict[str, Any], pt: PassiveTags, exp: float, msg: str
    ) -> None:
        d, c, p = _ev(_card(2010, pt=pt), _stage([_phase(1, **kw)]))
        assert d == exp
        assert any(msg in t for t in (*c, *p))

    def test_multi_battle_rainbow_and_multi_phase(self) -> None:
        ms, dms = _ms(), _ms(no_dodge=True)
        p_s, p_g = "Raises DEF", "Guards all attacks; reduces damage received by 50%"
        d_s, _, p_s_list = _ev(_card(7001, el=2, sa=p_s, auto=True), ms)
        d_t, c_t, _ = _ev(_card(7002, el=1, p=p_g, auto=True), ms)
        assert d_s <= -15.0
        assert any("Stacking Reset Vulnerability" in x for x in p_s_list)
        assert d_t >= 15.0
        assert any("Multi-Battle Reliability" in x for x in c_t)
        gg_p = "Guards all attacks for 6 turns from start of turn; great chance of evading enemy attacks"
        gg = _card(1034461, el=4, p=gg_p, auto=True)
        assert DokkanConstraintSolver().is_slot1_viable(gg, boss_stage=dms) is False
        d_g, _, p_g = _ev(gg, dms)
        assert d_g < 0.0
        assert any("Cancels Dodge" in x for x in p_g)
        assert any("Guard Expiration" in x for x in p_g)
        bs = [BossEnemy(901 + i, f"E{i}", element=20 + i) for i in range(5)]
        rb = _stage([_phase(1, 20, bosses=bs)], sid=999)
        rb0 = rb.phases[0]
        assert (rb0.enemy_count, rb0.is_multi_enemy, rb0.is_rainbow) == (5, True, True)
        aoe = _card(8001, sa="colossal damage to all enemies", p="Guards all attacks", auto=True)
        deb = _card(8002, sa="Greatly lowers ATK", p="Reduces damage received by 60%", auto=True)
        frg = _card(8003, el=2, sa="immense damage to enemy", p="ATK +150%", auto=True)
        assert _ev(aoe, rb)[0] == pytest.approx(40.0)
        assert _ev(deb, rb)[0] == pytest.approx(30.0)
        d_f, _, p_f = _ev(frg, rb)
        assert d_f == pytest.approx(-15.0)
        assert any("Rainbow Phase Vulnerability" in x for x in p_f)
        gt = _stage([_phase(1, 3), _phase(2, 2), _phase(3, 1)], sid=20001)
        assert _ev(_card(9101, el=4, p="ATK +200%", auto=True), gt)[0] == pytest.approx(-12.0)
        dg, cg, pg = _ev(_card(9102, el=4, p="Guards all attacks; ATK & DEF +150%", auto=True), gt)
        assert dg == pytest.approx(3.0)
        assert not any("Type Disadvantage in Phase 1" in x for x in pg)
        assert any("mitigated by Guard/DR" in x for x in cg)


class TestSameNameAndScaling:
    """Same-name base form penalty, name normalization, and late-game scaling."""

    @pytest.mark.parametrize(
        ("name", "exp"), [("Beast Gohan", True), ("Super Gogeta (Base)", False)]
    )
    def test_same_name_penalty(self, name: str, exp: bool) -> None:
        lead = _card(3001, "LR Beast Gohan", el=3, cids=[10], spec=_spec([10]), form="Beast Gohan")
        cand = _card(3002, name, el=3, cids=[10], form=name)
        fil = [_card(3100 + i, f"U{i}", el=i % 5, cids=[10]) for i in range(6)]
        res = DokkanConstraintSolver().solve([lead, cand, *fil], forced_leader=lead)
        evs = {**res.sub_evaluations, **{e.card.id: e for e in res.shortlist}}
        if exp:
            assert all(c.id != cand.id for c in res.team_cards)
        if cand.id in evs:
            assert (
                any("Same-Name Base Form Penalty" in p for p in evs[cand.id].penalty_points) is exp
            )

    def test_normalizer_and_late_game_scaling(self) -> None:
        n1 = get_base_form_name(_card(3005, form="Super Saiyan Goku (Base)"))
        assert (
            n1 == get_base_form_name(_card(3006, form="super saiyan goku")) == "super saiyan goku"
        )
        lead = _card(4001, cids=[10], spec=_spec([10]))
        stk, pln = _card(4002, cids=[10], st=SATags(stacks_def=True)), _card(4003, cids=[10])
        tx_pt, tx_sa = (
            PassiveTags(has_guard=True, dr_base_percent=50, has_revive=True),
            SATags(stacks_def=True),
        )
        txf = CardForm(
            40051, 1, "Final Ascended State", passive_tags=tx_pt, sa_tags=tx_sa, min_turn=4
        )
        txc = _card(4005, cids=[10], tx=[txf])
        fil = [_card(4100 + i, cids=[10]) for i in range(4)]
        res = DokkanConstraintSolver().solve([lead, stk, pln, txc, *fil], forced_leader=lead)
        evs = {**res.sub_evaluations, **{e.card.id: e for e in res.shortlist}}
        assert evs[stk.id].score > evs[pln.id].score
        assert any("Permanent DEF stacking" in c for c in evs[stk.id].counter_points)
        assert any(
            "Final Ascended State" in c and "Turn 4+" in c for c in evs[txc.id].counter_points
        )


class TestFullSolverIntegration:
    """Full solve() invariants, leader hierarchy, and DokkanDB category leader enrichment."""

    @pytest.fixture
    def pool(self) -> list[DokkanCard]:
        s, pt = (
            _spec([10], [20], 170, 30),
            PassiveTags(slot1_viable=True, has_guard=True, dr_base_percent=50),
        )
        ts = [
            _card(
                5001 + i,
                el=e,
                r=5 if i < 2 else 4,
                cids=[10, 20] if i < 2 else [10],
                spec=s if i < 2 else None,
                pt=pt,
                st=SATags(stacks_def=i == 0),
            )
            for i, e in enumerate([0, 3, 1])
        ]
        sb = [
            _card(
                5000 + i,
                el=i % 5,
                cids=[10, 20] if i % 2 == 0 else [10],
                pt=PassiveTags(dr_base_percent=20),
                st=SATags(raise_def_turns=1),
            )
            for i in range(4, 11)
        ]
        return [*ts, *sb]

    def test_core_solve_invariants(self, pool: list[DokkanCard]) -> None:
        sv = DokkanConstraintSolver()
        res = sv.solve([*pool, pool[0]])
        tids = {c.id for c in res.team_cards}
        assert len(res.team_cards) == len(tids) == 6
        assert res.leader.id == res.team_cards[0].id
        assert res.base_slot1_count >= 2
        assert sum(1 for c in res.team_cards if sv.is_slot1_viable(c)) == res.base_slot1_count
        assert 0 < len(res.shortlist) <= 5
        assert all(e.card.id not in tids for e in res.shortlist)
        assert [e.score for e in res.shortlist] == sorted(
            (e.score for e in res.shortlist), reverse=True
        )
        assert sv.solve(pool, forced_leader=pool[1]).leader.id == pool[1].id
        ru = sv.solve([*pool, _card(9999, cids=[999])], forced_leader=pool[0])
        assert 9999 not in {c.id for c in ru.team_cards} | {e.card.id for e in ru.shortlist}

    @pytest.mark.parametrize(
        ("bad", "fi", "match"),
        [
            ([_card(i, cids=[10]) for i in range(5)], None, "Need at least 6 distinct cards"),
            (
                [
                    _card(1001, cids=[10], spec=_spec([10], b=130)),
                    *[_card(1002 + i, cids=[10]) for i in range(6)],
                ],
                0,
                "no valid category leader skill",
            ),
            ([_card(i, cids=[10]) for i in range(1, 8)], 0, "no valid category leader skill"),
        ],
    )
    def test_invalid_inputs_raise(self, bad: list[DokkanCard], fi: int | None, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            DokkanConstraintSolver().solve(bad, forced_leader=bad[fi] if fi is not None else None)

    def test_leader_boost_reasoning_and_hierarchy(self) -> None:
        sv = DokkanConstraintSolver()
        l1, l2 = (
            _card(6001, cids=[10], spec=_spec([10])),
            _card(1030431, cids=[17, 89], spec=_spec([17], [89], 170, 50)),
        )
        assert (
            sv.solve([l1, l2, *[_card(6100 + i, cids=[10, 17, 89]) for i in range(6)]]).leader.id
            == 1030431
        )
        c = _card(999, cats=[*_PS, "Hybrid Saiyans", "Goku's Family"])
        assert (
            CandidateEvaluation(c, 95.0, 200.0, True, counter_points=["Guard", "DR 50%"]).reasoning
            == "Guard; DR 50%"
        )
        assert CandidateEvaluation(c, 80.0, 170.0, True).reasoning == "Slot 1 Tank viable"
        assert (
            CandidateEvaluation(c, 70.0, 170.0, False).reasoning
            == "Pure Saiyans, Hybrid Saiyans, Goku's Family"
        )
        t1, t2 = (
            _card(8001, el=1, cids=[10], spec=_spec([10], [10], 170, 50)),
            _card(8002, el=0, cids=[17], spec=_spec([17], [17], 170, 30)),
        )
        assert sv.solve(
            [t1, t2, *[_card(8100 + i, cids=[10, 17]) for i in range(5)]],
            boss_stage=_stage([_phase(1, 3)]),
        ).leader.id in (8001, 8002)
        sp, fl = (
            _card(8003, cids=[99], spec=_spec([99], e=50)),
            _card(8004, cids=[17], spec=_spec([17], e=30)),
        )
        p_fb = [
            sp,
            fl,
            _card(8201, cids=[99]),
            _card(8202, cids=[99]),
            *[_card(8300 + i, cids=[17]) for i in range(5)],
        ]
        assert sv.solve(p_fb).leader.id == 8004
        lm = _card(9001, cids=[22], cats=_ROG, spec=_spec([22], e=30))
        le = _card(9002, cids=[17, 22], cats=[*_PS, *_ROG], spec=_spec([17], [22], 170, 30))
        lp = _card(9003, cids=[17, 22], cats=[*_PS, *_ROG], spec=_spec([17], e=30))
        sm = [_card(9100 + i, cids=[17, 22], cats=[*_PS, *_ROG]) for i in range(5)]
        assert sv.solve([lm, le, lp, *sm], mission_batch=_mb([(3, "Realm of Gods")])).leader.id in (
            9001,
            9002,
        )
        assert sv.solve([le, lp, *sm], mission_batch=_mb([(3, "Realm of Gods")])).leader.id == 9002
        for x in [lp, *sm]:
            x.categories.append("Golden Warriors")
        assert sv.solve([lp, le, *sm], mission_batch=_mb([(3, "Golden Warriors")])).leader.id in (
            9002,
            9003,
        )

    def test_card_1030431_no_arbitrary_priority(self) -> None:
        s = _spec([17], e=30)
        c1, r = _card(1030431, el=1, cids=[17], spec=s), _card(99999, el=0, cids=[17], spec=s)
        subs = [_card(8500 + i, cids=[17]) for i in range(5)]
        row = {
            "exec_timing_type": 1,
            "calc_option": 2,
            "efficacy_type": 3,
            "eff_value1": 200,
            "eff_value2": 200,
            "causality_rows": [],
        }

        class _Sym(FakeDokkanDBClient):
            def get_card(
                self,
                card_id: int,
                region: str = "glb",
                force_refresh: bool = False,
                cache_only: bool = False,
            ) -> dict[str, Any] | None:
                return (
                    {"id": card_id, "rarity": 5, "element": int(card_id == 1030431)}
                    if card_id in (1030431, 99999)
                    else super().get_card(
                        card_id, region=region, force_refresh=force_refresh, cache_only=cache_only
                    )
                )

            def get_card_stats_with_hp(
                self,
                card_id: int,
                region: str = "glb",
                force_refresh: bool = False,
                cache_only: bool = False,
            ) -> dict[str, Any] | None:
                _ = (region, force_refresh, cache_only)
                return (
                    {"card_id": card_id, "def_max": 10000} if card_id in (1030431, 99999) else None
                )

            def get_card_calculator_passive(
                self,
                card_id: int,
                region: str = "glb",
                force_refresh: bool = False,
                cache_only: bool = False,
            ) -> dict[str, Any] | None:
                _ = (region, force_refresh, cache_only)
                return {"variants": [{"rows": [row]}]} if card_id in (1030431, 99999) else None

        clear_profile_mem_cache()
        try:
            assert (
                DokkanConstraintSolver(dokkandb=_Sym())
                .solve([c1, r, *subs], boss_stage=_stage([_phase(1, 3)]))
                .leader.id
                == 99999
            )
        finally:
            clear_profile_mem_cache()

    def test_dokkandb_leader_parsing_enrichment_and_isolation(self) -> None:
        p = parse_category_leader(_pay(1034201, 9, 220, 30), category_id=9)
        keys = ("base_boost_pct", "extra_boost_pct", "total_boost_pct", "ki")
        assert tuple(p[k] for k in keys) == (220.0, 30.0, 250.0, 3)
        assert (p["is_main_leader"], p["is_extra_leader"]) == (True, True)
        t = [{"target_value": 9}]
        raw = {
            "id": 1034151,
            "name": "Buu",
            "leader_skills": [
                {"efficacy_type": 83, "efficacy_values": "[31,4,0]", "sub_target_types": t},
                {"efficacy_type": 104, "efficacy_values": "[200,170,170]", "sub_target_types": t},
            ],
        }
        p2 = parse_category_leader(raw, category_id=9)
        k2 = ("base_boost_pct", "hp_stat_pct", "ki", "is_extra_leader")
        assert tuple(p2[k] for k in k2) == (170.0, 200.0, 4, False)
        db = _db(
            [{"id": 9, "name": "Majin Buu Saga"}],
            {9: [_pay(1034201, 9, 220), _pay(1020000, 9, 170)]},
        )
        l2 = _card(1034201, cids=[9], cats=_MBS, spec=_spec([9]))
        l1 = _card(1020000, cids=[9], cats=_MBS, spec=_spec([9]))
        subs = [_card(5500 + i, cids=[9], cats=_MBS) for i in range(5)]
        res = DokkanConstraintSolver(dokkandb=db).solve(
            [l1, l2, *subs], mission_batch=_mb([(6, "Majin Buu Saga")])
        )
        assert res.leader.id == 1034201
        assert res.leader.leader_spec is not None
        assert res.leader.leader_spec.base_boost_pct == 220.0
        iso = _db(
            [{"id": 8, "name": "Cat A"}, {"id": 19, "name": "Cat B"}],
            {8: [_pay(1, 8, 170)], 19: [_pay(2, 19, 170)]},
        )
        c1, c2 = _card(1, cids=[8, 19], cats=_AB), _card(2, cids=[8, 19], cats=_AB)
        iso_subs = [_card(100 + i, cids=[8, 19], cats=_AB) for i in range(5)]
        DokkanConstraintSolver(dokkandb=iso).solve(
            [c1, c2, *iso_subs], mission_batch=_mb([(3, "Cat A"), (3, "Cat B")])
        )
        assert c1.leader_spec is not None
        assert c1.leader_spec.main_category_ids == [8]
        assert c2.leader_spec is not None
        assert c2.leader_spec.main_category_ids == [19]

    def test_220pct_leader_and_sub_boost_outscores_200pct_and_170pct(self) -> None:
        passive = "Guards all attacks; damage reduction rate 50%"
        l170 = _card(
            6101,
            cids=[9],
            cats=_MBS,
            p=passive,
            spec=_spec([9], b=170),
        )
        l200 = _card(
            6102,
            cids=[9, 20],
            cats=[*_MBS, "Full Power"],
            p=passive,
            spec=_spec([9], [20], b=170, e=30),
        )
        l220 = _card(
            6103,
            cids=[9, 20],
            cats=[*_MBS, "Full Power"],
            p=passive,
            spec=LeaderSkillSpec(
                main_category_ids=[9],
                extra_category_ids=[20],
                base_boost_pct=170.0,
                extra_boost_pct=50.0,
                hp_stat_pct=200.0,
                atk_stat_pct=170.0,
                def_stat_pct=170.0,
            ),
        )
        sub = _card(6200, cids=[9, 20], cats=[*_MBS, "Full Power"], p=passive)
        ev170 = evaluate_card(sub, l170, None)
        ev200 = evaluate_card(sub, l200, None)
        ev220 = evaluate_card(sub, l220, None)
        assert ev220.score > ev200.score > ev170.score
        assert any("Full 220% Leader Boost" in pt for pt in ev220.counter_points)

        subs = [
            _card(6201 + i, cids=[9, 20], cats=[*_MBS, "Full Power"], p=passive) for i in range(5)
        ]
        res = DokkanConstraintSolver().solve([l200, l220, *subs])
        assert res.leader.id == 6103
