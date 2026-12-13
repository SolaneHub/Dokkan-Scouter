"""Unit and integration tests for event news team-formation restrictions and solver filtering."""

from __future__ import annotations

from typing import Any

import pytest

from dokkan_scouter.ai.models.boss_models import (
    BossPhase,
    BossStage,
    StageMechanics,
    StageRestrictions,
)
from dokkan_scouter.ai.models.card_models import DokkanCard
from dokkan_scouter.ai.models.skill_models import LeaderSkillSpec
from dokkan_scouter.ai.parsers.dokkandb_parser import infer_is_f2p_flag
from dokkan_scouter.ai.parsers.event_restrictions_parser import (
    parse_event_news_mechanics,
    parse_event_news_restrictions,
)
from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver
from dokkan_scouter.ai.solver.pool import is_card_allowed_by_restrictions

_HEROINE_BATTLE_NEWS = """
{color:#FF9900}- Phase 1:{color} {color:#CC66FF}Super INT Type{color}
* Support Items are not allowed in Stage 11.

* In Stages 3 to 11, certain characters cannot be included
on your team or selected as a Friend. Please tap on the
"Character" button to check the specified characters.

{color:#FF9900}- Characters that cannot take on the stages: {color}
{relatedCharacterListBtn:card_id:1002360,1004070,1006521,1028331}
"""

_SUPPORT_MEMORY_NEWS = """
Only certain characters recruited from events can
attempt this event!

= Event Tips =

Stage 21 "Gift from the Hero"

- Character that needs to be included on your team:
{relatedCharacterListBtn:card_id:1022011}
The following characters can gain an advantage
in battles against the bosses of Stage 21!
"""

_EZA_AREA_NEWS = """
= Event Details =

- Characters that need to be included on your team:
Stage 1:
{relatedCharacterListBtn:card_id:1021441}
Stage 2:
{relatedCharacterListBtn:card_id:1019171}
- Characters that can take on this event:
{relatedCharacterListBtn:card_id:1021441,1019171,1019091,1019221,1019201,1019241,1019101}
* Characters that are not listed above cannot take on this event.
"""

_CELL_MAX_NEWS = """
- Advantageous Characters
{relatedCharacterListBtn:card_id:1025501,1025511}

* In Stage 2, certain characters cannot be included on
your team or selected as a Friend.
- Characters that cannot take on Stage 2:
{relatedCharacterListBtn:card_id:1002360,1002361}
"""


def _make_card(
    card_id: int,
    name: str,
    *,
    element: int = 10,
    rarity: int = 4,
    is_f2p: bool = False,
    is_eza: bool = False,
    categories: list[str] | None = None,
    category_ids: list[int] | None = None,
    is_leader: bool = False,
) -> DokkanCard:
    cats = categories if categories is not None else ["Pure Saiyans"]
    cat_ids = category_ids if category_ids is not None else [17]
    spec = (
        LeaderSkillSpec(
            base_boost_pct=170.0,
            extra_boost_pct=30.0,
            hp_stat_pct=170.0,
            atk_stat_pct=170.0,
            def_stat_pct=170.0,
            main_category_ids=list(cat_ids),
            extra_category_ids=list(cat_ids),
        )
        if is_leader
        else None
    )
    return DokkanCard(
        id=card_id,
        name=name,
        rarity=rarity,
        element=element,
        categories=cats,
        category_ids=cat_ids,
        links=["Prepared for Battle", "Fierce Battle", "Super Saiyan"],
        link_ids=[1, 2, 3],
        leader_skill='"Pure Saiyans" Category Ki +3 and HP, ATK & DEF +170%' if is_leader else "",
        leader_spec=spec,
        passive_skill="ATK & DEF +200%; guards all attacks; reduces damage received by 50%",
        is_f2p=is_f2p,
        is_eza=is_eza,
        has_eza=is_eza,
    )


