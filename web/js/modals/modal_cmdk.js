/**
 * Dokkan Scouter — Command Palette (⌘K)
 * Quick search modal for jumping to events/stages or opening unit cards on DokkanDB.
 */

import { getOfficialFrameUrls, toCachedAssetUrl } from '../store.js';
import { escapeHtml } from './modal_boss.js';

const CMDK_EVENTS_LIMIT = 12;
const CMDK_UNITS_DEFAULT = 24;

/**
 * Opens and renders the global ⌘K Command Palette dialog.
 * @param {HTMLDialogElement} cmdk
 * @param {import("../store.js").ScouterStore} store
 */
export function renderCommandPalette(cmdk, store) {
  let q = '';
  let activeIdx = 0;

  /** @returns {{ items: Array<{ kind: "event" | "unit", title: string, sub: string, badge: string, id: string | number, payload: Record<string, unknown> }>, totalEvents: number, totalUnits: number }} */
  const getItems = () => {
    const needle = q.trim().toLowerCase();
    const matchedEvents = store.events.filter((ev) => {
      if (!needle) return true;
      const id = String(ev.id ?? '');
      const haystack =
        store.eventSearchMap.get(id) ??
        `${String(ev.name ?? '')} ${String(ev.stage ?? '')} ${String(ev.category ?? '')}`.toLowerCase();
      return haystack.includes(needle);
    });

    const evItems = matchedEvents.slice(0, CMDK_EVENTS_LIMIT).map((ev) => ({
      kind: /** @type {const} */ ('event'),
      title: String(ev.name ?? ''),
      sub: String(ev.stage ?? ''),
      badge: String(ev.category ?? 'Event'),
      id: String(ev.id ?? ''),
      payload: ev,
    }));

    const matchedUnits = store.cards.filter((c) => {
      if (!needle) return true;
      const id = Number(c.id);
      const haystack =
        store.cardSearchMap.get(id) ??
        `${String(c.name ?? '')} ${String(c.subname ?? '')}`.toLowerCase();
      return haystack.includes(needle);
    });

    const unitLimit = needle ? matchedUnits.length : CMDK_UNITS_DEFAULT;
    const unitItems = matchedUnits.slice(0, unitLimit).map((c) => ({
      kind: /** @type {const} */ ('unit'),
      title: String(c.name ?? ''),
      sub: String(c.subname ?? ''),
      badge: `${String(c.element ?? '')} ${String(c.rarity ?? '')}`,
      id: Number(c.id),
      payload: c,
    }));

    return {
      items: [...evItems, ...unitItems],
      totalEvents: matchedEvents.length,
      totalUnits: matchedUnits.length,
    };
  };

  const activate = (item) => {
    cmdk.close();
    if (item.kind === 'event') {
      store.navigate('solver', String(item.id));
    } else {
      const unitId = Number(item.id);
      if (Number.isFinite(unitId) && unitId > 0) {
        globalThis.open?.(
          `https://www.dokkandb.com/cards/${unitId}`,
          '_blank',
          'noopener,noreferrer'
        );
      }
    }
  };

  cmdk.innerHTML = `
      <div class="cmdk-input-wrap">
        <span style="display:inline-flex;align-items:center;color:var(--text-muted);flex-shrink:0;" aria-hidden="true">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        </span>
        <input type="search" class="cmdk-input" id="cmdk-search" placeholder="Search events, stages, units, or links…" autofocus />
        <kbd class="search-kbd">Esc</kbd>
      </div>
      <div class="cmdk-results" id="cmdk-results" role="listbox"></div>
    `;

  const input = cmdk.querySelector('#cmdk-search');
  const resultsEl = cmdk.querySelector('#cmdk-results');

  const drawResults = () => {
    if (!resultsEl) return;
    const { items, totalEvents, totalUnits } = getItems();
    if (activeIdx >= items.length) activeIdx = Math.max(0, items.length - 1);

    if (items.length === 0) {
      resultsEl.innerHTML = `<div class="cmdk-empty">No matching events or units.</div>`;
      return;
    }

    const evItems = items.filter((i) => i.kind === 'event');
    const unitItems = items.filter((i) => i.kind === 'unit');
    let idx = 0;

    const rowHtml = (item) => {
      const myIdx = idx;
      idx += 1;
      const bannerUrl = String(item.payload?.banner_url ?? '');
      const thumbHtml = bannerUrl
        ? `<span class="cmdk-thumb is-event"><img src="${escapeHtml(bannerUrl)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.parentElement.classList.add('is-fallback');this.remove()" /></span>`
        : `<span class="cmdk-thumb is-event is-fallback" aria-hidden="true"></span>`;
      const badgeHtml = `<span class="badge-cat" data-category="${escapeHtml(item.badge)}">${escapeHtml(item.badge)}</span>`;
      return `
          <button
            type="button"
            class="cmdk-item ${myIdx === activeIdx ? 'is-active' : ''}"
            data-cmdk-idx="${myIdx}"
            role="option"
            aria-selected="${myIdx === activeIdx ? 'true' : 'false'}"
          >
            ${thumbHtml}
            <span class="cmdk-item-main">
              <span class="cmdk-item-title">${escapeHtml(item.title)}</span>
              <span class="cmdk-item-sub">${escapeHtml(item.sub)}</span>
            </span>
            ${badgeHtml}
          </button>
        `;
    };

    const unitTileHtml = (item) => {
      const myIdx = idx;
      idx += 1;
      const el = String(item.payload?.element ?? '').toUpperCase();
      const cardClass = String(item.payload?.card_class ?? 'Super');
      const rarity = String(item.payload?.rarity ?? 'UR').toUpperCase();
      const isSeza = Boolean(item.payload?.is_seza);
      const isEza = !isSeza && Boolean(item.payload?.is_eza);
      const rawThumb = String(item.payload?.thumb_url ?? item.payload?.art_url ?? '');
      const thumbUrl = toCachedAssetUrl(rawThumb);
      const frameUrls = getOfficialFrameUrls(el, cardClass, rarity);
      const sezaEffect = isSeza
        ? `<span class="char-tile-seza-frame" aria-hidden="true"></span><span class="char-tile-seza-effect" aria-hidden="true"></span>`
        : '';
      const lrLightning =
        rarity === 'LR' ? `<span class="char-tile-lr-lightning" aria-hidden="true"></span>` : '';
      const sezaBadgeImg = isSeza
        ? `<img class="char-tile-seza-badge" src="https://www.dokkandb.com/assets/images/seza-badge-ai-soft-global-small-v1-150.png" alt="SEZA" width="60" height="39" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
        : isEza
          ? `<img class="char-tile-seza-badge" src="https://www.dokkandb.com/assets/images/eza-badge-ai-soft-global-small-v1-150.png" alt="EZA" width="60" height="39" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
          : '';
      return `
          <button
            type="button"
            class="char-tile cmdk-unit-tile ${isSeza ? 'is-seza' : ''} ${myIdx === activeIdx ? 'is-active' : ''}"
            data-el="${escapeHtml(el)}"
            data-cmdk-idx="${myIdx}"
            role="option"
            aria-selected="${myIdx === activeIdx ? 'true' : 'false'}"
            aria-label="${escapeHtml(item.title)}"
            title="${escapeHtml(item.title)}${item.sub ? ` — ${escapeHtml(item.sub)}` : ''}"
          >
            <div class="char-tile-icon" aria-hidden="true">
              ${frameUrls ? `<img class="char-tile-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="126" height="126" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />` : ''}
              ${sezaEffect}
              ${lrLightning}
              ${thumbUrl ? `<img class="char-tile-art" src="${escapeHtml(thumbUrl)}" alt="" width="158" height="158" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />` : ''}
              ${
                frameUrls
                  ? `<img class="char-tile-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="88" height="88" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                     <img class="char-tile-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="54" height="54" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ''
              }
              ${sezaBadgeImg}
            </div>
          </button>
        `;
    };

    const evLabel =
      totalEvents > evItems.length
        ? `Events (${evItems.length} of ${totalEvents})`
        : `Events (${totalEvents})`;
    const unitLabel =
      totalUnits > unitItems.length
        ? `Units (${unitItems.length} of ${totalUnits})`
        : `Units (${totalUnits})`;

    resultsEl.innerHTML = `
        ${evItems.length ? `<div class="cmdk-group-label">${evLabel}</div>${evItems.map(rowHtml).join('')}` : ''}
        ${unitItems.length ? `<div class="cmdk-group-label">${unitLabel}</div><div class="cmdk-unit-grid">${unitItems.map(unitTileHtml).join('')}</div>` : ''}
      `;

    for (const btn of resultsEl.querySelectorAll('[data-cmdk-idx]')) {
      btn.addEventListener('click', () => {
        const i = Number(btn.getAttribute('data-cmdk-idx'));
        if (items[i]) activate(items[i]);
      });
    }
  };

  input?.addEventListener('input', () => {
    if (input instanceof HTMLInputElement) {
      q = input.value;
      activeIdx = 0;
      drawResults();
    }
  });

  input?.addEventListener('keydown', (e) => {
    const ke = /** @type {KeyboardEvent} */ (e);
    const { items } = getItems();
    if (ke.key === 'ArrowDown') {
      ke.preventDefault();
      activeIdx = Math.min(items.length - 1, activeIdx + 1);
      drawResults();
    } else if (ke.key === 'ArrowUp') {
      ke.preventDefault();
      activeIdx = Math.max(0, activeIdx - 1);
      drawResults();
    } else if (ke.key === 'Enter' && items[activeIdx]) {
      ke.preventDefault();
      activate(items[activeIdx]);
    }
  });

  drawResults();
  if (!cmdk.open) cmdk.showModal();
  if (input instanceof HTMLInputElement) input.focus();
}
