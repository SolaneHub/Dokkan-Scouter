/**
 * Dokkan Scouter — View 02 · Solver (#view-solver)
 * Orchestrates Python /api/solve requests (with AbortController & timeout),
 * local JS solver fallback (./solver_engine.js), and view rendering (./solver_render.js).
 */

import { getSelectedMissionIds, setSelectedMissionIds, subscribeMissions } from "./missions.js";
import {
  POOLS,
  SOLVE_TIMEOUT_MS,
  computeSquadMetrics,
  escapeHtml,
  extractRequiredCategory,
  formatDef,
  getEligibleCards,
  nextHipoValue,
  normalizePythonSlot,
  solveTeam,
} from "./solver_engine.js";
import {
  openBossPlaybookModal,
  openShareSquadModal,
  renderRailLoadoutHtml,
  renderSolverLoaderHtml,
  renderUnitTile,
} from "./solver_render.js";

/**
 * Initializes and binds the Solver view.
 * @param {HTMLElement} container
 * @param {import("./store.js").ScouterStore} store
 */
export function initSolverView(container, store) {
  /** @type {"lazy" | "bis" | "box"} */
  let activePool = "lazy";
  /** @type {string | null} */
  let lastPythonKey = null;
  /** @type {string} */
  let lastExcludedKey = [...store.box.excludedIds].sort((a, b) => a - b).join(",");
  /** @type {Record<string, unknown> | null} */
  let pythonSolveResult = null;
  let pythonSolveSeq = 0;
  let pythonBackendAvailable = true;
  /** @type {AbortController | null} */
  let activeSolveController = null;

  function abortInFlightSolve() {
    if (activeSolveController) {
      activeSolveController.abort(
        new DOMException("Superseded by newer solve request", "AbortError"),
      );
      activeSolveController = null;
    }
  }

  subscribeMissions(() => {
    abortInFlightSolve();
    lastPythonKey = null;
    manualSquad = null;
    isComputing = false;
    if (selectedEventId && store.route.route === "solver") {
      render(selectedEventId);
    }
  });
  /** @type {string | null} */
  let selectedEventId = null;
  /** @type {string | null} */
  let selectedStageId = null;
  /** @type {string | null} */
  let selectedDiffStageId = null;
  let selectedDifficulty = 5;
  /** @type {string | null} */
  let activeBundleId = null;
  /** @type {Array<Record<string, unknown>> | null} */
  let manualSquad = null;
  /** @type {number | null} */
  let selectedUnitId = null;
  /** @type {string | null} */
  let solverError = null;
  /** @type {boolean} */
  let isComputing = false;
  /** @type {boolean} */
  let isWarmingUp = false;
  let ignoreCategoryConstraint = false;

  const WARMUP_POLL_MS = 2_000;
  const WARMUP_MAX_MS = 120_000;

  /**
   * Fetches `/api/health` once and returns its JSON payload or null.
   * @param {AbortSignal} signal
   */
  async function fetchHealth(signal) {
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
   * @param {AbortSignal} signal
   * @param {number} seq
   */
  async function waitForCatalogReady(signal, seq) {
    const deadline = Date.now() + WARMUP_MAX_MS;
    while (!signal.aborted && seq === pythonSolveSeq && Date.now() < deadline) {
      const health = await fetchHealth(signal);
      if (signal.aborted || seq !== pythonSolveSeq) return false;
      if (!health || typeof health.catalog_ready !== "boolean") return true;
      store.catalogReady = health.catalog_ready;
      if (health.catalog_ready) return true;
      if (!health.catalog_warming) return true;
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
    return !signal.aborted && seq === pythonSolveSeq;
  }

  /** @param {string | null} preferredId */
  function resolveEvent(preferredId) {
    if (store.events.length === 0) return null;
    if (preferredId) {
      const found = store.getEventById(preferredId);
      if (found) return found;
    }
    if (selectedEventId) {
      const found = store.getEventById(selectedEventId);
      if (found) return found;
    }
    return store.events.find((e) => Boolean(e.featured)) ?? store.events[0];
  }

  /** @param {Record<string, unknown>} event */
  function getActiveMissionIds(event) {
    const bundles = Array.isArray(event.bundles) ? event.bundles : [];
    if (activeBundleId) {
      const bundle = bundles.find((b) => String(b.id) === activeBundleId);
      if (bundle && Array.isArray(bundle.mission_ids)) {
        return new Set(bundle.mission_ids.map(String));
      }
    }
    return getSelectedMissionIds(event);
  }

  /**
   * Calls the real Python `DokkanConstraintSolver` via POST /api/solve.
   * Uses AbortController for in-flight cancellation + explicit timeout, and
   * falls back silently to the local JS solver when served statically without Python.
   * @param {Record<string, unknown>} event
   * @param {string} effectiveStageId
   * @param {string} key
   * @param {number} stageNum
   */
  async function fetchPythonSolve(event, effectiveStageId, key, stageNum) {
    if (!pythonBackendAvailable) return;
    abortInFlightSolve();
    const controller = new AbortController();
    activeSolveController = controller;
    const seq = ++pythonSolveSeq;
    isComputing = true;
    solverError = null;
    render(selectedEventId);

    const activeMissionList = [...getActiveMissionIds(event)];
    let waitedForWarmup = false;
    /** @type {ReturnType<typeof setTimeout> | null} */
    let fallbackTimer = null;

    const createAttemptSignal = () => {
      let timedOut = false;
      if (fallbackTimer !== null) {
        globalThis.clearTimeout(fallbackTimer);
        fallbackTimer = null;
      }
      if (
        typeof AbortSignal !== "undefined" &&
        typeof AbortSignal.timeout === "function" &&
        typeof AbortSignal.any === "function"
      ) {
        return {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(SOLVE_TIMEOUT_MS)]),
          didTimeout: () => timedOut,
        };
      }
      const attemptController = new AbortController();
      controller.signal.addEventListener(
        "abort",
        () => attemptController.abort(controller.signal.reason),
        { once: true },
      );
      fallbackTimer = globalThis.setTimeout(() => {
        timedOut = true;
        attemptController.abort(new DOMException("Solver request timed out", "TimeoutError"));
      }, SOLVE_TIMEOUT_MS);
      return {
        signal: attemptController.signal,
        didTimeout: () => timedOut,
      };
    };

    const requestBody = JSON.stringify({
      eventId: event.id,
      stageId: selectedDiffStageId || effectiveStageId || 0,
      difficulty: selectedDifficulty || 5,
      stageName: String(event.stage ?? "Stage 1"),
      eventName: String(event.name ?? "Event"),
      mode: activePool,
      ownedIds: store.box.ownedIds,
      excludedIds: store.box.excludedIds,
      potentialMap: store.box.potentialMap,
      missionIds: activeMissionList,
      stageNum,
    });

    try {
      if (store.catalogReady === false) {
        waitedForWarmup = true;
        isWarmingUp = true;
        render(selectedEventId);
        const ready = await waitForCatalogReady(controller.signal, seq);
        if (!ready || seq !== pythonSolveSeq) return;
        isWarmingUp = false;
        render(selectedEventId);
      }

      for (let attempt = 0; attempt < 2; attempt += 1) {
        const attemptHandle = createAttemptSignal();
        try {
          const res = await fetch("/api/solve", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: attemptHandle.signal,
            body: requestBody,
          });
          if (seq !== pythonSolveSeq) return;
          if (res.status === 404 || res.status === 405 || res.status === 501) {
            pythonBackendAvailable = false;
            pythonSolveResult = null;
            isComputing = false;
            render(selectedEventId);
            return;
          }
          if (res.status >= 500) {
            lastPythonKey = key;
            pythonSolveResult = null;
            solverError = `Python solver returned HTTP ${res.status}. Click Retry Solve to try again.`;
            return;
          }
          const data = await res.json();
          if (seq !== pythonSolveSeq) return;
          store.catalogReady = true;
          if (data && data.ok === true && Array.isArray(data.rot1) && Array.isArray(data.rot2)) {
            lastPythonKey = key;
            pythonSolveResult = data;
            solverError = null;
          } else {
            lastPythonKey = key;
            pythonSolveResult = null;
            solverError =
              typeof data?.error === "string" && data.error.trim()
                ? data.error.trim()
                : "No valid team could satisfy the active stage and mission constraints.";
          }
          return;
        } catch (err) {
          if (seq !== pythonSolveSeq) return;
          const errName = err && typeof err === "object" && "name" in err ? String(err.name) : "";
          const isTimeout = attemptHandle.didTimeout() || errName === "TimeoutError";
          if (isTimeout && attempt === 0 && !waitedForWarmup) {
            const health = await fetchHealth(controller.signal);
            if (seq !== pythonSolveSeq) return;
            if (health && health.catalog_warming === true && health.catalog_ready === false) {
              waitedForWarmup = true;
              isWarmingUp = true;
              store.catalogReady = false;
              render(selectedEventId);
              const ready = await waitForCatalogReady(controller.signal, seq);
              if (!ready || seq !== pythonSolveSeq) return;
              isWarmingUp = false;
              render(selectedEventId);
              continue;
            }
          }
          if (isTimeout) {
            lastPythonKey = key;
            pythonSolveResult = null;
            solverError = `Solver request timed out after ${Math.round(SOLVE_TIMEOUT_MS / 1000)}s. Click Retry Solve to try again.`;
            return;
          }
          if (controller.signal.aborted || errName === "AbortError") {
            return;
          }
          pythonBackendAvailable = false;
          pythonSolveResult = null;
          return;
        }
      }
    } finally {
      if (fallbackTimer !== null) {
        globalThis.clearTimeout(fallbackTimer);
      }
      if (activeSolveController === controller) {
        activeSolveController = null;
      }
      if (seq === pythonSolveSeq) {
        isComputing = false;
        isWarmingUp = false;
        render(selectedEventId);
      }
    }
  }

  /** @param {Record<string, unknown>} card */
  function inspectUnit(card) {
    const id = Number(card?.id);
    if (Number.isFinite(id) && id > 0) {
      globalThis.open?.(`https://www.dokkandb.com/cards/${id}`, "_blank", "noopener,noreferrer");
    }
  }

  /** @param {string | null} routeEventId */
  function render(routeEventId = null) {
    if (!store.loaded) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">Loading Solver Telemetry…</h2>
          <p class="state-desc">Preparing cards, events, and constraint solver caches.</p>
        </div>
      `;
      return;
    }

    if (solverError && !resolveEvent(routeEventId)) {
      container.innerHTML = `<div class="v6-card state-card"><h2 class="state-title">Solver Error</h2><p class="state-desc">${escapeHtml(solverError)}</p><button type="button" class="btn-primary" id="btn-solver-retry">Retry Solve</button></div>`;
      container.querySelector("#btn-solver-retry")?.addEventListener("click", () => {
        abortInFlightSolve(); lastPythonKey = null; pythonBackendAvailable = true; pythonSolveResult = null; manualSquad = null; solverError = null; isComputing = false;
        render(selectedEventId ?? routeEventId);
      });
      return;
    }

    const rawEvent = resolveEvent(routeEventId);
    if (!rawEvent) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">No Event Selected</h2>
          <p class="state-desc">Return to the Events Directory to choose a stage.</p>
          <a class="btn-primary" href="#events">Browse Events</a>
        </div>
      `;
      return;
    }

    if (selectedEventId !== String(rawEvent.id)) {
      abortInFlightSolve();
      isComputing = false;
      selectedEventId = String(rawEvent.id);
      const rawStages = Array.isArray(rawEvent.stages) ? rawEvent.stages : [];
      selectedStageId = rawStages.length > 0 ? String(rawStages[0]?.stage_id ?? "") : null;
      selectedDiffStageId = null;
      selectedDifficulty = 5;
      activeBundleId = null;
      manualSquad = null;
      ignoreCategoryConstraint = false;
      if (getSelectedMissionIds(rawEvent).size > 0) {
        setSelectedMissionIds(selectedEventId, []);
      }
    }

    const stages = Array.isArray(rawEvent.stages) ? rawEvent.stages : [];
    const event = store.getEventWithStage(rawEvent, selectedStageId) ?? rawEvent;
    const effectiveStageId = String(event.active_stage_id ?? selectedStageId ?? "");
    const activeStageObj =
      stages.find((s) => String(s?.stage_id ?? "") === effectiveStageId) ?? stages[0] ?? null;
    const stageDiffs = Array.isArray(activeStageObj?.difficulties)
      ? activeStageObj.difficulties
      : [];
    if (stageDiffs.length > 0) {
      const matchDiff = stageDiffs.find(
        (d) => String(d?.stage_id ?? "") === String(selectedDiffStageId ?? ""),
      );
      const chosenDiff = matchDiff ?? stageDiffs[0];
      selectedDiffStageId = String(chosenDiff.stage_id);
      selectedDifficulty = Number(chosenDiff.difficulty ?? 5);
    } else {
      selectedDiffStageId = effectiveStageId || null;
      selectedDifficulty = 5;
    }

    const diffOptionsHtml =
      stageDiffs.length > 0
        ? stageDiffs
            .map((d) => {
              const dSid = String(d?.stage_id ?? "");
              const dLbl = String(d?.label ?? `DIFF ${d?.difficulty ?? ""}`);
              return `<option value="${escapeHtml(dSid)}" data-diff="${Number(d?.difficulty ?? 5)}" ${dSid === selectedDiffStageId ? "selected" : ""}>${escapeHtml(dLbl)}</option>`;
            })
            .join("")
        : "";

    const eventOptionsHtml = store.events
      .map(
        (ev) =>
          `<option value="${escapeHtml(ev.id)}" ${String(ev.id) === selectedEventId ? "selected" : ""}>${escapeHtml(ev.name)}</option>`,
      )
      .join("");

    const stageOptionsHtml =
      stages.length > 0
        ? stages
            .map((st) => {
              const stId = String(st?.stage_id ?? "");
              const stName = String(st?.stage ?? stId);
              return `<option value="${escapeHtml(stId)}" ${stId === effectiveStageId ? "selected" : ""}>${escapeHtml(stName)}</option>`;
            })
            .join("")
        : `<option value="">${escapeHtml(event.stage ?? "Default Stage")}</option>`;

    const bundles = Array.isArray(event.bundles) ? event.bundles : [];
    const missions = Array.isArray(event.missions) ? event.missions : [];
    const missionIds = getActiveMissionIds(event);
    /** @param {string} rawId */
    const normMissionNum = (rawId) => {
      const m = String(rawId ?? "").match(/(\d+)(?!.*\d)/);
      return m ? m[1] : String(rawId ?? "");
    };
    const missionNumSet = new Set([...missionIds].map(normMissionNum));
    const activeMissions = missions.filter(
      (m) => missionIds.has(String(m.id)) || missionNumSet.has(normMissionNum(String(m.id))),
    );
    const reqCat = ignoreCategoryConstraint ? null : extractRequiredCategory(event, missionIds);
    const activeStageIdx = stages.findIndex((s) => String(s?.stage_id ?? "") === effectiveStageId);
    const stageLabelMatch = String(event.stage ?? "").match(/stage\s+(\d+)/i);
    const stageNumFromStage = stageLabelMatch
      ? Number(stageLabelMatch[1])
      : activeStageIdx >= 0
        ? activeStageIdx + 1
        : 1;

    const excludedCount = store.box.excludedIds.length;
    const ownedCount = Math.max(0, store.cards.length - excludedCount);

    const poolTabsHtml = POOLS.map((pool) => {
      const isSelected = pool.id === activePool;
      const label = pool.id === "box" ? `${pool.label} (${ownedCount})` : pool.label;
      return `
        <button
          type="button"
          class="seg-tab"
          role="tab"
          data-pool-tab="${pool.id}"
          aria-selected="${isSelected ? "true" : "false"}"
          tabindex="${isSelected ? "0" : "-1"}"
        >
          ${escapeHtml(label)}
        </button>
      `;
    }).join("");

    const matchedBundle = bundles.find((b) => {
      const bIds = Array.isArray(b?.mission_ids) ? b.mission_ids.map(String) : [];
      return (
        bIds.length > 0 &&
        activeMissions.length > 0 &&
        bIds.every((id) => missionIds.has(id) || missionNumSet.has(normMissionNum(id)))
      );
    });

    const missionSummaryText =
      activeMissions.length > 0
        ? matchedBundle
          ? String(matchedBundle.label ?? "")
          : activeMissions
              .slice(0, 2)
              .map((m) => String(m.label ?? ""))
              .filter(Boolean)
              .join(" + ") + (activeMissions.length > 2 ? ` (+${activeMissions.length - 2})` : "")
        : "No mission constraints active";

    const missionsBarHtml = `
      <section class="active-missions-bar solver-area-missions" aria-label="Active missions">
        <div class="active-missions-summary">
          <span class="mission-status-dot" aria-hidden="true"></span>
          <span class="missions-eyebrow">MISSIONS (${activeMissions.length}/${missions.length})</span>
          <span class="missions-summary-text">${escapeHtml(missionSummaryText)}</span>
        </div>
        <button type="button" class="btn-missions-change" id="btn-change-missions">Change Missions…</button>
      </section>
    `;

    const buildSubheaderHtml = () => `
      <header class="solver-subheader" aria-label="Solver header">
        <div class="solver-subheader-inner">
          <div class="solver-subheader-left">
            <div class="solver-breadcrumb">
              <a href="#events">EVENTS</a>
              <span aria-hidden="true">/</span>
              <span>${escapeHtml(String(event.category ?? "CHALLENGE").toUpperCase())}</span>
              <span aria-hidden="true">·</span>
              <span>${escapeHtml(String(event.stage ?? "STAGE 1").toUpperCase())}</span>
            </div>
            <div class="solver-title-row">
              <h1 class="solver-title">${escapeHtml(event.name)}</h1>
              <div class="solver-select-inline-group">
                <select class="solver-select" id="solver-event-select" aria-label="Select event">
                  ${eventOptionsHtml}
                </select>
                ${
                  stages.length > 1
                    ? `<select class="solver-select" id="solver-stage-select" aria-label="Select stage">${stageOptionsHtml}</select>`
                    : ""
                }
                ${
                  diffOptionsHtml
                    ? `<select class="solver-select" id="solver-diff-select" aria-label="Select difficulty">${diffOptionsHtml}</select>`
                    : ""
                }
              </div>
            </div>
          </div>

          <div class="solver-subheader-right">
            <div class="segmented-tabs" role="tablist" aria-label="Unit pool mode">
              ${poolTabsHtml}
            </div>
            <button type="button" class="btn-primary" id="btn-share-url">Share URL</button>
          </div>
        </div>
      </header>
    `;

    if (solverError) {
      container.innerHTML = `<div class="solver-shell">${buildSubheaderHtml()}<div class="solver-body"><div class="v6-card state-card"><h2 class="state-title">Solver Error</h2><p class="state-desc">${escapeHtml(solverError)}</p><button type="button" class="btn-primary" id="btn-solver-retry">Retry Solve</button></div></div></div>`;
      bindControls(event, []);
      container.querySelector("#btn-solver-retry")?.addEventListener("click", () => {
        abortInFlightSolve(); lastPythonKey = null; pythonBackendAvailable = true; pythonSolveResult = null; manualSquad = null; solverError = null; isComputing = false;
        render(selectedEventId ?? routeEventId);
      });
      return;
    }

    const currentExcludedKey = [...store.box.excludedIds].sort((a, b) => a - b).join(",");
    if (currentExcludedKey !== lastExcludedKey) {
      lastExcludedKey = currentExcludedKey;
      manualSquad = null;
      lastPythonKey = null;
    }

    const missionKey = [...missionNumSet].sort().join(",");
    const solveKey = `${selectedEventId}:${effectiveStageId}:${selectedDiffStageId ?? ""}:${activePool}:${store.box.ownedIds.length}:${currentExcludedKey}:${missionKey}`;
    if (pythonBackendAvailable && lastPythonKey !== solveKey && !manualSquad) {
      lastPythonKey = solveKey;
      pythonSolveResult = null;
      void fetchPythonSolve(event, effectiveStageId, solveKey, stageNumFromStage);
      return;
    }

    if (isComputing) {
      container.innerHTML = `<div class="solver-shell">${buildSubheaderHtml()}<div class="solver-body">${renderSolverLoaderHtml({ isWarmingUp })}</div></div>`;
      bindControls(event, []);
      return;
    }

    /** @type {{ squad: Array<Record<string, unknown>> } | null} */
    let solved = null;
    if (pythonSolveResult && pythonSolveResult.ok === true && !manualSquad) {
      const pyRot1 = Array.isArray(pythonSolveResult.rot1)
        ? pythonSolveResult.rot1.map((s) => normalizePythonSlot(s, store))
        : [];
      const pyRot2 = Array.isArray(pythonSolveResult.rot2)
        ? pythonSolveResult.rot2.map((s) => normalizePythonSlot(s, store))
        : [];
      const pyFloaters = Array.isArray(pythonSolveResult.floaters)
        ? pythonSolveResult.floaters.map((s) => normalizePythonSlot(s, store))
        : [];
      if (pyRot1.length >= 2 && pyRot2.length >= 2 && pyFloaters.length >= 3) {
        solved = {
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
    }
    if (!solved) {
      const eligible = getEligibleCards(
        event,
        activePool,
        missionIds,
        ignoreCategoryConstraint,
        store,
      );
      solved = manualSquad ? { squad: manualSquad } : solveTeam(eligible, store);
      if (
        solved &&
        solved.squad.length >= 7 &&
        !solved.squad.some((c) => c?.is_leader || c?.is_friend)
      ) {
        solved.squad = solved.squad.map((c, i) => ({
          ...c,
          is_leader: i === 0,
          is_friend: i === 6,
        }));
      }
    }

    if (!solved || solved.squad.length === 0) {
      container.innerHTML = `
        <div class="solver-shell">
          ${buildSubheaderHtml()}
          <div class="solver-body">
            <div class="view-stack">
              ${missionsBarHtml}
              <div class="v6-card state-card">
                <h2 class="state-title">No compatible units found</h2>
                <p class="state-desc">
                  No units matched the current pool (${escapeHtml(activePool.toUpperCase())}), mission restriction${reqCat ? ` (${escapeHtml(reqCat)})` : ""}, and ${excludedCount} excluded unit(s).
                </p>
                <div style="display:flex; gap:10px; flex-wrap:wrap; justify-content:center;">
                  <button type="button" class="btn-primary" id="btn-reset-filters">Reset Filters</button>
                </div>
              </div>
            </div>
          </div>
        </div>
      `;
      bindControls(event, []);
      container.querySelector("#btn-reset-filters")?.addEventListener("click", () => {
        activePool = "bis";
        ignoreCategoryConstraint = true;
        manualSquad = null;
        if (store.box.excludedIds.length > 0) {
          store.setBox({ ...store.box, excludedIds: [] });
        } else {
          render(selectedEventId);
        }
      });
      return;
    }

    manualSquad = solved.squad;
    const [r1s1, r1s2, r2s1, r2s2, f1, f2, friend] = solved.squad;
    const metrics = computeSquadMetrics(solved.squad, event, store);
    const totalLinksActive = Math.min(28, Math.round(metrics.avgLinks * 4));

    const phases = Array.isArray(event.phases) ? event.phases : [];
    const peakPhase = phases.reduce(
      (best, p) => (Number(p?.atk ?? 0) > Number(best?.atk ?? 0) ? p : best),
      phases[0] ?? null,
    );
    const gimmicks = Array.isArray(event.gimmicks) ? event.gimmicks.map(String) : [];
    const pyNotes = Array.isArray(pythonSolveResult?.tactical_notes)
      ? pythonSolveResult.tactical_notes.slice(0, 6).map((n) => ({
          tone:
            n?.severity === "critical" || n?.severity === "bad"
              ? "is-error"
              : n?.severity === "warn" || n?.severity === "warning"
                ? "is-warn"
                : "is-ok",
          title: String(n?.title ?? n?.category ?? "Tactical Note"),
          detail: String(n?.detail ?? ""),
        }))
      : null;

    const pyLoadout =
      pythonSolveResult &&
      pythonSolveResult.loadout &&
      typeof pythonSolveResult.loadout === "object"
        ? /** @type {Record<string, unknown>} */ (pythonSolveResult.loadout)
        : null;
    const railLoadoutHtml = renderRailLoadoutHtml(pyLoadout);

    const tacticalRules =
      pyNotes && pyNotes.length > 0
        ? pyNotes
        : [
            {
              tone: "is-error",
              title: peakPhase
                ? `Phase ${peakPhase.phase_index ?? phases.length} · SA ${formatDef(Number(peakPhase.atk ?? 0))}`
                : "Final Phase Super ATK",
              detail: `Covered by ${String(r1s1?.name ?? "Slot 1")} + ${String(r2s1?.name ?? "Slot 1")}.`,
            },
            {
              tone: "is-warn",
              title: gimmicks.length > 0 ? gimmicks.slice(0, 2).join(" · ") : "Standard Boss Rules",
              detail:
                gimmicks.length > 0
                  ? `Rotate ${String(f1?.name ?? "Floater 1")} if Slot 1 is pressured.`
                  : "No dodge cancellation or slot lock detected.",
            },
            {
              tone: "is-ok",
              title: "Burst & Active Window",
              detail: `Sync ${String(r1s2?.name ?? "Slot 2")} + ${String(f2?.name ?? "Floater 2")} support.`,
            },
          ];

    const r1LinksCount = Array.isArray(pythonSolveResult?.rot1_shared_links)
      ? pythonSolveResult.rot1_shared_links.length
      : metrics.r1Links;
    const r2LinksCount = Array.isArray(pythonSolveResult?.rot2_shared_links)
      ? pythonSolveResult.rot2_shared_links.length
      : metrics.r2Links;
    const r1KiCount = Array.isArray(pythonSolveResult?.rot1_shared_ki_links)
      ? Math.max(1, pythonSolveResult.rot1_shared_ki_links.length * 2)
      : Math.min(4, Math.max(1, Math.floor(r1LinksCount / 2)));
    const r2KiCount = Array.isArray(pythonSolveResult?.rot2_shared_ki_links)
      ? Math.max(1, pythonSolveResult.rot2_shared_ki_links.length * 2)
      : Math.min(4, Math.max(1, Math.floor(r2LinksCount / 2)));

    container.innerHTML = `
      <div class="solver-shell">
        ${buildSubheaderHtml()}

        <div class="solver-body">
          <div class="solver-grid">
            ${missionsBarHtml}

            <div class="solver-area-rotations">
              <section class="v6-card rotation-card" aria-label="Rotation 1">
                <div class="card-header">
                  <h2 class="card-title">ROTATION 1 · CORE GUARD</h2>
                  <span class="rot-links-meta">${r1LinksCount} / 7 links · +${r1KiCount} Ki</span>
                </div>
                <div class="rotation-pair">
                  ${renderUnitTile(r1s1, "SLOT 1", false, 0, store, selectedUnitId)}
                  ${renderUnitTile(r1s2, "SLOT 2", false, 1, store, selectedUnitId)}
                </div>
              </section>

              <section class="v6-card rotation-card" aria-label="Rotation 2">
                <div class="card-header">
                  <h2 class="card-title">ROTATION 2 · NUKE &amp; TANK</h2>
                  <span class="rot-links-meta">${r2LinksCount} / 7 links · +${r2KiCount} Ki</span>
                </div>
                <div class="rotation-pair">
                  ${renderUnitTile(r2s1, "SLOT 1", false, 2, store, selectedUnitId)}
                  ${renderUnitTile(r2s2, "SLOT 2", false, 3, store, selectedUnitId)}
                </div>
              </section>
            </div>

            <section class="v6-card floaters-card solver-area-floaters" aria-label="Slot 3 Floaters">
              <div class="card-header">
                <h2 class="card-title">SLOT 3 · FLOATERS</h2>
              </div>
              <div class="floaters-row">
                ${renderUnitTile(f1, "FL 1", true, 4, store, selectedUnitId)}
                ${renderUnitTile(f2, "FL 2", true, 5, store, selectedUnitId)}
                ${renderUnitTile(friend, "FL 3", true, 6, store, selectedUnitId)}
              </div>
            </section>

            <aside class="v6-card solver-rail-card" aria-label="Tactical telemetry">
              <div class="rail-eyebrow">TACTICAL TELEMETRY</div>

              <div class="v6-kpi-row">
                <div class="v6-kpi">
                  <span class="v6-kpi-label">CLEAR</span>
                  <span class="v6-kpi-val is-success">${metrics.clearPct.toFixed(1)}%</span>
                </div>
                <div class="v6-kpi">
                  <span class="v6-kpi-label">AVG DEF</span>
                  <span class="v6-kpi-val">${formatDef(metrics.avgDef)}</span>
                </div>
                <div class="v6-kpi">
                  <span class="v6-kpi-label">LINKS</span>
                  <span class="v6-kpi-val is-info">${totalLinksActive}/28</span>
                </div>
              </div>

              <div class="v6-rules-list">
                ${tacticalRules
                  .map(
                    (rule) => `
                  <div class="v6-rule-item">
                    <div class="v6-rule-head">
                      <span class="v6-rule-dot ${rule.tone}" aria-hidden="true"></span>
                      <span class="v6-rule-title">${escapeHtml(rule.title)}</span>
                    </div>
                    <div class="v6-rule-desc">${escapeHtml(rule.detail)}</div>
                  </div>
                `,
                  )
                  .join("")}
              </div>

              ${railLoadoutHtml}

              <button type="button" class="v6-playbook-link" id="btn-boss-playbook">Full Playbook &amp; Phases →</button>
            </aside>
          </div>
        </div>
      </div>
    `;

    bindControls(event, solved.squad);

    // Inline Hidden Potential cycle (re-solves with updated HiPo %)
    for (const hipoBtn of container.querySelectorAll("[data-cycle-hipo]")) {
      const cycle = (e) => {
        e.stopPropagation();
        e.preventDefault();
        const id = Number(hipoBtn.getAttribute("data-cycle-hipo"));
        const current = Number(store.box.potentialMap?.[String(id)] ?? 55);
        const next = nextHipoValue(current);
        manualSquad = null;
        store.setBox({
          ...store.box,
          potentialMap: { ...store.box.potentialMap, [String(id)]: next },
        });
      };
      hipoBtn.addEventListener("click", cycle);
      hipoBtn.addEventListener("keydown", (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === "Enter" || ke.key === " ") cycle(e);
      });
    }

    // Open card on DokkanDB (rotation tiles, floater tiles)
    for (const btn of container.querySelectorAll("[data-inspect-id]")) {
      btn.addEventListener("click", (e) => {
        if (e.target instanceof HTMLElement && e.target.closest("[data-cycle-hipo]")) return;
        const id = Number(btn.getAttribute("data-inspect-id"));
        const card = store.getCardById(id);
        if (card) {
          inspectUnit(card);
        }
      });
    }
  }

  /**
   * @param {Record<string, unknown>} event
   * @param {Array<Record<string, unknown>>} squad
   */
  function bindControls(event, squad) {
    const evSelect = container.querySelector("#solver-event-select");
    evSelect?.addEventListener("change", () => {
      if (evSelect instanceof HTMLSelectElement) {
        abortInFlightSolve();
        isComputing = false;
        solverError = null;
        selectedEventId = evSelect.value;
        selectedStageId = null;
        selectedDiffStageId = null;
        activeBundleId = null;
        manualSquad = null;
        ignoreCategoryConstraint = false;
        setSelectedMissionIds(evSelect.value, []);
        store.navigate("solver", evSelect.value);
      }
    });

    const stageSelect = container.querySelector("#solver-stage-select");
    stageSelect?.addEventListener("change", () => {
      if (stageSelect instanceof HTMLSelectElement) {
        abortInFlightSolve();
        isComputing = false;
        solverError = null;
        selectedStageId = stageSelect.value;
        selectedDiffStageId = null;
        activeBundleId = null;
        manualSquad = null;
        ignoreCategoryConstraint = false;
        if (selectedEventId) setSelectedMissionIds(selectedEventId, []);
        render(selectedEventId);
      }
    });

    const diffSelect = container.querySelector("#solver-diff-select");
    diffSelect?.addEventListener("change", () => {
      if (diffSelect instanceof HTMLSelectElement) {
        abortInFlightSolve();
        isComputing = false;
        solverError = null;
        selectedDiffStageId = diffSelect.value;
        const opt = diffSelect.selectedOptions[0];
        selectedDifficulty = Number(opt?.dataset?.diff ?? 5) || 5;
        activeBundleId = null;
        manualSquad = null;
        ignoreCategoryConstraint = false;
        if (selectedEventId) setSelectedMissionIds(selectedEventId, []);
        render(selectedEventId);
      }
    });

    const poolTabs = [...container.querySelectorAll("[data-pool-tab]")];
    for (const tab of poolTabs) {
      tab.addEventListener("click", () => {
        const pool = tab.getAttribute("data-pool-tab");
        if (pool === "lazy" || pool === "bis" || pool === "box") {
          abortInFlightSolve();
          isComputing = false;
          solverError = null;
          activePool = pool;
          manualSquad = null;
          render(selectedEventId);
        }
      });
    }

    container.querySelector("#btn-boss-playbook")?.addEventListener("click", () => {
      openBossPlaybookModal(event, pythonSolveResult);
    });

    container.querySelector("#btn-share-url")?.addEventListener("click", () => {
      openShareSquadModal(event, squad, activePool, store);
    });

    container.querySelector("#btn-change-missions")?.addEventListener("click", () => {
      const rawStages = Array.isArray(event.stages) ? event.stages : [];
      const stIdx = rawStages.findIndex(
        (s) => String(s?.stage_id ?? "") === String(event.active_stage_id ?? selectedStageId ?? ""),
      );
      const stMatch = String(event.stage ?? "").match(/stage\s+(\d+)/i);
      const stageNum = stMatch ? Number(stMatch[1]) : stIdx >= 0 ? stIdx + 1 : 0;
      const ev = new CustomEvent("scouter:modal", {
        cancelable: true,
        detail: {
          modalType: "missions",
          eventId: event.id,
          stageNum,
          stageName: String(event.stage ?? ""),
        },
      });
      if (globalThis.dispatchEvent(ev)) {
        store.navigate("missions", String(event.id));
      }
    });
  }

  return { render };
}
