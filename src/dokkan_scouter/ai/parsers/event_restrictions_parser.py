"""Pure parser for Dokkan Battle event announcement team-formation restrictions.

Extracts structured ``StageRestrictions`` (banned/allowed/required card IDs, F2P-only,
EZA-only, class/type/category/rarity locks, no-same-name rules) from DokkanDB
``news-details`` announcement body markup, respecting per-stage scopes.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from dokkan_scouter.ai.models.boss_models import BossStage, StageMechanics, StageRestrictions

if TYPE_CHECKING:
    from collections.abc import Sequence

_MARKUP_TAG_RE = re.compile(
    r"\{(?:color|size|outline|shadow|center|date|display)\b[^}]*\}",
    re.IGNORECASE,
)
_CARD_BTN_RE = re.compile(
    r"\{relatedCharacterListBtn:card_id:([\d,\s]+)\}",
    re.IGNORECASE,
)
_SECTION_HEADER_RE = re.compile(r"^\s*=\s*[^=]+\s*=\s*$")

# Stage scope patterns: "Stages 3 to 11", "Stages 3-11", "Stage 2", "Stage 21:"
_STAGE_RANGE_RE = re.compile(
    r"\bstages?\s+(\d+)\s*(?:to|-|~)\s*(\d+)\b",
    re.IGNORECASE,
)
_STAGE_SINGLE_RE = re.compile(
    r"\bstage\s+(\d+)\b",
    re.IGNORECASE,
)
_STAGE_HEADING_RE = re.compile(
    r'^\s*(?:\*\s*)?(?:in\s+)?stage\s+(\d+)(?:\s*[:\-"\u201c]|\s*$)',
    re.IGNORECASE,
)

# Button classification cues
_IGNORE_BTN_RE = re.compile(
    r"advantageous\s+character|special\s+friend|can\s+be\s+extreme\s+z-awakened|"
    r"can\s+be\s+dokkan\s+awakened|awakening\s+medals",
    re.IGNORECASE,
)
_BANNED_BTN_RE = re.compile(
    r"cannot\s+take\s+on|cannot\s+be\s+included|cannot\s+participate|"
    r"prohibited|not\s+allowed\s+on\s+your\s+team|banned\s+character",
    re.IGNORECASE,
)
_REQUIRED_BTN_RE = re.compile(
    r"needs?\s+to\s+be\s+included|must\s+be\s+included|required\s+character|"
    r"required\s+on\s+your\s+team",
    re.IGNORECASE,
)
_ALLOWED_BTN_RE = re.compile(
    r"characters?\s+that\s+can\s+take\s+on|characters?\s+that\s+can\s+participate|"
    r"eligible\s+characters?|characters?\s+that\s+are\s+not\s+listed\s+above\s+cannot|"
    r"other\s+than\s+the\s+(?:ones|specified\s+characters)\s+cannot",
    re.IGNORECASE,
)

# Trait / rule patterns
_F2P_ONLY_RE = re.compile(
    r"only\s+(?:certain\s+)?characters?\s+(?:recruited|obtained)\s+from\s+events|"
    r"only\s+(?:drop|free[- ]to[- ]play|f2p)\s+characters?|"
    r"(?:drop|free[- ]to[- ]play|f2p)\s+characters?\s+only|"
    r"only\s+characters?\s+who\s+can\s+be\s+recruited\s+from\s+events",
    re.IGNORECASE,
)
_EZA_ONLY_RE = re.compile(
    r"only\s+(?:characters?\s+(?:who|that)\s+have\s+been\s+)?extreme\s+z-awakened\s+characters?|"
    r"only\s+characters?\s+(?:who|that)\s+have\s+been\s+extreme\s+z-awakened|"
    r"extreme\s+z-awakened\s+characters?\s+only|"
    r"must\s+(?:be|have\s+been)\s+extreme\s+z-awakened",
    re.IGNORECASE,
)
_SUPER_ONLY_RE = re.compile(
    r"only\s+super\s+class\s+characters?\s+(?:can|may|are\s+allowed)|"
    r"super\s+class\s+characters?\s+only",
    re.IGNORECASE,
)
_EXTREME_ONLY_RE = re.compile(
    r"only\s+extreme\s+class\s+characters?\s+(?:can|may|are\s+allowed)|"
    r"extreme\s+class\s+characters?\s+only",
    re.IGNORECASE,
)
_TYPE_ONLY_RE = re.compile(
    r"only\s+(?:(super|extreme)\s+)?(agl|teq|int|str|phy)\s+type\s+characters?\s+"
    r"(?:can|may|are\s+allowed)|"
    r"(?:(super|extreme)\s+)?(agl|teq|int|str|phy)\s+type\s+characters?\s+only",
    re.IGNORECASE,
)
_CATEGORY_ONLY_RE = re.compile(
    r'(?:can\s+only\s+be\s+attempted\s+by|only)\s+"([^"]+)"\s+category\s+characters?|'
    r'"([^"]+)"\s+category\s+characters?\s+only',
    re.IGNORECASE,
)
_RARITY_ONLY_RE = re.compile(
    r"only\s+(lr|ur|ssr|sr)\s+characters?\s+(?:can|may|are\s+allowed)|"
    r"(lr|ur|ssr|sr)\s+characters?\s+only",
    re.IGNORECASE,
)
_RARITY_BOUND_RE = re.compile(
    r"rarity\s+(lr|ur|ssr|sr)\s+or\s+(lower|higher)",
    re.IGNORECASE,
)
_NO_SAME_NAME_RE = re.compile(
    r"characters?\s+with\s+the\s+same\s+name\s+cannot|"
    r"same[- ]name\s+characters?\s+cannot|"
    r"no\s+characters?\s+with\s+the\s+same\s+name",
    re.IGNORECASE,
)
_NOISE_LINE_RE = re.compile(
    r"skill\s+orb|support\s+item|support\s+memory|dragon\s+stone|awakening\s+medal",
    re.IGNORECASE,
)

# Mechanics patterns
_RAINBOW_KI_MECH_RE = re.compile(
    r"(?:fail\s+to\s+collect|obtain(?:ing|ed)?|collect)\s+.*?rainbow\s+ki\s+spheres?",
    re.IGNORECASE,
)
_NON_RAINBOW_OR_KI_MECH_RE = re.compile(
    r"(?:non-rainbow\s+ki\s+spheres?|gauge\s+will\s+increase\s+every\s+time\s+a\s+ki\s+sphere|"
    r"collect\s+as\s+many\s+(?!rainbow\b)(?:non-rainbow\s+)?ki\s+spheres?)",
    re.IGNORECASE,
)
_KI_DRAIN_OR_SA_COUNT_RE = re.compile(
    r"(?:lower\s+your\s+characters['\u2019]?\s+ki|fail\s+to\s+launch\s+a\s+certain\s+number\s+of\s+super\s+attacks)",
    re.IGNORECASE,
)
_SA_TYPE_TOKENS = r"(Unarmed|Ki\s+Blast|Physical|Other)"
_FAVORS_SA_TYPE_RE = re.compile(
    rf"(?:launch|possess|using|receives\s+an?)\s+{_SA_TYPE_TOKENS}\s+super\s+attacks?",
    re.IGNORECASE,
)
_NULLIFY_SA_TYPE_RE = re.compile(
    rf"nullif(?:y|ies)\s+{_SA_TYPE_TOKENS}\s+super\s+attacks?",
    re.IGNORECASE,
)
_CHARGE_OR_BLITZ_RE = re.compile(
    r"(?:within\s+(?:the\s+first\s+)?\d+\s+charges?|given\s+number\s+of\s+charges|"
    r"fail\s+to\s+clear\s+a\s+phase\s+within|end\s+the\s+battle\s+in\s+a\s+flash|"
    r"deal\s+overwhelming\s+damage\s+before)",
    re.IGNORECASE,
)
_DMG_THRESHOLD_ZERO_RE = re.compile(
    r"damage\s+dealt(?:\s+to\s+\w+)?\s+will\s+become\s+0\s+if\s+the\s+damage\s+dealt\s+does\s+not\s+exceed",
    re.IGNORECASE,
)
_COUNTER_CHAR_RE = re.compile(
    r"(?:characters?\s+whose\s+names?\s+includes?|allies\s+whose\s+names?\s+include)\s+"
    r'["\u201c]([^"\u201d]+)["\u201d]',
    re.IGNORECASE,
)
_COUNTER_CONTEXT_RE = re.compile(
    r"upper\s+hand|advantage|atk\s*&\s*def\s*\+\d+%|ki\s*\+\d+|overwhelming\s+super\s+attack",
    re.IGNORECASE,
)
_RECOMMENDS_STUN_RE = re.compile(
    r"(?:make\s+use\s+of|using|effective\s+against.*?)\s+stunning\s+effects?",
    re.IGNORECASE,
)
_RECOMMENDS_SEAL_RE = re.compile(
    r"(?:make\s+use\s+of|using|effective\s+against.*?)\s+super\s+attack-sealing\s+effects?",
    re.IGNORECASE,
)
_RECOMMENDS_DODGE_RE = re.compile(
    r"(?:make\s+use\s+of|use|using)\s+evasion\s+skills?",
    re.IGNORECASE,
)
_RECOMMENDS_DEBUFF_RE = re.compile(
    r"(?:make\s+use\s+of\s+def\s+reduction|lowering\s+(?:his|her|their|the\s+enemy['\u2019]?s)\s+atk(?:\s+and\s+def)?)",
    re.IGNORECASE,
)
_NO_ITEMS_AND_MEM_RE = re.compile(
    r"support\s+items?\s+and\s+support\s+memor(?:y|ies)\s+are\s+not\s+allowed",
    re.IGNORECASE,
)
_NO_ITEMS_RE = re.compile(
    r"support\s+items?\s+are\s+not\s+allowed",
    re.IGNORECASE,
)
_NO_MEMORY_RE = re.compile(
    r"support\s+memor(?:y|ies)\s+are\s+not\s+allowed",
    re.IGNORECASE,
)
_MAX_ITEMS_RE = re.compile(
    r"(?:up\s+to\s+|bring\s+)?(\d+)\s+types?\s+of\s+support\s+items?",
    re.IGNORECASE,
)
_CLONE_GIMMICK_RE = re.compile(
    r"spot\s+the\s+difference\s+between\s+the\s+real\s+.*?\s+and\s+(?:his|her|their)\s+clones",
    re.IGNORECASE,
)
_FINISHING_BLOW_HOLD_RE = re.compile(
    r"finishing\s+blow.*?pay\s+attention\s+to\s+the\s+ki\s+spheres|exceeds\s+a\s+certain\s+value,\s+the\s+stats\s+of",
    re.IGNORECASE,
)
_OVERWHELMING_KO_RE = re.compile(
    r"launch\s+an\s+overwhelming\s+super\s+attack\s+that\s+results\s+in\s+your\s+defeat",
    re.IGNORECASE,
)

_TYPE_TO_BASE_ELEMENT: dict[str, int] = {
    "agl": 0,
    "teq": 1,
    "int": 2,
    "str": 3,
    "phy": 4,
}
_RARITY_MAP: dict[str, int] = {"sr": 2, "ssr": 3, "ur": 4, "lr": 5}


def _strip_dokkan_markup(text: str) -> str:
    """Strips Dokkan color/size/outline/shadow/date tags while keeping card button tags."""
    return _MARKUP_TAG_RE.sub("", text)


_EVENT_WIDE_RE = re.compile(r"\bthis\s+event\b", re.IGNORECASE)


def _extract_stage_scope(text: str) -> tuple[int, int] | None:
    """Extracts an inclusive (lo, hi) stage range from a line or paragraph, if present."""
    range_match = _STAGE_RANGE_RE.search(text)
    if range_match:
        lo, hi = int(range_match.group(1)), int(range_match.group(2))
        return (min(lo, hi), max(lo, hi))
    single_matches = [int(m.group(1)) for m in _STAGE_SINGLE_RE.finditer(text)]
    if len(single_matches) == 1:
        val = single_matches[0]
        return (val, val)
    return None


def _scope_applies(scope: tuple[int, int] | None, stage_num: int | None) -> bool:
    if scope is None or stage_num is None:
        return True
    return scope[0] <= stage_num <= scope[1]


def _parse_card_ids_csv(raw_csv: str) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for part in raw_csv.split(","):
        tok = part.strip()
        if tok.isdigit():
            cid = int(tok)
            if cid > 0 and cid not in seen:
                seen.add(cid)
                ids.append(cid)
    return ids


def _append_unique(target: list[int], new_ids: list[int]) -> None:
    existing = set(target)
    for cid in new_ids:
        if cid not in existing:
            existing.add(cid)
            target.append(cid)


def _collect_context_window(lines: list[str], idx: int, *, back: int = 8) -> tuple[str, str]:
    """Collects preceding lines (stopping at section headers) and following 2 non-empty lines."""
    prev_lines: list[str] = []
    for j in range(idx - 1, max(-1, idx - back - 1), -1):
        line = lines[j].strip()
        if not line:
            continue
        if _SECTION_HEADER_RE.match(line):
            break
        if _CARD_BTN_RE.search(line):
            # Keep scanning up to find the heading if this is a multi-stage button block
            # (e.g. "Stage 1: {btn} Stage 2: {btn}"), but stop if we already collected a heading
            if any(
                _BANNED_BTN_RE.search(p)
                or _REQUIRED_BTN_RE.search(p)
                or _ALLOWED_BTN_RE.search(p)
                or _IGNORE_BTN_RE.search(p)
                for p in prev_lines
            ):
                break
            continue
        prev_lines.append(line)
    prev_lines.reverse()

    next_lines: list[str] = []
    for j in range(idx + 1, min(len(lines), idx + 5)):
        line = lines[j].strip()
        if not line:
            continue
        if _SECTION_HEADER_RE.match(line) or _CARD_BTN_RE.search(line):
            break
        next_lines.append(line)
        if len(next_lines) >= 2:
            break

    return "\n".join(prev_lines), "\n".join(next_lines)


def _classify_card_button(
    prev_ctx: str,
    next_ctx: str,
    immediate_prev: str,
) -> str | None:
    """Classifies a card_id button into 'banned', 'required', 'allowed', or None (ignore)."""
    # Check immediate heading first so a nearby earlier section doesn't override it
    if _IGNORE_BTN_RE.search(immediate_prev):
        return None
    if _BANNED_BTN_RE.search(immediate_prev):
        return "banned"
    if _REQUIRED_BTN_RE.search(immediate_prev):
        return "required"
    if _ALLOWED_BTN_RE.search(immediate_prev):
        return "allowed"

    # Fall back to broader preceding context + immediate trailing explanation
    if _IGNORE_BTN_RE.search(prev_ctx):
        return None
    if _BANNED_BTN_RE.search(prev_ctx):
        return "banned"
    if _REQUIRED_BTN_RE.search(prev_ctx):
        return "required"
    if _ALLOWED_BTN_RE.search(prev_ctx) or _ALLOWED_BTN_RE.search(next_ctx):
        return "allowed"
    return None


def _parse_trait_rules_from_paragraph(
    paragraph: str,
    restrictions: StageRestrictions,
    stage_num: int | None,
    active_stage_scope: tuple[int, int] | None,
) -> None:
    """Extracts non-card-ID team rules (F2P, EZA, Class, Type, Category, Rarity, Same-Name)."""
    if not paragraph.strip() or _NOISE_LINE_RE.search(paragraph):
        return

    local_scope = _extract_stage_scope(paragraph) or active_stage_scope
    if not _scope_applies(local_scope, stage_num):
        return

    if _F2P_ONLY_RE.search(paragraph):
        restrictions.f2p_only = True
    if _EZA_ONLY_RE.search(paragraph):
        restrictions.eza_only = True
    if _SUPER_ONLY_RE.search(paragraph):
        restrictions.required_class = "Super"
    elif _EXTREME_ONLY_RE.search(paragraph):
        restrictions.required_class = "Extreme"

    type_match = _TYPE_ONLY_RE.search(paragraph)
    if type_match:
        cls_tok = (type_match.group(1) or type_match.group(3) or "").strip().lower()
        type_tok = (type_match.group(2) or type_match.group(4) or "").strip().lower()
        base_el = _TYPE_TO_BASE_ELEMENT.get(type_tok)
        if base_el is not None:
            if cls_tok == "super":
                restrictions.required_class = "Super"
                restrictions.required_element = 10 + base_el
            elif cls_tok == "extreme":
                restrictions.required_class = "Extreme"
                restrictions.required_element = 20 + base_el
            else:
                restrictions.required_element = base_el

    for cat_m in _CATEGORY_ONLY_RE.finditer(paragraph):
        cat_name = (cat_m.group(1) or cat_m.group(2) or "").strip()
        if cat_name and cat_name not in restrictions.required_categories:
            restrictions.required_categories.append(cat_name)

    rar_m = _RARITY_ONLY_RE.search(paragraph)
    if rar_m:
        r_tok = (rar_m.group(1) or rar_m.group(2) or "").strip().lower()
        r_val = _RARITY_MAP.get(r_tok)
        if r_val is not None and r_val not in restrictions.allowed_rarities:
            restrictions.allowed_rarities.append(r_val)

    bound_m = _RARITY_BOUND_RE.search(paragraph)
    if bound_m:
        r_val = _RARITY_MAP.get(bound_m.group(1).strip().lower())
        direction = bound_m.group(2).strip().lower()
        if r_val is not None:
            allowed = (
                [r for r in (2, 3, 4, 5) if r <= r_val]
                if direction == "lower"
                else [r for r in (2, 3, 4, 5) if r >= r_val]
            )
            restrictions.allowed_rarities = allowed

    if _NO_SAME_NAME_RE.search(paragraph):
        restrictions.no_same_name = True


def parse_event_news_restrictions(
    news_descriptions: Sequence[str] | str | None,
    *,
    stage_num: int | None = None,
    announcement_id: int | None = None,
) -> StageRestrictions | None:
    """Parses DokkanDB event news bodies into structured ``StageRestrictions``.

    Args:
        news_descriptions: List of raw announcement body strings (or a single string).
        stage_num: Optional 1-based stage number to evaluate stage-scoped rules against.
            When ``None``, all rules found in the announcement are included.
        announcement_id: Optional DokkanDB announcement ID for traceability.

    Returns:
        A populated ``StageRestrictions`` if any active team-formation restriction was
        found for the target stage, otherwise ``None``.

    """
    if not news_descriptions:
        return None

    raw_bodies = (
        [news_descriptions]
        if isinstance(news_descriptions, str)
        else [str(b) for b in news_descriptions if b]
    )
    if not raw_bodies:
        return None

    restrictions = StageRestrictions(source_announcement_id=announcement_id)

    for raw_body in raw_bodies:
        cleaned = _strip_dokkan_markup(raw_body).replace("\r\n", "\n").replace("\r", "\n")
        lines = cleaned.split("\n")

        active_stage_scope: tuple[int, int] | None = None
        current_para_lines: list[str] = []

        def _flush_paragraph(para_lines: list[str], scope_snapshot: tuple[int, int] | None) -> None:
            if not para_lines:
                return
            para_text = " ".join(para_lines)
            para_lines.clear()
            _parse_trait_rules_from_paragraph(para_text, restrictions, stage_num, scope_snapshot)

        for idx, raw_line in enumerate(lines):
            stripped = raw_line.strip()
            if not stripped:
                _flush_paragraph(current_para_lines, active_stage_scope)
                continue

            if _SECTION_HEADER_RE.match(stripped):
                _flush_paragraph(current_para_lines, active_stage_scope)
                active_stage_scope = None
                continue

            # Update active stage scope when encountering a stage heading line
            heading_match = _STAGE_HEADING_RE.match(stripped)
            if heading_match:
                _flush_paragraph(current_para_lines, active_stage_scope)
                s_val = int(heading_match.group(1))
                active_stage_scope = (s_val, s_val)
                # Keep the rest of the line for paragraph scanning in case it contains a rule
                current_para_lines.append(stripped)
                continue

            btn_matches = list(_CARD_BTN_RE.finditer(stripped))
            if btn_matches:
                _flush_paragraph(current_para_lines, active_stage_scope)
                prev_ctx, next_ctx = _collect_context_window(lines, idx)
                immediate_prev = ""
                for j in range(idx - 1, max(-1, idx - 3), -1):
                    cand = lines[j].strip()
                    if cand and not _CARD_BTN_RE.search(cand):
                        immediate_prev = cand
                        break

                kind = _classify_card_button(prev_ctx, next_ctx, immediate_prev)
                if kind is not None:
                    # Determine stage scope: event-wide heading overrides active stage section
                    if _EVENT_WIDE_RE.search(immediate_prev):
                        btn_scope: tuple[int, int] | None = None
                    else:
                        btn_scope = (
                            _extract_stage_scope(immediate_prev)
                            or _extract_stage_scope(prev_ctx)
                            or active_stage_scope
                        )
                    if _scope_applies(btn_scope, stage_num):
                        for m in btn_matches:
                            card_ids = _parse_card_ids_csv(m.group(1))
                            if kind == "banned":
                                _append_unique(restrictions.banned_card_ids, card_ids)
                            elif kind == "required":
                                _append_unique(restrictions.required_card_ids, card_ids)
                            elif kind == "allowed":
                                _append_unique(restrictions.allowed_card_ids, card_ids)
                continue

            current_para_lines.append(stripped)

        _flush_paragraph(current_para_lines, active_stage_scope)

    if restrictions.is_empty:
        return None
    restrictions.summary_notes = restrictions.describe()
    return restrictions


BossStage.bind_restrictions_parser(parse_event_news_restrictions)


def _normalize_sa_type(raw_tok: str) -> str:
    low = " ".join(raw_tok.strip().lower().split())
    if low == "ki blast":
        return "Ki Blast"
    if low == "unarmed":
        return "Unarmed"
    if low == "physical":
        return "Physical"
    return "Other"


_BODY_STAGE_CUE_RE = re.compile(
    r"(?:not\s+allowed\s+in|brought\s+into)\s+stage\s+(\d+)\b",
    re.IGNORECASE,
)


def _detect_body_default_stage_scope(cleaned_body: str) -> tuple[int, int] | None:
    """If a news body is dedicated to a single stage (e.g. Heroine Stage 1..11), returns (N, N)."""
    cue_nums = {int(m.group(1)) for m in _BODY_STAGE_CUE_RE.finditer(cleaned_body)}
    if len(cue_nums) == 1:
        val = next(iter(cue_nums))
        return (val, val)
    all_nums = {int(m.group(1)) for m in _STAGE_SINGLE_RE.finditer(cleaned_body)}
    if len(all_nums) == 1 and not _STAGE_RANGE_RE.search(cleaned_body):
        val = next(iter(all_nums))
        return (val, val)
    return None


def _parse_mechanics_paragraph(
    paragraph: str,
    mechanics: StageMechanics,
    stage_num: int | None,
    active_stage_scope: tuple[int, int] | None,
) -> None:
    if not paragraph.strip():
        return

    local_scope = _extract_stage_scope(paragraph) or active_stage_scope
    if not _scope_applies(local_scope, stage_num):
        return

    if _NO_ITEMS_AND_MEM_RE.search(paragraph):
        mechanics.max_item_slots_override = 0
        mechanics.allow_support_memory_override = False
    else:
        if _NO_ITEMS_RE.search(paragraph):
            mechanics.max_item_slots_override = 0
        else:
            max_m = _MAX_ITEMS_RE.search(paragraph)
            if max_m:
                mechanics.max_item_slots_override = int(max_m.group(1))
        if _NO_MEMORY_RE.search(paragraph):
            mechanics.allow_support_memory_override = False

    if _RAINBOW_KI_MECH_RE.search(paragraph):
        mechanics.requires_rainbow_ki = True
    if _NON_RAINBOW_OR_KI_MECH_RE.search(paragraph):
        mechanics.requires_ki_spheres = True
    if _KI_DRAIN_OR_SA_COUNT_RE.search(paragraph):
        mechanics.ki_drain_or_super_check = True

    for m in _NULLIFY_SA_TYPE_RE.finditer(paragraph):
        sa_t = _normalize_sa_type(m.group(1))
        if sa_t not in mechanics.nullified_sa_types:
            mechanics.nullified_sa_types.append(sa_t)

    for m in _FAVORS_SA_TYPE_RE.finditer(paragraph):
        sa_t = _normalize_sa_type(m.group(1))
        if sa_t not in mechanics.nullified_sa_types and sa_t not in mechanics.required_sa_types:
            mechanics.required_sa_types.append(sa_t)

    if _CHARGE_OR_BLITZ_RE.search(paragraph):
        mechanics.charge_or_turn_limit = True
    if _DMG_THRESHOLD_ZERO_RE.search(paragraph):
        mechanics.damage_threshold_zero = True

    if _COUNTER_CONTEXT_RE.search(paragraph):
        for cm in _COUNTER_CHAR_RE.finditer(paragraph):
            cname = cm.group(1).strip()
            if cname and cname not in mechanics.counter_character_names:
                mechanics.counter_character_names.append(cname)

    if _RECOMMENDS_STUN_RE.search(paragraph):
        mechanics.recommends_stun = True
    if _RECOMMENDS_SEAL_RE.search(paragraph):
        mechanics.recommends_seal = True
    if _RECOMMENDS_DODGE_RE.search(paragraph):
        mechanics.recommends_dodge = True
    if _RECOMMENDS_DEBUFF_RE.search(paragraph):
        mechanics.recommends_atk_def_down = True

    if _CLONE_GIMMICK_RE.search(paragraph):
        msg = "Spot the real boss vs clones before attacking (clones counter with lethal attack)"
        if msg not in mechanics.manual_play_warnings:
            mechanics.manual_play_warnings.append(msg)
    if _FINISHING_BLOW_HOLD_RE.search(paragraph):
        msg = "Control finishing-blow damage in Phase 3 (excess damage buffs Phase 4 boss)"
        if msg not in mechanics.manual_play_warnings:
            mechanics.manual_play_warnings.append(msg)
    if _OVERWHELMING_KO_RE.search(paragraph):
        msg = "End-of-turn KO Super Attack unless countered or cleared fast"
        if msg not in mechanics.manual_play_warnings:
            mechanics.manual_play_warnings.append(msg)


def parse_event_news_mechanics(
    news_descriptions: Sequence[str] | str | None,
    *,
    stage_num: int | None = None,
    announcement_id: int | None = None,
) -> StageMechanics | None:
    """Parses DokkanDB event news bodies into structured per-stage ``StageMechanics``.

    Returns:
        A populated ``StageMechanics`` if any tactical mechanic or item override was
        detected for ``stage_num``, otherwise ``None``.

    """
    if not news_descriptions:
        return None

    raw_bodies = (
        [news_descriptions]
        if isinstance(news_descriptions, str)
        else [str(b) for b in news_descriptions if b]
    )
    if not raw_bodies:
        return None

    mechanics = StageMechanics(source_announcement_id=announcement_id)

    for raw_body in raw_bodies:
        cleaned = _strip_dokkan_markup(raw_body).replace("\r\n", "\n").replace("\r", "\n")
        body_default_scope = _detect_body_default_stage_scope(cleaned)
        active_stage_scope = body_default_scope
        current_para_lines: list[str] = []

        def _flush_para(para_lines: list[str], scope_snap: tuple[int, int] | None) -> None:
            if not para_lines:
                return
            para_text = " ".join(para_lines)
            para_lines.clear()
            _parse_mechanics_paragraph(para_text, mechanics, stage_num, scope_snap)

        for raw_line in cleaned.split("\n"):
            stripped = raw_line.strip()
            if not stripped:
                _flush_para(current_para_lines, active_stage_scope)
                continue

            if _SECTION_HEADER_RE.match(stripped):
                _flush_para(current_para_lines, active_stage_scope)
                active_stage_scope = body_default_scope
                continue

            heading_match = _STAGE_HEADING_RE.match(stripped)
            if heading_match:
                _flush_para(current_para_lines, active_stage_scope)
                s_val = int(heading_match.group(1))
                active_stage_scope = (s_val, s_val)
                current_para_lines.append(stripped)
                continue

            if _CARD_BTN_RE.search(stripped):
                _flush_para(current_para_lines, active_stage_scope)
                continue

            current_para_lines.append(stripped)

        _flush_para(current_para_lines, active_stage_scope)

    if not mechanics.has_active_mechanics:
        return None
    mechanics.summary_notes = mechanics.describe()
    return mechanics


BossStage.bind_mechanics_parser(parse_event_news_mechanics)

__all__ = [
    "parse_event_news_mechanics",
    "parse_event_news_restrictions",
]
