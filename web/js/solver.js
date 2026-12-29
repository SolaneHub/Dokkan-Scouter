/**
 * Dokkan Scouter — View 02 · Solver (#view-solver)
 * Orchestrates Python /api/solve requests (./solver_api.js),
 * local JS solver fallback (./solver_engine.js), and view rendering (./solver_render.js).
 */

import { getSelectedMissionIds, setSelectedMissionIds, subscribeMissions } from "./missions.js";
import { toCachedAssetUrl } from "./store.js";
import {
  createSolverApiClient,
  extractPythonLoadout,
  mapPythonSolveSquad,
  mapPythonTacticalNotes,
} from "./solver_api.js";
import {
  POOLS,
  computeSquadMetrics,
  escapeHtml,
  extractRequiredCategory,
  formatDef,
  getEligibleCards,
  nextHipoValue,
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
  /** @type {Record<string, string>} */
  let linkEffectsMap = {};
  let linkEffectsRequested = false;

  const ensureLinkEffects = () => {
    if (linkEffectsRequested || typeof fetch !== "function") return;
    linkEffectsRequested = true;
    fetch("./data/link_skills.json")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!data || typeof data !== "object") return;
        linkEffectsMap = /** @type {Record<string, string>} */ (data);
        for (const el of container.querySelectorAll(".rot-link-badge[data-link-name]")) {
          const name = el.getAttribute("data-link-name") || "";
          const desc = linkEffectsMap[name];
          if (desc) {
            el.setAttribute("data-effect", desc);
            el.removeAttribute("title");
            const tipEl = el.querySelector(".rot-link-tooltip");
            if (tipEl) tipEl.textContent = desc;
          }
        }
      })
      .catch(() => {});
  };

  /** @type {"lazy" | "bis" | "box"} */
  let activePool = "lazy";
  /** @type {string} */
  let lastExcludedKey = [...store.box.excludedIds].sort((a, b) => a - b).join(",");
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
  let ignoreCategoryConstraint = false;

  const api = createSolverApiClient({
    store,
    onUpdate: () => render(selectedEventId),
  });

  subscribeMissions(() => {
    api.invalidate();
    manualSquad = null;
    if (selectedEventId && store.route.route === "solver") {
      render(selectedEventId);
    }
  });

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

    if (api.error && !resolveEvent(routeEventId)) {
      container.innerHTML = `<div class="v6-card state-card"><h2 class="state-title">Solver Error</h2><p class="state-desc">${escapeHtml(api.error)}</p><button type="button" class="btn-primary" id="btn-solver-retry">Retry Solve</button></div>`;
      container.querySelector("#btn-solver-retry")?.addEventListener("click", () => {
        api.resetForRetry();
        manualSquad = null;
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
      api.abort();
      api.clearTransient();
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
    const effectiveSidNum = Number(effectiveStageId);
    const stageNumFromId =
      Number.isFinite(effectiveSidNum) && effectiveSidNum >= 10000
        ? Math.floor((effectiveSidNum % 10000) / 10)
        : 0;
    const stageLabelMatch = String(event.stage ?? "").match(/stage\s+(\d+)/i);
    const stageNumFromStage =
      stageNumFromId > 0
        ? stageNumFromId
        : stageLabelMatch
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
                <select class="solver-select" id="solver-event-select" aria-label="Select event" title="${escapeHtml(event.name)}">
                  ${eventOptionsHtml}
                </select>
                ${
                  stages.length > 0
                    ? `<select class="solver-select" id="solver-stage-select" aria-label="Select stage" title="${escapeHtml(String(event.stage ?? ""))}">${stageOptionsHtml}</select>`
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

    if (api.error) {
      container.innerHTML = `<div class="solver-shell">${buildSubheaderHtml()}<div class="solver-body"><div class="v6-card state-card"><h2 class="state-title">Solver Error</h2><p class="state-desc">${escapeHtml(api.error)}</p><button type="button" class="btn-primary" id="btn-solver-retry">Retry Solve</button></div></div></div>`;
      bindControls(event, []);
      container.querySelector("#btn-solver-retry")?.addEventListener("click", () => {
        api.resetForRetry();
        manualSquad = null;
        render(selectedEventId ?? routeEventId);
      });
      return;
    }

    const currentExcludedKey = [...store.box.excludedIds].sort((a, b) => a - b).join(",");
    if (currentExcludedKey !== lastExcludedKey) {
      lastExcludedKey = currentExcludedKey;
      manualSquad = null;
      api.lastKey = null;
    }

    const missionKey = [...missionNumSet].sort().join(",");
    const solveKey = `${selectedEventId}:${effectiveStageId}:${selectedDiffStageId ?? ""}:${activePool}:${store.box.ownedIds.length}:${currentExcludedKey}:${missionKey}`;
    if (api.available && api.lastKey !== solveKey && !manualSquad) {
      void api.solve({
        event,
        stageId: selectedDiffStageId || effectiveStageId || 0,
        difficulty: selectedDifficulty || 5,
        mode: activePool,
        missionIds: [...getActiveMissionIds(event)],
        stageNum: stageNumFromStage,
        key: solveKey,
      });
      return;
    }

    if (api.isComputing) {
      container.innerHTML = `<div class="solver-shell">${buildSubheaderHtml()}<div class="solver-body">${renderSolverLoaderHtml({ isWarmingUp: api.isWarmingUp })}</div></div>`;
      bindControls(event, []);
      return;
    }

    /** @type {{ squad: Array<Record<string, unknown>> } | null} */
    let solved = !manualSquad ? mapPythonSolveSquad(api.result, store) : null;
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
    const pyNotes = mapPythonTacticalNotes(api.result);
    const railLoadoutHtml = renderRailLoadoutHtml(extractPythonLoadout(api.result));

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

    const getSharedLinks = (apiList, a, b) => {
      if (Array.isArray(apiList)) return apiList.filter(Boolean);
      const aLinks = Array.isArray(a?.links) ? a.links : [];
      const bSet = new Set(Array.isArray(b?.links) ? b.links : []);
      return aLinks.filter((l) => bSet.has(l));
    };
    ensureLinkEffects();
    const renderLinkBadges = (links) => {
      if (!links.length) return `<span class="rot-links-empty">No active links</span>`;
      return links
        .map((name) => {
          const desc = linkEffectsMap[name] || "";
          const effectAttr = desc ? ` data-effect="${escapeHtml(desc)}"` : "";
          const safeName = escapeHtml(name);
          const safeDesc = escapeHtml(desc);
          return `<span class="rot-link-badge" tabindex="0" data-link-name="${safeName}"${effectAttr} aria-label="${safeName}${desc ? `: ${safeDesc}` : ""}"><img class="rot-link-badge-bg" src="https://www.dokkandb.com/assets/images/lv10.png" alt="" aria-hidden="true" decoding="async" referrerpolicy="no-referrer" /><span class="rot-link-level" aria-hidden="true"><span class="rot-link-level-cap">Lv</span><span class="rot-link-level-val">10</span></span><span class="rot-link-badge-label">${safeName}</span><span class="rot-link-tooltip" role="tooltip">${safeDesc}</span></span>`;
        })
        .join("");
    };
    const r1SharedLinks = getSharedLinks(api.result?.rot1_shared_links, r1s1, r1s2);
    const r2SharedLinks = getSharedLinks(api.result?.rot2_shared_links, r2s1, r2s2);
    const dynRotations = Array.isArray(api.result?.dynamic_rotations)
      ? api.result.dynamic_rotations.filter(
          (sh) => sh?.rotation === "Rotation 1" || sh?.rotation === "Rotation 2",
        )
      : [];
    const shiftByRot = new Map(dynRotations.map((sh) => [String(sh.rotation), sh]));
    const allSlotsForShift = [r1s1, r1s2, r2s1, r2s2, f1, f2, friend].filter(Boolean);
    const floaterSlots = [
      { key: "fl3", label: "FL 3", unit: friend, idx: 6 },
      { key: "fl1", label: "FL 1", unit: f1, idx: 4 },
      { key: "fl2", label: "FL 2", unit: f2, idx: 5 },
    ];
    const swapPlanByRot = new Map();
    const swapByFloaterKey = new Map();
    dynRotations.forEach((sh, i) => {
      const rotLabel = String(sh.rotation);
      const isRot1 = rotLabel === "Rotation 1";
      const shId = Number(sh.card_id);
      const tempUnit =
        allSlotsForShift.find((u) => Number(u?.id) === shId) || (isRot1 ? r1s1 : r2s1);
      const targetFl = floaterSlots[i] || floaterSlots[0];
      const safeKey = rotLabel.toLowerCase().replace(/\s+/g, "-");
      const plan = {
        rotLabel,
        safeKey,
        tempUnit,
        tempName: String(tempUnit?.name ?? sh.name ?? "Unit").replace(/\n/g, " "),
        replacementUnit: targetFl.unit || friend || f1 || f2,
        floaterKey: targetFl.key,
        floaterLabel: targetFl.label,
        baseIdx: isRot1 ? 0 : 2,
        rotShort: isRot1 ? "R1" : "R2",
      };
      swapPlanByRot.set(rotLabel, plan);
      swapByFloaterKey.set(targetFl.key, plan);
    });
    const allTacticalNotes = Array.isArray(api.result?.tactical_notes)
      ? api.result.tactical_notes
      : [];
    const MECHANIC_CATS = new Set([
      "Active",
      "Transform",
      "Domain",
      "Standby",
      "Switch",
      "Giant Form",
      "Revive",
      "Taunt",
    ]);
    const parseMinTurn = (timingStr) => {
      const m = String(timingStr || "").match(/T(\d+)/i);
      return m ? Number(m[1]) : 1;
    };
    const unitMechanics = allTacticalNotes
      .filter((n) => MECHANIC_CATS.has(String(n?.category ?? "")))
      .map((n) => ({
        cat: String(n.category),
        timing: typeof n?.timing === "string" ? n.timing.trim() : "",
        minTurn: parseMinTurn(n?.timing),
        title: String(n?.title ?? ""),
        detail: String(n?.detail ?? ""),
        search: `${String(n?.title ?? "")} ${String(n?.detail ?? "")}`.toLowerCase(),
      }));
    const buildRotationCardHtml = (rotLabel, s1, s2, baseLinks, baseIdx) => {
      const plan = swapPlanByRot.get(rotLabel);
      if (!plan) {
        return `
              <section class="v6-card rotation-card" aria-label="${escapeHtml(rotLabel)}">
                <div class="card-header rot-card-header">
                  <h2 class="card-title">${escapeHtml(rotLabel.toUpperCase())}</h2>
                  <div class="rot-links-badges">${renderLinkBadges(baseLinks)}</div>
                </div>
                <div class="rotation-pair">
                  ${renderUnitTile(s1, "SLOT 1", false, baseIdx, store, selectedUnitId)}
                  ${renderUnitTile(s2, "SLOT 2", false, baseIdx + 1, store, selectedUnitId)}
                </div>
              </section>`;
      }
      const newS1 = s2;
      const newS2 = plan.replacementUnit;
      const newLinks = getSharedLinks(null, newS1, newS2);
      const safeKey = escapeHtml(plan.safeKey);
      const tempName = escapeHtml(plan.tempName);
      return `
              <section class="v6-card rotation-card" data-dyn-rot="${safeKey}" aria-label="${escapeHtml(rotLabel)}">
                <div class="card-header rot-card-header">
                  <div class="rot-phase-group">
                    <h2 class="card-title">${escapeHtml(rotLabel.toUpperCase())}</h2>
                    <div class="rot-phase-tabs" role="tablist" aria-label="${escapeHtml(rotLabel)} phase">
                      <button type="button" class="rot-phase-btn" role="tab" aria-selected="true" data-rot-phase="turn1" data-rot-target="${safeKey}">TURN 1</button>
                      <button type="button" class="rot-phase-btn" role="tab" aria-selected="false" data-rot-phase="later" data-rot-target="${safeKey}">AFTER INTRO</button>
                    </div>
                  </div>
                  <div class="rot-links-badges" data-rot-pane="${safeKey}-turn1">${renderLinkBadges(baseLinks)}</div>
                  <div class="rot-links-badges" data-rot-pane="${safeKey}-later" style="display: none;">${renderLinkBadges(newLinks)}</div>
                </div>
                <div class="rotation-pair" data-rot-pane="${safeKey}-turn1">
                  ${renderUnitTile(s1, "SLOT 1 · T1", false, baseIdx, store, selectedUnitId)}
                  ${renderUnitTile(s2, "SLOT 2", false, baseIdx + 1, store, selectedUnitId)}
                </div>
                <div class="rotation-pair" data-rot-pane="${safeKey}-later" style="display: none;">
                  ${renderUnitTile(newS1, "SLOT 1", false, baseIdx + 1, store, selectedUnitId)}
                  ${renderUnitTile(newS2, "SLOT 2", false, 6, store, selectedUnitId)}
                </div>
                <div class="rot-phase-note" data-rot-pane="${safeKey}-later" style="display: none;">
                  <span class="v6-rule-dot is-warn" aria-hidden="true"></span>
                  <span><strong>${tempName}</strong> moves to Slot 3 after its temporary Guard/DR expires.</span>
                </div>
              </section>`;
    };
    const getFloaterRoleLabel = (unit) => {
      if (!unit) return "SLOT 3";
      const nm = String(unit.name ?? "").replace(/\n/g, " ").trim().toLowerCase();
      const mechs = unitMechanics.filter((m) => nm && m.search.includes(nm));
      const tags = Array.isArray(unit.kit_tags) ? unit.kit_tags.map(String).join(" ").toLowerCase() : "";
      const pLow = String(unit.passive_summary ?? unit.passive_skill ?? "").toLowerCase();
      if (mechs.some((m) => m.cat === "Domain")) return "DOMAIN";
      if (mechs.some((m) => m.cat === "Revive") || tags.includes("revive")) return "REVIVE";
      if (mechs.some((m) => m.cat === "Taunt")) return "TAUNT";
      if (pLow.includes("changes ki spheres") || pLow.includes("changes spheres")) return "ORBS";
      if (pLow.includes("all allies") && (pLow.includes("atk") || pLow.includes("def") || pLow.includes("ki +"))) {
        return "SUPPORT";
      }
      if (tags.includes("dodge")) return "DODGE";
      if (tags.includes("stack")) return "STACK";
      if (tags.includes("guard") || tags.includes("dr ")) return "TANK";
      return "";
    };
    const formatRoleHtml = (baseRole, mechWord, mechKey) => {
      if (!mechWord) return escapeHtml(baseRole);
      const key = escapeHtml(String(mechKey || mechWord).toLowerCase());
      return `${escapeHtml(baseRole)} · <span class="mech-word" data-mech="${key}">${escapeHtml(mechWord)}</span>`;
    };
    const renderFloaterSlotHtml = (flKey, label, unit, idx) => {
      const role = getFloaterRoleLabel(unit);
      const roleText = role ? `${label} · ${role}` : label;
      const plan = swapByFloaterKey.get(flKey);
      const applyColor = (html) => {
        if (!role) return html;
        return html.replace(
          `>${escapeHtml(roleText)}<`,
          `>${formatRoleHtml(label, role, role)}<`,
        );
      };
      if (!plan) return applyColor(renderUnitTile(unit, roleText, true, idx, store, selectedUnitId));
      const rk = escapeHtml(plan.safeKey);
      return `<div data-fl-swap-rot="${rk}" data-fl-swap="turn1">${applyColor(renderUnitTile(unit, roleText, true, idx, store, selectedUnitId))}</div><div data-fl-swap-rot="${rk}" data-fl-swap="later" style="display: none;">${renderUnitTile(plan.tempUnit, `${label} · FROM ${plan.rotShort}`, true, plan.baseIdx, store, selectedUnitId)}</div>`;
    };

    container.innerHTML = `
      <div class="solver-shell">
        ${buildSubheaderHtml()}

        <div class="solver-body">
          <div class="solver-grid">
            ${missionsBarHtml}

            <div class="solver-area-rotations">
              <div class="rot-global-turnbar" role="region" aria-label="Turn-based rotation view">
                <div class="rot-global-left">
                  <span class="rot-global-lbl">TURN VIEW</span>
                  <div class="rot-phase-tabs" role="tablist" aria-label="Select battle turn">
                    <button type="button" class="rot-phase-btn" role="tab" aria-selected="true" data-global-turn="1">T1–T2</button>
                    <button type="button" class="rot-phase-btn" role="tab" aria-selected="false" data-global-turn="4">T3–T4</button>
                    <button type="button" class="rot-phase-btn" role="tab" aria-selected="false" data-global-turn="5">T5+</button>
                  </div>
                </div>
              </div>
              ${buildRotationCardHtml("Rotation 1", r1s1, r1s2, r1SharedLinks, 0)}
              ${buildRotationCardHtml("Rotation 2", r2s1, r2s2, r2SharedLinks, 2)}
            </div>

            <section class="v6-card floaters-card solver-area-floaters" aria-label="Slot 3 Floaters">
              <div class="card-header">
                <h2 class="card-title">SLOT 3 · FLOATERS</h2>
              </div>
              <div class="floaters-row">
                ${renderFloaterSlotHtml("fl1", "FL 1", f1, 4)}
                ${renderFloaterSlotHtml("fl2", "FL 2", f2, 5)}
                ${renderFloaterSlotHtml("fl3", "FL 3", friend, 6)}
              </div>
            </section>

            <aside class="v6-card solver-rail-card" aria-label="Boss phases and loadout">
              <div class="rail-eyebrow">BOSS PHASES</div>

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

              <div class="v6-phases-rail">
                ${(Array.isArray(api.result?.phases) && api.result.phases.length > 0
                  ? api.result.phases
                  : Array.isArray(event?.phases)
                    ? event.phases
                    : []
                )
                  .slice(0, 6)
                  .map((p, idx) => {
                    const pLabel = escapeHtml(String(p?.phase ?? `F${idx + 1}`));
                    const el = escapeHtml(String(p?.element ?? "").toUpperCase());
                    const elColor = escapeHtml(String(p?.element_color ?? "#94a3b8"));
                    const bossName = escapeHtml(
                      String(p?.boss_name ?? p?.name ?? `Phase ${idx + 1}`),
                    );
                    const hp = escapeHtml(
                      typeof p?.hp === "string" ? p.hp : formatDef(Number(p?.hp ?? 0)),
                    );
                    const sa = escapeHtml(
                      typeof p?.sa === "string" && p.sa
                        ? p.sa
                        : formatDef(Math.round(Number(p?.atk ?? 0) * 2.6)),
                    );
                    const gims = Array.isArray(p?.gimmicks)
                      ? p.gimmicks
                          .map((g) =>
                            typeof g === "string"
                              ? { label: g, severity: "warn" }
                              : {
                                  label: String(g?.label ?? g?.text ?? ""),
                                  severity: String(g?.severity ?? "info"),
                                },
                          )
                          .filter((g) => g.label)
                          .slice(0, 3)
                      : [];
                    return `
                  <div class="v6-phase-rail-item">
                    <div class="v6-phase-rail-head">
                      <span class="v6-phase-rail-tag mono">${pLabel}</span>
                      ${el ? `<span class="v6-phase-rail-el mono" style="color:${elColor};">${el}</span>` : ""}
                      <span class="v6-phase-rail-name">${bossName}</span>
                    </div>
                    <div class="v6-phase-rail-stats mono">HP ${hp} · SA ${sa}</div>
                    ${
                      gims.length
                        ? `<div class="v6-phase-rail-gims">${gims
                            .map(
                              (g) =>
                                `<span class="v6-phase-gim is-${escapeHtml(g.severity)}">${escapeHtml(g.label)}</span>`,
                            )
                            .join("")}</div>`
                        : ""
                    }
                  </div>`;
                  })
                  .join("")}
              </div>

              ${railLoadoutHtml}

              <button type="button" class="v6-playbook-link" id="btn-boss-playbook">Boss Details &amp; Alerts →</button>
            </aside>
          </div>
        </div>
      </div>
    `;

    bindControls(event, solved.squad);

    // Global turn toggle (T1-T2 / T3-T4 / T5+) synchronizes all rotations, floaters & mechanic chips
    const applyGlobalTurn = (turnNum) => {
      const phase = turnNum >= 3 ? "later" : "turn1";
      for (const btn of container.querySelectorAll("[data-global-turn]")) {
        btn.setAttribute(
          "aria-selected",
          Number(btn.getAttribute("data-global-turn")) === turnNum ? "true" : "false",
        );
      }
      for (const cardEl of container.querySelectorAll("[data-dyn-rot]")) {
        const target = cardEl.getAttribute("data-dyn-rot");
        if (!target) continue;
        for (const btn of cardEl.querySelectorAll("[data-rot-phase]")) {
          btn.setAttribute(
            "aria-selected",
            btn.getAttribute("data-rot-phase") === phase ? "true" : "false",
          );
        }
        for (const pane of cardEl.querySelectorAll("[data-rot-pane]")) {
          pane.style.display =
            pane.getAttribute("data-rot-pane") === `${target}-${phase}` ? "" : "none";
        }
        for (const flPane of container.querySelectorAll(`[data-fl-swap-rot="${target}"]`)) {
          flPane.style.display = flPane.getAttribute("data-fl-swap") === phase ? "" : "none";
        }
      }
      const formsByCardId = new Map(
        allSlotsForShift
          .filter((u) => Array.isArray(u?.forms) && u.forms.length > 0)
          .map((u) => [Number(u.id), u.forms]),
      );
      const baseLinksByCardId = new Map(
        allSlotsForShift.map((u) => [
          Number(u.id),
          Array.isArray(u?.links) ? u.links.map(String) : [],
        ]),
      );
      const activeLinksByCardId = new Map(baseLinksByCardId);
      const getTileCardId = (tile) =>
        Number(
          tile.getAttribute("data-toggle-own") ||
            tile.querySelector("[data-base-dokkandb]")?.getAttribute("data-base-dokkandb") ||
            tile.querySelector("[data-open-dokkandb]")?.getAttribute("data-open-dokkandb") ||
            tile.querySelector("[data-cycle-hipo]")?.getAttribute("data-cycle-hipo") ||
            0,
        );
      for (const tile of container.querySelectorAll(".v6-rot-card, .v6-floater-card")) {
        const nameEl = tile.querySelector(".v6-unit-name");
        const roleEl = tile.querySelector(".v6-unit-role");
        const thumbImg = tile.querySelector(".v6-unit-img");
        const extBtn = tile.querySelector("[data-open-dokkandb]");
        const cardId = getTileCardId(tile);
        if (!nameEl || !roleEl) continue;
        if (!roleEl.getAttribute("data-base-role")) {
          roleEl.setAttribute("data-base-role", roleEl.textContent || "");
        }
        if (!nameEl.getAttribute("data-base-name")) {
          nameEl.setAttribute("data-base-name", nameEl.textContent || "");
        }
        if (thumbImg && !thumbImg.getAttribute("data-base-thumb")) {
          thumbImg.setAttribute("data-base-thumb", thumbImg.getAttribute("src") || "");
        }
        if (extBtn && !extBtn.getAttribute("data-base-dokkandb")) {
          extBtn.setAttribute("data-base-dokkandb", extBtn.getAttribute("data-open-dokkandb") || "");
        }
        const baseRole = roleEl.getAttribute("data-base-role") || "";
        const baseName = nameEl.getAttribute("data-base-name") || "";
        const baseThumb = thumbImg?.getAttribute("data-base-thumb") || "";
        const baseDokkanDbId = extBtn?.getAttribute("data-base-dokkandb") || "";
        const baseNameLow = baseName.replace(/\n/g, " ").trim().toLowerCase();

        // Swap card artwork & name ONLY when the form makes sense (recommended !== false)
        const cardForms = formsByCardId.get(cardId) || [];
        const expiredForms =
          turnNum > 1
            ? cardForms.filter((f) => {
                const mt = Number(f?.min_turn ?? 99);
                const dur = Number(f?.duration_turns ?? 0);
                return dur > 0 && f?.mechanic === "giant form" && mt <= turnNum && turnNum > mt + dur - 1;
              })
            : [];
        const eligibleForms =
          turnNum > 1
            ? cardForms.filter((f) => {
                const mt = Number(f?.min_turn ?? 99);
                if (mt > turnNum) return false;
                const dur = Number(f?.duration_turns ?? 0);
                // Temporary forms (e.g. Giant Form) expire back to base after their window
                if (dur > 0 && f?.mechanic === "giant form" && turnNum > mt + dur - 1) return false;
                return true;
              })
            : [];
        const sensibleForms = eligibleForms.filter((f) => f?.recommended !== false);
        const activeForm =
          sensibleForms.length > 0
            ? sensibleForms.reduce((a, b) =>
                Number(b?.min_turn ?? 0) >= Number(a?.min_turn ?? 0) ? b : a,
              )
            : null;
        const skippedOptionalForm = !activeForm && eligibleForms.length > 0 ? eligibleForms[0] : null;
        if (activeForm) {
          if (activeForm.name) nameEl.textContent = String(activeForm.name);
          if (thumbImg && activeForm.thumb_url) {
            thumbImg.setAttribute("src", toCachedAssetUrl(String(activeForm.thumb_url)));
          }
          if (extBtn && activeForm.form_id) {
            extBtn.setAttribute("data-open-dokkandb", String(activeForm.form_id));
            extBtn.setAttribute("title", `Open ${activeForm.name || baseName} details`);
            extBtn.setAttribute("aria-label", `Open ${activeForm.name || baseName} details`);
          }
          if (Array.isArray(activeForm.links) && activeForm.links.length > 0) {
            activeLinksByCardId.set(cardId, activeForm.links.map(String));
          }
        } else {
          nameEl.textContent = baseName;
          if (thumbImg && baseThumb) thumbImg.setAttribute("src", baseThumb);
          if (extBtn && baseDokkanDbId) {
            extBtn.setAttribute("data-open-dokkandb", baseDokkanDbId);
            extBtn.setAttribute("title", `Open ${baseName} details`);
            extBtn.setAttribute("aria-label", `Open ${baseName} details`);
          }
          activeLinksByCardId.set(cardId, baseLinksByCardId.get(cardId) || []);
        }

        // Only show mechanics consistent with whether the card actually switched/transformed
        const ready = unitMechanics.filter((m) => {
          if (m.minTurn > turnNum || !baseNameLow || !m.search.includes(baseNameLow)) return false;
          if (!activeForm && (m.cat === "Switch" || m.cat === "Transform")) return false;
          return true;
        });
        const reviveReady = ready.find((m) => m.cat === "Revive");
        const slotPrefix = baseRole.split(" · ")[0];
        if (activeForm && turnNum > 1) {
          const mechKey = String(activeForm.mechanic || "").toLowerCase();
          const MECH_LABELS = {
            taunt: "TAUNT",
            revive: "REVIVE",
            standby: "STANDBY",
            switch: `SWITCH (T${Number(activeForm.min_turn)}+)`,
            "giant form": "GIANT FORM",
            transform: `T${Number(activeForm.min_turn)}+`,
          };
          const dur = Number(activeForm.duration_turns ?? 0);
          const durSuffix = dur > 0 ? ` (${dur}T)` : "";
          const label = `${MECH_LABELS[mechKey] || `T${Number(activeForm.min_turn)}+`}${durSuffix}`;
          const key = mechKey || "transform";
          roleEl.innerHTML = formatRoleHtml(slotPrefix, label, key);
          roleEl.classList.add("is-mech-ready");
          roleEl.removeAttribute("data-mech");
          const why = activeForm.reason ? ` (${activeForm.reason})` : "";
          const durNote = dur > 0 ? ` · lasts ${dur} turn${dur === 1 ? "" : "s"}` : "";
          roleEl.setAttribute("title", `${baseName} → ${activeForm.name}${why}${durNote}`);
        } else if (reviveReady && turnNum > 1) {
          roleEl.innerHTML = formatRoleHtml(slotPrefix, "REVIVE", "revive");
          roleEl.classList.add("is-mech-ready");
          roleEl.removeAttribute("data-mech");
          roleEl.setAttribute("title", `${reviveReady.title} — ${reviveReady.detail}`);
        } else if (skippedOptionalForm && turnNum > 1) {
          roleEl.innerHTML = formatRoleHtml(
            slotPrefix,
            `KEEP BASE (T${Number(skippedOptionalForm.min_turn)}+)`,
            "hold",
          );
          roleEl.classList.add("is-mech-ready");
          roleEl.removeAttribute("data-mech");
          roleEl.setAttribute(
            "title",
            `Switch to ${skippedOptionalForm.name} unlocks T${Number(skippedOptionalForm.min_turn)}+ — ${skippedOptionalForm.reason || "optional switch"}`,
          );
        } else if (expiredForms.length > 0 && turnNum > 1) {
          const ex = expiredForms[expiredForms.length - 1];
          const dur = Number(ex.duration_turns ?? 0);
          roleEl.innerHTML = formatRoleHtml(slotPrefix, "USED", "used");
          roleEl.classList.add("is-mech-ready");
          roleEl.removeAttribute("data-mech");
          roleEl.setAttribute(
            "title",
            `${ex.name} (${dur}T) expired — back on base form`,
          );
        } else if (ready.length > 0 && turnNum > 1) {
          const best = ready.reduce((a, b) => (b.minTurn >= a.minTurn ? b : a));
          const isTauntAct =
            best.cat === "Active" && best.detail.toLowerCase().includes("taunt");
          const word = isTauntAct ? "TAUNT" : best.cat.toUpperCase();
          const key = isTauntAct ? "taunt" : best.cat.toLowerCase();
          roleEl.innerHTML = formatRoleHtml(slotPrefix, word, key);
          roleEl.classList.add("is-mech-ready");
          roleEl.removeAttribute("data-mech");
          roleEl.setAttribute("title", `${best.title} — ${best.detail}`);
        } else {
          const parts = baseRole.split(" · ");
          if (parts.length === 2 && parts[1]) {
            roleEl.innerHTML = formatRoleHtml(parts[0], parts[1], parts[1].toLowerCase());
          } else {
            roleEl.textContent = baseRole;
          }
          roleEl.classList.remove("is-mech-ready");
          roleEl.removeAttribute("data-mech");
          roleEl.removeAttribute("title");
        }
      }
      // Recompute shared links badges for each visible rotation pair
      for (const rotCard of container.querySelectorAll(".rotation-card")) {
        const visiblePair = Array.from(rotCard.querySelectorAll(".rotation-pair")).find(
          (p) => p.style.display !== "none",
        );
        const badgesEl = Array.from(rotCard.querySelectorAll(".rot-links-badges")).find(
          (b) => b.style.display !== "none",
        );
        if (!visiblePair || !badgesEl) continue;
        const pairTiles = Array.from(visiblePair.querySelectorAll(".v6-rot-card"));
        if (pairTiles.length < 2) continue;
        const id1 = getTileCardId(pairTiles[0]);
        const id2 = getTileCardId(pairTiles[1]);
        const l1 = activeLinksByCardId.get(id1) || [];
        const l2Set = new Set(activeLinksByCardId.get(id2) || []);
        const shared = l1.filter((lnk) => l2Set.has(lnk));
        badgesEl.innerHTML = renderLinkBadges(shared);
      }
    };
    for (const gBtn of container.querySelectorAll("[data-global-turn]")) {
      gBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        applyGlobalTurn(Number(gBtn.getAttribute("data-global-turn") || 1));
      });
    }

    // Inline TURN 1 / AFTER INTRO toggle inside dynamic rotation cards
    for (const tabBtn of container.querySelectorAll("[data-rot-phase]")) {
      tabBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const phase = tabBtn.getAttribute("data-rot-phase");
        const target = tabBtn.getAttribute("data-rot-target");
        if (!phase || !target) return;
        const cardEl = tabBtn.closest("[data-dyn-rot]");
        if (!cardEl) return;
        for (const btn of cardEl.querySelectorAll("[data-rot-phase]")) {
          const active = btn.getAttribute("data-rot-phase") === phase;
          btn.setAttribute("aria-selected", active ? "true" : "false");
        }
        for (const pane of cardEl.querySelectorAll("[data-rot-pane]")) {
          pane.style.display = pane.getAttribute("data-rot-pane") === `${target}-${phase}` ? "" : "none";
        }
        for (const flPane of container.querySelectorAll(`[data-fl-swap-rot="${target}"]`)) {
          flPane.style.display = flPane.getAttribute("data-fl-swap") === phase ? "" : "none";
        }
      });
    }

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

    // Discreet ↗ button opens card on DokkanDB without toggling ownership
    for (const extBtn of container.querySelectorAll("[data-open-dokkandb]")) {
      const openExt = (e) => {
        e.stopPropagation();
        e.preventDefault();
        const id = Number(extBtn.getAttribute("data-open-dokkandb"));
        const card = store.getCardById(id);
        if (card) inspectUnit(card);
      };
      extBtn.addEventListener("click", openExt);
      extBtn.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") openExt(e);
      });
    }

    // Clicking own card directly toggles Owned <-> Excluded & re-solves (same UX as Box)
    for (const ownBtn of container.querySelectorAll("[data-toggle-own]")) {
      ownBtn.addEventListener("click", (e) => {
        if (
          e.target instanceof HTMLElement &&
          e.target.closest("[data-cycle-hipo], [data-open-dokkandb]")
        ) {
          return;
        }
        const id = Number(ownBtn.getAttribute("data-toggle-own"));
        const excluded = new Set(store.box.excludedIds.map(Number));
        if (excluded.has(id)) excluded.delete(id);
        else excluded.add(id);
        manualSquad = null;
        store.setBox({ ...store.box, excludedIds: [...excluded] });
      });
    }

    // Friend Leader card opens DokkanDB directly
    for (const btn of container.querySelectorAll("[data-inspect-id]")) {
      btn.addEventListener("click", (e) => {
        if (
          e.target instanceof HTMLElement &&
          e.target.closest("[data-cycle-hipo], [data-open-dokkandb]")
        ) {
          return;
        }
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
        api.clearTransient();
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
        api.clearTransient();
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
        api.clearTransient();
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
          api.clearTransient();
          activePool = pool;
          manualSquad = null;
          render(selectedEventId);
        }
      });
    }

    container.querySelector("#btn-boss-playbook")?.addEventListener("click", () => {
      openBossPlaybookModal(event, api.result);
    });

    container.querySelector("#btn-share-url")?.addEventListener("click", () => {
      openShareSquadModal(event, squad, activePool, store);
    });

    container.querySelector("#btn-change-missions")?.addEventListener("click", () => {
      const rawStages = Array.isArray(event.stages) ? event.stages : [];
      const activeSidStr = String(event.active_stage_id ?? selectedStageId ?? "");
      const activeSidNum = Number(activeSidStr);
      const sidStageNum =
        Number.isFinite(activeSidNum) && activeSidNum >= 10000
          ? Math.floor((activeSidNum % 10000) / 10)
          : 0;
      const stIdx = rawStages.findIndex((s) => String(s?.stage_id ?? "") === activeSidStr);
      const stMatch = String(event.stage ?? "").match(/stage\s+(\d+)/i);
      const stageNum =
        sidStageNum > 0 ? sidStageNum : stMatch ? Number(stMatch[1]) : stIdx >= 0 ? stIdx + 1 : 0;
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