def test_parse_heroine_battle_stage_scoped_bans() -> None:
    """Stages 1-2 have no bans; Stages 3-11 ban the listed card IDs."""
    assert parse_event_news_restrictions([_HEROINE_BATTLE_NEWS], stage_num=1) is None
    assert parse_event_news_restrictions([_HEROINE_BATTLE_NEWS], stage_num=2) is None

    r3 = parse_event_news_restrictions([_HEROINE_BATTLE_NEWS], stage_num=3, announcement_id=104435)
    assert r3 is not None
    assert r3.banned_card_ids == [1002360, 1004070, 1006521, 1028331]
    assert r3.source_announcement_id == 104435

    r11 = parse_event_news_restrictions([_HEROINE_BATTLE_NEWS], stage_num=11)
    assert r11 is not None
    assert 1002360 in r11.banned_card_ids


def test_parse_support_memory_f2p_and_required_card() -> None:
    """Parses F2P-only rule + stage-specific required character."""
    r21 = parse_event_news_restrictions([_SUPPORT_MEMORY_NEWS], stage_num=21)
    assert r21 is not None
    assert r21.f2p_only is True
    assert r21.required_card_ids == [1022011]

    # Stage 1 still inherits event-wide F2P-only, without Stage 21's required card
    r1 = parse_event_news_restrictions([_SUPPORT_MEMORY_NEWS], stage_num=1)
    assert r1 is not None
    assert r1.f2p_only is True
    assert r1.required_card_ids == []


def test_parse_eza_area_per_stage_required_and_event_wide_whitelist() -> None:
    """Event-wide whitelist applies to all stages while required cards stay per-stage."""
    r1 = parse_event_news_restrictions([_EZA_AREA_NEWS], stage_num=1)
    assert r1 is not None
    assert r1.required_card_ids == [1021441]
    assert len(r1.allowed_card_ids) == 7

    r2 = parse_event_news_restrictions([_EZA_AREA_NEWS], stage_num=2)
    assert r2 is not None
    assert r2.required_card_ids == [1019171]
    assert len(r2.allowed_card_ids) == 7


def test_parse_ignores_advantageous_and_parses_stage_ban() -> None:
    """Advantageous characters are NOT treated as bans or whitelists."""
    assert parse_event_news_restrictions([_CELL_MAX_NEWS], stage_num=1) is None

    r2 = parse_event_news_restrictions([_CELL_MAX_NEWS], stage_num=2)
    assert r2 is not None
    assert r2.banned_card_ids == [1002360, 1002361]
    assert r2.allowed_card_ids == []


def test_parse_trait_rules_eza_class_category_rarity_no_same_name() -> None:
    """Parses EZA-only, Super Class-only, Category-only, LR-only, and no-same-name rules."""
    news = (
        "Only Extreme Z-Awakened characters can attempt this event.\n\n"
        'Stage 1 can only be attempted by "Pure Saiyans" Category characters.\n\n'
        "Super Class characters only.\n\n"
        "Only LR characters can participate.\n\n"
        "Characters with the same name cannot be included on your team."
    )
    r = parse_event_news_restrictions([news], stage_num=1)
    assert r is not None
    assert r.eza_only is True
    assert r.required_class == "Super"
    assert r.required_categories == ["Pure Saiyans"]
    assert r.allowed_rarities == [5]
    assert r.no_same_name is True


def test_infer_is_f2p_flag() -> None:
    """Detects F2P cards from DokkanDB numeric/string tags and potential_board_id."""
    assert infer_is_f2p_flag({"tag": "4"}) is True
    assert infer_is_f2p_flag({"tag": "Free to Play"}) is True
    assert infer_is_f2p_flag({"tag": "0", "potential_board_id": 11}) is True
    assert infer_is_f2p_flag({"tag": "1", "potential_board_id": 22}) is False


def test_banned_id_matches_pre_and_post_z_awaken_family() -> None:
    """Banning 1002360 (pre-Z) must also exclude 1002361 (Z-awakened)."""
    restrictions = StageRestrictions(banned_card_ids=[1002360])
    devilman_z = _make_card(1002361, "Devilman")
    allowed, reason = is_card_allowed_by_restrictions(devilman_z, restrictions)
    assert allowed is False
    assert reason is not None


