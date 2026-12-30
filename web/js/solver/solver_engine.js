/**
 * Dokkan Scouter — Client-Side Solver Engine & Telemetry Helpers
 * Pure, DOM-free constraint solver, KPI metrics, and Python slot normalization.
 */

export const POOLS = [
  { id: 'lazy', label: 'Lazy' },
  { id: 'bis', label: 'BiS' },
  { id: 'box', label: 'My Box' },
];

export const MAX_RANKED_CANDIDATES = 60;
export const MAX_SLOT1_CANDIDATES = 24;
export const SOLVE_TIMEOUT_MS = 30_000;
export const HIPO_OPTIONS = [55, 69, 79, 90, 100];

/** @param {number} current */
export function nextHipoValue(current) {
  const idx = HIPO_OPTIONS.indexOf(current);
  return idx === -1 ? HIPO_OPTIONS[0] : HIPO_OPTIONS[(idx + 1) % HIPO_OPTIONS.length];
}

/** @param {unknown} value */
export function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

/** @param {number} num */
export function formatDef(num) {
  if (!Number.isFinite(num) || num <= 0) {
    return '—';
  }
  if (num >= 1_000_000) {
    return `${(num / 1_000_000).toFixed(2)}M`;
  }
  if (num >= 1_000) {
    return `${Math.round(num / 1_000)}K`;
  }
  return String(Math.round(num));
}

/** @param {string} element */
export function elementClass(element) {
  const normalized = String(element ?? '').toLowerCase();
  if (['agl', 'teq', 'int', 'str', 'phy'].includes(normalized)) {
    return `el-${normalized}`;
  }
  return '';
}

/**
 * Checks whether a card reads like a strong Slot 1 anchor.
 * @param {Record<string, unknown>} card
 */
export function slot1Fitness(card) {
  const tags = Array.isArray(card.kit_tags)
    ? card.kit_tags.map((t) => String(t).toLowerCase())
    : [];
  let bonus = 0;
  if (tags.some((t) => t.includes('slot 1'))) bonus += 240_000;
  if (tags.some((t) => t.includes('guard'))) bonus += 180_000;
  if (tags.some((t) => t.includes('dr '))) bonus += 160_000;
  return Number(card.slot1_def ?? 0) + bonus;
}

/**
 * Extracts category restriction string from an event's missions if present.
 * @param {Record<string, unknown>} event
 * @param {Set<string>} activeMissionIds
 * @returns {string | null}
 */
const REQUIRED_CAT_6_ALLIES_RE = /Clear with 6 (.+?) allies/i;
const CARD_CLASS_PREFIX_RE = /^(Super|Extreme)\s+/i;

export function extractRequiredCategory(event, activeMissionIds) {
  const missions = Array.isArray(event?.missions) ? event.missions : [];
  for (const mission of missions) {
    const id = String(mission?.id ?? '');
    if (!activeMissionIds.has(id)) {
      continue;
    }
    const req = String(mission?.requirement ?? '');
    const match = req.match(REQUIRED_CAT_6_ALLIES_RE);
    if (match?.[1]) {
      return match[1].trim();
    }
  }
  return null;
}

/**
 * Normalizes a Python `pack_team_slot` item into our UI card shape.
 * @param {Record<string, unknown>} slot
 * @param {import("../store.js").ScouterStore} store
 */
