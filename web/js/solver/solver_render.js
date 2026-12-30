/**
 * Dokkan Scouter — Solver View Markup & Fallback Dialog Helpers
 * Pure template renderers for unit cards, rail loadout, and fallback modal dialogs.
 */

import { getOfficialFrameUrls, toCachedAssetUrl } from '../store.js';
import { elementClass, escapeHtml, formatDef } from './solver_engine.js';

/**
 * Ensures a single reusable native <dialog> fallback exists on body.
 * @returns {HTMLDialogElement}
 */
function ensureDialog() {
  let dialog = document.getElementById('scouter-fallback-dialog');
  if (!(dialog instanceof HTMLDialogElement)) {
    dialog = document.createElement('dialog');
    dialog.id = 'scouter-fallback-dialog';
    dialog.className = 'scouter-dialog';
    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) {
        dialog.close();
      }
    });
    document.body.append(dialog);
  }
  return dialog;
}

/**
 * Dispatches a cancelable CustomEvent for dedicated modals; opens fallback <dialog> otherwise.
 * @param {string} modalType
 * @param {Record<string, unknown>} detail
 * @param {() => string} renderFallbackHtml
 */
export function openModal(modalType, detail, renderFallbackHtml) {
  const ev = new CustomEvent('scouter:modal', {
    cancelable: true,
    detail: { modalType, ...detail },
  });
  const notCanceled = globalThis.dispatchEvent(ev);
  if (!notCanceled) {
    return;
  }
  const dialog = ensureDialog();
  dialog.innerHTML = renderFallbackHtml();
  dialog.querySelector('[data-close-dialog]')?.addEventListener('click', () => dialog.close());
  dialog.querySelector('[data-copy-share]')?.addEventListener('click', async (e) => {
    const input = dialog.querySelector('#share-url-field');
    if (input instanceof HTMLInputElement) {
      try {
        await navigator.clipboard.writeText(input.value);
        if (e.currentTarget instanceof HTMLElement) {
          e.currentTarget.textContent = 'Copied!';
        }
      } catch {
        input.select();
      }
    }
  });
  if (!dialog.open) {
    dialog.showModal();
  }
}

/**
 * Opens Boss & Playbook modal (delegating to modals.js or rendering fallback dialog).
 * @param {Record<string, unknown>} event
 * @param {Record<string, unknown> | null} pythonSolveResult
 */
export function openBossPlaybookModal(event, pythonSolveResult) {
  const pyPhases =
    pythonSolveResult &&
    Array.isArray(pythonSolveResult.phases) &&
    pythonSolveResult.phases.length > 0
      ? pythonSolveResult.phases
      : null;
  const pyNotes =
    pythonSolveResult &&
    Array.isArray(pythonSolveResult.tactical_notes) &&
    pythonSolveResult.tactical_notes.length > 0
      ? pythonSolveResult.tactical_notes
      : null;
  const enrichedEvent = {
    ...event,
    phases: pyPhases ?? event.phases ?? [],
    py_tactical_notes: pyNotes,
    py_loadout: pythonSolveResult?.loadout ?? null,
    py_live_telemetry: Boolean(pyPhases),
  };
  const phases = Array.isArray(enrichedEvent.phases) ? enrichedEvent.phases : [];
  openModal(
    'boss-playbook',
    { event: enrichedEvent },
    () => `
        <div class="dialog-inner">
          <div class="dialog-header">
            <div>
              <div class="missions-eyebrow" style="margin-bottom:4px;">BOSS & PLAYBOOK</div>
              <h2 class="dialog-title">${escapeHtml(event.name)}</h2>
              <div style="font-size:13px; color:var(--text-secondary);">${escapeHtml(event.stage ?? '')}</div>
            </div>
            <button type="button" class="dialog-close" data-close-dialog aria-label="Close modal">✕</button>
          </div>
          <ul class="dialog-list">
            ${phases
              .map(
                (p) => `
              <li class="dialog-kv">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">
                  <strong>${escapeHtml(p.name)}</strong>
                  <span class="badge-el ${elementClass(String(p.element ?? ''))}">${escapeHtml(p.element ?? '')}</span>
                </div>
                <div class="mono" style="font-size:12px; color:var(--text-secondary);">
                  HP ${formatDef(Number(p.hp ?? 0))} · ATK ${formatDef(Number(p.atk ?? 0))} · DEF ${formatDef(Number(p.def_stat ?? 0))}
                </div>
                <div class="dialog-chip-list" style="margin-top:8px;">
                  ${(Array.isArray(p.gimmicks) ? p.gimmicks : []).map((g) => `<span class="badge-cat" data-category="Red Zone">${escapeHtml(g)}</span>`).join('')}
                </div>
              </li>
            `
              )
              .join('')}
          </ul>
        </div>
      `
  );
}