def test_solver_excludes_banned_cards_from_team_and_friend() -> None:
    """DokkanConstraintSolver excludes banned cards from both owned team and Friend Leader."""
    banned_lead = _make_card(1028331, "Banned Gogeta", is_leader=True)
    legal_lead = _make_card(2000011, "Legal Lead Goku", is_leader=True)
    subs = [_make_card(2000021 + i * 10, f"Warrior {i}") for i in range(6)]
    pool = [banned_lead, legal_lead, *subs]

    stage = BossStage(
        stage_id=7930115,
        event_id=793,
        stage_name="Vs. Brianne de Chateau",
        event_name="Heart-Pounding Heroine Battle",
        restrictions=StageRestrictions(banned_card_ids=[1028330], source_announcement_id=104435),
    )
    res = DokkanConstraintSolver().solve(pool, boss_stage=stage, friend_pool=pool)
    team_ids = {c.id for c in res.team_cards}
    assert 1028331 not in team_ids
    assert res.effective_friend_leader.id != 1028331


def test_solver_enforces_f2p_only_and_eza_only() -> None:
    """Solver filters to F2P-only and EZA-only cards when active on BossStage."""
    summon_card = _make_card(3000011, "Summon LR", is_f2p=False, is_eza=False, is_leader=True)
    f2p_eza_lead = _make_card(3000021, "F2P EZA Lead", is_f2p=True, is_eza=True, is_leader=True)
    f2p_eza_subs = [
        _make_card(3000031 + i * 10, f"F2P EZA Sub {i}", is_f2p=True, is_eza=True) for i in range(5)
    ]
    pool = [summon_card, f2p_eza_lead, *f2p_eza_subs]

    stage = BossStage(
        stage_id=7670212,
        event_id=767,
        stage_name="Stage 21",
        event_name="Behold! Support Memory Boost",
        restrictions=StageRestrictions(f2p_only=True, eza_only=True),
    )
    res = DokkanConstraintSolver().solve(pool, boss_stage=stage, friend_pool=pool)
    assert all(c.is_f2p and c.is_eza for c in res.team_cards)
    assert res.effective_friend_leader.is_f2p
    assert res.effective_friend_leader.is_eza


def test_solver_enforces_required_card_and_raises_when_missing() -> None:
    """Solver guarantees required card is included and raises ValueError if absent."""
    lead = _make_card(4000011, "Lead Goku", is_leader=True)
    req_card = _make_card(1022011, "Required Kid Trunks", is_f2p=True)
    subs = [_make_card(4000021 + i * 10, f"Sub {i}") for i in range(6)]

    stage = BossStage(
        stage_id=7670212,
        event_id=767,
        stage_name="Stage 21",
        event_name="Behold! Support Memory Boost",
        restrictions=StageRestrictions(required_card_ids=[1022011]),
    )
    res = DokkanConstraintSolver().solve([lead, req_card, *subs], boss_stage=stage)
    assert any(c.id == 1022011 for c in res.team_cards)

    with pytest.raises(ValueError, match="required character ID 1022011"):
        DokkanConstraintSolver().solve([lead, *subs], boss_stage=stage)


def test_boss_stage_from_dokkandb_parses_news_descriptions_and_roundtrips() -> None:
    """BossStage.from_dokkandb auto-parses news_descriptions and round-trips via to_dict/from_dict."""
    raw: dict[str, Any] = {
        "event_id": 793,
        "stage_id": 7930115,
        "event_name": "Heart-Pounding Heroine Battle",
        "stage_name": "Vs. Brianne de Chateau",
        "difficulty": 4,
        "announcement_id": 104435,
        "news_descriptions": [_HEROINE_BATTLE_NEWS],
        "phases": [],
    }
    stage = BossStage.from_dokkandb(raw)
    assert stage.restrictions is not None
    assert 1002360 in stage.restrictions.banned_card_ids

    restored = BossStage.from_dict(stage.to_dict())
    assert restored.restrictions is not None
    assert restored.restrictions.banned_card_ids == stage.restrictions.banned_card_ids
    assert restored.restrictions.source_announcement_id == 104435


