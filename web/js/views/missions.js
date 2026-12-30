/**
 * Dokkan Scouter — View 04 · Event Missions & Bundles (#view-missions)
 * Manages shared mission selection state (persisted in localStorage) synced
 * between #view-missions, Modal 04 (Event Missions & Bundles), and #view-solver.
 */

const MISSIONS_STORAGE_KEY = 'dokkan_scouter_missions_v1';

/** @type {Set<() => void>} */
const missionListeners = new Set();

/** @type {string | null} */
let pendingMissionHandoffEventId = null;

/**
 * Marks the next navigation to #solver/:eventId as a handoff from #missions/:eventId
 * so the solver preserves the selected mission IDs instead of resetting them.
 * @param {string | null | undefined} eventId
 */
export function markMissionHandoff(eventId) {
  pendingMissionHandoffEventId = eventId ? String(eventId) : null;
}

/**
 * Consumes the one-shot mission handoff flag if it matches eventId.
 * @param {string | null | undefined} eventId
 * @returns {boolean}
 */
export function consumeMissionHandoff(eventId) {
  if (!eventId || pendingMissionHandoffEventId !== String(eventId)) {
    return false;
  }
  pendingMissionHandoffEventId = null;
  return true;
}

/** @param {unknown} value */
function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

/** @returns {Record<string, string[]>} */
function readMissionStore() {
  try {
    const raw = globalThis.localStorage?.getItem(MISSIONS_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

/** @param {Record<string, string[]>} map */
function writeMissionStore(map) {
  try {
    globalThis.localStorage?.setItem(MISSIONS_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage errors in privacy mode
  }
}

/** @param {() => void} listener */
export function subscribeMissions(listener) {
  missionListeners.add(listener);
  return () => {
    missionListeners.delete(listener);
  };
}

function emitMissionsChanged() {
  for (const listener of missionListeners) {
    listener();
  }
}

/**
 * Resolves the active event object from an optional eventId.
 * @param {import("../store.js").ScouterStore} store
 * @param {string | null | undefined} preferredId
 * @returns {Record<string, unknown> | null}
 */
export function resolveMissionEvent(store, preferredId) {
  if (!store.events.length) return null;
  if (preferredId) {
    const found = store.events.find((e) => String(e.id) === String(preferredId));
    if (found) return found;
  }
  return store.events.find((e) => Boolean(e.featured)) ?? store.events[0];
}

/**
 * Reads selected mission IDs for a given event (defaults to none — Free Run).
 * @param {Record<string, unknown>} event
 * @returns {Set<string>}
 */
export function getSelectedMissionIds(event) {
  const eventId = String(event?.id ?? '');
  const map = readMissionStore();
  const stored = map[eventId];
  if (Array.isArray(stored)) {
    return new Set(stored.map(String));
  }
  return new Set();
}

/**
 * Saves selected mission IDs for an event and notifies listeners.
 * @param {string} eventId
 * @param {Iterable<string>} ids
 */
export function setSelectedMissionIds(eventId, ids) {
  const map = readMissionStore();
  map[eventId] = [...new Set([...ids].map(String))];
  writeMissionStore(map);
  emitMissionsChanged();
}

const MISSION_6_ALLIES_RE = /Clear with 6 (.+?) allies/i;
const DRAGON_STONE_REWARD_RE = /(\d+)\s*Dragon Stone/i;

/**
 * Extracts category requirement text from a mission object if present.
 * @param {Record<string, unknown>} mission
 * @returns {string | null}
 */
export function extractMissionCategory(mission) {
  const req = String(mission?.requirement ?? '');
  const match = req.match(MISSION_6_ALLIES_RE);
  return match?.[1] ? match[1].trim() : null;
}

/**
 * Sums Dragon Stones across a list of missions.
 * @param {Array<Record<string, unknown>>} missions
 */
export function countDragonStones(missions) {
  let total = 0;
  for (const m of missions) {
    const reward = String(m?.reward ?? '');
    const match = reward.match(DRAGON_STONE_REWARD_RE);
    if (match) {
      total += Number(match[1]);
    }
  }
  return total;
}

/**
 * Builds recommended bundles HTML (reused by View 04 and Modal 04).
 * @param {Record<string, unknown>} event
 * @param {boolean} optimizerOn
 */
export function renderBundlesMarkup(event, optimizerOn) {
  const bundles = Array.isArray(event?.bundles) ? event.bundles : [];
  const missions = Array.isArray(event?.missions) ? event.missions : [];
  if (bundles.length === 0) {
    return `<p class="v6-modal-subtitle">No pre-computed bundles for this event.</p>`;
  }

  const ordered = optimizerOn
    ? [...bundles].sort((a, b) => {
        const aLen = Array.isArray(a?.mission_ids) ? a.mission_ids.length : 0;
        const bLen = Array.isArray(b?.mission_ids) ? b.mission_ids.length : 0;
        return bLen - aLen;
      })
    : bundles;

  return ordered
    .map((bundle) => {
      const id = String(bundle?.id ?? '');
      const label = String(bundle?.label ?? id);
      const ids = Array.isArray(bundle?.mission_ids) ? bundle.mission_ids.map(String) : [];
      const included = missions.filter((m) => ids.includes(String(m?.id ?? '')));
      const stones = countDragonStones(included);
      return `
        <article class="bundle-card">
          <div class="bundle-card-top">
            <span class="bundle-eyebrow">${optimizerOn ? 'Single-Run Bundle' : 'Mission Bundle'}</span>
            ${stones > 0 ? `<span class="bundle-stone-badge">${stones} DS</span>` : ''}
          </div>
          <h3 class="bundle-title">${escapeHtml(label)}</h3>
          <div class="bundle-meta">${included.length} mission${included.length === 1 ? '' : 's'} cleared in 1 run</div>
          <div class="bundle-missions-preview">
            ${included.map((m) => `<span class="mission-chip">${escapeHtml(m?.label ?? '')}</span>`).join('')}
          </div>
          <div class="bundle-card-footer">
            <button type="button" class="btn-primary" data-apply-bundle="${escapeHtml(id)}">
              Apply Bundle in Solver →
            </button>
          </div>
        </article>
      `;
    })
    .join('');
}

/**
 * Builds interactive missions checklist HTML (reused by View 04 and Modal 04).
 * @param {Record<string, unknown>} event
 * @param {Set<string>} selectedIds
 */
export function renderMissionsChecklistMarkup(event, selectedIds) {
  const missions = Array.isArray(event?.missions) ? event.missions : [];
  if (missions.length === 0) {
    return `<p class="v6-modal-subtitle">No missions registered for this event.</p>`;
  }

  return missions
    .map((mission) => {
      const id = String(mission?.id ?? '');
      const checked = selectedIds.has(id);
      const cat = extractMissionCategory(mission);
      const reward = String(mission?.reward ?? '');
      return `
        <li>
          <label class="mission-row ${checked ? 'is-checked' : ''}">
            <input
              type="checkbox"
              class="mission-checkbox"
              data-mission-check="${escapeHtml(id)}"
              ${checked ? 'checked' : ''}
            />
            <span class="mission-body">
              <span class="mission-label">${escapeHtml(mission?.label ?? id)}</span>
              <span class="mission-req">${escapeHtml(mission?.requirement ?? '')}</span>
            </span>
            <span class="mission-badges">
              ${cat ? `<span class="mission-cat-pill">${escapeHtml(cat)}</span>` : ''}
              ${reward ? `<span class="mission-reward-pill">${escapeHtml(reward)}</span>` : ''}
            </span>
          </label>
        </li>
      `;
    })
    .join('');
}

/**
 * Initializes and binds View 04 · Event Missions & Bundles (#view-missions).
 * @param {HTMLElement} container
 * @param {import("../store.js").ScouterStore} store
 */
export function initMissionsView(container, store) {
  let optimizerOn = true;
  /** @type {string | null} */
  let currentEventId = null;

  /** @param {string | null} [routeEventId] */
  function render(routeEventId = null) {
    if (!store.loaded) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">Loading Missions…</h2>
          <p class="state-desc">Preparing mission bundles and reward telemetry.</p>
        </div>
      `;
      return;
    }

    const event = resolveMissionEvent(store, routeEventId ?? currentEventId);
    if (!event) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">No Events Available</h2>
          <p class="state-desc">Return to Events Directory to pick a stage.</p>
          <a class="btn-primary" href="#events">Browse Events</a>
        </div>
      `;
      return;
    }

    currentEventId = String(event.id);
    const missions = Array.isArray(event.missions) ? event.missions : [];
    const selectedIds = getSelectedMissionIds(event);
    const selectedMissions = missions.filter((m) => selectedIds.has(String(m?.id ?? '')));
    const totalStones = countDragonStones(selectedMissions);

    const eventOptions = store.events
      .map((ev) => {
        const stagesCount = Array.isArray(ev.stages) ? ev.stages.length : 0;
        const stageSummary = stagesCount > 1 ? `${stagesCount} stages` : String(ev.stage ?? '');
        return `<option value="${escapeHtml(ev.id)}" ${String(ev.id) === currentEventId ? 'selected' : ''}>${escapeHtml(ev.name)}${stageSummary ? ` — ${escapeHtml(stageSummary)}` : ''}</option>`;
      })
      .join('');

    const stagesCount = Array.isArray(event.stages) ? event.stages.length : 0;

    container.innerHTML = `
      <div class="view-stack">
        <header class="missions-header">
          <div class="missions-header-left">
            <span class="missions-eyebrow">Event Missions &amp; Bundles</span>
            <h1 class="missions-title">${escapeHtml(event.name)}</h1>
            <p class="missions-subtitle">${escapeHtml(event.stage ?? '')}${stagesCount > 1 ? ` (${stagesCount} stages)` : ''} · ${missions.length} missions available</p>
          </div>
          <div class="missions-header-controls">
            <select class="solver-select" id="missions-event-select" aria-label="Choose event">
              ${eventOptions}
            </select>
            <label class="optimizer-toggle">
              <input type="checkbox" class="optimizer-switch" id="bundle-optimizer-toggle" ${optimizerOn ? 'checked' : ''} />
              <span>Bundle Clear Optimizer</span>
            </label>
          </div>
        </header>

        ${
          optimizerOn
            ? `
          <section class="view-stack" style="gap:10px;" aria-label="Recommended mission bundles">
            <div class="inspector-section-label">Recommended Bundles</div>
            <div class="bundles-grid">
              ${renderBundlesMarkup(event, optimizerOn)}
            </div>
          </section>
        `
            : ''
        }

        <section class="v6-card missions-checklist-card" aria-label="Missions checklist">
          <div class="card-header" style="margin-block-end: 0;">
            <div class="card-title-group">
              <h2 class="card-title">Mission Checklist</h2>
              <span class="card-subtitle">${selectedMissions.length}/${missions.length} selected</span>
            </div>
            <div style="display:flex; gap:8px;">
              <button type="button" class="btn-subtle" id="btn-missions-all">Select All</button>
              <button type="button" class="btn-subtle" id="btn-missions-clear">Clear</button>
            </div>
          </div>

          <ul class="missions-list">
            ${renderMissionsChecklistMarkup(event, selectedIds)}
          </ul>

          <div class="missions-action-bar">
            <span class="missions-selection-summary">
              <strong class="mono">${selectedMissions.length}</strong> mission${selectedMissions.length === 1 ? '' : 's'} selected
              ${totalStones > 0 ? ` · <span class="mono" style="color:var(--status-warn);">${totalStones} Dragon Stones</span>` : ''}
            </span>
            <button type="button" class="btn-primary" id="btn-solve-selected-missions">
              Solve Selected Missions →
            </button>
          </div>
        </section>
      </div>
    `;

    container.querySelector('#missions-event-select')?.addEventListener('change', (e) => {
      if (e.currentTarget instanceof HTMLSelectElement) {
        currentEventId = e.currentTarget.value;
        store.navigate('missions', currentEventId);
      }
    });

    container.querySelector('#bundle-optimizer-toggle')?.addEventListener('change', (e) => {
      if (e.currentTarget instanceof HTMLInputElement) {
        optimizerOn = e.currentTarget.checked;
        render(currentEventId);
      }
    });

    container.querySelector('#btn-missions-all')?.addEventListener('click', () => {
      setSelectedMissionIds(
        currentEventId ?? '',
        missions.map((m) => String(m?.id ?? '')).filter(Boolean)
      );
      render(currentEventId);
    });

    container.querySelector('#btn-missions-clear')?.addEventListener('click', () => {
      setSelectedMissionIds(currentEventId ?? '', []);
      render(currentEventId);
    });

    for (const cb of container.querySelectorAll('[data-mission-check]')) {
      cb.addEventListener('change', () => {
        if (!(cb instanceof HTMLInputElement)) return;
        const mId = cb.dataset.missionCheck;
        if (!mId) return;
        const next = getSelectedMissionIds(event);
        if (cb.checked) {
          next.add(mId);
        } else {
          next.delete(mId);
        }
        setSelectedMissionIds(currentEventId ?? '', next);
        render(currentEventId);
      });
    }

    for (const btn of container.querySelectorAll('[data-apply-bundle]')) {
      btn.addEventListener('click', () => {
        const bundleId = btn.getAttribute('data-apply-bundle');
        const bundles = Array.isArray(event.bundles) ? event.bundles : [];
        const bundle = bundles.find((b) => String(b?.id ?? '') === bundleId);
        if (bundle && Array.isArray(bundle.mission_ids)) {
          setSelectedMissionIds(currentEventId ?? '', bundle.mission_ids.map(String));
        }
        markMissionHandoff(currentEventId);
        store.navigate('solver', currentEventId);
      });
    }

    container.querySelector('#btn-solve-selected-missions')?.addEventListener('click', () => {
      markMissionHandoff(currentEventId);
      store.navigate('solver', currentEventId);
    });
  }

  subscribeMissions(() => {
    if (store.route.route === 'missions') {
      render(currentEventId);
    }
  });

  return { render };
}
