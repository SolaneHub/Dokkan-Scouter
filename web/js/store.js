/**
 * Dokkan Scouter Event Clearing — Client-side Store & State Manager
 * Loads static JSON bundles, persists user box in localStorage, handles
 * hash routing (#events, #solver/:eventId, #box, #missions/:eventId),
 * and encodes/decodes shareable team URLs (?t=...).
 */

const BOX_STORAGE_KEY = 'dokkan_scouter_box_v2';

const DOKKANDB_CHAR_ASSETS = 'layout/en/image/character_folder';
const ASSET_PREFIXES = [
  'https://api.dokkandb.com/assets/',
  'https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets/',
];
/** @type {Record<string, number>} */
const ELEMENT_CODE = { AGL: 0, TEQ: 1, INT: 2, STR: 3, PHY: 4 };

/**
 * Routes allowlisted DokkanDB/Supabase asset URLs through the local disk-cached `/api/asset` proxy.
 * @param {string} urlOrPath
 * @returns {string}
 */
export function toCachedAssetUrl(urlOrPath) {
  if (!urlOrPath) return '';
  for (const prefix of ASSET_PREFIXES) {
    if (urlOrPath.startsWith(prefix)) {
      return `/api/asset?path=${encodeURIComponent(urlOrPath.slice(prefix.length))}`;
    }
  }
  if (!urlOrPath.includes('://')) {
    return `/api/asset?path=${encodeURIComponent(urlOrPath)}`;
  }
  return urlOrPath;
}

/**
 * Builds the official DokkanDB composite thumbnail layer URLs for a card.
 * @param {string} el
 * @param {string} cardClass
 * @param {string} rarity
 */
export function getOfficialFrameUrls(el, cardClass, rarity) {
  const typeDigit = ELEMENT_CODE[el];
  if (typeDigit === undefined) {
    return null;
  }
  const isLr = rarity === 'LR';
  const rareSlug = isLr ? 'lr' : 'ur';
  const rareCode = isLr ? '05' : '04';
  const classPrefix = String(cardClass).toLowerCase() === 'extreme' ? 20 : 10;
  return {
    bgUrl: toCachedAssetUrl(
      `${DOKKANDB_CHAR_ASSETS}/character_thumb_bg/cha_base_0${typeDigit}_${rareCode}.png`
    ),
    rarityUrl: toCachedAssetUrl(`${DOKKANDB_CHAR_ASSETS}/cha_rare_${rareSlug}.png`),
    typeUrl: toCachedAssetUrl(
      `${DOKKANDB_CHAR_ASSETS}/cha_type_icon_${classPrefix + typeDigit}.png`
    ),
  };
}

/**
 * @typedef {{ ownedIds: number[], excludedIds: number[], potentialMap: Record<string, number> }} BoxState
 * @typedef {{ route: "events" | "solver" | "box" | "missions", eventId: string | null }} RouteState
 */

/** @returns {BoxState} */
function createEmptyBox() {
  return {
    ownedIds: [],
    excludedIds: [],
    potentialMap: {},
  };
}

/**
 * Safely normalizes an untrusted box JSON payload.
 * Supports both the web format ({ ownedIds, excludedIds, potentialMap })
 * and the native Desktop user_box.json format ({ cards: [...] } or [...]).
 * @param {unknown} raw
 * @returns {BoxState}
 */
