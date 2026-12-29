from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from dokkan_scouter.ai.models.card_models import DokkanCard

logger = logging.getLogger(__name__)

# Curated Tier-1 Support Items ranked strictly from strongest to weakest
TIER_1_SUPPORT_ITEMS: list[dict[str, Any]] = [
    {
        "rank": 1,
        "id": 30505,
        "name": "Whis",
        "effect": "Danno subito ridotto del 40% per 2 turni",
        "rarity": "SSR",
        "tactical_timing": (
            "Usa a cavallo di 2 turni ad alta pressione o durante fasi boss con attacchi AoE / Super Attack letali."
        ),
    },
    {
        "rank": 2,
        "id": 1700,
        "name": "Ghost Usher",
        "effect": "Ritarda tutti gli attacchi nemici per 1 turno",
        "rarity": "SSR",
        "tactical_timing": (
            "Salva-vita immediato: usa quando la salute è critica (< 40%) o le rotazioni iniziali non consentono una difesa solida."
        ),
    },
    {
        "rank": 3,
        "id": 31502,
        "name": "Icarus",
        "effect": "Danno subito ridotto del 35% per 2 turni",
        "rarity": "SSR",
        "tactical_timing": (
            "Ottimo per concatenare la riduzione danno con Whis e mantenere il team protetto per 4 turni consecutivi."
        ),
    },
    {
        "rank": 4,
        "id": 32301,
        "name": "Princess Snake",
        "effect": "Recupera il 55% di HP e riduce i danni subiti del 30% per 1 turno",
        "rarity": "SSR",
        "tactical_timing": (
            "Doppia utilità: cura di emergenza combinata a mitigazione del danno nello stesso turno."
        ),
    },
    {
        "rank": 5,
        "id": 32102,
        "name": "Android #8",
        "effect": "Recupera il 70% di HP e DEF alleati +50% per 2 turni",
        "rarity": "SSR",
        "tactical_timing": (
            "Alternativa eccellente per team basati su statistiche grezze di difesa e cure massive."
        ),
    },
]

