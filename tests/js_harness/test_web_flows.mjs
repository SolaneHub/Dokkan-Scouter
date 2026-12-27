/**
 * End-to-end in-memory behavioral tests for web/js/ ES modules.
 * Loads web/index.html, a real subset of web/data/*.json, and real ES modules.
 */

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

import { createFakeDom } from "./fake_dom.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const WEB_DIR = path.join(REPO_ROOT, "web");

const WEB_HTML = fs.readFileSync(path.join(WEB_DIR, "index.html"), "utf8");
const RAW_EVENTS = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "data", "events.json"), "utf8"));
const RAW_CARDS = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "data", "cards.json"), "utf8"));
const DEMO_BOX = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "data", "demo_box.json"), "utf8"));

// Pick a real subset of events and cards (including all demo_box IDs + top cards).
const EVENTS_SUBSET = RAW_EVENTS.events.slice(0, 4);
const DEMO_ID_SET = new Set((DEMO_BOX.ownedIds ?? []).map(Number));
const demoCards = RAW_CARDS.cards.filter((c) => DEMO_ID_SET.has(Number(c.id)));
const extraCards = RAW_CARDS.cards.filter((c) => !DEMO_ID_SET.has(Number(c.id))).slice(0, 20);
const CARDS_SUBSET = [...demoCards, ...extraCards];

function webModuleUrl(filename, query = "") {
  const base = pathToFileURL(path.join(WEB_DIR, "js", filename)).href;
  return query ? `${base}?${query}` : base;
}