export function normalizeBoxPayload(raw) {
  if (!raw || typeof raw !== 'object') {
    return createEmptyBox();
  }

  /** @type {unknown[] | null} */
  let rawCards = null;
  /** @type {Record<string, unknown> | null} */
  let obj = null;

  if (Array.isArray(raw)) {
    rawCards = raw;
  } else {
    obj = /** @type {Record<string, unknown>} */ (raw);
    if (Array.isArray(obj.cards)) {
      rawCards = obj.cards;
    }
  }

  if (rawCards) {
    /** @type {Set<number>} */
    const ownedSet = new Set();
    /** @type {Record<string, number>} */
    const potentialMap = {};
    for (const entry of rawCards) {
      if (!entry || typeof entry !== 'object') {
        continue;
      }
      const card = /** @type {Record<string, unknown>} */ (entry);
      const id = Number(card.id ?? card.card_id);
      if (!Number.isFinite(id) || id <= 0) {
        continue;
      }
      ownedSet.add(id);
      if (card.is_rainbow === true) {
        potentialMap[String(id)] = 100;
      } else if (card.potential_percent !== undefined && card.potential_percent !== null) {
        const pct = Number(card.potential_percent);
        potentialMap[String(id)] = Number.isFinite(pct)
          ? Math.max(0, Math.min(100, Math.round(pct)))
          : 55;
      } else {
        potentialMap[String(id)] = 55;
      }
    }
    const excludedIds =
      obj && Array.isArray(obj.excludedIds)
        ? [
            ...new Set(
              obj.excludedIds.map((v) => Number(v)).filter((n) => Number.isFinite(n) && n > 0)
            ),
          ]
        : [];
    return { ownedIds: [...ownedSet], excludedIds, potentialMap };
  }

  const record = /** @type {Record<string, unknown>} */ (obj);
  const ownedIds = Array.isArray(record.ownedIds)
    ? [...new Set(record.ownedIds.map((v) => Number(v)).filter((n) => Number.isFinite(n) && n > 0))]
    : [];
  const excludedIds = Array.isArray(record.excludedIds)
    ? [
        ...new Set(
          record.excludedIds.map((v) => Number(v)).filter((n) => Number.isFinite(n) && n > 0)
        ),
      ]
    : [];
  /** @type {Record<string, number>} */
  const potentialMap = {};
  if (record.potentialMap && typeof record.potentialMap === 'object') {
    for (const [k, v] of Object.entries(record.potentialMap)) {
      const pct = Number(v);
      if (Number.isFinite(pct) && pct >= 0 && pct <= 100) {
        potentialMap[String(k)] = Math.round(pct);
      }
    }
  }
  return { ownedIds, excludedIds, potentialMap };
}

const LEADING_HASH_RE = /^#/;
const TRAILING_BASE64_PAD_RE = /[=]+$/u;

/**
 * Parses hash route into { route, eventId }.
 * Supported: #events, #solver/:eventId, #box, #missions/:eventId
 * @param {string} hash
 * @returns {RouteState}
 */
export function parseHashRoute(hash = globalThis.location?.hash ?? '') {
  const cleaned = hash.replace(LEADING_HASH_RE, '').trim();
  if (!cleaned) {
    return { route: 'events', eventId: null };
  }
  const [segment, param] = cleaned.split('/');
  const eventId = param ? decodeURIComponent(param) : null;
  if (segment === 'solver' || segment === 'box' || segment === 'missions' || segment === 'events') {
    return { route: segment, eventId };
  }
  return { route: 'events', eventId: null };
}

/**
 * Formats a RouteState into a hash string.
 * @param {"events" | "solver" | "box" | "missions"} route
 * @param {string | null} [eventId]
 * @returns {string}
 */
export function formatHashRoute(route, eventId = null) {
  if ((route === 'solver' || route === 'missions') && eventId) {
    return `#${route}/${encodeURIComponent(eventId)}`;
  }
  return `#${route}`;
}

/**
 * Serializes a shareable team payload into a URL-safe base64 string (?t=...).
 * @param {Record<string, unknown>} payload
 * @returns {string}
 */
export function encodeShareableTeam(payload) {
  const json = JSON.stringify(payload);
  const bytes = new TextEncoder().encode(json);
  let binary = '';
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replaceAll('+', '-').replaceAll('/', '_').replace(TRAILING_BASE64_PAD_RE, '');
}

/**
 * Decodes a shareable team token from ?t=...
 * @param {string | null} token
 * @returns {Record<string, unknown> | null}
 */
export function decodeShareableTeam(token) {
  if (!token) {
    return null;
  }
  try {
    const base64 = token.replaceAll('-', '+').replaceAll('_', '/');
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0));
    const parsed = JSON.parse(new TextDecoder().decode(bytes));
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

/**
 * Reads ?t=... from the current URL query string.
 * @returns {Record<string, unknown> | null}
 */
export function readShareableTeamFromUrl() {
  const params = new URLSearchParams(globalThis.location?.search ?? '');
  return decodeShareableTeam(params.get('t'));
}