def test_mission_parser_and_solver_handle_required_character_name() -> None:
    """MissionParser detects required character-name missions as restricted and solver includes them."""
    from dokkan_scouter.ai.solver.mission_solver import MissionBundler, MissionParser

    raw_roshi = {
        "id": 24895,
        "name": 'Clear Stage 6 with "Master Roshi"  on your team.',
        "description": (
            'Clear Stage 6 of the Challenge Event "Heart-Pounding Heroine Battle" '
            'with "Master Roshi" on your team! * Friends do not count. {cards: by_conditions}'
        ),
    }
    raw_peppy = {
        "id": 24893,
        "name": 'Clear Stage 6 with "Peppy Gals"  Category characters on your team.',
        "description": (
            'Clear Stage 6 of the Challenge Event "Heart-Pounding Heroine Battle" once '
            'with at least 4 "Peppy Gals" Category characters on your team!'
        ),
    }
    m_roshi = MissionParser.parse(raw_roshi)
    m_peppy = MissionParser.parse(raw_peppy)

    assert m_roshi.is_restricted is True
    assert m_roshi.required_characters == [(1, "Master Roshi")]
    assert m_roshi.categories == []
    assert "Master Roshi" in m_roshi.display_title

    assert m_peppy.is_restricted is True
    assert m_peppy.categories == [(4, "Peppy Gals")]
    assert m_peppy.required_characters == []

    batch = MissionBundler.create_batch_from_selection([m_peppy, m_roshi])
    assert batch.required_categories == [(4, "Peppy Gals")]
    assert batch.required_characters == [(1, "Master Roshi")]
    assert "Master Roshi" in batch.summary

    lead = _make_card(
        5000011,
        "Master Roshi",
        categories=["DB Saga", "Turtle School"],
        category_ids=[34, 65],
        is_leader=True,
    )
    lead.leader_spec = LeaderSkillSpec(
        base_boost_pct=170.0,
        extra_boost_pct=30.0,
        hp_stat_pct=170.0,
        atk_stat_pct=170.0,
        def_stat_pct=170.0,
        main_category_ids=[4, 34],
        extra_category_ids=[4, 34],
    )
    peppy_units = [
        _make_card(
            5000021 + i * 10,
            f"Peppy Heroine {i}",
            categories=["Peppy Gals", "DB Saga"],
            category_ids=[4, 34],
        )
        for i in range(6)
    ]
    res = DokkanConstraintSolver().solve([lead, *peppy_units], mission_batch=batch)
    passed, _ = batch.matches_team(res.team_cards)
    assert passed is True
    assert any("master roshi" in c.name.lower() for c in res.team_cards)


