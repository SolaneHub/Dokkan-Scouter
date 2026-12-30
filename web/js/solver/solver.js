/**
 * Dokkan Scouter — View 02 · Solver (#view-solver)
 * Orchestrates Python /api/solve requests (./solver_api.js),
 * local JS solver fallback (./solver_engine.js), rotation layout (./solver_rotations.js),
 * and view rendering (./solver_render.js).
 */

import {
  consumeMissionHandoff,
  getSelectedMissionIds,
  setSelectedMissionIds,
  subscribeMissions,
} from '../views/missions.js';
import { createSolverApiClient, extractPythonLoadout, mapPythonSolveSquad } from './solver_api.js';
import {
  computeSquadMetrics,
  escapeHtml,
  extractRequiredCategory,
  getEligibleCards,
  nextHipoValue,
  POOLS,
  solveTeam,
} from './solver_engine.js';
import {
  openBossPlaybookModal,
  openShareSquadModal,
  renderRailLoadoutHtml,
  renderSolverLoaderHtml,
} from './solver_render.js';
import {
  bindRotationPhaseTabs,
  buildDynamicSwapPlans,
  buildUnitMechanics,
  formatRoleHtml,
  getSharedLinks,
  renderLinkBadges,
  renderSolverMainGridHtml,
} from './solver_rotations.js';
import { bindGlobalTurnToggle } from './solver_turns.js';

/**
 * Initializes and binds the Solver view.
 * @param {HTMLElement} container
 * @param {import("../store.js").ScouterStore} store
 */
const LAST_DIGITS_RE = /(\d+)(?!.*\d)/;
const STAGE_LABEL_NUM_RE = /stage\s+(\d+)/i;

