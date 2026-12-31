from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

import pytest

from dokkan_scouter.ai.catalogs.support_catalog import (
    get_recommended_support_items,
    get_recommended_support_memory,
)
from dokkan_scouter.ai.combat.card_heuristics import (
    evaluate_kit_power,
    get_tactical_form_timeline,
    is_slot1_viable,
)
from dokkan_scouter.ai.combat.leader_coverage import is_covered_by_leader
from dokkan_scouter.ai.combat.rotations import (
    evaluate_rotation_pair,
    optimize_rotations_for_team,
    select_best_friend_leader,
)
from dokkan_scouter.ai.combat.synergy import (
    calculate_link_synergy,
    calculate_slot1_def_priority,
    calculate_slot2_partner_weight,
    rate_sub_unit,
)
from dokkan_scouter.ai.models.boss_models import BossPhase, BossStage
from dokkan_scouter.ai.models.card_models import CardForm, DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec, PassiveTags
from dokkan_scouter.ai.models.team_models import RotationPair
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.mission_solver import (
    MissionBatch,
    MissionBundler,
    MissionParser,
)
from dokkan_scouter.ai.solver.team_builder import TeamBuilder
from dokkan_scouter.integrations.dokkandb.client import DokkanDBClient

if TYPE_CHECKING:
    from pathlib import Path


def _mk_card(
    cid: int,
    name: str,
    *,
    cats: list[str] | None = None,
    cids: list[int] | None = None,
    links: list[str] | None = None,
    el: int = 0,
    rarity: int = 4,
    lead: str = "",
    lead_spec: LeaderSkillSpec | None = None,
    passive: str = "",
    sa: str = "",
    tank: bool = False,
    rainbow: bool = False,
    cls: str = "",
) -> DokkanCard:
    return DokkanCard(
        id=cid,
        name=name,
        element=el,
        rarity=rarity,
        card_class=cls,
        categories=cats or [],
        category_ids=cids or [],
        links=links or [],
        leader_skill=lead,
        leader_spec=lead_spec,
        passive_skill=passive,
        super_attack=sa,
        is_tank_override=tank,
        is_rainbow=rainbow,
    )