def test_parse_event_news_mechanics_heroine_and_special_gimmicks() -> None:
    """Parses per-stage orb/SA/blitz/counter mechanics and exact item/memory overrides."""
    pan_body = (
        "- Phase 1: Super STR Type\n"
        "You will lose the fight if you fail to collect a certain number of Rainbow Ki Spheres "
        "within a certain number of turns!\n"
        "* Support Items and Support Memories are not allowed in Stage 1."
    )
    videl_body = (
        "- Phase 1: Super INT Type\n"
        "Launch Unarmed Super Attacks to increase the gauge!\n"
        "- Phase 2: Super TEQ Type\n"
        "Stunning effects and Super Attack-sealing effects are effective against Great Saiyaman!\n"
        "Aim to defeat Great Saiyaman first by lowering his ATK and DEF or using stunning effects.\n"
        "* Up to 1 type of Support Item can be brought into Stage 7."
    )
    kyawei_body = (
        "- Phase 1: Super TEQ Type\n"
        "At the end of the turn, she will launch an overwhelming Super Attack that results in your defeat! "
        'You can gain an upper hand in battle by including characters whose names include "Master Roshi" '
        "on your team!\n"
        "* Support Items are not allowed in Stage 10."
    )
    clones_body = (
        "Be aware that once you attack a clone, he will launch an extremely powerful attack!\n"
        "Spot the difference between the real Gogeta and his clones, then attack the real one!"
    )

    m1 = parse_event_news_mechanics([pan_body, videl_body, kyawei_body], stage_num=1)
    assert m1 is not None
    assert m1.requires_rainbow_ki is True
    assert m1.max_item_slots_override == 0
    assert m1.allow_support_memory_override is False

    m7 = parse_event_news_mechanics([pan_body, videl_body, kyawei_body], stage_num=7)
    assert m7 is not None
    assert m7.required_sa_types == ["Unarmed"]
    assert m7.recommends_stun is True
    assert m7.recommends_atk_def_down is True
    assert m7.max_item_slots_override == 1
    assert m7.allow_support_memory_override is None

    m10 = parse_event_news_mechanics([pan_body, videl_body, kyawei_body], stage_num=10)
    assert m10 is not None
    assert m10.counter_character_names == ["Master Roshi"]
    assert m10.max_item_slots_override == 0
    assert len(m10.manual_play_warnings) == 1

    m_clones = parse_event_news_mechanics([clones_body], stage_num=1)
    assert m_clones is not None
    assert any("clones" in w.lower() for w in m_clones.manual_play_warnings)


def test_boss_stage_from_dokkandb_applies_mechanics_item_overrides() -> None:
    """BossStage.from_dokkandb overrides max_item_slots & allow_support_memory from news."""
    pan_body = (
        "You will lose the fight if you fail to collect a certain number of Rainbow Ki Spheres.\n"
        "* Support Items and Support Memories are not allowed in Stage 1."
    )
    stage = BossStage.from_dokkandb(
        {
            "event_id": 793,
            "stage_id": 7930015,
            "event_name": "Heart-Pounding Heroine Battle",
            "stage_name": "Stage 1",
            "difficulty": 4,
            "news_descriptions": [pan_body],
            "phases": [],
        }
    )
    assert stage.mechanics is not None
    assert stage.mechanics.requires_rainbow_ki is True
    assert stage.max_item_slots == 0
    assert stage.allow_support_memory is False

    restored = BossStage.from_dict(stage.to_dict())
    assert restored.mechanics is not None
    assert restored.mechanics.requires_rainbow_ki is True
    assert restored.max_item_slots == 0
    assert restored.allow_support_memory is False


def test_solver_scores_stage_mechanics_sa_type_and_counter_unit() -> None:
    """Solver rewards Unarmed SA / Rainbow Orb Changers / Counter units and penalizes nullified SA."""
    lead = _make_card(6000011, "Lead Goku", is_leader=True)
    unarmed_card = _make_card(6000021, "Unarmed Fighter")
    unarmed_card.special_types = ["Unarmed"]
    ki_blast_card = _make_card(6000031, "Ki Blast Fighter")
    ki_blast_card.special_types = ["Ki Blast"]
    roshi_card = _make_card(6000041, "Master Roshi (Max Power)")

    solver = DokkanConstraintSolver()
    stage = BossStage(
        stage_id=7930075,
        event_id=793,
        stage_name="Stage 7",
        event_name="Heart-Pounding Heroine Battle",
        mechanics=StageMechanics(
            required_sa_types=["Unarmed"],
            nullified_sa_types=["Ki Blast"],
            counter_character_names=["Master Roshi"],
        ),
    )

    ev_unarmed = solver.evaluate_card(unarmed_card, lead, boss_stage=stage)
    ev_blast = solver.evaluate_card(ki_blast_card, lead, boss_stage=stage)
    ev_roshi = solver.evaluate_card(roshi_card, lead, boss_stage=stage)
    assert ev_unarmed.score > ev_blast.score
    assert any("Unarmed" in cp for cp in ev_unarmed.counter_points)
    assert any("nullified" in pp.lower() for pp in ev_blast.penalty_points)
    assert any("Master Roshi" in cp for cp in ev_roshi.counter_points)


