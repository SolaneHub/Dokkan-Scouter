"""Offline unit tests for ai/stats_engine.py."""

from __future__ import annotations

import pytest
from tests.harness.fake_dokkandb import FakeDokkanDBClient

from dokkan_scouter.ai.combat.stats_engine import compute_defense_profile


def test_pre_and_post_attack_def_with_and_without_links() -> None:
    """Verify 55% HiPo + double 220% lead + Phase 1/2 + Lv.10 link DEF%."""
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        1001,
        card={"id": 1001, "rarity": 5, "element": 11},  # TEQ (no INT dodge)
        stats={"card_id": 1001, "def_max": 10000, "def_max_eza": None},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value1": 200,
                            "eff_value2": 200,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 4,
                            "calc_option": 2,
                            "efficacy_type": 2,
                            "eff_value1": 50,
                            "eff_value2": 0,
                            "causality_rows": [],
                        },
                    ]
                }
            ]
        },
        links={
            97: {
                "id": 97,
                "efficacies_10": [
                    {"efficacy_type": 2, "calc_option": 2, "eff_value1": 10, "eff_value2": 0}
                ],
            }
        },
    )

    # 0 links: base_def_55 = 12000; lead_mult = 5.4; phase1 = 3.0 -> 12000 * 5.4 * 3.0 = 194400.0
    # post_attack = 194400 * 1.5 = 291600.0
    prof_no_links = compute_defense_profile(1001, lead_pct=220.0, shared_link_ids=[], client=client)
    assert prof_no_links.base_def_55 == 12000
    assert prof_no_links.pre_attack_def == pytest.approx(194400.0)
    assert prof_no_links.post_attack_def == pytest.approx(291600.0)
    assert prof_no_links.int_free_dodge == 0.0

    # With link 97 (+10% DEF): pre = 194400 * 1.1 = 213840.0; post = 213840 * 1.5 = 320760.0
    prof_with_links = compute_defense_profile(
        1001, lead_pct=220.0, shared_link_ids=[97], client=client
    )
    assert prof_with_links.link_def_pct == 10.0
    assert prof_with_links.pre_attack_def == pytest.approx(213840.0)
    assert prof_with_links.post_attack_def == pytest.approx(320760.0)


def test_phase_separation_1030571_and_1032921() -> None:
    """Verify Phase 1 vs Phase 2 separation and conditional exclusion on 1030571 & 1032921."""
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        1030571,
        card={"id": 1030571, "rarity": 5, "element": 13},  # STR? No, 13 is INT in test
        stats={"card_id": 1030571, "def_max": 9000},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 13,
                            "eff_value1": 70,
                            "turn": 6,
                            "is_once": 1,
                            "causality_rows": [{"causality_type": 34}],
                        },
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value1": 200,
                            "eff_value2": 200,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 5,
                            "calc_option": 2,
                            "efficacy_type": 13,
                            "eff_value1": 70,
                            "turn": 999,
                            "is_once": 0,
                            "causality_rows": [{"causality_type": 44}],
                        },
                    ]
                }
            ]
        },
    )
    client.register_card_bundle(
        1032921,
        card={"id": 1032921, "rarity": 5, "element": 14},
        stats={"card_id": 1032921, "def_max": 10081},
        passive={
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
                            "efficacy_type": 13,
                            "eff_value1": 40,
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
                            "efficacy_type": 91,
                            "eff_value1": 10,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 4,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value1": 177,
                            "eff_value2": 177,
                            "causality_rows": [{"causality_type": 3}],
                        },
                    ]
                }
            ]
        },
    )

    p_veg = compute_defense_profile(1030571, lead_pct=220.0, client=client)
    assert p_veg.pre_hit_dr == 0.0
    assert p_veg.temp_pre_hit_dr == 30.0  # 100 - 70
    assert p_veg.temp_dr_turns == 6
    assert p_veg.temp_dr_turns == 6
    assert p_veg.int_free_dodge == 0.0  # element=13 is Super STR, not INT

    p_ui = compute_defense_profile(1032921, lead_pct=220.0, client=client)
    assert p_ui.pre_hit_dr == 60.0  # 100 - 40
    assert p_ui.dodge_chance == 80.0
    assert p_ui.pre_attack_def == 260949.6
    assert p_ui.post_attack_def == 722830.4  # includes +177% Phase 2 Ki-threshold row