export function initSolverView(container, store) {
  /** @type {Record<string, string>} */
  let linkEffectsMap = {};
  let linkEffectsRequested = false;

  const ensureLinkEffects = () => {
    if (linkEffectsRequested || typeof fetch !== 'function') return;
    linkEffectsRequested = true;
    fetch('./data/link_skills.json')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!data || typeof data !== 'object') return;
        linkEffectsMap = /** @type {Record<string, string>} */ (data);
        for (const el of container.querySelectorAll('.rot-link-badge[data-link-name]')) {
          const name = el.getAttribute('data-link-name') || '';
          const desc = linkEffectsMap[name];
          if (desc) {
            el.setAttribute('data-effect', desc);
            el.removeAttribute('title');
            const tipEl = el.querySelector('.rot-link-tooltip');
            if (tipEl) tipEl.textContent = desc;
          }
        }
      })
      .catch(() => {
        /* ignore link tooltip fetch failures */
      });
  };

  /** @type {"lazy" | "bis" | "box"} */
  let activePool = 'lazy';
  /** @type {string} */
  let lastExcludedKey = [...store.box.excludedIds].sort((a, b) => a - b).join(',');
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
  const selectedUnitId = null;
  let ignoreCategoryConstraint = false;

  const api = createSolverApiClient({
    store,
    onUpdate: () => render(selectedEventId),
  });

  subscribeMissions(() => {
    api.invalidate();
    manualSquad = null;
    if (selectedEventId && store.route.route === 'solver') {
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
      globalThis.open?.(`https://www.dokkandb.com/cards/${id}`, '_blank', 'noopener,noreferrer');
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
      container.querySelector('#btn-solver-retry')?.addEventListener('click', () => {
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
      selectedStageId = rawStages.length > 0 ? String(rawStages[0]?.stage_id ?? '') : null;
      selectedDiffStageId = null;
      selectedDifficulty = 5;
      activeBundleId = null;
      manualSquad = null;
      ignoreCategoryConstraint = false;
      const preserveMissions = consumeMissionHandoff(selectedEventId);
      if (!preserveMissions && getSelectedMissionIds(rawEvent).size > 0) {
        setSelectedMissionIds(selectedEventId, []);
      }
    }

    const stages = Array.isArray(rawEvent.stages) ? rawEvent.stages : [];
    const event = store.getEventWithStage(rawEvent, selectedStageId) ?? rawEvent;
    const effectiveStageId = String(event.active_stage_id ?? selectedStageId ?? '');
    const activeStageObj =
      stages.find((s) => String(s?.stage_id ?? '') === effectiveStageId) ?? stages[0] ?? null;
    const stageDiffs = Array.isArray(activeStageObj?.difficulties)
      ? activeStageObj.difficulties
      : [];
    if (stageDiffs.length > 0) {
      const matchDiff = stageDiffs.find(
        (d) => String(d?.stage_id ?? '') === String(selectedDiffStageId ?? '')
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
              const dSid = String(d?.stage_id ?? '');
              const dLbl = String(d?.label ?? `DIFF ${d?.difficulty ?? ''}`);
              return `<option value="${escapeHtml(dSid)}" data-diff="${Number(d?.difficulty ?? 5)}" ${dSid === selectedDiffStageId ? 'selected' : ''}>${escapeHtml(dLbl)}</option>`;
            })
            .join('')
        : '';

    const eventOptionsHtml = store.events
      .map(
        (ev) =>
          `<option value="${escapeHtml(ev.id)}" ${String(ev.id) === selectedEventId ? 'selected' : ''}>${escapeHtml(ev.name)}</option>`
      )
      .join('');

    const stageOptionsHtml =
      stages.length > 0
        ? stages
            .map((st) => {
              const stId = String(st?.stage_id ?? '');
              const stName = String(st?.stage ?? stId);
              return `<option value="${escapeHtml(stId)}" ${stId === effectiveStageId ? 'selected' : ''}>${escapeHtml(stName)}</option>`;
            })
            .join('')
        : `<option value="">${escapeHtml(event.stage ?? 'Default Stage')}</option>`;

    const bundles = Array.isArray(event.bundles) ? event.bundles : [];
    const missions = Array.isArray(event.missions) ? event.missions : [];
    const missionIds = getActiveMissionIds(event);
    /** @param {string} rawId */
    const normMissionNum = (rawId) => {
      const m = String(rawId ?? '').match(LAST_DIGITS_RE);
      return m ? m[1] : String(rawId ?? '');
    };
    const missionNumSet = new Set([...missionIds].map(normMissionNum));
    const activeMissions = missions.filter(
      (m) => missionIds.has(String(m.id)) || missionNumSet.has(normMissionNum(String(m.id)))
    );
    const reqCat = ignoreCategoryConstraint ? null : extractRequiredCategory(event, missionIds);
    const activeStageIdx = stages.findIndex((s) => String(s?.stage_id ?? '') === effectiveStageId);
    const effectiveSidNum = Number(effectiveStageId);
    const stageNumFromId =
      Number.isFinite(effectiveSidNum) && effectiveSidNum >= 10000
        ? Math.floor((effectiveSidNum % 10000) / 10)
        : 0;
    const stageLabelMatch = String(event.stage ?? '').match(STAGE_LABEL_NUM_RE);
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
      const label = pool.id === 'box' ? `${pool.label} (${ownedCount})` : pool.label;
      return `
        <button
          type="button"
          class="seg-tab"
          role="tab"
          data-pool-tab="${pool.id}"
          aria-selected="${isSelected ? 'true' : 'false'}"
          tabindex="${isSelected ? '0' : '-1'}"
        >
          ${escapeHtml(label)}
        </button>
      `;
    }).join('');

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
          ? String(matchedBundle.label ?? '')
          : activeMissions
              .slice(0, 2)
              .map((m) => String(m.label ?? ''))
              .filter(Boolean)
              .join(' + ') + (activeMissions.length > 2 ? ` (+${activeMissions.length - 2})` : '')
        : 'No mission constraints active';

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
              <span>${escapeHtml(String(event.category ?? 'CHALLENGE').toUpperCase())}</span>
              <span aria-hidden="true">·</span>
              <span>${escapeHtml(String(event.stage ?? 'STAGE 1').toUpperCase())}</span>
            </div>
            <div class="solver-title-row">
              <h1 class="solver-title">${escapeHtml(event.name)}</h1>
              <div class="solver-select-inline-group">
                <select class="solver-select" id="solver-event-select" aria-label="Select event" title="${escapeHtml(event.name)}">
                  ${eventOptionsHtml}
                </select>
                ${
                  stages.length > 0
                    ? `<select class="solver-select" id="solver-stage-select" aria-label="Select stage" title="${escapeHtml(String(event.stage ?? ''))}">${stageOptionsHtml}</select>`
                    : ''
                }
                ${
                  diffOptionsHtml
                    ? `<select class="solver-select" id="solver-diff-select" aria-label="Select difficulty">${diffOptionsHtml}</select>`
                    : ''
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
      container.querySelector('#btn-solver-retry')?.addEventListener('click', () => {
        api.resetForRetry();
        manualSquad = null;
        render(selectedEventId ?? routeEventId);
      });
      return;
    }

    const currentExcludedKey = [...store.box.excludedIds].sort((a, b) => a - b).join(',');
    if (currentExcludedKey !== lastExcludedKey) {
      lastExcludedKey = currentExcludedKey;
      manualSquad = null;
      api.lastKey = null;
    }

    const missionKey = [...missionNumSet].sort((a, b) => a.localeCompare(b)).join(',');
    const solveKey = `${selectedEventId}:${effectiveStageId}:${selectedDiffStageId ?? ''}:${activePool}:${store.box.ownedIds.length}:${currentExcludedKey}:${missionKey}`;
    if (api.available && api.lastKey !== solveKey && !manualSquad) {
      api.solve({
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
        store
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
                  No units matched the current pool (${escapeHtml(activePool.toUpperCase())}), mission restriction${reqCat ? ` (${escapeHtml(reqCat)})` : ''}, and ${excludedCount} excluded unit(s).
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
      container.querySelector('#btn-reset-filters')?.addEventListener('click', () => {
        activePool = 'bis';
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
    const [r1s1, r1s2, r2s1, r2s2] = solved.squad;
    const metrics = computeSquadMetrics(solved.squad, event, store);
    const totalLinksActive = Math.min(28, Math.round(metrics.avgLinks * 4));
    const railLoadoutHtml = renderRailLoadoutHtml(extractPythonLoadout(api.result));

    ensureLinkEffects();
    const r1SharedLinks = getSharedLinks(api.result?.rot1_shared_links, r1s1, r1s2);
    const r2SharedLinks = getSharedLinks(api.result?.rot2_shared_links, r2s1, r2s2);
    const { allSlotsForShift, swapPlanByRot, swapByFloaterKey } = buildDynamicSwapPlans(
      api.result,
      solved.squad
    );
    const unitMechanics = buildUnitMechanics(api.result);

    container.innerHTML = `
      <div class="solver-shell">
        ${buildSubheaderHtml()}

        <div class="solver-body">
          ${renderSolverMainGridHtml({
            missionsBarHtml,
            squad: solved.squad,
            r1SharedLinks,
            r2SharedLinks,
            swapPlanByRot,
            swapByFloaterKey,
            unitMechanics,
            linkEffectsMap,
            metrics,
            totalLinksActive,
            apiResult: api.result,
            event,
            railLoadoutHtml,
            store,
            selectedUnitId,
          })}
        </div>
      </div>
    `;

    bindControls(event, solved.squad);

    // Global turn toggle (T1..T7+) synchronizes all rotations, floaters & mechanic chips
    bindGlobalTurnToggle(container, {
      allSlotsForShift,
      unitMechanics,
      formatRoleHtml,
      renderLinkBadges: (links) => renderLinkBadges(links, linkEffectsMap),
    });

    // Inline TURN 1 / AFTER INTRO toggle inside dynamic rotation cards
    bindRotationPhaseTabs(container);

    // Inline Hidden Potential cycle (re-solves with updated HiPo %)
    for (const hipoBtn of container.querySelectorAll('[data-cycle-hipo]')) {
      const cycle = (e) => {
        e.stopPropagation();
        e.preventDefault();
        const id = Number(hipoBtn.getAttribute('data-cycle-hipo'));
        const current = Number(store.box.potentialMap?.[String(id)] ?? 55);
        const next = nextHipoValue(current);
        manualSquad = null;
        store.setBox({
          ...store.box,
          potentialMap: { ...store.box.potentialMap, [String(id)]: next },
        });
      };
      hipoBtn.addEventListener('click', cycle);
      hipoBtn.addEventListener('keydown', (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === 'Enter' || ke.key === ' ') cycle(e);
      });
    }

    // Discreet ↗ button opens card (including transformed form IDs) on DokkanDB without toggling ownership
    for (const extBtn of container.querySelectorAll('[data-open-dokkandb]')) {
      const openExt = (e) => {
        e.stopPropagation();
        e.preventDefault();
        const id = Number(extBtn.getAttribute('data-open-dokkandb'));
        if (Number.isFinite(id) && id > 0) {
          inspectUnit({ id });
        }
      };
      extBtn.addEventListener('click', openExt);
      extBtn.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') openExt(e);
      });
    }

    // Clicking own card directly toggles Owned <-> Excluded & re-solves (same UX as Box)
    for (const ownBtn of container.querySelectorAll('[data-toggle-own]')) {
      ownBtn.addEventListener('click', (e) => {
        if (
          e.target instanceof HTMLElement &&
          e.target.closest('[data-cycle-hipo], [data-open-dokkandb]')
        ) {
          return;
        }
        const id = Number(ownBtn.getAttribute('data-toggle-own'));
        const excluded = new Set(store.box.excludedIds.map(Number));
        if (excluded.has(id)) excluded.delete(id);
        else excluded.add(id);
        manualSquad = null;
        store.setBox({ ...store.box, excludedIds: [...excluded] });
      });
    }

    // Friend Leader card opens DokkanDB directly
    for (const btn of container.querySelectorAll('[data-inspect-id]')) {
      btn.addEventListener('click', (e) => {
        if (
          e.target instanceof HTMLElement &&
          e.target.closest('[data-cycle-hipo], [data-open-dokkandb]')
        ) {
          return;
        }
        const id = Number(btn.getAttribute('data-inspect-id'));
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
    const evSelect = container.querySelector('#solver-event-select');
    evSelect?.addEventListener('change', () => {
      if (evSelect instanceof HTMLSelectElement) {
        api.clearTransient();
        selectedEventId = evSelect.value;
        selectedStageId = null;
        selectedDiffStageId = null;
        activeBundleId = null;
        manualSquad = null;
        ignoreCategoryConstraint = false;
        setSelectedMissionIds(evSelect.value, []);
        store.navigate('solver', evSelect.value);
      }
    });

    const stageSelect = container.querySelector('#solver-stage-select');
    stageSelect?.addEventListener('change', () => {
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

    const diffSelect = container.querySelector('#solver-diff-select');
    diffSelect?.addEventListener('change', () => {
      if (diffSelect instanceof HTMLSelectElement) {
        api.clearTransient();
        selectedDiffStageId = diffSelect.value;
        const [opt] = diffSelect.selectedOptions;
        selectedDifficulty = Number(opt?.dataset?.diff ?? 5) || 5;
        activeBundleId = null;
        manualSquad = null;
        ignoreCategoryConstraint = false;
        if (selectedEventId) setSelectedMissionIds(selectedEventId, []);
        render(selectedEventId);
      }
    });

    const poolTabs = [...container.querySelectorAll('[data-pool-tab]')];
    for (const tab of poolTabs) {
      tab.addEventListener('click', () => {
        const pool = tab.getAttribute('data-pool-tab');
        if (pool === 'lazy' || pool === 'bis' || pool === 'box') {
          api.clearTransient();
          activePool = pool;
          manualSquad = null;
          render(selectedEventId);
        }
      });
    }

    container.querySelector('#btn-boss-playbook')?.addEventListener('click', () => {
      openBossPlaybookModal(event, api.result);
    });

    container.querySelector('#btn-share-url')?.addEventListener('click', () => {
      openShareSquadModal(event, squad, activePool, store);
    });

    container.querySelector('#btn-change-missions')?.addEventListener('click', () => {
      const rawStages = Array.isArray(event.stages) ? event.stages : [];
      const activeSidStr = String(event.active_stage_id ?? selectedStageId ?? '');
      const activeSidNum = Number(activeSidStr);
      const sidStageNum =
        Number.isFinite(activeSidNum) && activeSidNum >= 10000
          ? Math.floor((activeSidNum % 10000) / 10)
          : 0;
      const stIdx = rawStages.findIndex((s) => String(s?.stage_id ?? '') === activeSidStr);
      const stMatch = String(event.stage ?? '').match(STAGE_LABEL_NUM_RE);
      const stageNum =
        sidStageNum > 0 ? sidStageNum : stMatch ? Number(stMatch[1]) : stIdx >= 0 ? stIdx + 1 : 0;
      const ev = new CustomEvent('scouter:modal', {
        cancelable: true,
        detail: {
          modalType: 'missions',
          eventId: event.id,
          stageNum,
          stageName: String(event.stage ?? ''),
        },
      });
      if (globalThis.dispatchEvent(ev)) {
        store.navigate('missions', String(event.id));
      }
    });
  }

  return { render };
}