export class ScouterStore {
  constructor() {
    /** @type {Array<Record<string, unknown>>} */
    this.events = [];
    /** @type {Array<Record<string, unknown>>} */
    this.cards = [];
    /** @type {Map<string, Record<string, unknown>>} */
    this.eventById = new Map();
    /** @type {Map<string, string>} */
    this.eventSearchMap = new Map();
    /** @type {Map<number, Record<string, unknown>>} */
    this.cardById = new Map();
    /** @type {Map<number, Set<string>>} */
    this.cardLinksMap = new Map();
    /** @type {Map<number, Set<string>>} */
    this.cardCategoriesMap = new Map();
    /** @type {Map<number, string>} */
    this.cardSearchMap = new Map();
    /** @type {string[]} */
    this.allCategories = [];
    /** @type {BoxState} */
    this.box = createEmptyBox();
    /** @type {RouteState} */
    this.route = parseHashRoute();
    /** @type {Record<string, unknown> | null} */
    this.sharedTeam = readShareableTeamFromUrl();
    /** @type {Set<(store: ScouterStore) => void>} */
    this._listeners = new Set();
    /** @type {boolean | null} */
    this.catalogReady = null;
    this.loaded = false;
  }

  /** Pre-indexes events and cards for O(1) lookup, link sets, and fast search. */
  _buildIndexes() {
    this.eventById.clear();
    this.eventSearchMap.clear();
    for (const ev of this.events) {
      const id = String(ev?.id ?? '');
      if (!id) continue;
      this.eventById.set(id, ev);
      const stages = Array.isArray(ev?.stages) ? ev.stages : [];
      const stageNames = stages.map((s) => String(s?.stage ?? '')).join(' ');
      this.eventSearchMap.set(
        id,
        `${String(ev?.name ?? '')} ${String(ev?.stage ?? '')} ${String(ev?.category ?? '')} ${stageNames}`.toLowerCase()
      );
    }

    this.cardById.clear();
    this.cardLinksMap.clear();
    this.cardCategoriesMap.clear();
    this.cardSearchMap.clear();
    /** @type {Set<string>} */
    const uniqueCats = new Set();

    for (const card of this.cards) {
      const id = Number(card?.id);
      if (!Number.isFinite(id) || id <= 0) continue;
      this.cardById.set(id, card);

      const links = Array.isArray(card?.links) ? card.links.map(String) : [];
      this.cardLinksMap.set(id, new Set(links));

      const cats = Array.isArray(card?.categories) ? card.categories.map(String) : [];
      this.cardCategoriesMap.set(id, new Set(cats));
      for (const cat of cats) {
        if (cat) uniqueCats.add(cat);
      }

      this.cardSearchMap.set(
        id,
        `${String(card?.name ?? '')} ${String(card?.subname ?? '')} ${links.join(' ')} ${cats.join(' ')}`.toLowerCase()
      );
    }

    this.allCategories = [...uniqueCats].sort((a, b) => a.localeCompare(b));
  }

  /** @param {number} id */
  getCardById(id) {
    return this.cardById.get(Number(id)) ?? null;
  }

  /** @param {number} id */
  getCardLinkSet(id) {
    return this.cardLinksMap.get(Number(id)) ?? null;
  }

  /**
   * Returns shared link names between two cards using pre-indexed Sets.
   * @param {Record<string, unknown> | null | undefined} a
   * @param {Record<string, unknown> | null | undefined} b
   * @returns {string[]}
   */
  getSharedLinks(a, b) {
    if (!(a && b)) return [];
    const setA = this.cardLinksMap.get(Number(a.id));
    const setB = this.cardLinksMap.get(Number(b.id));
    if (!(setA && setB) || setA.size === 0 || setB.size === 0) return [];
    /** @type {string[]} */
    const shared = [];
    const smaller = setA.size <= setB.size ? setA : setB;
    const larger = setA.size <= setB.size ? setB : setA;
    for (const link of smaller) {
      if (larger.has(link)) shared.push(link);
    }
    return shared;
  }

  /**
   * Counts shared links between two cards in O(min(|A|, |B|)) using pre-indexed Sets.
   * @param {Record<string, unknown> | null | undefined} a
   * @param {Record<string, unknown> | null | undefined} b
   * @returns {number}
   */
  countSharedLinks(a, b) {
    if (!(a && b)) return 0;
    const setA = this.cardLinksMap.get(Number(a.id));
    const setB = this.cardLinksMap.get(Number(b.id));
    if (!(setA && setB) || setA.size === 0 || setB.size === 0) return 0;
    let shared = 0;
    const smaller = setA.size <= setB.size ? setA : setB;
    const larger = setA.size <= setB.size ? setB : setA;
    for (const link of smaller) {
      if (larger.has(link)) shared += 1;
    }
    return Math.min(7, shared);
  }