export function normalizePythonSlot(slot, store) {
  const cid = Number(slot?.card_id ?? slot?.id ?? 0);
  const localCard = store.getCardById(cid);
  const rawTags = Array.isArray(slot?.tags) ? slot.tags.map(String) : [];
  const localTags = Array.isArray(localCard?.kit_tags) ? localCard.kit_tags.map(String) : [];
  return {
    ...(localCard ?? {}),
    id: cid,
    name: String(slot?.name ?? localCard?.name ?? `Card #${cid}`),
    subname: String(slot?.subtitle ?? localCard?.subname ?? ''),
    element: String(slot?.card_type ?? localCard?.element ?? '')
      .replace(CARD_CLASS_PREFIX_RE, '')
      .trim()
      .toUpperCase(),
    rarity: String(slot?.rarity ?? localCard?.rarity ?? 'UR'),
    thumb_url: String(slot?.thumb_url ?? localCard?.thumb_url ?? ''),
    art_url: String(slot?.art_url ?? localCard?.art_url ?? ''),
    score: Number(slot?.score ?? localCard?.score ?? 0),
    kit_tags: rawTags.length > 0 ? rawTags : localTags,
    links: Array.isArray(slot?.links) ? slot.links.map(String) : (localCard?.links ?? []),
    forms: Array.isArray(slot?.forms) ? slot.forms : [],
    py_slot1_def: typeof slot?.slot1_def === 'string' ? slot.slot1_def : null,
    py_slot2_def: typeof slot?.slot2_def === 'string' ? slot.slot2_def : null,
    py_worst_sa: typeof slot?.worst_sa_dmg === 'string' ? slot.worst_sa_dmg : null,
    py_potential: Number(slot?.potential_percent ?? 0) || null,
    is_friend: Boolean(
      slot?.is_friend || slot?.is_friend_leader || slot?.slot_badge === 'Friend Lead'
    ),
    is_leader: Boolean(slot?.is_leader || slot?.slot_badge === 'Leader'),
    slot_badge: String(slot?.slot_badge ?? ''),
  };
}

/**
 * Filters store.cards based on active pool, exclusions, and optional category mission.
 * @param {Record<string, unknown>} event
 * @param {"lazy" | "bis" | "box"} activePool
 * @param {Set<string>} activeMissionIds
 * @param {boolean} ignoreCategoryConstraint
 * @param {import("../store.js").ScouterStore} store
 */
export function getEligibleCards(
  event,
  activePool,
  activeMissionIds,
  ignoreCategoryConstraint,
  store
) {
  const ownedSet = new Set(store.box.ownedIds.map(Number));
  const excludedSet = new Set(store.box.excludedIds.map(Number));
  const reqCat = ignoreCategoryConstraint ? null : extractRequiredCategory(event, activeMissionIds);

  return store.cards.filter((card) => {
    const id = Number(card.id);
    if (excludedSet.has(id)) return false;
    if (activePool === 'box' && ownedSet.size > 0 && !ownedSet.has(id)) return false;
    if (reqCat) {
      const cats = store.cardCategoriesMap.get(id);
      if (!cats?.has(reqCat)) return false;
    }
    return true;
  });
}

/**
 * Builds a complete team from eligible cards.
 * Uses bounded top-candidate slices + pre-indexed link Sets to stay well under 50ms on 1,000+ cards.
 * @param {Array<Record<string, unknown>>} eligible
 * @param {import("../store.js").ScouterStore} store
 */