def test_int_free_dodge_and_within_turn_dr() -> None:
    """Verify INT (+5% dodge) and Phase 2 within-the-turn DR stacking."""
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        2001,
        card={"id": 2001, "rarity": 5, "element": 12},  # Super INT
        stats={"card_id": 2001, "def_max": 10000},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 13,
                            "eff_value1": 70,
                            "turn": 6,
                            "is_once": 1,
                            "causality_rows": [{"causality_type": 34}],
                        },
                        {
                            "exec_timing_type": 5,
                            "calc_option": 2,
                            "efficacy_type": 98,
                            "eff_value1": 7,
                            "eff_value2": 100,
                            "eff_value3": 4,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 4,
                            "calc_option": 2,
                            "efficacy_type": 2,
                            "eff_value1": 50,
                            "eff_value2": 0,
                            "causality_rows": [],
                        },
                    ]
                }
            ]
        },
    )
    prof = compute_defense_profile(2001, lead_pct=220.0, client=client)
    assert prof.int_free_dodge == 5.0


def test_structured_profile_overrides_regex_false_positives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dokkan_scouter.ai.combat.stats_engine import StructuredDefenseProfile
    from dokkan_scouter.ai.models.card_models import DokkanCard
    from dokkan_scouter.ai.solver.engine import DokkanConstraintSolver

    card = DokkanCard(
        id=999001,
        name="Piccolo Test",
        rarity=4,
        element=10,
        category_ids=[91],
        passive_skill="*Basic effect(s)*\n- Damage reduction rate 70%\n- Guards all attacks",
    )
    fake_prof = StructuredDefenseProfile(
        base_def_55=10_000,
        pre_attack_def=150_000.0,
        post_attack_def=150_000.0,
        pre_hit_dr=30.0,
        post_attack_dr=30.0,
        pre_hit_guard=False,
        post_attack_guard=False,
        dodge_chance=50.0,
        int_free_dodge=0.0,
        link_def_pct=0.0,
        temp_guard_turns=0,
        temp_dr_turns=0,
    )

    def _fake_prof(*_a: object, **_kw: object) -> StructuredDefenseProfile:
        return fake_prof

    monkeypatch.setattr(
        "dokkan_scouter.ai.solver.scoring.try_structured_profile",
        _fake_prof,
    )
    res = DokkanConstraintSolver().evaluate_card(card, card, None)
    assert res.guard_type == "none"


def test_selects_eza_or_seza_variant_over_base_or_pre_eza() -> None:
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        1020341,
        card={"id": 1020341, "element": 12, "optimal_awakening_step": 7},
        stats={"def_init": 6000, "def_max": 10000},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 2,
                            "eff_value1": 150,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        }
                    ],
                },
                {
                    "variant": "eza",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 2,
                            "eff_value1": 200,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        }
                    ],
                },
                {
                    "variant": "pre-eza",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 2,
                            "eff_value1": 150,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        }
                    ],
                },
            ]
        },
    )
    prof = compute_defense_profile(1020341, lead_pct=200.0, client=client)
    # 11200 * (1 + 4.0) * (1 + 2.0) = 168000.0 (EZA 200% DEF, not Base 150% DEF = 140000.0)
    assert prof.pre_attack_def == pytest.approx(168000.0)


