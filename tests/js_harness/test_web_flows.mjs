/**
 * End-to-end in-memory behavioral tests for web/js/ ES modules.
 * Loads web/index.html, a real subset of web/data/*.json, and real ES modules.
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { createFakeDom } from './fake_dom.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const WEB_DIR = path.join(REPO_ROOT, 'web');

const WEB_HTML = fs.readFileSync(path.join(WEB_DIR, 'index.html'), 'utf8');
const RAW_EVENTS = JSON.parse(fs.readFileSync(path.join(WEB_DIR, 'data', 'events.json'), 'utf8'));
const RAW_CARDS = JSON.parse(fs.readFileSync(path.join(WEB_DIR, 'data', 'cards.json'), 'utf8'));
const WARMUP_STILL_IN_PROGRESS_RE = /warm-up is still in progress/i;

// Pick a real deterministic subset of events and cards.
const EVENTS_SUBSET = RAW_EVENTS.events.slice(0, 4);
const CARDS_SUBSET = RAW_CARDS.cards.slice(0, 40);
const DEMO_BOX = {
  ownedIds: CARDS_SUBSET.slice(0, 20).map((c) => Number(c.id)),
  excludedIds: [],
  potentialMap: Object.fromEntries(CARDS_SUBSET.slice(0, 20).map((c) => [String(c.id), 100])),
};

function webModuleUrl(filename, query = '') {
  const base = pathToFileURL(path.join(WEB_DIR, 'js', filename)).href;
  return query ? `${base}?${query}` : base;
}

function makePythonSolvePayload(cards, overrides = {}) {
  const pick = (idx, extra = {}) => {
    const c = cards[idx % cards.length];
    return {
      card_id: Number(c.id),
      name: String(c.name),
      subtitle: String(c.subname ?? ''),
      card_type: `Super ${c.element ?? 'STR'}`,
      rarity: String(c.rarity ?? 'LR'),
      score: Number(c.score ?? 90),
      slot1_def: '1.20M',
      slot2_def: '1.45M',
      worst_sa_dmg: '120K',
      potential_percent: 100,
      links: Array.isArray(c.links) ? c.links : [],
      tags: Array.isArray(c.kit_tags) ? c.kit_tags : ['Guard'],
      ...extra,
    };
  };
  return {
    ok: true,
    solver_engine: 'python',
    rot1: [pick(0, { is_leader: true, slot_badge: 'Leader' }), pick(1)],
    rot2: [pick(2), pick(3)],
    floaters: [pick(4), pick(5), pick(0, { is_friend: true, slot_badge: 'Friend Lead' })],
    bench: [pick(6), pick(7)],
    rot1_shared_links: ['Fierce Battle', 'Prepared for Battle'],
    rot2_shared_links: ['Fierce Battle'],
    rot1_shared_ki_links: ['Prepared for Battle'],
    rot2_shared_ki_links: [],
    tactical_notes: [{ severity: 'ok', title: 'Slot 1 Verified', detail: 'Survives peak SA.' }],
    loadout: {
      items_allowed: true,
      max_item_slots: 2,
      items: [{ name: 'Whis', effect: 'DR +40% for 2 turns' }],
      memory_allowed: false,
      support_memory: null,
    },
    ...overrides,
  };
}

async function flushMicrotasks(ticks = 6) {
  for (let i = 0; i < ticks; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

describe('web/js end-to-end in-memory flows', () => {
  it('bootstraps store, filters events directory, and manages mission selection', async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#events',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const storeMod = await import(webModuleUrl('store.js', 'case=bootstrap'));
      const eventsMod = await import(webModuleUrl('views/events.js', 'case=bootstrap'));
      const missionsMod = await import(webModuleUrl('views/missions.js', 'case=bootstrap'));

      const { ScouterStore } = storeMod;
      const store = new ScouterStore();
      await store.init();

      assert.equal(store.loaded, true);
      assert.equal(store.events.length, EVENTS_SUBSET.length);
      assert.equal(store.cards.length, CARDS_SUBSET.length);
      assert.ok(store.eventById.size === EVENTS_SUBSET.length);
      assert.ok(store.cardById.size === CARDS_SUBSET.length);
      assert.ok(store.allCategories.length > 0);

      // Events view renders directory rows and filters by category tab
      const eventsContainer = dom.document.getElementById('view-events');
      assert.ok(eventsContainer);
      const eventsView = eventsMod.initEventsView(eventsContainer, store);
      eventsView.render();
      assert.ok(eventsContainer.innerHTML.includes(EVENTS_SUBSET[0].name));
      const allRows = eventsContainer.querySelectorAll('tr.events-row');
      assert.equal(allRows.length, EVENTS_SUBSET.length);

      const challengeTab = eventsContainer.querySelector('[data-category-tab="Red Zone"]');
      assert.ok(challengeTab);
      challengeTab.click();
      const filteredRows = eventsContainer.querySelectorAll('tr.events-row');
      assert.ok(filteredRows.length <= EVENTS_SUBSET.length);

      // Missions view renders checklist and persists selections
      const targetEvent = EVENTS_SUBSET.find(
        (e) => Array.isArray(e.missions) && e.missions.length > 0
      );
      assert.ok(targetEvent, 'Expected at least one real event with missions');
      const missionsContainer = dom.document.getElementById('view-missions');
      assert.ok(missionsContainer);
      const missionsView = missionsMod.initMissionsView(missionsContainer, store);
      missionsView.render(targetEvent.id);

      const firstMissionId = String(targetEvent.missions[0].id);
      missionsMod.setSelectedMissionIds(targetEvent.id, [firstMissionId]);
      const selected = missionsMod.getSelectedMissionIds(targetEvent);
      assert.equal(selected.has(firstMissionId), true);
      assert.ok(dom.localStorage.getItem('dokkan_scouter_missions_v1')?.includes(firstMissionId));
    } finally {
      dom.restoreGlobals();
    }
  });

  it('manages box exclusions and persists updates to localStorage', async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#box',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=box'));
      const { initBoxView } = await import(webModuleUrl('views/box.js', 'case=box'));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);

      const boxContainer = dom.document.getElementById('view-box');
      assert.ok(boxContainer);
      const boxView = initBoxView(boxContainer, store);
      boxView.render();

      const tiles = boxContainer.querySelectorAll('[data-tile-id]');
      assert.equal(tiles.length, CARDS_SUBSET.length);
      assert.equal(boxContainer.querySelector('.link-inspector'), null);

      // Multi-select bulk exclude and bulk mark owned
      const multiBtn = boxContainer.querySelector('#btn-box-multiselect');
      assert.ok(multiBtn);
      multiBtn.click();
      assert.ok(boxContainer.querySelector('.box-bulk-bar'));

      const visibleTiles = boxContainer.querySelectorAll('[data-tile-id]');
      const idA = Number(visibleTiles[0].getAttribute('data-tile-id'));
      const idB = Number(visibleTiles[1].getAttribute('data-tile-id'));
      visibleTiles[0].click();
      // Re-query because click triggers re-render
      boxContainer.querySelector(`[data-tile-id="${idB}"]`)?.click();

      assert.ok(boxContainer.querySelector('.box-bulk-count')?.textContent?.includes('2 selected'));
      boxContainer.querySelector('#btn-bulk-mark-excluded')?.click();
      assert.equal(store.box.excludedIds.includes(idA), true);
      assert.equal(store.box.excludedIds.includes(idB), true);
      const persisted = JSON.parse(dom.localStorage.getItem('dokkan_scouter_box_v2') ?? '{}');
      assert.ok(Array.isArray(persisted.excludedIds) && persisted.excludedIds.includes(idA));

      // Select both again and mark owned
      boxContainer.querySelector(`[data-tile-id="${idA}"]`)?.click();
      boxContainer.querySelector(`[data-tile-id="${idB}"]`)?.click();
      boxContainer.querySelector('#btn-bulk-mark-owned')?.click();
      assert.equal(store.box.excludedIds.includes(idA), false);
      assert.equal(store.box.excludedIds.includes(idB), false);

      // Bulk-set HiPo to 100% for multiple owned cards
      boxContainer.querySelector(`[data-tile-id="${idA}"]`)?.click();
      boxContainer.querySelector(`[data-tile-id="${idB}"]`)?.click();
      const hipo100Btn = boxContainer.querySelector('[data-bulk-hipo="100"]');
      assert.ok(hipo100Btn);
      hipo100Btn.click();
      assert.equal(store.box.potentialMap?.[String(idA)], 100);
      assert.equal(store.box.potentialMap?.[String(idB)], 100);

      // Filter by HiPo = 100%
      const hipoSelect = boxContainer.querySelector('#box-hipo-select');
      assert.ok(hipoSelect);
      hipoSelect.value = '100';
      hipoSelect.dispatchEvent({ type: 'change' });
      const filtered100Ids = boxContainer
        .querySelectorAll('[data-tile-id]')
        .map((el) => Number(el.getAttribute('data-tile-id')));
      assert.ok(filtered100Ids.includes(idA));
      assert.ok(filtered100Ids.includes(idB));
      assert.ok(
        filtered100Ids.every((cid) => Number(store.box.potentialMap?.[String(cid)] ?? 55) === 100)
      );
      // Reset all filters immediately
      const resetFiltersBtn = boxContainer.querySelector('#btn-box-reset-filters');
      assert.ok(resetFiltersBtn, 'Expected Reset button while HiPo filter is active');
      resetFiltersBtn.click();
      assert.equal(boxContainer.querySelector('#btn-box-reset-filters'), null);
      assert.equal(boxContainer.querySelectorAll('[data-tile-id]').length, CARDS_SUBSET.length);

      // Exit multi-select mode
      boxContainer.querySelector('#btn-box-multiselect')?.click();
      assert.equal(boxContainer.querySelector('.box-bulk-bar'), null);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('omits ALT/BASE overlay badges on box tiles and cycles HiPo inline', async () => {
    const cardsWithVariant = CARDS_SUBSET.map((c, idx) =>
      idx === 0
        ? { ...c, is_art_variant: true, base_card_id: 1012901 }
        : idx === 1
          ? { ...c, variant_card_ids: [1034761] }
          : c
    );
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#box',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: cardsWithVariant } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=variant'));
      const { initBoxView } = await import(webModuleUrl('views/box.js', 'case=variant'));
      const { initModals } = await import(webModuleUrl('modals/modals.js', 'case=variant'));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      initModals(store);

      const boxContainer = dom.document.getElementById('view-box');
      assert.ok(boxContainer);
      const boxView = initBoxView(boxContainer, store);
      boxView.render();

      assert.equal(
        boxContainer.querySelector('.char-tile-variant-badge'),
        null,
        'Box tiles must not render ALT/BASE overlay badges'
      );

      // Link Inspector side panel is removed from Box
      assert.equal(boxContainer.querySelector('.link-inspector'), null);

      // Opzione B: inline HiPo cycle button updates potentialMap without opening modal
      const targetId = cardsWithVariant[0].id;
      const beforePct = Number(store.box.potentialMap?.[String(targetId)] ?? 55);
      boxContainer.querySelector(`[data-cycle-hipo="${targetId}"]`)?.click();
      const afterPct = Number(store.box.potentialMap?.[String(targetId)] ?? 55);
      assert.notEqual(afterPct, beforePct, 'Expected inline HiPo click to cycle potential %');

      // Clicking card directly toggles Owned <-> Excluded in 1 click
      const toggleId = cardsWithVariant[1].id;
      const wasExcluded = store.box.excludedIds.includes(toggleId);
      boxContainer.querySelector(`[data-tile-id="${toggleId}"]`)?.click();
      assert.equal(
        store.box.excludedIds.includes(toggleId),
        !wasExcluded,
        'Expected clicking Box tile to toggle Owned/Excluded'
      );

      // Discreet external link button opens DokkanDB without toggling ownership
      const openedUrls = [];
      const prevOpen = globalThis.open;
      globalThis.open = (url) => {
        openedUrls.push(String(url));
        return null;
      };
      try {
        boxContainer.querySelector(`[data-open-dokkandb="${toggleId}"]`)?.click();
      } finally {
        globalThis.open = prevOpen;
      }
      assert.ok(
        openedUrls.some((u) => u.endsWith(`/cards/${toggleId}`)),
        'Expected clicking ↗ button to open card on DokkanDB'
      );
      assert.equal(
        store.box.excludedIds.includes(toggleId),
        !wasExcluded,
        'Expected ↗ button not to toggle ownership'
      );
      assert.equal(dom.document.querySelector('.v6-unit-modal'), null);
    } finally {
      dom.restoreGlobals();
    }
  });

  it("uses Python /api/solve response and re-solves on pool switch and Don't Own exclusion", async () => {
    /** @type {Array<Record<string, unknown>>} */
    const solveRequests = [];
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url, init) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === '/api/solve') {
          const body = JSON.parse(String(init?.body ?? '{}'));
          solveRequests.push(body);
          const excludedSet = new Set((body.excludedIds ?? []).map(Number));
          const available = CARDS_SUBSET.filter((c) => !excludedSet.has(Number(c.id)));
          return { body: makePythonSolvePayload(available) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=pysolve'));
      const { initSolverView } = await import(webModuleUrl('solver/solver.js', 'case=pysolve'));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      assert.equal(solveRequests.length, 1);
      assert.equal(solveRequests[0].mode, 'lazy');
      assert.ok(solverContainer.innerHTML.includes('Whis'));
      assert.ok(solverContainer.innerHTML.includes('Whis'));

      // Switch pool: lazy -> bis -> box
      const bisTab = solverContainer.querySelector('[data-pool-tab="bis"]');
      assert.ok(bisTab);
      bisTab.click();
      await flushMicrotasks();
      assert.equal(solveRequests.at(-1)?.mode, 'bis');

      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();
      assert.equal(solveRequests.at(-1)?.mode, 'box');

      // Exclude a unit ("Don't Own") and confirm re-solve sends excludedIds
      const excludedUnitId = Number(CARDS_SUBSET[0].id);
      store.setBox({ ...store.box, excludedIds: [excludedUnitId] });
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      assert.ok(Array.isArray(solveRequests.at(-1)?.excludedIds));
      assert.equal(solveRequests.at(-1).excludedIds.includes(excludedUnitId), true);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('falls back to client-side solver when /api/solve is unavailable', async () => {
    let apiSolveAttempts = 0;
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === '/api/solve') {
          apiSolveAttempts += 1;
          return { status: 404, body: { ok: false, error: 'Not found' } };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=fallback'));
      const { initSolverView } = await import(webModuleUrl('solver/solver.js', 'case=fallback'));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      assert.equal(apiSolveAttempts, 1);
      // Fallback JS solver should render rotations & floaters
      assert.ok(solverContainer.innerHTML.includes('ROTATION 1'));
      assert.ok(solverContainer.innerHTML.includes('ROTATION 2'));
      assert.ok(solverContainer.innerHTML.includes('SLOT 3'));

      // Pool switch should work locally without calling /api/solve again
      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();
      assert.equal(apiSolveAttempts, 1);
      assert.ok(solverContainer.innerHTML.includes('ROTATION 1'));

      // Excluding an owned unit triggers clean client-side recalculation
      const dropId = Number(DEMO_BOX.ownedIds[0]);
      store.setBox({ ...store.box, excludedIds: [dropId] });
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();
      assert.equal(apiSolveAttempts, 1);
      assert.ok(solverContainer.innerHTML.includes('ROTATION 1'));
    } finally {
      dom.restoreGlobals();
    }
  });

  it('omits Bench section from solver DOM', async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === '/api/solve') {
          const payload = makePythonSolvePayload(CARDS_SUBSET);
          payload.bench = CARDS_SUBSET.slice(6, 11).map((c) => ({
            card_id: Number(c.id),
            name: String(c.name),
            card_type: `Super ${c.element ?? 'STR'}`,
            rarity: String(c.rarity ?? 'LR'),
            score: Number(c.score ?? 85),
          }));
          return { body: payload };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=bench'));
      const { initSolverView } = await import(webModuleUrl('solver/solver.js', 'case=bench'));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      assert.equal(
        solverContainer.querySelector('.v6-bench-section'),
        null,
        'Expected .v6-bench-section to be removed from solver DOM'
      );
      assert.equal(solverContainer.querySelectorAll('[data-bench-id]').length, 0);
      assert.equal(solverContainer.querySelector('#btn-bench-toggle'), null);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('aborts in-flight /api/solve on rapid pool switch and retries via #btn-solver-retry', async () => {
    /** @type {Array<{ mode: string, signal?: AbortSignal }>} */
    const calls = [];
    /** @type {Array<() => void>} */
    const pendingResolvers = [];
    let failNext = false;

    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url, init) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === '/api/solve') {
          const body = JSON.parse(String(init?.body ?? '{}'));
          const signal = init?.signal;
          calls.push({ mode: String(body.mode), signal });
          if (calls.length === 1) {
            return await new Promise((resolve, reject) => {
              const onAbort = () => reject(new DOMException('Aborted', 'AbortError'));
              if (signal?.aborted) {
                onAbort();
                return;
              }
              signal?.addEventListener('abort', onAbort, { once: true });
              pendingResolvers.push(() => resolve({ body: makePythonSolvePayload(CARDS_SUBSET) }));
            });
          }
          if (failNext) {
            failNext = false;
            return { status: 500, body: { ok: false, error: 'Temporary solver failure' } };
          }
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=abort-retry'));
      const { initSolverView } = await import(webModuleUrl('solver/solver.js', 'case=abort-retry'));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks(2);

      // First solve is in-flight; rapidly switch pool to BiS before it finishes
      assert.equal(calls.length, 1);
      assert.equal(calls[0].signal?.aborted, false);

      const bisTab = solverContainer.querySelector('[data-pool-tab="bis"]');
      assert.ok(bisTab);
      bisTab.click();
      await flushMicrotasks();

      assert.equal(calls[0].signal?.aborted, true, 'First in-flight solve should be aborted');
      assert.equal(calls.length, 2);
      assert.equal(calls[1].mode, 'bis');
      assert.ok(solverContainer.innerHTML.includes('Whis'));

      // Trigger a 500 error on next pool switch and verify #btn-solver-retry re-emits /api/solve
      failNext = true;
      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();

      const retryBtn = solverContainer.querySelector('#btn-solver-retry');
      assert.ok(retryBtn, 'Expected #btn-solver-retry on solver error state');
      const callsBeforeRetry = calls.length;
      retryBtn.click();
      await flushMicrotasks();

      assert.equal(calls.length, callsBeforeRetry + 1);
      assert.ok(solverContainer.innerHTML.includes('Whis'));
    } finally {
      dom.restoreGlobals();
    }
  });

  it('opens DokkanDB when selecting a unit from the ⌘K Command Palette', async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=cmdk-unit'));
      const { initModals } = await import(webModuleUrl('modals/modals.js', 'case=cmdk-unit'));

      const store = new ScouterStore();
      await store.init();
      const modals = initModals(store);

      const [unit] = CARDS_SUBSET;
      modals.openCommandPalette();
      const input = dom.document.getElementById('cmdk-search');
      assert.ok(input);
      input.value = String(unit.name);
      input.dispatchEvent(new globalThis.Event('input', { bubbles: true }));

      const openedUrls = [];
      const prevOpen = globalThis.open;
      globalThis.open = (url) => {
        openedUrls.push(String(url));
        return null;
      };
      try {
        const unitBtn = [
          ...dom.document.querySelectorAll('#cmdk-results button.cmdk-unit-tile'),
        ].find((btn) => btn.getAttribute('aria-label') === String(unit.name));
        assert.ok(unitBtn, 'Expected matching unit item in ⌘K Command Palette');
        unitBtn.click();
      } finally {
        globalThis.open = prevOpen;
      }

      assert.ok(
        openedUrls.some((u) => u.endsWith(`/cards/${Number(unit.id)}`)),
        'Expected selecting a unit in ⌘K to open DokkanDB'
      );
      assert.equal(dom.document.querySelector('.v6-unit-modal'), null);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('waits for /api/health warmup before dispatching /api/solve', async () => {
    let healthChecks = 0;
    let solveCalls = 0;
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === './api/health') {
          healthChecks += 1;
          return {
            body: { ok: true, catalog_ready: true, catalog_warming: false },
          };
        }
        if (url === '/api/solve') {
          solveCalls += 1;
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=warmup-wait'));
      const { initSolverView } = await import(webModuleUrl('solver/solver.js', 'case=warmup-wait'));

      const store = new ScouterStore();
      await store.init();
      store.catalogReady = false;
      store.setBox(DEMO_BOX);
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks(12);

      assert.equal(healthChecks, 1);
      assert.equal(solveCalls, 1);
      assert.equal(store.catalogReady, true);
      assert.ok(solverContainer.innerHTML.includes('Whis'));
    } finally {
      dom.restoreGlobals();
    }
  });

  it('sends empty ownedIds and excludedIds in box mode when ownedIds is empty', async () => {
    /** @type {Array<Record<string, unknown>>} */
    const solveRequests = [];
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url, init) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === '/api/solve') {
          const body = JSON.parse(String(init?.body ?? '{}'));
          solveRequests.push(body);
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=default-box-owned'));
      const { initSolverView } = await import(
        webModuleUrl('solver/solver.js', 'case=default-box-owned')
      );

      const excludedId = Number(CARDS_SUBSET[0].id);
      const store = new ScouterStore();
      await store.init();
      store.setBox({ ownedIds: [], excludedIds: [excludedId], potentialMap: {} });
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();

      const last = solveRequests.at(-1);
      assert.ok(last);
      assert.equal(last.mode, 'box');
      assert.deepEqual(last.ownedIds, []);
      assert.deepEqual(last.excludedIds, [excludedId]);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('keeps Events rows free of nested role=link wrapping Solve anchor', async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#events',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=events-a11y'));
      const { initEventsView } = await import(webModuleUrl('views/events.js', 'case=events-a11y'));

      const store = new ScouterStore();
      await store.init();
      const eventsContainer = dom.document.getElementById('view-events');
      assert.ok(eventsContainer);
      const eventsView = initEventsView(eventsContainer, store);
      eventsView.render();

      const row = eventsContainer.querySelector('.events-row');
      assert.ok(row);
      assert.equal(row.getAttribute('role'), null);
      assert.ok(row.querySelector('a.event-solve-link'));
    } finally {
      dom.restoreGlobals();
    }
  });

  it('computes consistent ownedCount in Shareable URL modal when ownedIds is empty', async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#box',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=share-owned-count'));
      const { initModals } = await import(
        webModuleUrl('modals/modals.js', 'case=share-owned-count')
      );

      const store = new ScouterStore();
      await store.init();
      const excludedId = Number(CARDS_SUBSET[0].id);
      store.setBox({ ownedIds: [], excludedIds: [excludedId], potentialMap: {} });
      store.route = { route: 'box', eventId: EVENTS_SUBSET[0].id };

      initModals(store);
      const expectedOwned = Math.max(0, store.cards.length - store.box.excludedIds.length);
      globalThis.dispatchEvent(
        new CustomEvent('scouter:modal', {
          cancelable: true,
          detail: { modalType: 'share-url' },
        })
      );

      const urlInput = dom.document.getElementById('modal-share-url');
      assert.ok(urlInput);
      const parsed = new URL(urlInput.value);
      const token = parsed.searchParams.get('t');
      assert.ok(token);
      const b64 = token.replaceAll('-', '+').replaceAll('_', '/');
      const decoded = JSON.parse(Buffer.from(b64, 'base64').toString('utf8'));
      assert.equal(decoded.ownedCount, expectedOwned);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('keeps Stage Missions modal edits in draft state until Apply & Re-Solve', async () => {
    const solveRequests = [];
    const targetEvent =
      EVENTS_SUBSET.find((e) => Array.isArray(e.missions) && e.missions.length > 0) ??
      EVENTS_SUBSET[0];
    const firstMissionId = String(targetEvent.missions[0].id);

    const dom = createFakeDom({
      html: WEB_HTML,
      url: `http://127.0.0.1:8000/#solver/${encodeURIComponent(targetEvent.id)}`,
      fetchHandler: async (url, init) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url.startsWith('/api/missions')) {
          return {
            body: {
              ok: true,
              missions: targetEvent.missions.map((m) => ({
                id: String(m.id),
                name: String(m.label ?? m.id),
                description: String(m.requirement ?? ''),
              })),
              batches: [],
            },
          };
        }
        if (url === '/api/solve') {
          solveRequests.push(JSON.parse(String(init?.body ?? '{}')));
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=missions-draft'));
      const { initSolverView } = await import(
        webModuleUrl('solver/solver.js', 'case=missions-draft')
      );
      const { initModals } = await import(webModuleUrl('modals/modals.js', 'case=missions-draft'));
      const { getSelectedMissionIds } = await import(
        webModuleUrl('views/missions.js', 'case=missions-draft')
      );

      const store = new ScouterStore();
      await store.init();
      store.route = { route: 'solver', eventId: targetEvent.id };

      initModals(store);
      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(targetEvent.id);
      await flushMicrotasks();

      const solvesBeforeModal = solveRequests.length;

      globalThis.dispatchEvent(
        new CustomEvent('scouter:modal', {
          cancelable: true,
          detail: { modalType: 'missions', eventId: targetEvent.id },
        })
      );
      await flushMicrotasks();

      const checkbox = dom.document.querySelector(`[data-mission-check="${firstMissionId}"]`);
      assert.ok(checkbox);
      checkbox.checked = true;
      checkbox.dispatchEvent(new Event('change', { bubbles: true }));
      await flushMicrotasks();

      assert.equal(solveRequests.length, solvesBeforeModal);
      assert.equal(getSelectedMissionIds(targetEvent).has(firstMissionId), false);

      const applyBtn = dom.document.getElementById('modal-solve-missions');
      assert.ok(applyBtn);
      applyBtn.click();
      await flushMicrotasks();

      assert.equal(getSelectedMissionIds(targetEvent).has(firstMissionId), true);
      assert.ok(solveRequests.length > solvesBeforeModal);
    } finally {
      dom.restoreGlobals();
    }
  });

  it('preserves bundle missions on handoff from #missions/:eventId to #solver/:eventId', async () => {
    const solveRequests = [];
    const baseEvent =
      EVENTS_SUBSET.find((e) => Array.isArray(e.missions) && e.missions.length >= 2) ??
      EVENTS_SUBSET[0];
    const mIds = baseEvent.missions.slice(0, 2).map((m) => String(m.id));
    const bundleEvent = {
      ...baseEvent,
      bundles: [
        {
          id: 'bundle_test_1',
          label: 'Test Bundle',
          mission_ids: mIds,
        },
      ],
    };
    const eventsWithBundle = EVENTS_SUBSET.map((e) =>
      String(e.id) === String(baseEvent.id) ? bundleEvent : e
    );

    const dom = createFakeDom({
      html: WEB_HTML,
      url: `http://127.0.0.1:8000/#missions/${encodeURIComponent(bundleEvent.id)}`,
      fetchHandler: async (url, init) => {
        if (url.endsWith('/data/events.json')) return { body: { events: eventsWithBundle } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === '/api/solve') {
          solveRequests.push(JSON.parse(String(init?.body ?? '{}')));
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=missions-handoff'));
      const { initMissionsView, getSelectedMissionIds } = await import(
        webModuleUrl('views/missions.js')
      );
      const { initSolverView } = await import(
        webModuleUrl('solver/solver.js', 'case=missions-handoff')
      );

      const store = new ScouterStore();
      await store.init();
      store.route = { route: 'missions', eventId: bundleEvent.id };

      const missionsContainer = dom.document.getElementById('view-missions');
      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(missionsContainer);
      assert.ok(solverContainer);

      const missionsView = initMissionsView(missionsContainer, store);
      const solverView = initSolverView(solverContainer, store);

      missionsView.render(bundleEvent.id);
      const bundlesGrid = missionsContainer.querySelector('.bundles-grid');
      assert.ok(bundlesGrid, 'Expected .bundles-grid container in missions view');
      assert.equal(
        bundlesGrid.querySelectorAll('.bundle-card').length,
        1,
        'Expected single bundle card rendered inside .bundles-grid'
      );
      const applyBtn = missionsContainer.querySelector('[data-apply-bundle="bundle_test_1"]');
      assert.ok(applyBtn, 'Expected Apply Bundle button in missions view');

      applyBtn.click();
      assert.equal(store.route.route, 'solver');
      assert.equal(String(store.route.eventId), String(bundleEvent.id));

      solverView.render(bundleEvent.id);
      await flushMicrotasks();

      const activeAfterHandoff = getSelectedMissionIds(bundleEvent);
      for (const id of mIds) {
        assert.equal(activeAfterHandoff.has(id), true, `Expected mission ${id} to be preserved`);
      }

      assert.ok(solveRequests.length > 0, 'Expected POST /api/solve to be called');
      const lastBody = solveRequests.at(-1);
      const sentIds = Array.isArray(lastBody.missionIds) ? lastBody.missionIds.map(String) : [];
      for (const id of mIds) {
        assert.equal(sentIds.includes(id), true, `Expected mission ${id} in POST /api/solve`);
      }
    } finally {
      dom.restoreGlobals();
    }
  });

  it('shows inline error alert and Retry button when /api/missions fails, then renders live missions on retry', async () => {
    let missionsCalls = 0;
    const targetEvent =
      EVENTS_SUBSET.find((e) => Array.isArray(e.missions) && e.missions.length > 0) ??
      EVENTS_SUBSET[0];

    const dom = createFakeDom({
      html: WEB_HTML,
      url: `http://127.0.0.1:8000/#solver/${encodeURIComponent(targetEvent.id)}`,
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url.startsWith('/api/missions')) {
          missionsCalls += 1;
          if (missionsCalls === 1) {
            return {
              status: 500,
              body: { ok: false, error: 'Live missions unavailable' },
            };
          }
          return {
            body: {
              ok: true,
              event_id: Number(targetEvent.id) || 1,
              stage_num: 1,
              missions: [
                {
                  id: 9901,
                  name: 'Live Mission Alpha',
                  description: 'Clear with 6 Super Class allies',
                },
              ],
              batches: [
                {
                  index: 1,
                  summary: 'Live Batch 1',
                  mission_ids: [9901],
                },
              ],
            },
          };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=missions-retry'));
      const { initModals } = await import(webModuleUrl('modals/modals.js', 'case=missions-retry'));

      const store = new ScouterStore();
      await store.init();
      store.route = { route: 'solver', eventId: targetEvent.id };
      initModals(store);

      globalThis.dispatchEvent(
        new CustomEvent('scouter:modal', {
          cancelable: true,
          detail: { modalType: 'missions', eventId: targetEvent.id, stageNum: 1 },
        })
      );
      await flushMicrotasks();

      assert.equal(missionsCalls, 1);
      const alertBanner = dom.document.querySelector('[role="alert"]');
      assert.ok(alertBanner, 'Expected inline error banner with role=alert');
      assert.ok(alertBanner.textContent?.includes('Live missions unavailable'));

      const retryBtn = dom.document.getElementById('modal-retry-missions');
      assert.ok(retryBtn, 'Expected Retry button inside error banner');

      retryBtn.click();
      await flushMicrotasks();

      assert.equal(missionsCalls, 2);
      assert.equal(dom.document.querySelector('[role="alert"]'), null);
      const dialog = dom.document.getElementById('web-modal');
      assert.ok(dialog?.innerHTML.includes('Live Mission Alpha'));
      assert.ok(dialog?.innerHTML.includes('Live Batch 1'));
    } finally {
      dom.restoreGlobals();
    }
  });

  it('does not POST /api/solve when warmup deadline expires while catalog is still warming', async () => {
    let healthChecks = 0;
    let solveCalls = 0;
    let nowMs = 1_000_000;
    const realDateNow = Date.now;

    const dom = createFakeDom({
      html: WEB_HTML,
      url: 'http://127.0.0.1:8000/#solver',
      fetchHandler: async (url) => {
        if (url.endsWith('/data/events.json')) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith('/data/cards.json')) return { body: { cards: CARDS_SUBSET } };
        if (url === './api/health') {
          healthChecks += 1;
          // Jump past the 300_000ms warmup deadline on the health response
          nowMs += 300_001;
          return {
            body: { ok: true, catalog_ready: false, catalog_warming: true },
          };
        }
        if (url === '/api/solve') {
          solveCalls += 1;
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();
    Date.now = () => nowMs;

    try {
      const apiMod = await import(webModuleUrl('solver/solver_api.js', 'case=warmup-deadline'));
      assert.equal(apiMod.WARMUP_MAX_MS, 300_000);

      const { ScouterStore } = await import(webModuleUrl('store.js', 'case=warmup-deadline'));
      const { initSolverView } = await import(
        webModuleUrl('solver/solver.js', 'case=warmup-deadline')
      );

      const store = new ScouterStore();
      await store.init();
      store.catalogReady = false;
      store.setBox(DEMO_BOX);
      store.route = { route: 'solver', eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById('view-solver');
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks(12);

      assert.equal(healthChecks, 1);
      assert.equal(solveCalls, 0);
      assert.equal(store.catalogReady, false);
      assert.match(solverContainer.innerHTML, WARMUP_STILL_IN_PROGRESS_RE);
      assert.ok(solverContainer.querySelector('#btn-solver-retry'));
    } finally {
      Date.now = realDateNow;
      dom.restoreGlobals();
    }
  });
});