# Permanent Support Memories (Buffs lasting for the entire duration of the battle)
# Verified against https://api.dokkandb.com/api/support-memories
CURATED_PERMANENT_MEMORIES: list[dict[str, Any]] = [
    {
        "id": 10002,
        "name": "Goku Gets Married!",
        "categories": ["Goku's Family"],
        "effect": "\"Goku's Family\" Category allies' Ki +1 and ATK & DEF +20% in battle",
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 10007,
        "name": "Reunion Guided by Fate",
        "categories": ["Otherworld Warriors", "Time Limit"],
        "effect": '"Otherworld Warriors" or "Time Limit" Category allies\' Ki +1 and ATK & DEF +20% in battle',
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 20005,
        "name": "Power Level 530000",
        "categories": ["Planet Namek Saga"],
        "class_bonus": "Extreme",
        "effect": (
            '"Planet Namek Saga" Category allies\' ATK & DEF +15% in battle and for 7 turns, '
            '"Planet Namek Saga" Category Extreme Class allies\' Ki +1 and ATK & DEF +7%'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 20006,
        "name": "Warrior Awakened through Fury",
        "categories": ["Planet Namek Saga"],
        "class_bonus": "Super",
        "effect": (
            '"Planet Namek Saga" Category allies\' ATK & DEF +15% in battle and for 7 turns, '
            '"Planet Namek Saga" Category Super Class allies\' Ki +1 and ATK & DEF +7%'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 20014,
        "name": "Declaration of the Cell Games",
        "categories": ["Androids/Cell Saga"],
        "class_bonus": "Extreme",
        "effect": (
            '"Androids/Cell Saga" Category allies\' ATK & DEF +15% in battle and for 7 turns, '
            '"Androids/Cell Saga" Category Extreme Class allies\' Ki +1 and ATK & DEF +7%'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 20015,
        "name": "Gift from Piccolo",
        "categories": ["Androids/Cell Saga"],
        "class_bonus": "Super",
        "effect": (
            '"Androids/Cell Saga" Category allies\' ATK & DEF +15% in battle and for 7 turns, '
            '"Androids/Cell Saga" Category Super Class allies\' Ki +1 and ATK & DEF +7%'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 20016,
        "name": "Wavering Thoughts",
        "categories": ["Androids", "Earthlings"],
        "effect": '"Androids" or "Earthlings" Category allies\' Ki +1 and ATK & DEF +20% in battle',
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 20020,
        "name": "Get Even Stronger!",
        "categories": ["Bond of Master and Disciple"],
        "effect": (
            '"Bond of Master and Disciple" Category allies\' Ki +1 and ATK & DEF +20% in battle '
            'and for 7 turns, "Earth-Bred Fighters" Category allies\' Ki +1'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 20024,
        "name": "Vow to Return",
        "categories": ["Saiyan Saga"],
        "effect": '"Saiyan Saga" Category allies\' ATK & DEF +20% in battle',
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 20025,
        "name": "Buu's Slumber",
        "categories": ["Majin Buu Saga"],
        "effect": '"Majin Buu Saga" Category allies\' ATK & DEF +20% in battle',
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 30006,
        "name": "Farewell, Goku!",
        "categories": ["GT Heroes"],
        "effect": (
            '"GT Heroes" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            'Ki +1 for allies whose names include "Goku"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 30008,
        "name": "Shenron as an Enemy?!",
        "categories": ["Shadow Dragon Saga"],
        "class_bonus": "Extreme",
        "effect": (
            '"Shadow Dragon Saga" Category allies\' Ki +1 and ATK & DEF +20% in battle and '
            '"Shadow Dragon Saga" Category Extreme Class allies\' Ki +2 for 7 turns'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 30012,
        "name": "A Hundred Years Later...",
        "categories": ["Goku's Family", "Vegeta's Family"],
        "effect": '"Goku\'s Family" or "Vegeta\'s Family" Category allies\' ATK & DEF +10% in battle',
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 8,
    },
    {
        "id": 30013,
        "name": "Confident Gogeta",
        "categories": ["Fused Fighters"],
        "effect": (
            '"Fused Fighters" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            '"Shadow Dragon Saga" Category allies\' Ki +1'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 40003,
        "name": "Zen-Ohs' Welcome Words",
        "categories": ["Universe Survival Saga"],
        "effect": (
            '"Universe Survival Saga" Category allies\' Ki +1 and ATK & DEF +20% in battle '
            'and an additional Ki +2 for "Tournament Participants" allies for 7 turns'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 40006,
        "name": "Bulla Is Born!",
        "categories": ["Vegeta's Family"],
        "effect": (
            "\"Vegeta's Family\" Category allies' Ki +1 and ATK & DEF +20% in battle "
            'and an additional Ki +2 for "Bond of Parent and Child" allies for 7 turns'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 40007,
        "name": "Two Zamasus",
        "categories": ["Worldwide Chaos"],
        "effect": (
            '"Worldwide Chaos" Category allies\' Ki +1 and ATK & DEF +20% in battle and for 7 turns, '
            'Ki +2 for allies whose names include "Zamasu" or "Goku Black"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 40009,
        "name": "Trunks and Mai's Departure",
        "categories": ["Future Saga"],
        "effect": (
            '"Future Saga" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            'Ki +1 for allies whose names include "Trunks" or "Mai (Future)"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 40011,
        "name": "Endless Battles of Saiyans",
        "categories": ["Power Beyond Super Saiyan"],
        "effect": (
            '"Power Beyond Super Saiyan" Category allies\' Ki +1 and ATK & DEF +20% in battle '
            'and for 7 turns, "Pure Saiyans" Category allies\' Ki +1'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 40013,
        "name": "Two Zen-Ohs",
        "categories": ["Time Travelers"],
        "effect": (
            '"Time Travelers" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            '"Realm of Gods" Category allies\' Ki +1'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 50003,
        "name": "Kakarot",
        "categories": ["Movie Heroes"],
        "effect": (
            '"Movie Heroes" Category allies\' Ki +1 and ATK & DEF +20% in battle and for 7 turns, '
            'Ki +2 for allies whose names include "Goku"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 10,
    },
    {
        "id": 50006,
        "name": "Cooler's Cold Remark",
        "categories": ["Wicked Bloodline"],
        "effect": (
            '"Wicked Bloodline" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            'Ki +1 for allies whose names include "Cooler"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 50011,
        "name": "God of Destruction's Pride",
        "categories": ["Realm of Gods"],
        "effect": (
            '"Realm of Gods" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            '"Planetary Destruction" Category allies\' Ki +1'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 50012,
        "name": "Super Hero Fading Away",
        "categories": ["Super Heroes"],
        "effect": (
            '"Super Heroes" Category allies\' ATK & DEF +10% in battle and with a "Gamma" ally, '
            "all allies' Ki +2 for 7 turns"
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 50014,
        "name": "Goku and Chi-Chi's Interview",
        "categories": ["Bond of Parent and Child"],
        "effect": (
            '"Bond of Parent and Child" Category allies\' ATK & DEF +10% in battle and for 7 turns, '
            'Ki +1 for allies whose names include "Gohan"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 50015,
        "name": "Broly's Inner Power",
        "categories": ["Movie Bosses", "Revenge"],
        "effect": (
            '"Movie Bosses" or "Revenge" Category allies\' ATK & DEF +10% in battle '
            'and for 7 turns, Ki +1 for allies whose names include "Broly" or "Paragus"'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 50020,
        "name": "Thank You",
        "categories": ["Gifted Warriors", "Pure Saiyans"],
        "effect": '"Gifted Warriors" or "Pure Saiyans" Category allies\' ATK & DEF +10% in battle',
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 9,
    },
    {
        "id": 10003,
        "name": "Training Complete!",
        "categories": [],  # Universal
        "effect": (
            "All allies' ATK & DEF +4000 and Crit +4% for 4000 turns from the start of battle "
            'and "Turtle School" Category allies\' Ki +1 and ATK & DEF +20% for 4 turns'
        ),
        "duration": "Tutta la durata della battaglia (Permanente)",
        "priority": 5,
    },
]


def get_recommended_support_items(
    boss_stage: Any | None = None,
    max_items: int | None = None,
    *,
    no_items: bool = False,
) -> list[dict[str, Any]]:
    """
    Returns the top recommended support items ranked strictly from strongest to weakest.
    Maximum items allowed: 4.
    """
    if no_items:
        return []
    if max_items is not None:
        limit = max_items
    elif boss_stage is not None and getattr(boss_stage, "max_item_slots", None) is not None:
        limit = int(boss_stage.max_item_slots)
    else:
        limit = 4
    if limit <= 0:
        return []

    # English descriptions
    en_desc = {
        30505: (
            "Damage received reduced by 40% for 2 turns",
            "Use during high-pressure turns or against lethal AoE / Super Attacks.",
        ),
        1700: (
            "Delays all enemy attacks for 1 turn",
            "Emergency lifesaver: use when HP is critical (< 40%) or starting rotations lack solid defense.",
        ),
        31502: (
            "Damage received reduced by 35% for 2 turns",
            "Great for chaining damage reduction with Whis for 4 consecutive safe turns.",
        ),
        32301: (
            "Recovers 55% HP and reduces damage received by 30% for 1 turn",
            "Dual-utility: emergency heal combined with damage mitigation in the same turn.",
        ),
        32102: (
            "Recovers 70% HP and allies' DEF +50% for 2 turns",
            "Top pick for teams relying on raw defensive stats and massive healing.",
        ),
    }

    phases = list(getattr(boss_stage, "phases", None) or ()) if boss_stage is not None else []
    prioritize_usher = any(
        getattr(p, "locks_slots", False) or getattr(p, "sa_guaranteed_slot0", False) for p in phases
    )
    ordered = (
        sorted(TIER_1_SUPPORT_ITEMS, key=lambda it: 0 if it.get("id") == 1700 else int(it["rank"]))
        if prioritize_usher
        else TIER_1_SUPPORT_ITEMS
    )

    result: list[dict[str, Any]] = []
    for idx, it in enumerate(ordered[:limit], 1):
        item_id = it.get("id")
        eff, timing = (en_desc.get(item_id) if isinstance(item_id, int) else None) or (
            it["effect"],
            it["tactical_timing"],
        )
        if prioritize_usher and item_id == 1700:
            timing = "Priority pick for Slot Lock / Turn-1 Slot 0 SA: delays all enemy attacks for 1 turn."
        result.append(
            {
                "rank": idx,
                "id": it["id"],
                "name": it["name"],
                "effect": eff,
                "rarity": it["rarity"],
                "tactical_timing": timing,
                "usage": timing,
            }
        )
    return result


def _memory_buff_priority(mem: dict[str, Any]) -> int:
    """Derives tie-break strength from permanent buff text, falling back to configured priority."""
    eff = str(mem.get("effect") or "").lower()
    score = int(mem.get("priority", 0) or 0)
    if "+20%" in eff:
        score += 4
    elif "+15%" in eff:
        score += 2
    if "ki +1" in eff:
        score += 2
    return score


def get_recommended_support_memory(
    team_cards: list[DokkanCard],
    boss_stage: Any | None = None,
) -> dict[str, Any] | None:
    """
    Recommends the best Support Memory prioritizing those that last for the entire battle duration
    ("in battle" / "rest of battle") matching the dominant categories of the synthesized team.
    """
    if boss_stage is not None and getattr(boss_stage, "allow_support_memory", True) is False:
        return None
    if not team_cards:
        universal = CURATED_PERMANENT_MEMORIES[-1]
        return {
            "id": universal.get("id"),
            "name": universal.get("name"),
            "effect": universal.get("effect"),
            "duration": "Entire battle duration (Permanent)",
            "matched_category": "Universal (All allies)",
            "tactical_rationale": "Provides a continuous stat increase for the entire battle.",
        }

    # Normalize category sets once per card (case-insensitive, trimmed)
    card_cat_sets: list[set[str]] = [
        {cat.strip().lower() for cat in card.categories if cat.strip()} for card in team_cards
    ]

    best_memory: dict[str, Any] | None = None
    best_score = -1

    # Check curated permanent memories first (guaranteed permanent battle duration)
    for mem in CURATED_PERMANENT_MEMORIES:
        cats = [str(c).strip() for c in mem.get("categories", []) if str(c).strip()]
        if not cats:
            # Universal memory fallback
            score = 1
        else:
            cats_low = {c.lower() for c in cats}
            # Score based on how many team members belong to targeted categories
            matched_indices = [i for i, cset in enumerate(card_cat_sets) if cset & cats_low]
            if not matched_indices:
                continue
            class_bonus = str(mem.get("class_bonus") or "").strip().lower()
            class_matches = (
                sum(
                    1
                    for i in matched_indices
                    if str(getattr(team_cards[i], "card_class", "") or "").strip().lower()
                    == class_bonus
                )
                if class_bonus
                else 0
            )
            score = (len(matched_indices) * 20) + _memory_buff_priority(mem) + class_matches

        if score > best_score:
            best_score = score
            best_memory = mem

    if best_memory:
        target_cats = best_memory.get("categories", [])
        cat_str = ", ".join(target_cats) if target_cats else "All categories"
        rationale = f"Permanently buffs ({cat_str}) for the entire fight."
        return {
            "id": best_memory.get("id"),
            "name": best_memory.get("name"),
            "effect": best_memory.get("effect"),
            "duration": "Entire battle duration (Permanent)",
            "matched_category": cat_str,
            "tactical_rationale": rationale,
        }

    # Fallback to universal permanent memory
    universal = CURATED_PERMANENT_MEMORIES[-1]
    return {
        "id": universal.get("id"),
        "name": universal.get("name"),
        "effect": universal.get("effect"),
        "duration": "Entire battle duration (Permanent)",
        "matched_category": "Universal (All allies)",
        "tactical_rationale": "Provides a continuous stat increase for the entire battle.",
    }