def test_phase1_turn1_only_dodge_is_not_treated_as_permanent() -> None:
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        1031221,
        card={"id": 1031221, "element": 14},
        stats={"def_init": 6000, "def_max": 10000},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 91,
                            "eff_value1": 100,
                            "probability": 100,
                            "turn": 1,
                            "is_once": 1,
                            "causality_rows": [],
                        }
                    ],
                }
            ]
        },
    )
    prof = compute_defense_profile(1031221, lead_pct=200.0, client=client)
    assert prof.dodge_chance == 0.0

    # Permanent dodge (is_once=0, turn=1) must be preserved
    client2 = FakeDokkanDBClient()
    client2.register_card_bundle(
        1032921,
        card={"id": 1032921, "element": 14},
        stats={"def_init": 6000, "def_max": 10000},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 91,
                            "eff_value1": 70,
                            "probability": 100,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        }
                    ],
                }
            ]
        },
    )
    prof2 = compute_defense_profile(1032921, lead_pct=200.0, client=client2)
    assert prof2.dodge_chance == 70.0


def test_probabilistic_dr_under_100_is_excluded_from_guaranteed_dr() -> None:
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        999731,
        card={"id": 999731, "element": 14},
        stats={"def_init": 6000, "def_max": 10000},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 13,
                            "eff_value1": 50,
                            "probability": 50,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 13,
                            "eff_value1": 10,
                            "probability": 100,
                            "turn": 1,
                            "is_once": 0,
                            "causality_rows": [],
                        },
                    ],
                }
            ]
        },
    )
    prof = compute_defense_profile(999731, lead_pct=200.0, client=client)
    assert prof.pre_hit_dr == 90.0


def test_phase2_ki_threshold_inclusion_and_high_ki_exclusion() -> None:
    """Verify <=18 Ki (cau_val1<=600) Phase 2 attack rows boost post_attack_def, while >18 Ki is excluded."""
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        999732,
        card={"id": 999732, "rarity": 5, "element": 14},
        stats={"card_id": 999732, "def_max": 10000},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value2": 200,
                            "probability": 100,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 4,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value2": 100,
                            "probability": 100,
                            "causality_rows": [{"causality_type": 3, "cau_val1": 600}],
                        },
                        {
                            "exec_timing_type": 4,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value2": 500,
                            "probability": 100,
                            "causality_rows": [{"causality_type": 3, "cau_val1": 800}],
                        },
                    ]
                }
            ]
        },
    )
    prof = compute_defense_profile(999732, lead_pct=200.0, client=client)
    # Base DEF (10000 + 2000 55% HiPo) * 5.0 (200% lead) * 3.0 (200% Phase 1) = 180000
    assert prof.pre_attack_def == 180000.0
    # Post-attack includes +100% (18 Ki, cau_val1=600) -> 360000, excludes +500% (24 Ki, cau_val1=800)
    assert prof.post_attack_def == 360000.0


def test_compute_defense_profile_scales_by_hidden_potential_table_and_cache() -> None:
    """HiPo tiers (55..100%) read distinct def_table_max entries and never collide in LRU cache."""
    client = FakeDokkanDBClient()
    client.register_card_bundle(
        1034341,
        card={
            "id": 1034341,
            "name": "Gohan (Beast)",
            "rarity": 5,
            "element": 11,
            "def_max": 9869,
        },
        stats={
            "def_max": 9869,
            "def_table_max": {
                "55": 11869,
                "69": 13569,
                "79": 13869,
                "90": 14179,
                "100": 14869,
            },
        },
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value2": 350,
                            "probability": 100,
                            "causality_rows": [],
                        }
                    ]
                }
            ]
        },
    )
    client.register_card_bundle(
        1034342,
        card={
            "id": 1034342,
            "name": "Fallback LR",
            "rarity": 5,
            "element": 11,
            "def_max": 10000,
        },
        stats={"def_max": 10000},
        passive={
            "variants": [
                {
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 3,
                            "eff_value2": 200,
                            "probability": 100,
                            "causality_rows": [],
                        }
                    ]
                }
            ]
        },
    )
    p55 = compute_defense_profile(
        1034341, lead_pct=220.0, client=client, cache_only=True, potential_percent=55
    )
    p79 = compute_defense_profile(
        1034341, lead_pct=220.0, client=client, cache_only=True, potential_percent=79
    )
    p100 = compute_defense_profile(
        1034341, lead_pct=220.0, client=client, cache_only=True, potential_percent=100
    )
    assert p55.base_def_55 == 11869
    assert p79.base_def_55 == 13869
    assert p100.base_def_55 == 14869
    assert p55.pre_attack_def < p79.pre_attack_def < p100.pre_attack_def

    # Fallback without def_table_max scales LR bonus from +2000 (55%) to +5000 (100%).
    fb55 = compute_defense_profile(1034342, lead_pct=200.0, client=client, potential_percent=55)
    fb100 = compute_defense_profile(1034342, lead_pct=200.0, client=client, potential_percent=100)
    assert fb55.base_def_55 == 12000
    assert fb100.base_def_55 == 15000
    assert fb100.pre_attack_def > fb55.pre_attack_def