/**
 * Opens Share Squad modal (delegating to modals.js or rendering fallback dialog).
 * @param {Record<string, unknown>} event
 * @param {Array<Record<string, unknown>>} squad
 * @param {string} activePool
 * @param {import("../store.js").ScouterStore} store
 */
export function openShareSquadModal(event, squad, activePool, store) {
  const shareUrl = store.buildShareUrl({
    eventId: event.id,
    pool: activePool,
    squadIds: squad.map((c) => c.id),
  });
  openModal(
    'share-url',
    { event, squad, shareUrl },
    () => `
        <div class="dialog-inner">
          <div class="dialog-header">
            <div>
              <div class="missions-eyebrow" style="margin-bottom:4px;">SHAREABLE TEAM URL</div>
              <h2 class="dialog-title">Share Squad</h2>
            </div>
            <button type="button" class="dialog-close" data-close-dialog aria-label="Close modal">✕</button>
          </div>
          <p style="margin:0; font-size:13px; color:var(--text-secondary);">
            Anyone opening this link loads the same event, pool, and 7-unit formation directly in the browser.
          </p>
          <input type="text" id="share-url-field" class="share-url-input" readonly value="${escapeHtml(shareUrl)}" />
          <div style="display:flex; justify-content:flex-end; gap:8px;">
            <button type="button" class="btn-ghost" data-close-dialog>Close</button>
            <button type="button" class="btn-primary" data-copy-share>Copy URL</button>
          </div>
        </div>
      `
  );
}

/** @param {Record<string, unknown>} card */
function thumbSrc(card) {
  if (typeof card.thumb_url === 'string' && card.thumb_url) return card.thumb_url;
  if (typeof card.art_url === 'string' && card.art_url) return card.art_url;
  return '';
}

const MONOGRAM_SPLIT_RE = /\s+/;

/** @param {Record<string, unknown>} card */
function monogram(card) {
  const words = String(card.name ?? '?')
    .trim()
    .split(MONOGRAM_SPLIT_RE);
  if (words.length >= 2) return `${words[0][0] ?? ''}${words[1][0] ?? ''}`.toUpperCase();
  return String(card.name ?? '?')
    .slice(0, 2)
    .toUpperCase();
}

/**
 * Renders a Figma v6 horizontal unit card (96x96 rotation card or 72x72 floater card).
 * @param {Record<string, unknown>} card
 * @param {string} roleLabel
 * @param {boolean} compact
 * @param {number} slotIdx
 * @param {import("../store.js").ScouterStore} store
 * @param {number | null} selectedUnitId
 */