class TestDokkanAI:
    """Compact end-to-end AI pipeline tests covering unique contracts and integration paths."""

    @pytest.mark.fast
    def test_rotation_optimizer_respects_tank_override(self) -> None:
        cards = [
            _mk_card(1, "Tank A", tank=True, links=["Super Saiyan", "Prepared for Battle"]),
            _mk_card(
                2,
                "Attacker A",
                tank=False,
                links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
            ),
            _mk_card(3, "Tank B", tank=True, links=["Shocking Speed", "Big Bad Bosses"]),
            _mk_card(4, "Attacker B", tank=False, links=["Shocking Speed", "Big Bad Bosses"]),
            _mk_card(5, "Floater 1", links=["Fierce Battle"]),
            _mk_card(6, "Floater 2", links=["Prepared for Battle"]),
        ]

        rot_a, rot_b, floaters = optimize_rotations_for_team(cards)
        assert rot_a is not None
        assert rot_b is not None
        assert len(floaters) == 2
        assert is_slot1_viable(rot_a.slot1) or is_slot1_viable(rot_a.slot2)
        assert is_slot1_viable(rot_b.slot1) or is_slot1_viable(rot_b.slot2)

    @pytest.mark.fast
    def test_team_builder_algorithmic_fallback(self) -> None:
        tb = TeamBuilder()
        cards = [
            _mk_card(
                1,
                "Leader",
                lead="Super Heroes Ki +3 HP, ATK & DEF +200%",
                links=["Super Saiyan"],
            ),
            *(_mk_card(i, f"Sub {i - 1}", links=["Super Saiyan"]) for i in range(2, 7)),
        ]

        rec = tb.build_team_plan(cards)
        assert rec.leader.name == "Leader"
        assert "Rotation A" in rec.tactical_analysis
        assert "Whis" in rec.recommended_items

    def test_support_catalog_items_and_memory(self) -> None:
        items = get_recommended_support_items(max_items=4)
        assert len(items) == 4
        assert items[0]["name"] == "Whis"
        assert items[0]["rank"] == 1
        assert "40%" in items[0]["effect"]
        assert items[1]["name"] == "Ghost Usher"
        assert items[2]["name"] == "Icarus"
        assert items[3]["name"] == "Princess Snake"

        # Team with Movie Heroes category
        movie_heroes_team = [
            _mk_card(1, "Gogeta", cats=["Movie Heroes", "Fused Fighters"]),
            _mk_card(2, "Piccolo", cats=["Movie Heroes"]),
            _mk_card(3, "Gohan", cats=["Movie Heroes", "Hybrid Saiyans"]),
            _mk_card(4, "Gamma 1", cats=["Movie Heroes", "Super Heroes"]),
            _mk_card(5, "Gamma 2", cats=["Movie Heroes", "Super Heroes"]),
            _mk_card(6, "Beast Gohan", cats=["Movie Heroes", "Super Heroes"]),
        ]
        mem = get_recommended_support_memory(movie_heroes_team)
        assert mem is not None
        assert "Permanent" in mem["duration"]
        assert mem["name"] in ("Kakarot", "Super Hero Fading Away")

        # Team with Majin Buu Saga
        buu_names = ["Buu", "Gotenks", "Vegito", "Goku", "Vegeta", "Gohan"]
        buu_team = [_mk_card(10 + i, n, cats=["Majin Buu Saga"]) for i, n in enumerate(buu_names)]
        mem_buu = get_recommended_support_memory(buu_team)
        assert mem_buu is not None
        assert mem_buu["name"] == "Buu's Slumber"
        assert "Permanent" in mem_buu["duration"]

        # Wicked Bloodline & case-insensitive matching
        wb_team = [
            _mk_card(20, "Cooler", cats=["wicked bloodline "]),
            _mk_card(21, "Frieza", cats=["Wicked Bloodline"]),
            _mk_card(22, "Metal Cooler", cats=["Wicked Bloodline"]),
            _mk_card(23, "King Cold", cats=["Wicked Bloodline"]),
            _mk_card(24, "Mecha Frieza", cats=["Wicked Bloodline"]),
            _mk_card(25, "Boujack", cats=["Space-Traveling Warriors"]),
        ]
        mem_wb = get_recommended_support_memory(wb_team)
        assert mem_wb is not None
        assert mem_wb["name"] == "Cooler's Cold Remark"

        # Androids/Cell Saga memory
        cell_team = [
            _mk_card(30, "Cell", cats=["Androids/Cell Saga"]),
            _mk_card(31, "Gohan", cats=["Androids/Cell Saga"]),
        ]
        mem_cell = get_recommended_support_memory(cell_team)
        assert mem_cell is not None
        assert mem_cell["name"] == "Declaration of the Cell Games"

        # Stronger permanent buff breaks coverage ties (Ki +1 & ATK/DEF +20% > ATK/DEF +10%)
        tie_team = [
            _mk_card(40, "Unit 1", cats=["Super Heroes", "Power Beyond Super Saiyan"]),
            _mk_card(41, "Unit 2", cats=["Super Heroes", "Power Beyond Super Saiyan"]),
        ]
        mem_tie = get_recommended_support_memory(tie_team)
        assert mem_tie is not None
        assert mem_tie["name"] == "Endless Battles of Saiyans"

        # Movie Bosses, Universe Survival Saga, GT Heroes & Realm of Gods
        mb_team = [
            _mk_card(50, "Broly", cats=["Movie Bosses"]),
            _mk_card(51, "Hirudegarn", cats=["Movie Bosses"]),
        ]
        assert (get_recommended_support_memory(mb_team) or {}).get("name") == "Broly's Inner Power"

        uss_team = [
            _mk_card(52, "Jiren", cats=["Universe Survival Saga"]),
            _mk_card(53, "UI Goku", cats=["Universe Survival Saga"]),
        ]
        assert (get_recommended_support_memory(uss_team) or {}).get(
            "name"
        ) == "Zen-Ohs' Welcome Words"

        gt_team = [_mk_card(54, "SSJ4 Goku", cats=["GT Heroes"])]
        assert (get_recommended_support_memory(gt_team) or {}).get("name") == "Farewell, Goku!"

        rog_team = [_mk_card(55, "Beerus", cats=["Realm of Gods"])]
        assert (get_recommended_support_memory(rog_team) or {}).get(
            "name"
        ) == "God of Destruction's Pride"

        # Extreme vs Super class tie-breaking on Planet Namek Saga
        ext_namek = [
            _mk_card(60, "Frieza", el=20, cls="Extreme", cats=["Planet Namek Saga"]),
            _mk_card(61, "Ginyu", el=20, cls="Extreme", cats=["Planet Namek Saga"]),
        ]
        assert (get_recommended_support_memory(ext_namek) or {}).get("name") == "Power Level 530000"

        sup_namek = [
            _mk_card(62, "Goku", el=10, cls="Super", cats=["Planet Namek Saga"]),
            _mk_card(63, "Gohan", el=10, cls="Super", cats=["Planet Namek Saga"]),
        ]
        assert (get_recommended_support_memory(sup_namek) or {}).get(
            "name"
        ) == "Warrior Awakened through Fury"

    def test_tactical_form_timeline_standby_exchange_switch(self) -> None:
        # 1. Standby card
        standby_card = DokkanCard(
            id=1025731,
            name="SSJ3 Goku & SSJ2 Vegeta",
            standby_skill_name="Enters Standby Mode",
            standby_skill_condition="Can be activated when HP is 50% or less, or from 4th turn",
            standby_skill_effect="Stands by for 5 turns, charge count increases with Ki",
        )
        timeline_sb = get_tactical_form_timeline(standby_card)
        assert len(timeline_sb) >= 1
        assert timeline_sb[0]["type"] == "Standby Mode"
        assert "Turno 4" in timeline_sb[0]["timing"]

        # 2. Exchange card
        exchange_card = DokkanCard(
            id=1017661,
            name="Super Vegeta/Super Trunks",
            active_skill_name="Exchange",
            active_skill_condition="Can be activated from the 3rd turn",
            active_skill_effect="Exchange with Super Trunks",
        )
        timeline_ex = get_tactical_form_timeline(exchange_card)
        assert len(timeline_ex) >= 1
        assert timeline_ex[0]["type"] == "Scambio (Exchange)"

        # 3. Reversible Switch card
        switch_card = DokkanCard(
            id=1099999,
            name="Gamma 1 & Gamma 2",
            active_skill_name="Switch Core",
            active_skill_condition="Can switch back and forth each turn",
            active_skill_effect="Switches between offensive and defensive mode",
        )
        timeline_sw = get_tactical_form_timeline(switch_card)
        assert len(timeline_sw) >= 1
        assert timeline_sw[0]["type"] == "Scambio Reversibile (Switch)"

        # 4. Transforming card
        trans_card = DokkanCard(
            id=1030431,
            name="Angel Goku & Vegeta",
            transformations=[
                CardForm(
                    form_id=1030432,
                    form_name="Super Gogeta",
                    min_turn=4,
                    passive_skill_text="Super effective against all types; high chance of critical hit",
                )
            ],
        )
        timeline_tr = get_tactical_form_timeline(trans_card)
        assert len(timeline_tr) >= 1
        assert timeline_tr[0]["type"] == "Trasformazione"
        assert "Fase Finale" in timeline_tr[0]["timing"]

    @pytest.mark.fast
    def test_friend_leader_flexible_rotation_slot1(self) -> None:
        tb = TeamBuilder()
        sh = ["Super Heroes"]
        ss_pfb = ["Super Saiyan", "Prepared for Battle"]
        pfb = ["Prepared for Battle"]
        spec_200 = LeaderSkillSpec(main_category_ids=[88], base_boost_pct=200)
        main_leader = _mk_card(
            1001,
            "Main Leader",
            el=0,
            lead="Super Heroes Ki +3 HP, ATK & DEF +200%",
            lead_spec=spec_200,
            cats=sh,
            links=ss_pfb,
        )
        beast_friend = DokkanCard(
            id=1002,
            name="Beast Gohan Friend",
            element=1,
            leader_skill="Super Heroes Ki +3 HP, ATK & DEF +200%",
            leader_spec=spec_200,
            categories=sh,
            passive_skill="Guards all attacks; reduces damage received by 58%",
            base_form=CardForm(
                form_id=1002,
                passive_tags=PassiveTags(slot1_viable=True, has_guard=True, dr_base_percent=58),
            ),
            links=[*ss_pfb, "Fierce Battle"],
        )
        sub_cards = [
            main_leader,
            _mk_card(1003, "Sub 1", cats=sh, links=ss_pfb),
            _mk_card(1004, "Sub 2", cats=sh, links=ss_pfb),
            *(_mk_card(1002 + i, f"Sub {i}", cats=sh, links=pfb) for i in range(3, 6)),
        ]
        selected_friend = select_best_friend_leader(sub_cards, candidate_pool=[beast_friend])
        assert selected_friend.id == beast_friend.id

        rec = tb.build_team_plan(sub_cards, candidate_pool=[beast_friend])
        assert rec.friend_leader is not None
        assert rec.friend_leader.id == beast_friend.id
        assert len(rec.floaters) == 3

        rot_cards = [
            rec.rotation_a.slot1,
            rec.rotation_a.slot2,
            rec.rotation_b.slot1,
            rec.rotation_b.slot2,
        ]
        assert any(c.id == beast_friend.id for c in rot_cards)
        assert beast_friend.id in (rec.rotation_a.slot1.id, rec.rotation_b.slot1.id)

    @pytest.mark.fast
    def test_build_best_team_for_batch_and_retry_permutation(self) -> None:
        tb = TeamBuilder()
        sh_links = ["Prepared for Battle", "Fierce Battle"]
        pfb = ["Prepared for Battle"]

        leader_200 = _mk_card(
            101,
            "Super Heroes Leader",
            lead='"Super Heroes" Category Ki +3 and HP, ATK & DEF +200%',
            cats=["Super Heroes"],
            links=sh_links,
            rarity=5,
        )
        leader_170 = _mk_card(
            102,
            "Alternate Heroes Lead",
            lead='"Super Heroes" Category Ki +3 and HP, ATK & DEF +170%',
            cats=["Super Heroes"],
            links=pfb,
        )
        sub_tank = _mk_card(
            103,
            "Tank Gohan",
            passive="Guards all attacks; reduces damage received by 50%",
            cats=["Super Heroes"],
            links=sh_links,
            rarity=5,
            rainbow=True,
        )
        sub_piccolo = _mk_card(
            104,
            "Orange Piccolo",
            passive="Reduces damage by 20%",
            cats=["Super Heroes"],
            links=pfb,
            rarity=5,
        )
        pool = [
            leader_170,
            sub_piccolo,
            _mk_card(107, "Pan", cats=["Super Heroes"], links=pfb),
            _mk_card(105, "Gamma 1", cats=["Super Heroes"], links=sh_links),
            leader_200,
            sub_tank,
            _mk_card(106, "Gamma 2", cats=["Super Heroes"], links=sh_links),
            _mk_card(108, "Goten", cats=["Super Heroes"], links=pfb),
        ]
        batch = MissionBatch(missions=[], required_categories=[(6, "Super Heroes")])

        # Attempt 1: Should pick leader_200 as leader because 200% > 170%
        rec_att1 = tb.build_best_team_for_batch(pool, batch, attempt=1)
        assert rec_att1.leader.id == leader_200.id

        # Attempt 2: Should rotate to leader_170 to test alternative team configuration
        rec_att2 = tb.build_best_team_for_batch(pool, batch, attempt=2)
        assert rec_att2.leader.id == leader_170.id

        # Rotation checks: sub_tank is a verified Slot 1 tank and should be placed in Slot 1
        all_slot1_ids = [rec_att1.rotation_a.slot1.id, rec_att1.rotation_b.slot1.id]
        assert sub_tank.id in all_slot1_ids

    def test_dokkandb_challenge_events_and_details(self, tmp_path: Path) -> None:
        client = DokkanDBClient(cache_dir=str(tmp_path))
        mock_events = [
            {
                "id": 1775,
                "category": 20,
                "name": "Supreme Magnificent Battle",
                "event_priority": 2609148,
                "active": "normal",
            },
            {
                "id": 1728,
                "category": 20,
                "name": "Union Master",
                "event_priority": 2610203,
                "active": "normal",
            },
            {"id": 501, "category": 5, "name": "Get STR Awakening Medals!", "active": "normal"},
            {
                "id": 999,
                "category": 20,
                "name": "Dummy Event",
                "banner_image_path": "banners/en/dummy_image/dummy_image.png",
                "active": "normal",
            },
            {"id": 100, "category": 1, "name": "Story Quest", "active": "normal"},
        ]
        mock_details = [
            {
                "id": 1775,
                "name": "Supreme Magnificent Battle",
                "quests": [
                    {
                        "quest_id": 1775003,
                        "quest_name": "Vs. Gohan",
                        "stages": [{"stage_id": 17750035}],
                    }
                ],
                "mission_categories": [
                    {
                        "missions": [
                            {
                                "id": 35108,
                                "name": "Clear Stage 3 with 6 Androids/Cell Saga",
                                "description": "Clear Stage 3",
                            }
                        ]
                    }
                ],
            }
        ]

        (tmp_path / "dokkandb_events_glb.json").write_text(
            json.dumps(mock_events), encoding="utf-8"
        )
        challenges = client.get_challenge_events(active_only=True)
        # Medals (cat 5), dummy image and category 1 are filtered out; 1728 sorted before 1775 by priority
        assert len(challenges) == 2
        assert challenges[0]["id"] == 1728
        assert challenges[1]["id"] == 1775

        (tmp_path / "dokkandb_event_details_1775_glb.json").write_text(
            json.dumps(mock_details[0]), encoding="utf-8"
        )
        detail = client.get_event_details(1775)
        assert detail is not None
        assert detail["id"] == 1775

        missions = client.get_event_missions(1775)
        assert len(missions) == 1
        assert missions[0]["id"] == 35108

    def test_dokkan_card_kit_evaluation_and_properties(self) -> None:
        # 1. Top Tier Modern LR with Guard, 50% DR, DEF Stacking, Revive and Standby
        god_unit = DokkanCard(
            id=1001,
            name="Beast Gohan",
            rarity=5,
            passive_skill="Guards all attacks; reduces damage received by 50%; activates Standby Skill; revival skill when HP <= 50%",
            super_attack="Greatly raises DEF and causes mega-colossal damage",
            categories=["Super Heroes", "Hybrid Saiyans", "Movie Heroes"],
            links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
            is_rainbow=True,
            has_eza=False,
        )

        assert god_unit.has_guard is True
        assert god_unit.has_damage_reduction is True
        assert god_unit.damage_reduction_percent == 50
        assert god_unit.has_stacking_def is True
        assert god_unit.has_revive is True
        assert god_unit.has_standby is True
        assert is_slot1_viable(god_unit) is True

        kit_score, breakdown = evaluate_kit_power(god_unit)
        assert kit_score > 0.0
        assert breakdown["guard"] > 0.0
        assert "stack_def" in breakdown

        # 2. Support / Orb Changer unit
        support_unit = DokkanCard(
            id=1002,
            name="Bulma",
            rarity=5,
            passive_skill="All allies' Ki +3 and ATK & DEF +50%; changes Ki spheres of a certain type to Rainbow Ki spheres",
            super_attack="Raises ATK & DEF for 1 turn and causes colossal damage",
            categories=["Dragon Ball Seekers", "Earthlings"],
        )

        assert support_unit.has_support is True
        assert support_unit.has_orb_changing is True
        assert support_unit.has_stacking_def is False  # Only 1 turn, not infinite

        _kit_score_supp, supp_breakdown = evaluate_kit_power(support_unit)
        assert "support" in supp_breakdown
        assert "orb_changing" in supp_breakdown

    def test_dokkan_card_leader_coverage_parsing(self) -> None:
        leader_200 = DokkanCard(
            id=2001,
            name="Beast Gohan Lead",
            leader_skill='"Super Heroes" or "Hybrid Saiyans" Category Ki +3 and HP, ATK & DEF +170%, plus an additional HP, ATK & DEF +30% for characters who also belong to the "Movie Heroes" Category',
        )

        # Unit with both base category (Super Heroes) and extra category (Movie Heroes) -> 200%
        full_200_unit = DokkanCard(
            id=2002,
            name="Orange Piccolo",
            categories=["Super Heroes", "Movie Heroes", "Namekians"],
        )
        is_cov, pct, desc = is_covered_by_leader(full_200_unit, leader_200)
        assert is_cov is True
        assert pct == 200.0
        assert "200%" in desc

        # Unit with only base category (Hybrid Saiyans) -> 170%
        sub_170_unit = DokkanCard(
            id=2003,
            name="Future Trunks",
            categories=["Hybrid Saiyans", "Future Saga"],
        )
        is_cov, pct, desc = is_covered_by_leader(sub_170_unit, leader_200)
        assert is_cov is True
        assert pct == 170.0
        assert "170%" in desc

        # Unit with NO matching categories -> False (0%)
        uncovered_unit = DokkanCard(
            id=2004,
            name="Broly",
            categories=["Pure Saiyans", "Planetary Destruction"],
        )
        is_cov, pct, desc = is_covered_by_leader(uncovered_unit, leader_200)
        assert is_cov is False
        assert pct == 0.0

    @pytest.mark.fast
    def test_three_level_priority_team_builder(self) -> None:
        """Verifies that TeamBuilder follows: 1) Leader Coverage, 2) Card Kit/Effects, 3) Link Skills."""
        leader = DokkanCard(
            id=3001,
            name="Leader Unit",
            leader_skill='"Super Heroes" Category Ki +3, HP, ATK & DEF +200%',
            categories=["Super Heroes"],
            links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
        )

        # Unit A: Covered by leader + Godly Kit (Guard + 50% DR) + Weak links with leader (1 link)
        unit_a_god_kit = DokkanCard(
            id=3002,
            name="God Kit Tank",
            categories=["Super Heroes"],
            passive_skill="Guards all attacks; reduces damage received by 50%",
            links=["Fierce Battle"],
            rarity=5,
        )

        # Unit B: Covered by leader + Glass cannon / Outdated Kit + Perfect 3 links with leader
        unit_b_glass = DokkanCard(
            id=3003,
            name="Glass Cannon Linker",
            categories=["Super Heroes"],
            passive_skill="ATK +100% at start of turn",
            links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
            rarity=4,
        )

        # Unit C: NOT covered by leader + Godly Kit + Perfect 3 links with leader
        unit_c_uncovered = DokkanCard(
            id=3004,
            name="Uncovered God",
            categories=["Majin Power"],
            passive_skill="Guards all attacks; reduces damage received by 50%",
            links=["Super Saiyan", "Prepared for Battle", "Fierce Battle"],
            rarity=5,
        )

        score_a = rate_sub_unit(unit_a_god_kit, leader)
        score_b = rate_sub_unit(unit_b_glass, leader)
        score_c = rate_sub_unit(unit_c_uncovered, leader)

        # Priority 1 Check: Uncovered unit C must be fatal / negative score
        assert score_c < 0.0

        # Priority 2 Check: God Kit Unit A MUST beat Glass Cannon Unit B, even though Unit B links better!
        assert score_a > score_b

    @pytest.mark.fast
    def test_challenge_stage_mission_parsing_and_matching(self) -> None:
        """Verifies that MissionParser extracts stage numbers and applies_to_stage filters properly."""
        # 1. Stage-specific mission
        m_stage3 = {
            "id": 33795,
            "name": "Clear Stage 3 with 6 Representatives of Universe 7",
            "description": 'Clear Stage 3 of the Challenge Event "Supreme Magnificent Battle: RE [Universe Survival Saga]" once with 6 "Representatives of Universe 7" Category characters on your team!',
        }
        parsed3 = MissionParser.parse(m_stage3)
        assert parsed3.stage_num == 3
        assert parsed3.applicable_stages == [3]
        assert parsed3.applies_to_stage(3) is True
        assert parsed3.applies_to_stage(2) is False
        assert parsed3.applies_to_stage(1) is False
        assert parsed3.applies_to_stage(None) is True
        assert parsed3.applies_to_stage(0) is True

        # 2. Any stage / general mission
        m_any = {
            "id": 33794,
            "name": "Clear any stage with Rainbow team",
            "description": 'Clear any stage of the Challenge Event "Supreme Magnificent Battle: RE [Universe Survival Saga]" once with an AGL, TEQ, INT, STR and PHY Type character on your team!',
        }
        parsed_any = MissionParser.parse(m_any)
        assert parsed_any.stage_num is None
        assert parsed_any.applicable_stages == []
        assert parsed_any.applies_to_stage(1) is True
        assert parsed_any.applies_to_stage(2) is True
        assert parsed_any.applies_to_stage(3) is True
        assert parsed_any.applies_to_stage(6) is True

        # 3. Multi-stage mission
        m_multi = {
            "id": 99999,
            "name": "Clear Stage 1 and Stage 2",
            "description": "Clear Stage 1 and Stage 2 without items",
        }
        parsed_multi = MissionParser.parse(m_multi)
        assert parsed_multi.applicable_stages == [1, 2]
        assert parsed_multi.applies_to_stage(1) is True
        assert parsed_multi.applies_to_stage(2) is True
        assert parsed_multi.applies_to_stage(3) is False

    @pytest.mark.fast
    def test_challenge_stage_specific_bundling(self) -> None:
        """Verifies that MissionBundler isolates missions for a chosen stage and bundles them."""
        missions_raw = [
            # General mission for any stage
            {
                "id": 1,
                "name": "Rainbow Clear",
                "description": "Clear any stage with AGL TEQ INT STR PHY",
            },
            # Stage 3 specific missions
            {
                "id": 2,
                "name": "Stage 3 RoU7",
                "description": 'Clear Stage 3 with 6 "Representatives of Universe 7" Category characters',
            },
            {
                "id": 3,
                "name": "Stage 3 Turn Limit",
                "description": "Clear Stage 3 within 8 turns",
            },
            {
                "id": 4,
                "name": "Stage 3 No Items",
                "description": "Clear Stage 3 without support items",
            },
            # Stage 6 specific missions (must be excluded when playing Stage 3)
            {
                "id": 5,
                "name": "Stage 6 Worthy Rivals",
                "description": 'Clear Stage 6 with 6 "Worthy Rivals" Category characters',
            },
            {
                "id": 6,
                "name": "Stage 6 USS No Items",
                "description": 'Clear Stage 6 with 6 "Universe Survival Saga" Category characters without support items',
            },
        ]

        parsed = [MissionParser.parse(m) for m in missions_raw]

        # Bundle for Stage 3:
        batches_s3 = MissionBundler.bundle_missions(parsed, target_stage=3)
        # All Stage 3 compatible missions + Any stage mission (1, 2, 3, 4) should bundle into 1 single batch
        assert len(batches_s3) == 1
        s3_batch_ids = [m.id for m in batches_s3[0].missions]
        assert set(s3_batch_ids) == {1, 2, 3, 4}
        assert 5 not in s3_batch_ids
        assert 6 not in s3_batch_ids
        assert batches_s3[0].requires_rainbow is True
        assert batches_s3[0].requires_no_items is True
        assert batches_s3[0].max_turns == 8

        # Bundle for Stage 6:
        batches_s6 = MissionBundler.bundle_missions(parsed, target_stage=6)
        # Stage 6 has two conflicting 6-card category missions (Worthy Rivals vs USS) -> 2 batches
        assert len(batches_s6) == 2
        all_s6_ids = [m.id for b in batches_s6 for m in b.missions]
        assert 1 in all_s6_ids
        assert 5 in all_s6_ids
        assert 6 in all_s6_ids
        assert 2 not in all_s6_ids
        assert 3 not in all_s6_ids

    @pytest.mark.fast
    def test_slot1_disqualification_and_guard_taxonomy(self) -> None:
        """Unconditional, intro/slot-2-3, and slot-1-only guard rules govern Slot 1 viability."""
        hard_boss = BossStage(
            stage_id=9999,
            event_id=99,
            event_name="Supreme Magnificent Battle",
            stage_name="Final Battle",
            phases=[
                BossPhase(
                    phase_index=1, element=0, element_name="AGL", estimated_sa_damage=1_500_000
                ),
                BossPhase(
                    phase_index=2, element=1, element_name="TEQ", estimated_sa_damage=2_000_000
                ),
                BossPhase(
                    phase_index=3, element=3, element_name="STR", estimated_sa_damage=3_200_000
                ),
            ],
        )
        lr_gogeta = DokkanCard(
            id=1030481,
            name="Super Saiyan Vegeta (Angel) + Super Saiyan Goku (Angel)",
            subname="Unprecedented Miracle",
            element=10,
            category_ids=[1, 2, 3],
            passive_skill=(
                "*Basic effect(s)*\n- Ki +5 and ATK & DEF 200%\n"
                "*For 3 turns from the character's entry turn*\n- DEF 300%\n- Guards all attacks\n"
                "*When attacking*\n- ATK 200%\n- DEF 100%\n"
                "*As the 2nd or 3rd attacker in a turn*\n- Guards all attacks\n"
                "- Launches an additional attack that has a great chance of becoming a Super Attack\n"
            ),
        )
        supreme_kai = DokkanCard(
            id=1015201,
            name="Supreme Kai",
            subname="Watchers of the Cosmos",
            element=12,
            category_ids=[1, 4],
            passive_skill=(
                "Super Class allies' Ki +1 and ATK & DEF 20%; "
                "Guards all attacks as the 1st attacker in a turn; "
                "recovers 15% HP at the end of turn after receiving an attack"
            ),
        )
        beast_gohan = DokkanCard(
            id=1028301,
            name="Ultimate Gohan",
            element=13,
            category_ids=[1, 2],
            passive_skill=(
                "*Basic effect(s)*\n- Ki +3 and ATK & DEF 250%\n"
                "- Guards all attacks\n- Reduces damage received by 50%\n"
            ),
        )

        # Guard ontology classification
        assert (
            beast_gohan.has_guard,
            beast_gohan.is_guard_unconditional,
            beast_gohan.is_guard_permanent,
            beast_gohan.has_slot_2_3_guard,
            beast_gohan.has_slot_1_only_guard,
        ) == (True, True, True, False, False)
        assert (
            lr_gogeta.has_guard,
            lr_gogeta.has_slot_2_3_guard,
            lr_gogeta.is_guard_unconditional,
            lr_gogeta.is_guard_permanent,
            lr_gogeta.guard_turns_limit,
        ) == (True, True, False, False, 3)
        assert (
            supreme_kai.has_guard,
            supreme_kai.has_slot_1_only_guard,
            supreme_kai.has_slot_2_3_guard,
            supreme_kai.is_guard_unconditional,
        ) == (True, True, False, False)

        # Slot 1 disqualification in solver
        assert DokkanConstraintSolver.is_slot1_viable(lr_gogeta, boss_stage=None) is False
        assert DokkanConstraintSolver.is_slot1_viable(lr_gogeta, boss_stage=hard_boss) is False
        assert DokkanConstraintSolver.is_slot1_viable(supreme_kai, boss_stage=hard_boss) is False

        leader = _mk_card(
            1,
            "Leader",
            cids=[1, 2, 3],
            lead_spec=LeaderSkillSpec(main_category_ids=[1, 2, 3], base_boost_pct=170),
        )
        ev = DokkanConstraintSolver().evaluate_card(lr_gogeta, leader, boss_stage=hard_boss)
        assert ev.base_slot1_viable is False
        assert any("Slot 2/3 Restricted Guard" in p for p in ev.penalty_points)

        # Rotation optimizer keeps LR Gogeta out of Slot 1 behind real Slot 1 tanks
        tank_2 = _mk_card(
            102,
            "Tank Two",
            cids=[1, 2],
            passive="Guards all attacks; reduces damage received by 60%",
        )
        partner_2 = _mk_card(
            103,
            "Partner Two",
            cids=[1, 2],
            passive="Ki +3 and ATK & DEF 200%; launches additional Super Attack",
        )
        floater_1 = _mk_card(
            104,
            "Support Floater 1",
            cids=[1, 2],
            passive="All allies' Ki +3 and DEF +50%; high chance of evading",
        )
        floater_2 = _mk_card(
            105,
            "Support Floater 2",
            cids=[1, 2],
            passive="All allies' Ki +3 and DEF +40%",
        )
        rot_a, rot_b, _ = optimize_rotations_for_team(
            [beast_gohan, lr_gogeta, tank_2, partner_2, floater_1, floater_2],
            boss_stage=hard_boss,
        )
        assert rot_a.slot1.id != 1030481
        assert rot_b.slot1.id != 1030481
        assert calculate_slot2_partner_weight(lr_gogeta, boss_stage=hard_boss) >= 18.0
        assert calculate_slot1_def_priority(
            lr_gogeta, boss_stage=hard_boss
        ) < calculate_slot1_def_priority(beast_gohan, boss_stage=hard_boss)

    @pytest.mark.fast
    def test_rotation_tiebreaking_and_synergy_boundary_safety(self) -> None:
        """Symmetric LR rotation tie-breaking, same-name/None/empty-name safety, and hydration."""
        lr_low_kit = DokkanCard(
            id=501,
            name="LR Low",
            rarity=5,
            element=0,
            base_form=CardForm(form_id=501, form_name="LR Low", element=0),
        )
        lr_high_kit = DokkanCard(
            id=502,
            name="LR High",
            rarity=5,
            element=1,
            passive_skill="Allies' ATK & DEF +30%",
            base_form=CardForm(
                form_id=502,
                form_name="LR High",
                element=1,
                passive_tags=PassiveTags(has_support=True, has_orb_changing=True),
            ),
        )
        assert calculate_slot1_def_priority(lr_low_kit) == calculate_slot1_def_priority(lr_high_kit)
        rot1 = evaluate_rotation_pair(lr_low_kit, lr_high_kit)
        rot2 = evaluate_rotation_pair(lr_high_kit, lr_low_kit)
        assert (rot1.slot1.id, rot1.slot2.id) == (502, 501)
        assert (rot2.slot1.id, rot2.slot2.id) == (502, 501)

        # Same card / same name / None links / empty name safety
        ss_pfb = ["Super Saiyan", "Prepared for Battle"]
        lead = _mk_card(
            101,
            "Goku",
            cids=[17],
            links=ss_pfb,
            lead_spec=LeaderSkillSpec(main_category_ids=[17], base_boost_pct=170.0),
        )
        same_name = _mk_card(302, "Goku", cids=[17], links=ss_pfb)
        diff_name = _mk_card(303, "Vegeta", cids=[17], links=ss_pfb)
        assert calculate_link_synergy(lead, lead) == (0.0, [], [])
        assert calculate_link_synergy(lead, same_name) == (0.0, [], [])
        assert rate_sub_unit(diff_name, lead) > rate_sub_unit(same_name, lead)
        assert calculate_link_synergy(
            DokkanCard(id=201, name="A", element=0, links=cast("Any", None)),
            DokkanCard(id=202, name="B", element=1, links=cast("Any", None)),
        ) == (0.0, [], [])
        empty_score, _, _ = calculate_link_synergy(
            DokkanCard(id=601, name="", element=0),
            DokkanCard(id=602, name="", element=1),
        )
        assert isinstance(empty_score, float)

        # Already-hydrated RotationPair.from_dict idempotency and mixed dict hydration
        rot = RotationPair(
            slot1=lead,
            slot2=diff_name,
            shared_links=["Super Saiyan"],
            shared_ki_links=[],
            synergy_score=5.0,
        )
        assert RotationPair.from_dict(rot) is rot
        mixed = RotationPair.from_dict(
            {
                "slot1": lead,
                "slot2": diff_name,
                "shared_links": ["Super Saiyan"],
                "shared_ki_links": [],
                "synergy_score": 5.0,
            }
        )
        assert (mixed.slot1.id, mixed.slot2.id) == (lead.id, diff_name.id)