def test_slot23_calc0_dodge_and_survive_ko_and_cau51_timed_buffs() -> None:
    client = FakeDokkanDBClient()
    # Slot 2/3 calc_option=0 dodge (50%) + Slot 2/3 survive K.O. (eff=52)
    client.register_card_bundle(
        4032131,
        card={"id": 4032131, "element": 12},
        stats={"def_init": 8000, "def_max": 12000},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 91,
                            "eff_value1": 30,
                            "probability": 100,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 11,
                            "calc_option": 0,
                            "efficacy_type": 91,
                            "eff_value1": 50,
                            "probability": 100,
                            "causality_rows": [
                                {"causality_type": 19, "cau_val1": 1},
                                {"causality_type": 19, "cau_val1": 2},
                            ],
                        },
                        {
                            "exec_timing_type": 11,
                            "calc_option": 0,
                            "efficacy_type": 52,
                            "eff_value1": 0,
                            "probability": 100,
                            "causality_rows": [
                                {"causality_type": 19, "cau_val1": 1},
                                {"causality_type": 19, "cau_val1": 2},
                            ],
                        },
                    ],
                }
            ]
        },
    )
    prof = compute_defense_profile(4032131, lead_pct=220.0, client=client)
    assert prof.dodge_chance == 85.0  # 30% base + 50% slot2/3 + 5% INT free dodge
    assert prof.has_survive_ko is True

    # cau=51 timed entry-turn dodge + survive K.O.
    client.register_card_bundle(
        1034201,
        card={"id": 1034201, "element": 12},
        stats={"def_init": 8000, "def_max": 12000},
        passive={
            "variants": [
                {
                    "variant": "base",
                    "rows": [
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 91,
                            "eff_value1": 50,
                            "probability": 100,
                            "causality_rows": [],
                        },
                        {
                            "exec_timing_type": 1,
                            "calc_option": 2,
                            "efficacy_type": 91,
                            "eff_value1": 35,
                            "probability": 100,
                            "causality_rows": [{"causality_type": 51, "cau_val1": 6}],
                        },
                        {
                            "exec_timing_type": 1,
                            "calc_option": 0,
                            "efficacy_type": 52,
                            "eff_value1": 0,
                            "probability": 100,
                            "causality_rows": [{"causality_type": 51, "cau_val1": 4}],
                        },
                    ],
                }
            ]
        },
    )
    p2 = compute_defense_profile(1034201, lead_pct=220.0, client=client)
    assert p2.temp_dodge_turns == 6
    assert p2.temp_dodge_chance == 90.0  # 55% + 35%
    assert p2.has_survive_ko is True


def test_stats_engine_returns_empty_profile_when_calc_missing() -> None:
    fake_db = FakeDokkanDBClient(catalog=[])
    fake_db.seed_card(
        999501,
        {"id": 999501, "element": 11, "rarity": 5, "def_max": 8913, "category_ids": [6]},
    )
    sp = compute_defense_profile(999501, lead_pct=200.0, client=fake_db)
    assert (sp.base_def_55, sp.pre_attack_def, sp.post_attack_def) == (0, 0.0, 0.0)