export function renderUnitTile(card, roleLabel, compact, slotIdx, store, selectedUnitId) {
  const id = Number(card.id);
  const el = String(card.element ?? '').toUpperCase();
  const potPct = Number(store.box.potentialMap?.[String(id)] ?? 55);
  const defVal =
    slotIdx === 0 || slotIdx === 2 ? Number(card.slot1_def ?? 0) : Number(card.slot2_def ?? 0);
  const defText =
    (slotIdx === 0 || slotIdx === 2 ? card.py_slot1_def : card.py_slot2_def) || formatDef(defVal);
  const saText =
    typeof card.py_worst_sa === 'string' && card.py_worst_sa !== '-'
      ? `DMG ${card.py_worst_sa}`
      : `SA ${formatDef(Math.round(Number(card.slot2_def ?? defVal) * 1.9))}`;
  const tags =
    Array.isArray(card.kit_tags) && card.kit_tags.length > 0
      ? card.kit_tags
          .slice(0, compact ? 2 : 3)
          .map(String)
          .join(' · ')
      : '';
  const url = toCachedAssetUrl(thumbSrc(card));
  const rarity = String(card.rarity ?? 'UR').toUpperCase();
  const cardClass = String(card.card_class ?? 'Super');
  const frameUrls = getOfficialFrameUrls(el, cardClass, rarity);
  const displayName = String(card.name ?? '');
  const isLeader = Boolean(card.is_leader);
  const isFriend = Boolean(card.is_friend);
  const isSeza = Boolean(card.is_seza);
  const isExcluded = !isFriend && store.box.excludedIds.map(Number).includes(id);
  const crownBadgeHtml = isLeader
    ? `<img class="v6-role-badge-img" src="${escapeHtml(toCachedAssetUrl('layout/en/image/character_folder/cha_icon_leader.png'))}" alt="LEADER" width="55" height="25" decoding="async" referrerpolicy="no-referrer" />`
    : isFriend
      ? `<img class="v6-role-badge-img" src="${escapeHtml(toCachedAssetUrl('layout/en/image/character_folder/cha_icon_friend.png'))}" alt="FRIEND" width="55" height="25" decoding="async" referrerpolicy="no-referrer" />`
      : '';
  const extBtnHtml = `<span
      role="button"
      tabindex="0"
      class="char-tile-ext-btn v6-unit-ext-btn"
      data-open-dokkandb="${id}"
      title="Open ${escapeHtml(displayName)} details"
      aria-label="Open ${escapeHtml(displayName)} details"
    >↗</span>`;
  const sezaEffectHtml = isSeza
    ? `<span class="char-tile-seza-frame" aria-hidden="true"></span><span class="char-tile-seza-effect" aria-hidden="true"></span>`
    : '';
  const lrLightningHtml =
    rarity === 'LR' ? `<span class="char-tile-lr-lightning" aria-hidden="true"></span>` : '';
  const hipoStarHtml = `
    <span
      role="button"
      tabindex="0"
      class="char-tile-hipo-btn v6-unit-hipo-star-btn ${potPct >= 100 ? 'is-rainbow' : ''}"
      data-cycle-hipo="${id}"
      data-hipo="${potPct}"
      title="Click to cycle Hidden Potential (${potPct}%)"
      aria-label="Cycle ${escapeHtml(displayName)} Hidden Potential from ${potPct}%"
    >
      <img class="char-tile-hipo-star char-tile-hipo-star-base" src="https://www.dokkandb.com/assets/images/rainbow-star.png" alt="" aria-hidden="true" width="28" height="34" decoding="async" referrerpolicy="no-referrer" />
      <img class="char-tile-hipo-star char-tile-hipo-star-fill" src="https://www.dokkandb.com/assets/images/rainbow-star.png" alt="${potPct >= 100 ? '100% Rainbow' : `${potPct}% Hidden Potential`}" width="28" height="34" decoding="async" referrerpolicy="no-referrer" />
      ${potPct < 100 ? `<span class="char-tile-hipo-pct">${potPct}%</span>` : ''}
    </span>
  `;
  const specialCardCls = isLeader ? 'is-leader-card' : isFriend ? 'is-friend-card' : '';

  if (compact) {
    return `
        <button
          type="button"
          class="v6-floater-card ${specialCardCls} ${isExcluded ? 'is-excluded' : ''} ${selectedUnitId === id ? 'is-selected' : ''}"
          data-el="${escapeHtml(el)}"
          ${isFriend ? `data-inspect-id="${id}"` : `data-toggle-own="${id}"`}
          data-slot-index="${slotIdx}"
          title="${isFriend ? `Open ${escapeHtml(displayName)} details` : isExcluded ? `Click to mark ${escapeHtml(displayName)} as Owned` : `Click to mark ${escapeHtml(displayName)} as Not Owned & re-solve`}"
          aria-label="${isFriend ? `Open ${escapeHtml(displayName)} (Friend Leader) details` : `${isExcluded ? 'Mark Owned' : 'Exclude'} ${escapeHtml(displayName)}`}"
        >
          ${extBtnHtml}
          <span class="v6-unit-art is-floater">
            <span class="v6-unit-icon ${isSeza ? 'is-seza' : ''}" data-el="${escapeHtml(el)}">
              <span class="v6-unit-fallback" aria-hidden="true">${escapeHtml(monogram(card))}</span>
              ${
                frameUrls
                  ? `<img class="v6-unit-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="56" height="56" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ''
              }
              ${sezaEffectHtml}
              ${lrLightningHtml}
              ${
                url
                  ? `<img class="v6-unit-img" src="${escapeHtml(url)}" alt="" width="70" height="70" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ''
              }
              ${
                frameUrls
                  ? `<img class="v6-unit-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="39" height="39" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                     <img class="v6-unit-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="24" height="24" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ''
              }
              ${hipoStarHtml}
              ${crownBadgeHtml}
            </span>
          </span>
          <span class="v6-unit-info is-floater">
            <span class="v6-unit-role-row">
              <span class="v6-unit-role">${escapeHtml(roleLabel)}</span>
            </span>
            <span class="v6-unit-name">${escapeHtml(displayName)}</span>
            <span class="v6-unit-kit">${escapeHtml(tags)}</span>
          </span>
        </button>
      `;
  }

  return `
      <button
        type="button"
        class="v6-rot-card ${specialCardCls} ${isExcluded ? 'is-excluded' : ''} ${selectedUnitId === id ? 'is-selected' : ''}"
        data-el="${escapeHtml(el)}"
        ${isFriend ? `data-inspect-id="${id}"` : `data-toggle-own="${id}"`}
        data-slot-index="${slotIdx}"
        title="${isFriend ? `Open ${escapeHtml(displayName)} details` : isExcluded ? `Click to mark ${escapeHtml(displayName)} as Owned` : `Click to mark ${escapeHtml(displayName)} as Not Owned & re-solve`}"
        aria-label="${isFriend ? `Open ${escapeHtml(displayName)} (Friend Leader) details` : `${isExcluded ? 'Mark Owned' : 'Exclude'} ${escapeHtml(displayName)}`}"
      >
        ${extBtnHtml}
        <span class="v6-unit-art">
          <span class="v6-unit-icon ${isSeza ? 'is-seza' : ''}" data-el="${escapeHtml(el)}">
            <span class="v6-unit-fallback" aria-hidden="true">${escapeHtml(monogram(card))}</span>
            ${
              frameUrls
                ? `<img class="v6-unit-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="72" height="72" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ''
            }
            ${sezaEffectHtml}
            ${lrLightningHtml}
            ${
              url
                ? `<img class="v6-unit-img" src="${escapeHtml(url)}" alt="" width="90" height="90" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ''
            }
            ${
              frameUrls
                ? `<img class="v6-unit-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="50" height="50" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                   <img class="v6-unit-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="31" height="31" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ''
            }
            ${hipoStarHtml}
            ${crownBadgeHtml}
          </span>
        </span>
        <span class="v6-unit-info">
          <span class="v6-unit-role-row">
            <span class="v6-unit-role">${escapeHtml(roleLabel)}</span>
          </span>
          <span class="v6-unit-name">${escapeHtml(displayName)}</span>
          <span class="v6-unit-stats">DEF ${escapeHtml(defText)} · ${escapeHtml(saText)}</span>
          <span class="v6-unit-kit">${escapeHtml(tags)}</span>
        </span>
      </button>
    `;
}

/**
 * Renders the recommended support items & memory strip inside the tactical rail.
 * @param {Record<string, unknown> | null} pyLoadout
 */
export function renderRailLoadoutHtml(pyLoadout) {
  if (!pyLoadout) return '';
  const loadoutItemsAllowed = Boolean(pyLoadout.items_allowed);
  const loadoutItems = Array.isArray(pyLoadout.items)
    ? pyLoadout.items.slice(0, Math.max(1, Number(pyLoadout.max_item_slots ?? 2)))
    : [];
  const loadoutMemory =
    pyLoadout.memory_allowed !== false && pyLoadout.support_memory
      ? /** @type {Record<string, unknown>} */ (pyLoadout.support_memory)
      : null;

  return `
        <div class="v6-rail-loadout">
          <div class="rail-eyebrow">LOADOUT</div>
          <div class="v6-rail-loadout-row">
            ${
              loadoutItemsAllowed
                ? loadoutItems
                    .map((it) => {
                      const img = typeof it?.image_url === 'string' ? it.image_url : '';
                      const nm = String(it?.name ?? 'Item');
                      return `
                        <div class="v6-rail-item" title="${escapeHtml(nm)} — ${escapeHtml(String(it?.effect ?? ''))}">
                          ${
                            img
                              ? `<img src="${escapeHtml(img)}" alt="${escapeHtml(nm)}" width="28" height="28" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />`
                              : ''
                          }
                          <span>${escapeHtml(nm)}</span>
                        </div>
                      `;
                    })
                    .join('')
                : `<span class="v6-rail-disabled">No Items</span>`
            }
            ${
              loadoutMemory
                ? (
                    () => {
                      const img =
                        typeof loadoutMemory.image_url === 'string' ? loadoutMemory.image_url : '';
                      const nm = String(loadoutMemory.name ?? 'Memory');
                      return `
                      <div class="v6-rail-item is-memory" title="${escapeHtml(nm)} — ${escapeHtml(String(loadoutMemory.effect ?? ''))}">
                        ${
                          img
                            ? `<img src="${escapeHtml(img)}" alt="${escapeHtml(nm)}" width="28" height="28" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />`
                            : ''
                        }
                        <span>${escapeHtml(nm)}</span>
                      </div>
                    `;
                    }
                  )()
                : ''
            }
          </div>
        </div>
      `;
}

const LOADER_ASSET_BASE = './assets/loader';

const LOADER_STEPS = [
  { label: 'Leader Coverage', dot: '145428f7462861b6.svg' },
  { label: 'Passives', dot: 'bee67e812c285d23.svg' },
  { label: 'Slot 1 Survival', dot: '5a4bf87e6bc14afd.svg' },
  { label: 'Link Synergy', dot: 'f306bfee6b54b878.svg' },
];

/**
 * Renders the animated Precision Glass v6 solver loader card (Figma node 70:2).
 * @param {{ isWarmingUp?: boolean }} [opts]
 * @returns {string}
 */
export function renderSolverLoaderHtml({ isWarmingUp = false } = {}) {
  const title = isWarmingUp ? 'Warming up solver cache…' : 'Scanning Optimal Team';
  const subtitle = isWarmingUp
    ? 'First request after server wake-up. Caching card data — solving starts automatically.'
    : 'Analyzing leader skills, passives, Slot 1 survival & link synergy';
  const stepsHtml = LOADER_STEPS.map(
    (step) => `
      <span class="sl-step">
        <img class="sl-step-dot" src="${LOADER_ASSET_BASE}/${step.dot}" alt="" width="6" height="6" />
        <span>${escapeHtml(step.label)}</span>
      </span>
    `
  ).join('');

  return `
    <div class="solver-loader-card" role="status" aria-live="polite" data-node-id="70:2">
      <div class="sl-icon-stage" aria-hidden="true">
        <div class="sl-layer sl-aura">
          <img src="${LOADER_ASSET_BASE}/f88f1afd491e860a.svg" alt="" width="112" height="112" />
        </div>
        <div class="sl-layer sl-orbit">
          <img src="${LOADER_ASSET_BASE}/b15652ee78a4750a.png" alt="" width="104" height="104" />
        </div>
        <div class="sl-layer sl-visor">
          <div class="sl-layer sl-ear-hook"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/826b7cc11689481a.svg" alt="" /></div></div>
          <div class="sl-layer sl-visor-depth"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/603c84ba408cfe2d.svg" alt="" /></div></div>
          <div class="sl-layer sl-visor-glass"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/e88ff6b49af4051e.svg" alt="" /></div></div>
          <div class="sl-layer sl-visor-reflect"><img src="${LOADER_ASSET_BASE}/45d1af162fa0843a.svg" alt="" /></div>
          <div class="sl-layer sl-ghost-ring"><img src="${LOADER_ASSET_BASE}/c5697ccb4e450e02.png" alt="" width="20.5" height="20.5" /></div>
          <div class="sl-layer sl-target-ring"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/3cab1a78f9d3b8d1.png" alt="" width="22.742" height="22.742" /></div></div>
          <div class="sl-layer sl-lock-tri"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/4fd0f2b0e139515e.svg" alt="" /></div></div>
          <div class="sl-crosshair sl-ch-1"></div>
          <div class="sl-crosshair sl-ch-2"></div>
          <div class="sl-crosshair sl-ch-3"></div>
          <div class="sl-crosshair sl-ch-4"></div>
          <div class="sl-layer sl-core-dot"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/be954840fabb7db3.svg" alt="" /></div></div>
          <div class="sl-pbar sl-pbar-1"></div>
          <div class="sl-pbar sl-pbar-2"></div>
          <div class="sl-pbar sl-pbar-3"></div>
          <div class="sl-pbar sl-pbar-4"></div>
          <div class="sl-layer sl-pod-depth"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/bb1490e8dc4b6808.svg" alt="" /></div></div>
          <div class="sl-layer sl-pod-shell"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/1478f13d4053ac2b.svg" alt="" /></div></div>
          <div class="sl-layer sl-btn-socket"><img src="${LOADER_ASSET_BASE}/2d3a31042267ce32.svg" alt="" /></div>
          <div class="sl-layer sl-pwr-btn"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/0eda89e0a0163335.svg" alt="" /></div></div>
          <div class="sl-vent sl-vent-1"></div>
          <div class="sl-vent sl-vent-2"></div>
          <div class="sl-vent sl-vent-3"></div>
          <div class="sl-layer sl-mic-nub"><div class="sl-bleed"><img src="${LOADER_ASSET_BASE}/006b6cfd433602a1.svg" alt="" /></div></div>
        </div>
      </div>
      <div class="sl-copy">
        <h2 class="sl-title">${escapeHtml(title)}</h2>
        <p class="sl-subtitle">${escapeHtml(subtitle)}</p>
      </div>
      <div class="sl-track" aria-hidden="true"><div class="sl-shimmer"></div></div>
      <div class="sl-steps">${stepsHtml}</div>
    </div>
  `;
}
