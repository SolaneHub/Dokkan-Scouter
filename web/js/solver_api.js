/**
 * Dokkan Scouter — Solver API Client
 * Handles /api/health catalog warmup polling, /api/solve request/abort/timeout/retry
 * orchestration, and Python solver payload serialization and mapping.
 */

import { SOLVE_TIMEOUT_MS, normalizePythonSlot } from "./solver_engine.js";

export const WARMUP_POLL_MS = 2_000;
export const WARMUP_MAX_MS = 300_000;
const WARMUP_TIMEOUT_MESSAGE =
  "Catalog warm-up is still in progress on the server. Wait a moment and click Retry Solve.";

/**
 * Fetches `/api/health` once and returns its JSON payload or null.
 * @param {AbortSignal} signal
 */
export async function fetchHealth(signal) {
  try {
    const res = await fetch("./api/health", { signal });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

/**
 * Waits for the Python backend catalog warmup to finish via `/api/health` polling.
 * Returns `true` when ready (or when `/api/health` is unavailable), `false` when
 * aborted/superseded, or `"warming"` if the deadline expires while the server
 * still reports `catalog_ready === false && catalog_warming === true`.
 * @param {AbortSignal} signal
 * @param {() => boolean} isCurrent
 * @param {import("./store.js").ScouterStore} store
 * @returns {Promise<boolean | "warming">}
 */
export async function waitForCatalogReady(signal, isCurrent, store) {
  const deadline = Date.now() + WARMUP_MAX_MS;
  let lastStillWarming = false;
  while (!signal.aborted && isCurrent() && Date.now() < deadline) {
    const health = await fetchHealth(signal);
    if (signal.aborted || !isCurrent()) return false;
    if (!health || typeof health.catalog_ready !== "boolean") return true;
    store.catalogReady = health.catalog_ready;
    if (health.catalog_ready) return true;
    if (!health.catalog_warming) return true;
    lastStillWarming = true;
    if (Date.now() >= deadline) break;
    await new Promise((resolve) => {
      const timer = globalThis.setTimeout(resolve, WARMUP_POLL_MS);
      signal.addEventListener(
        "abort",
        () => {
          globalThis.clearTimeout(timer);
          resolve(undefined);
        },
        { once: true },
      );
    });
  }
  if (signal.aborted || !isCurrent()) return false;
  return lastStillWarming ? "warming" : true;
}

/**
 * Serializes the POST /api/solve request payload.
 * @param {object} params
 * @param {Record<string, unknown>} params.event
 * @param {string | number} params.stageId
 * @param {number} params.difficulty
 * @param {string} params.mode
 * @param {import("./store.js").ScouterStore} params.store
 * @param {Array<string>} params.missionIds
 * @param {number} params.stageNum
 * @returns {string}
 */
export function buildSolveRequestBody({
  event,
  stageId,
  difficulty,
  mode,
  store,
  missionIds,
  stageNum,
}) {
  return JSON.stringify({
    eventId: event.id,
    stageId: stageId || 0,
    difficulty: difficulty || 5,
    stageName: String(event.stage ?? "Stage 1"),
    eventName: String(event.name ?? "Event"),
    mode,
    ownedIds: store.box.ownedIds,
    excludedIds: store.box.excludedIds,
    potentialMap: store.box.potentialMap,
    missionIds,
    stageNum,
  });
}

/**
 * Maps a raw Python `/api/solve` response into the 7-unit squad array.
 * Returns null when the response does not contain a complete rotation set.
 * @param {Record<string, unknown> | null} result
 * @param {import("./store.js").ScouterStore} store
 * @returns {{ squad: Array<Record<string, unknown>> } | null}
 */
export function mapPythonSolveSquad(result, store) {
  if (!result || result.ok !== true) return null;
  const pyRot1 = Array.isArray(result.rot1)
    ? result.rot1.map((s) => normalizePythonSlot(s, store))
    : [];
  const pyRot2 = Array.isArray(result.rot2)
    ? result.rot2.map((s) => normalizePythonSlot(s, store))
    : [];
  const pyFloaters = Array.isArray(result.floaters)
    ? result.floaters.map((s) => normalizePythonSlot(s, store))
    : [];
  if (pyRot1.length < 2 || pyRot2.length < 2 || pyFloaters.length < 3) {
    return null;
  }
  return {
    squad: [
      pyRot1[0],
      pyRot1[1],
      pyRot2[0],
      pyRot2[1],
      pyFloaters[0],
      pyFloaters[1],
      pyFloaters[2],
    ],
  };
}

/**
 * Maps tactical notes from a Python `/api/solve` response to display items.
 * @param {Record<string, unknown> | null} result
 */
export function mapPythonTacticalNotes(result) {
  if (!Array.isArray(result?.tactical_notes)) return null;
  return result.tactical_notes.slice(0, 14).map((n) => ({
    tone:
      n?.severity === "critical" || n?.severity === "bad"
        ? "is-error"
        : n?.severity === "warn" || n?.severity === "warning"
          ? "is-warn"
          : "is-ok",
    title: String(n?.title ?? n?.category ?? "Tactical Note"),
    detail: String(n?.detail ?? ""),
    timing: typeof n?.timing === "string" ? n.timing : "",
  }));
}

/**
 * Extracts the loadout object from a Python `/api/solve` response if present.
 * @param {Record<string, unknown> | null} result
 * @returns {Record<string, unknown> | null}
 */
export function extractPythonLoadout(result) {
  return result && result.loadout && typeof result.loadout === "object"
    ? /** @type {Record<string, unknown>} */ (result.loadout)
    : null;
}

/**
 * Creates a per-attempt AbortSignal bounded by SOLVE_TIMEOUT_MS.
 * @param {AbortController} parentController
 */
function createAttemptSignal(parentController) {
  let timedOut = false;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let fallbackTimer = null;

  const cleanup = () => {
    if (fallbackTimer !== null) {
      globalThis.clearTimeout(fallbackTimer);
      fallbackTimer = null;
    }
  };

  if (
    typeof AbortSignal !== "undefined" &&
    typeof AbortSignal.timeout === "function" &&
    typeof AbortSignal.any === "function"
  ) {
    return {
      signal: AbortSignal.any([parentController.signal, AbortSignal.timeout(SOLVE_TIMEOUT_MS)]),
      didTimeout: () => timedOut,
      cleanup,
    };
  }

  const attemptController = new AbortController();
  parentController.signal.addEventListener(
    "abort",
    () => attemptController.abort(parentController.signal.reason),
    { once: true },
  );
  fallbackTimer = globalThis.setTimeout(() => {
    timedOut = true;
    attemptController.abort(new DOMException("Solver request timed out", "TimeoutError"));
  }, SOLVE_TIMEOUT_MS);

  return {
    signal: attemptController.signal,
    didTimeout: () => timedOut,
    cleanup,
  };
}

/**
 * Creates a stateful API client for `/api/solve` requests, abort/timeout/retry
 * orchestration, and `/api/health` warmup checks.
 * @param {object} options
 * @param {import("./store.js").ScouterStore} options.store
 * @param {() => void} options.onUpdate
 */
export function createSolverApiClient({ store, onUpdate }) {
  /** @type {string | null} */
  let lastKey = null;
  /** @type {Record<string, unknown> | null} */
  let result = null;
  let seq = 0;
  let available = true;
  /** @type {string | null} */
  let error = null;
  let isComputing = false;
  let isWarmingUp = false;
  /** @type {AbortController | null} */
  let activeController = null;

  function abort() {
    if (activeController) {
      activeController.abort(
        new DOMException("Superseded by newer solve request", "AbortError"),
      );
      activeController = null;
    }
  }

  /**
   * Calls the real Python `DokkanConstraintSolver` via POST /api/solve.
   * Uses AbortController for in-flight cancellation + explicit timeout, and
   * falls back silently to the local JS solver when served statically without Python.
   * @param {object} params
   * @param {Record<string, unknown>} params.event
   * @param {string | number} params.stageId
   * @param {number} params.difficulty
   * @param {string} params.mode
   * @param {Array<string>} params.missionIds
   * @param {number} params.stageNum
   * @param {string} params.key
   */
  async function solve({ event, stageId, difficulty, mode, missionIds, stageNum, key }) {
    if (!available) return;
    abort();
    const controller = new AbortController();
    activeController = controller;
    const requestSeq = ++seq;
    const isCurrent = () => requestSeq === seq;

    lastKey = key;
    result = null;
    isComputing = true;
    error = null;
    onUpdate();

    let waitedForWarmup = false;
    /** @type {{ signal: AbortSignal, didTimeout: () => boolean, cleanup: () => void } | null} */
    let attemptHandle = null;

    const requestBody = buildSolveRequestBody({
      event,
      stageId,
      difficulty,
      mode,
      store,
      missionIds,
      stageNum,
    });

    try {
      if (store.catalogReady === false) {
        waitedForWarmup = true;
        isWarmingUp = true;
        onUpdate();
        const ready = await waitForCatalogReady(controller.signal, isCurrent, store);
        if (!ready || !isCurrent()) return;
        if (ready === "warming") {
          lastKey = key;
          result = null;
          error = WARMUP_TIMEOUT_MESSAGE;
          return;
        }
        isWarmingUp = false;
        onUpdate();
      }

      for (let attempt = 0; attempt < 2; attempt += 1) {
        attemptHandle?.cleanup();
        attemptHandle = createAttemptSignal(controller);
        try {
          const res = await fetch("/api/solve", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: attemptHandle.signal,
            body: requestBody,
          });
          if (!isCurrent()) return;
          if (res.status === 404 || res.status === 405 || res.status === 501) {
            available = false;
            result = null;
            isComputing = false;
            onUpdate();
            return;
          }
          if (res.status >= 500) {
            lastKey = key;
            result = null;
            error = `Python solver returned HTTP ${res.status}. Click Retry Solve to try again.`;
            return;
          }
          const data = await res.json();
          if (!isCurrent()) return;
          store.catalogReady = true;
          if (data && data.ok === true && Array.isArray(data.rot1) && Array.isArray(data.rot2)) {
            lastKey = key;
            result = data;
            error = null;
          } else {
            lastKey = key;
            result = null;
            error =
              typeof data?.error === "string" && data.error.trim()
                ? data.error.trim()
                : "No valid team could satisfy the active stage and mission constraints.";
          }
          return;
        } catch (err) {
          if (!isCurrent()) return;
          const errName = err && typeof err === "object" && "name" in err ? String(err.name) : "";
          const isTimeout = attemptHandle.didTimeout() || errName === "TimeoutError";
          if (isTimeout && attempt === 0 && !waitedForWarmup) {
            const health = await fetchHealth(controller.signal);
            if (!isCurrent()) return;
            if (health && health.catalog_warming === true && health.catalog_ready === false) {
              waitedForWarmup = true;
              isWarmingUp = true;
              store.catalogReady = false;
              onUpdate();
              const ready = await waitForCatalogReady(controller.signal, isCurrent, store);
              if (!ready || !isCurrent()) return;
              if (ready === "warming") {
                lastKey = key;
                result = null;
                error = WARMUP_TIMEOUT_MESSAGE;
                return;
              }
              isWarmingUp = false;
              onUpdate();
              continue;
            }
          }
          if (isTimeout) {
            lastKey = key;
            result = null;
            error = `Solver request timed out after ${Math.round(SOLVE_TIMEOUT_MS / 1000)}s. Click Retry Solve to try again.`;
            return;
          }
          if (controller.signal.aborted || errName === "AbortError") {
            return;
          }
          available = false;
          result = null;
          return;
        }
      }
    } finally {
      attemptHandle?.cleanup();
      if (activeController === controller) {
        activeController = null;
      }
      if (isCurrent()) {
        isComputing = false;
        isWarmingUp = false;
        onUpdate();
      }
    }
  }

  return {
    get available() {
      return available;
    },
    get lastKey() {
      return lastKey;
    },
    set lastKey(val) {
      lastKey = val;
    },
    get result() {
      return result;
    },
    get error() {
      return error;
    },
    get isComputing() {
      return isComputing;
    },
    get isWarmingUp() {
      return isWarmingUp;
    },
    abort,
    invalidate() {
      abort();
      lastKey = null;
      isComputing = false;
    },
    clearTransient() {
      abort();
      isComputing = false;
      error = null;
    },
    resetForRetry() {
      abort();
      lastKey = null;
      available = true;
      result = null;
      error = null;
      isComputing = false;
    },
    solve,
  };
}