  /** @param {string} id */
  getEventById(id) {
    return this.eventById.get(String(id)) ?? null;
  }

  /**
   * Resolves the effective stage payload for an event (supports multi-stage `event.stages`).
   * @param {Record<string, unknown> | null | undefined} event
   * @param {string | number | null | undefined} [stageId]
   * @returns {Record<string, unknown> | null}
   */
  getEventWithStage(event, stageId = null) {
    if (!event) return null;
    const stages = Array.isArray(event.stages) ? event.stages : [];
    if (stages.length === 0) {
      return event;
    }
    const target =
      stageId !== null && stageId !== undefined && stageId !== ''
        ? (stages.find((s) => String(s?.stage_id ?? '') === String(stageId)) ?? stages[0])
        : stages[0];
    if (!target || typeof target !== 'object') {
      return event;
    }
    return {
      ...event,
      active_stage_id: String(target.stage_id ?? ''),
      stage: String(target.stage ?? event.stage ?? ''),
      stamina: target.stamina ?? event.stamina ?? 0,
      phases: Array.isArray(target.phases) ? target.phases : (event.phases ?? []),
      gimmicks: Array.isArray(target.gimmicks) ? target.gimmicks : (event.gimmicks ?? []),
    };
  }

  /** @param {(store: ScouterStore) => void} listener */
  subscribe(listener) {
    this._listeners.add(listener);
    return () => {
      this._listeners.delete(listener);
    };
  }

  emit() {
    for (const listener of this._listeners) {
      listener(this);
    }
  }

  async init() {
    const [eventsRes, cardsRes] = await Promise.all([
      fetch('./data/events.json'),
      fetch('./data/cards.json'),
    ]);

    if (!(eventsRes.ok && cardsRes.ok)) {
      throw new Error('Failed to load static web data bundles.');
    }

    const [eventsData, cardsData] = await Promise.all([eventsRes.json(), cardsRes.json()]);

    this.events = Array.isArray(eventsData?.events) ? eventsData.events : [];
    this.cards = Array.isArray(cardsData?.cards) ? cardsData.cards : [];
    this._buildIndexes();

    const persisted = this.loadBoxFromStorage();
    this.box = persisted ?? createEmptyBox();
    this.loaded = true;
    this.emit();
  }

  /** @returns {BoxState | null} */
  loadBoxFromStorage() {
    try {
      const raw = globalThis.localStorage?.getItem(BOX_STORAGE_KEY);
      if (!raw) {
        return null;
      }
      return normalizeBoxPayload(JSON.parse(raw));
    } catch {
      return null;
    }
  }

  saveBoxToStorage() {
    try {
      globalThis.localStorage?.setItem(BOX_STORAGE_KEY, JSON.stringify(this.box));
    } catch {
      // Ignore quota / privacy-mode storage errors.
    }
  }

  /** @param {BoxState} nextBox */
  setBox(nextBox) {
    this.box = normalizeBoxPayload(nextBox);
    this.saveBoxToStorage();
    this.emit();
  }

  /** @param {string} jsonText */
  importBoxJson(jsonText) {
    const parsed = JSON.parse(jsonText);
    this.setBox(normalizeBoxPayload(parsed));
    return this.box;
  }

  /** @returns {string} */
  exportBoxJson() {
    return JSON.stringify(this.box, null, 2);
  }

  downloadBoxJson(filename = 'box.json') {
    const blob = new Blob([this.exportBoxJson()], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  /**
   * @param {"events" | "solver" | "box" | "missions"} route
   * @param {string | null} [eventId]
   */
  navigate(route, eventId = null) {
    this.route = { route, eventId };
    const nextHash = formatHashRoute(route, eventId);
    if (globalThis.location && globalThis.location.hash !== nextHash) {
      globalThis.location.hash = nextHash;
    }
    this.emit();
  }

  /** @param {Record<string, unknown>} teamPayload */
  buildShareUrl(teamPayload) {
    const token = encodeShareableTeam(teamPayload);
    const url = new URL(globalThis.location.href);
    url.searchParams.set('t', token);
    return url.toString();
  }
}

export const store = new ScouterStore();