function makePythonSolvePayload(cards, overrides = {}) {
  const pick = (idx, extra = {}) => {
    const c = cards[idx % cards.length];
    return {
      card_id: Number(c.id),
      name: String(c.name),
      subtitle: String(c.subname ?? ""),
      card_type: `Super ${c.element ?? "STR"}`,
      rarity: String(c.rarity ?? "LR"),
      score: Number(c.score ?? 90),
      slot1_def: "1.20M",
      slot2_def: "1.45M",
      worst_sa_dmg: "120K",
      potential_percent: 100,
      links: Array.isArray(c.links) ? c.links : [],
      tags: Array.isArray(c.kit_tags) ? c.kit_tags : ["Guard"],
      ...extra,
    };
  };
  return {
    ok: true,
    solver_engine: "python",
    rot1: [pick(0, { is_leader: true, slot_badge: "Leader" }), pick(1)],
    rot2: [pick(2), pick(3)],
    floaters: [pick(4), pick(5), pick(0, { is_friend: true, slot_badge: "Friend Lead" })],
    bench: [pick(6), pick(7)],
    rot1_shared_links: ["Fierce Battle", "Prepared for Battle"],
    rot2_shared_links: ["Fierce Battle"],
    rot1_shared_ki_links: ["Prepared for Battle"],
    rot2_shared_ki_links: [],
    tactical_notes: [
      { severity: "ok", title: "Slot 1 Verified", detail: "Survives peak SA." },
    ],
    loadout: {
      items_allowed: true,
      max_item_slots: 2,
      items: [{ name: "Whis", effect: "DR +40% for 2 turns" }],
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

describe("web/js end-to-end in-memory flows", () => {
  it("bootstraps store, filters events directory, and manages mission selection", async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#events",
      fetchHandler: async (url) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const storeMod = await import(webModuleUrl("store.js", "case=bootstrap"));
      const eventsMod = await import(webModuleUrl("events.js", "case=bootstrap"));
      const missionsMod = await import(webModuleUrl("missions.js", "case=bootstrap"));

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
      const eventsContainer = dom.document.getElementById("view-events");
      assert.ok(eventsContainer);
      const eventsView = eventsMod.initEventsView(eventsContainer, store);
      eventsView.render();
      assert.ok(eventsContainer.innerHTML.includes(EVENTS_SUBSET[0].name));
      const allRows = eventsContainer.querySelectorAll("tr.events-row");
      assert.equal(allRows.length, EVENTS_SUBSET.length);

      const challengeTab = eventsContainer.querySelector('[data-category-tab="Red Zone"]');
      assert.ok(challengeTab);
      challengeTab.click();
      const filteredRows = eventsContainer.querySelectorAll("tr.events-row");
      assert.ok(filteredRows.length <= EVENTS_SUBSET.length);

      // Missions view renders checklist and persists selections
      const targetEvent = EVENTS_SUBSET.find((e) => Array.isArray(e.missions) && e.missions.length > 0);
      assert.ok(targetEvent, "Expected at least one real event with missions");
      const missionsContainer = dom.document.getElementById("view-missions");
      assert.ok(missionsContainer);
      const missionsView = missionsMod.initMissionsView(missionsContainer, store);
      missionsView.render(targetEvent.id);

      const firstMissionId = String(targetEvent.missions[0].id);
      missionsMod.setSelectedMissionIds(targetEvent.id, [firstMissionId]);
      const selected = missionsMod.getSelectedMissionIds(targetEvent);
      assert.equal(selected.has(firstMissionId), true);
      assert.ok(dom.localStorage.getItem("dokkan_scouter_missions_v1")?.includes(firstMissionId));
    } finally {
      dom.restoreGlobals();
    }
  });

  it("manages box exclusions and persists updates to localStorage", async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#box",
      fetchHandler: async (url) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl("store.js", "case=box"));
      const { initBoxView } = await import(webModuleUrl("box.js", "case=box"));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);

      const boxContainer = dom.document.getElementById("view-box");
      assert.ok(boxContainer);
      const boxView = initBoxView(boxContainer, store);
      boxView.render();

      const tiles = boxContainer.querySelectorAll("[data-tile-id]");
      assert.equal(tiles.length, CARDS_SUBSET.length);

      // Toggle exclusion ("Don't Own" / Excluded) from inspector button
      const toggleBtn = boxContainer.querySelector("[data-inspector-toggle-state]");
      assert.ok(toggleBtn);
      const toggledId = Number(toggleBtn.getAttribute("data-inspector-toggle-state"));
      assert.ok(toggledId > 0);
      toggleBtn.click();

      assert.equal(store.box.excludedIds.includes(toggledId), true);
      const persisted = JSON.parse(dom.localStorage.getItem("dokkan_scouter_box_v2") ?? "{}");
      assert.ok(Array.isArray(persisted.excludedIds) && persisted.excludedIds.includes(toggledId));
    } finally {
      dom.restoreGlobals();
    }
  });

  it("uses Python /api/solve response and re-solves on pool switch and Don't Own exclusion", async () => {
    /** @type {Array<Record<string, unknown>>} */
    const solveRequests = [];
    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#solver",
      fetchHandler: async (url, init) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        if (url === "/api/solve") {
          const body = JSON.parse(String(init?.body ?? "{}"));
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
      const { ScouterStore } = await import(webModuleUrl("store.js", "case=pysolve"));
      const { initSolverView } = await import(webModuleUrl("solver.js", "case=pysolve"));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: "solver", eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById("view-solver");
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      assert.equal(solveRequests.length, 1);
      assert.equal(solveRequests[0].mode, "lazy");
      assert.ok(solverContainer.innerHTML.includes("Slot 1 Verified"));
      assert.ok(solverContainer.innerHTML.includes("Whis"));

      // Switch pool: lazy -> bis -> box
      const bisTab = solverContainer.querySelector('[data-pool-tab="bis"]');
      assert.ok(bisTab);
      bisTab.click();
      await flushMicrotasks();
      assert.equal(solveRequests.at(-1)?.mode, "bis");

      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();
      assert.equal(solveRequests.at(-1)?.mode, "box");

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

  it("falls back to client-side solver when /api/solve is unavailable", async () => {
    let apiSolveAttempts = 0;
    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#solver",
      fetchHandler: async (url) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        if (url === "/api/solve") {
          apiSolveAttempts += 1;
          return { status: 404, body: { ok: false, error: "Not found" } };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl("store.js", "case=fallback"));
      const { initSolverView } = await import(webModuleUrl("solver.js", "case=fallback"));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: "solver", eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById("view-solver");
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      assert.equal(apiSolveAttempts, 1);
      // Fallback JS solver should render rotations & floaters
      assert.ok(solverContainer.innerHTML.includes("ROTATION 1"));
      assert.ok(solverContainer.innerHTML.includes("ROTATION 2"));
      assert.ok(solverContainer.innerHTML.includes("SLOT 3"));

      // Pool switch should work locally without calling /api/solve again
      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();
      assert.equal(apiSolveAttempts, 1);
      assert.ok(solverContainer.innerHTML.includes("ROTATION 1"));

      // Excluding an owned unit triggers clean client-side recalculation
      const dropId = Number(DEMO_BOX.ownedIds[0]);
      store.setBox({ ...store.box, excludedIds: [dropId] });
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();
      assert.equal(apiSolveAttempts, 1);
      assert.ok(solverContainer.innerHTML.includes("ROTATION 1"));
    } finally {
      dom.restoreGlobals();
    }
  });

  it("renders Bench section in DOM with toggle and live swap controls", async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#solver",
      fetchHandler: async (url) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        if (url === "/api/solve") {
          const payload = makePythonSolvePayload(CARDS_SUBSET);
          payload.bench = CARDS_SUBSET.slice(6, 11).map((c) => ({
            card_id: Number(c.id),
            name: String(c.name),
            card_type: `Super ${c.element ?? "STR"}`,
            rarity: String(c.rarity ?? "LR"),
            score: Number(c.score ?? 85),
          }));
          return { body: payload };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl("store.js", "case=bench"));
      const { initSolverView } = await import(webModuleUrl("solver.js", "case=bench"));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: "solver", eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById("view-solver");
      assert.ok(solverContainer);
      const solverView = initSolverView(solverContainer, store);
      solverView.render(EVENTS_SUBSET[0].id);
      await flushMicrotasks();

      const benchSection = solverContainer.querySelector(".v6-bench-section");
      assert.ok(benchSection, "Expected .v6-bench-section in solver DOM");
      const initialRows = solverContainer.querySelectorAll("[data-bench-id]");
      assert.equal(initialRows.length, 3);

      const toggleBtn = solverContainer.querySelector("#btn-bench-toggle");
      assert.ok(toggleBtn, "Expected #btn-bench-toggle when bench has >3 units");
      toggleBtn.click();
      assert.equal(solverContainer.querySelectorAll("[data-bench-id]").length, 5);

      // Swap first bench unit into Floater 1 (slot 4)
      const swapBtn = solverContainer.querySelector("[data-swap-id]");
      assert.ok(swapBtn);
      const benchUnitId = swapBtn.getAttribute("data-swap-id");
      swapBtn.click();
      assert.ok(
        solverContainer.querySelector(`[data-slot-index="4"][data-inspect-id="${benchUnitId}"]`),
        "Expected swapped bench unit to occupy Floater 1 slot",
      );
    } finally {
      dom.restoreGlobals();
    }
  });

  it("aborts in-flight /api/solve on rapid pool switch and retries via #btn-solver-retry", async () => {
    /** @type {Array<{ mode: string, signal?: AbortSignal }>} */
    const calls = [];
    /** @type {Array<() => void>} */
    const pendingResolvers = [];
    let failNext = false;

    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#solver",
      fetchHandler: async (url, init) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        if (url === "/api/solve") {
          const body = JSON.parse(String(init?.body ?? "{}"));
          const signal = init?.signal;
          calls.push({ mode: String(body.mode), signal });
          if (calls.length === 1) {
            return await new Promise((resolve, reject) => {
              const onAbort = () =>
                reject(new DOMException("Aborted", "AbortError"));
              if (signal?.aborted) {
                onAbort();
                return;
              }
              signal?.addEventListener("abort", onAbort, { once: true });
              pendingResolvers.push(() => resolve({ body: makePythonSolvePayload(CARDS_SUBSET) }));
            });
          }
          if (failNext) {
            failNext = false;
            return { status: 500, body: { ok: false, error: "Temporary solver failure" } };
          }
          return { body: makePythonSolvePayload(CARDS_SUBSET) };
        }
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl("store.js", "case=abort-retry"));
      const { initSolverView } = await import(webModuleUrl("solver.js", "case=abort-retry"));

      const store = new ScouterStore();
      await store.init();
      store.setBox(DEMO_BOX);
      store.route = { route: "solver", eventId: EVENTS_SUBSET[0].id };

      const solverContainer = dom.document.getElementById("view-solver");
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

      assert.equal(calls[0].signal?.aborted, true, "First in-flight solve should be aborted");
      assert.equal(calls.length, 2);
      assert.equal(calls[1].mode, "bis");
      assert.ok(solverContainer.innerHTML.includes("Slot 1 Verified"));

      // Trigger a 500 error on next pool switch and verify #btn-solver-retry re-emits /api/solve
      failNext = true;
      const boxTab = solverContainer.querySelector('[data-pool-tab="box"]');
      assert.ok(boxTab);
      boxTab.click();
      await flushMicrotasks();

      const retryBtn = solverContainer.querySelector("#btn-solver-retry");
      assert.ok(retryBtn, "Expected #btn-solver-retry on solver error state");
      const callsBeforeRetry = calls.length;
      retryBtn.click();
      await flushMicrotasks();

      assert.equal(calls.length, callsBeforeRetry + 1);
      assert.ok(solverContainer.innerHTML.includes("Slot 1 Verified"));
    } finally {
      dom.restoreGlobals();
    }
  });

  it("opens and closes Unit Inspector modal without ReferenceError", async () => {
    const dom = createFakeDom({
      html: WEB_HTML,
      url: "http://127.0.0.1:8000/#solver",
      fetchHandler: async (url) => {
        if (url.endsWith("/data/events.json")) return { body: { events: EVENTS_SUBSET } };
        if (url.endsWith("/data/cards.json")) return { body: { cards: CARDS_SUBSET } };
        return { status: 404, body: { ok: false } };
      },
    });
    dom.installGlobals();

    try {
      const { ScouterStore } = await import(webModuleUrl("store.js", "case=unit-modal"));
      const { initModals } = await import(webModuleUrl("modals.js", "case=unit-modal"));

      const store = new ScouterStore();
      await store.init();
      initModals(store);

      const unit = CARDS_SUBSET[0];
      const ev = new globalThis.CustomEvent("scouter:modal", {
        cancelable: true,
        detail: { modalType: "unit-inspector", unit },
      });
      globalThis.dispatchEvent(ev);

      const dialog = dom.document.getElementById("web-modal");
      assert.ok(dialog);
      assert.equal(dialog.open, true);
      assert.ok(dialog.innerHTML.includes(String(unit.name)));

      const closeBtn = dialog.querySelector("[data-modal-close]");
      assert.ok(closeBtn);
      closeBtn.click();
      assert.equal(dialog.open, false);
    } finally {
      dom.restoreGlobals();
    }
  });
});