export function solveTeam(eligible, store) {
  if (eligible.length === 0) {
    return null;
  }

  const ranked = [...eligible].sort((a, b) => {
    const scoreDiff = Number(b.score ?? 0) - Number(a.score ?? 0);
    if (scoreDiff !== 0) return scoreDiff;
    const defDiff = Number(b.slot2_def ?? 0) - Number(a.slot2_def ?? 0);
    if (defDiff !== 0) return defDiff;
    return (a.is_art_variant ? 1 : 0) - (b.is_art_variant ? 1 : 0);
  });

  // Deduplicate art variants by canonical base ID, keeping the preferred (base) card first.
  /** @type {Set<number>} */
  const seenCanons = new Set();
  const dedupedRanked = ranked.filter((card) => {
    const cid = Number(card.id);
    const canon = Number(card.base_card_id ?? cid) || cid;
    if (seenCanons.has(canon)) return false;
    seenCanons.add(canon);
    return true;
  });

  // Pre-filter top candidate pool for fast O(1) synergy pairing
  const topCandidates = dedupedRanked.slice(0, MAX_RANKED_CANDIDATES);
  const slot1Pool = [...topCandidates]
    .sort((a, b) => slot1Fitness(b) - slot1Fitness(a))
    .slice(0, MAX_SLOT1_CANDIDATES);

  const used = new Set();

  /** @param {Array<Record<string, unknown>>} list */
  const pickBest = (list) => {
    for (const card of list) {
      if (!used.has(Number(card.id))) {
        used.add(Number(card.id));
        return card;
      }
    }
    return null;
  };

  // Pick 2 Slot 1 anchors
  const r1s1 = pickBest(slot1Pool) ?? dedupedRanked[0];
  const r2s1 = pickBest(slot1Pool) ?? r1s1;

  // Pick Slot 2 partners maximizing shared links + slot2_def from top candidates
  /** @param {Record<string, unknown>} anchor */
  const pickPartner = (anchor) => {
    /** @type {Record<string, unknown> | null} */
    let best = null;
    let bestLinks = -1;
    let bestDef = -1;
    for (const cand of topCandidates) {
      if (used.has(Number(cand.id))) continue;
      const links = store.countSharedLinks(cand, anchor);
      const defVal = Number(cand.slot2_def ?? 0);
      if (links > bestLinks || (links === bestLinks && defVal > bestDef)) {
        best = cand;
        bestLinks = links;
        bestDef = defVal;
      }
    }
    if (best) {
      used.add(Number(best.id));
      return best;
    }
    return anchor;
  };

  const r1s2 = pickPartner(r1s1);
  const r2s2 = pickPartner(r2s1);

  // Pick 2 own floaters + 1 Friend Lead (copy of best leader/anchor)
  const f1 = pickBest(topCandidates) ?? r1s1;
  const f2 = pickBest(topCandidates) ?? r2s1;
  const [friendLead] = dedupedRanked;

  const squad = [r1s1, r1s2, r2s1, r2s2, f1, f2, friendLead];

  return { squad };
}

/**
 * Computes live KPI metrics for the current 7-unit squad.
 * @param {Array<Record<string, unknown>>} squad
 * @param {Record<string, unknown> | null} event
 * @param {import("../store.js").ScouterStore} store
 */
export function computeSquadMetrics(squad, event, store) {
  const [r1s1, r1s2, r2s1, r2s2, f1, f2, friend] = squad;
  const r1Links = store.countSharedLinks(r1s1, r1s2);
  const r2Links = store.countSharedLinks(r2s1, r2s2);
  const floaterLinks =
    (store.countSharedLinks(r1s2, f1) +
      store.countSharedLinks(r2s2, f2) +
      store.countSharedLinks(r1s2, friend)) /
    3;
  const avgLinks = (r1Links + r2Links + floaterLinks) / 3;

  const avgDef =
    squad.reduce((sum, card, idx) => {
      const defVal =
        idx === 0 || idx === 2 ? Number(card?.slot1_def ?? 0) : Number(card?.slot2_def ?? 0);
      return sum + defVal;
    }, 0) / Math.max(1, squad.length);

  const phases = Array.isArray(event?.phases) ? event.phases : [];
  const peakAtk = phases.reduce((m, p) => Math.max(m, Number(p?.atk ?? 0)), 1_200_000);
  const avgScore =
    squad.reduce((sum, c) => sum + Number(c?.score ?? 0), 0) / Math.max(1, squad.length);

  // Heuristic clear chance clamped to 45% - 99%
  const defRatio = Math.min(1.25, avgDef / Math.max(800_000, peakAtk));
  const rawClear = Math.round(avgScore * 0.58 + defRatio * 24 + avgLinks * 2.8);
  const clearPct = Math.max(45, Math.min(99, rawClear));

  return {
    r1Links,
    r2Links,
    avgLinks,
    avgDef,
    clearPct,
  };
}