def test_dokkandb_parser_extracts_special_types() -> None:
    """DokkanCard.from_dokkandb populates special_types from DokkanDB card metadata."""
    card = DokkanCard.from_dokkandb(
        {
            "id": 1028331,
            "name": "Gogeta",
            "rarity": 4,
            "element": 14,
            "special_types": ["Ki Blast"],
            "special_types_eza": ["Ki Blast", "Unarmed"],
            "has_eza": True,
        },
        is_eza=True,
    )
    assert card.special_types == ["Ki Blast", "Unarmed"]


def test_solver_enforces_rainbow_orb_changer_for_rainbow_ki_mechanic() -> None:
    """When requires_rainbow_ki is active, solver ensures at least one Rainbow Orb Changer on team."""
    lead = _make_card(7000011, "Lead Goku", is_leader=True)
    strong_subs = [_make_card(7000021 + i * 10, f"Strong Sub {i}") for i in range(5)]
    rb_changer = DokkanCard(
        id=7000091,
        name="Rainbow Changer Unit",
        rarity=4,
        element=10,
        categories=["Pure Saiyans"],
        category_ids=[17],
        links=["Prepared for Battle", "Fierce Battle", "Super Saiyan"],
        link_ids=[1, 2, 3],
        passive_skill=(
            "ATK & DEF +150%; guards all attacks; "
            "randomly changes Ki Spheres of a certain Type to Rainbow Ki Spheres"
        ),
    )

    stage = BossStage(
        stage_id=7930095,
        event_id=793,
        stage_name="Vs. Bulma (Youth)",
        event_name="Heart-Pounding Heroine Battle",
        mechanics=StageMechanics(requires_rainbow_ki=True),
    )
    res = DokkanConstraintSolver().solve([lead, *strong_subs, rb_changer], boss_stage=stage)
    assert any(c.id == 7000091 for c in res.team_cards)


def test_damage_sim_accumulates_def_stacks_in_single_battle_and_resets_in_multi_battle() -> None:
    """Permanent DEF stackers take less SA damage in late phases of a single battle than in multi-battle."""
    lead = _make_card(8000011, "Lead Goku", is_leader=True)
    stacker = DokkanCard(
        id=8000021,
        name="Stacking Gohan",
        rarity=4,
        element=12,
        categories=["Pure Saiyans"],
        category_ids=[17],
        links=["Prepared for Battle"],
        link_ids=[1],
        passive_skill="ATK & DEF +200%; reduces damage received by 30%",
        super_attack="Raises ATK & DEF and causes immense damage to enemy",
    )

    phases_single = [
        BossPhase(
            phase_index=i,
            battle_index=1,
            round_index=i,
            is_new_battle=(i == 1),
            element=12,
            element_name="Super INT",
            hp=100_000_000,
            atk=300_000,
            estimated_sa_damage=1_500_000 if i < 5 else 2_500_000,
        )
        for i in range(1, 6)
    ]
    phases_multi = [
        BossPhase(
            phase_index=i,
            battle_index=i,
            round_index=1,
            is_new_battle=True,
            element=12,
            element_name="Super INT",
            hp=100_000_000,
            atk=300_000,
            estimated_sa_damage=1_500_000 if i < 5 else 2_500_000,
        )
        for i in range(1, 6)
    ]

    solver = DokkanConstraintSolver()
    ev_single = solver.evaluate_card(
        stacker,
        lead,
        boss_stage=BossStage(
            stage_id=9901,
            event_id=99,
            stage_name="Single Battle",
            event_name="Test",
            total_battles=1,
            phases=phases_single,
        ),
    )
    ev_multi = solver.evaluate_card(
        stacker,
        lead,
        boss_stage=BossStage(
            stage_id=9902,
            event_id=99,
            stage_name="Multi Battle",
            event_name="Test",
            total_battles=5,
            phases=phases_multi,
        ),
    )
    assert ev_single.estimated_damage_taken is not None
    assert ev_multi.estimated_damage_taken is not None
    assert ev_single.estimated_damage_taken < ev_multi.estimated_damage_taken
