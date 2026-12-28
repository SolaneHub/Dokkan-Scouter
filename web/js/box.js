/**
 * Dokkan Scouter — View 03 · Box Roster (#view-box)
 * Search/filter owned, LR/UR, excluded, and element rosters with multi-select
 * bulk ownership toggles. Clicking a CharacterTile opens the Unit Inspector modal.
 */

import { getOfficialFrameUrls, toCachedAssetUrl } from "./store.js";

const BATCH_SIZE = 60;
const SEARCH_DEBOUNCE_MS = 120;

const STATE_FILTERS = [
  { id: "all", label: "All" },
  { id: "owned", label: "Owned" },
  { id: "excluded", label: "Excluded" },
];

const RARITY_FILTERS = ["LR", "UR"];

const ELEMENTS = ["AGL", "TEQ", "INT", "STR", "PHY"];
const HIPO_OPTIONS = [55, 69, 79, 90, 100];

/** @param {number} current */
function nextHipoValue(current) {
  const idx = HIPO_OPTIONS.indexOf(current);
  return idx === -1 ? HIPO_OPTIONS[0] : HIPO_OPTIONS[(idx + 1) % HIPO_OPTIONS.length];
}

/** @param {number} unitId */
function openCardOnDokkanDb(unitId) {
  if (!Number.isFinite(unitId) || unitId <= 0) return;
  globalThis.open?.(`https://www.dokkandb.com/cards/${unitId}`, "_blank", "noopener,noreferrer");
}

/** @param {unknown} value */
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** @param {string} element */
function elementClass(element) {
  const normalized = String(element ?? "").toLowerCase();
  return ["agl", "teq", "int", "str", "phy"].includes(normalized) ? `el-${normalized}` : "";
}

/** @param {string} tag */
function kitTagClass(tag) {
  const low = tag.toLowerCase();
  if (low.includes("guard")) return "is-guard";
  if (low.includes("dr")) return "is-dr";
  if (low.includes("dodge")) return "is-dodge";
  if (low.includes("revive")) return "is-revive";
  return "";
}

/** @param {Record<string, unknown>} card */
function unitMonogram(card) {
  const words = String(card?.name ?? "?").trim().split(/\s+/);
  if (words.length >= 2) return `${words[0][0] ?? ""}${words[1][0] ?? ""}`.toUpperCase();
  return String(card?.name ?? "?").slice(0, 2).toUpperCase();
}

/**
 * Initializes and binds View 03 · Box Roster.
 * @param {HTMLElement} container
 * @param {import("./store.js").ScouterStore} store
 */
export function initBoxView(container, store) {
  let query = "";
  let stateFilter = "all";
  let rarityFilter = "";
  let elementFilter = "";
  let hipoFilter = "";
  let categoryFilter = "";
  let visibleLimit = BATCH_SIZE;
  /** @type {number | null} */
  let selectedId = null;
  let multiSelectMode = false;
  /** @type {Set<number>} */
  const multiSelectedIds = new Set();
  /** @type {ReturnType<typeof globalThis.setTimeout> | null} */
  let searchTimer = null;

  /** @param {number} unitId */
  function selectUnit(unitId) {
    toggleOwnedExcluded(unitId);
  }

  /** @param {number} unitId */
  function cycleUnitHipo(unitId) {
    if (store.box.excludedIds.map(Number).includes(unitId)) return;
    const current = Number(store.box.potentialMap?.[String(unitId)] ?? 55);
    const next = nextHipoValue(current);
    store.setBox({
      ...store.box,
      potentialMap: { ...store.box.potentialMap, [String(unitId)]: next },
    });
  }

  /** @param {number} unitId */
  function toggleMultiSelectUnit(unitId) {
    if (multiSelectedIds.has(unitId)) {
      multiSelectedIds.delete(unitId);
    } else {
      multiSelectedIds.add(unitId);
    }
    render();
  }

  /**
   * Bulk-updates ownership for all currently multi-selected cards.
   * @param {boolean} markExcluded
   */
  function applyBulkOwnership(markExcluded) {
    if (multiSelectedIds.size === 0) return;
    const excluded = new Set(store.box.excludedIds.map(Number));
    for (const id of multiSelectedIds) {
      if (markExcluded) {
        excluded.add(id);
      } else {
        excluded.delete(id);
      }
    }
    multiSelectedIds.clear();
    store.setBox({
      ...store.box,
      excludedIds: [...excluded],
    });
  }

  /**
   * Bulk-updates Hidden Potential percentage for all currently multi-selected owned cards.
   * @param {number} pct
   */
  function applyBulkHipo(pct) {
    if (multiSelectedIds.size === 0) return;
    const excluded = new Set(store.box.excludedIds.map(Number));
    const nextPotential = { ...store.box.potentialMap };
    let changed = false;
    for (const id of multiSelectedIds) {
      if (excluded.has(id)) continue;
      nextPotential[String(id)] = pct;
      changed = true;
    }
    if (!changed) return;
    multiSelectedIds.clear();
    store.setBox({
      ...store.box,
      potentialMap: nextPotential,
    });
  }

  /** Resets batch pagination when filters or search change. */
  function resetBatchAndRender() {
    visibleLimit = BATCH_SIZE;
    render();
  }

  /**
   * Toggles a unit between Owned (default) and Excluded in store.box.
   * All cards are assumed owned unless listed in excludedIds.
   * @param {number} unitId
   */
  function toggleOwnedExcluded(unitId) {
    const excluded = new Set(store.box.excludedIds.map(Number));
    if (excluded.has(unitId)) {
      excluded.delete(unitId);
    } else {
      excluded.add(unitId);
    }
    store.setBox({
      ...store.box,
      excludedIds: [...excluded],
    });
  }

  /** @param {Record<string, unknown>} card */
  function openUnitInspector(card) {
    globalThis.dispatchEvent(
      new CustomEvent("scouter:modal", {
        cancelable: true,
        detail: { modalType: "unit-inspector", unit: card },
      }),
    );
  }

  function openImportModal() {
    globalThis.dispatchEvent(
      new CustomEvent("scouter:modal", {
        cancelable: true,
        detail: { modalType: "share-url", focusImport: true },
      }),
    );
  }

  /**
   * Filters cards using pre-indexed search text and category Sets.
   * All cards are assumed owned unless present in excludedSet.
   * @param {Set<number>} excludedSet
   */
  function getFilteredCards(excludedSet) {
    const q = query.trim().toLowerCase();
    /** @type {Array<Record<string, unknown>>} */
    const result = [];

    for (const card of store.cards) {
      const id = Number(card.id);
      const rarity = String(card.rarity ?? "").toUpperCase();
      const el = String(card.element ?? "").toUpperCase();

      if (stateFilter === "owned" && excludedSet.has(id)) continue;
      if (stateFilter === "excluded" && !excludedSet.has(id)) continue;
      if (rarityFilter && rarity !== rarityFilter) continue;
      if (elementFilter && el !== elementFilter) continue;
      if (hipoFilter) {
        const potPct = Number(store.box.potentialMap?.[String(id)] ?? 55);
        if (String(potPct) !== hipoFilter) continue;
      }
      if (categoryFilter) {
        const cats = store.cardCategoriesMap.get(id);
        if (!cats || !cats.has(categoryFilter)) continue;
      }
      if (q) {
        const haystack = store.cardSearchMap.get(id) ?? "";
        if (!haystack.includes(q)) continue;
      }
      result.push(card);
    }

    return result;
  }

  /**
   * Builds HTML for an official DokkanDB composite card icon (background + thumb + rarity + type).
   * @param {Record<string, unknown>} card
   * @param {Set<number>} excludedSet
   */
  function renderTileHtml(card, excludedSet) {
    const id = Number(card.id);
    const el = String(card.element ?? "").toUpperCase();
    const rarity = String(card.rarity ?? "").toUpperCase();
    const cardClass = String(card.card_class ?? "Super");
    const isExcluded = excludedSet.has(id);
    const isSelected = id === selectedId;
    const isMultiSelected = multiSelectMode && multiSelectedIds.has(id);
    const potPct = Number(store.box.potentialMap?.[String(id)] ?? 55);
    const rawImgSrc =
      typeof card.thumb_url === "string" && card.thumb_url
        ? card.thumb_url
        : typeof card.art_url === "string" && card.art_url
          ? card.art_url
          : "";
    const imgSrc = toCachedAssetUrl(rawImgSrc);
    const frameUrls = getOfficialFrameUrls(el, cardClass, rarity);
    const isVariant = Boolean(card.is_art_variant);
    const isSeza = Boolean(card.is_seza);
    const isEza = !isSeza && Boolean(card.is_eza);
    const variantIds = Array.isArray(card.variant_card_ids)
      ? card.variant_card_ids.map(Number).filter((n) => n > 0)
      : [];
    const hasAltVariants = !isVariant && variantIds.length > 0;
    const sezaEffect = isSeza
      ? `<span class="char-tile-seza-frame" aria-hidden="true"></span><span class="char-tile-seza-effect" aria-hidden="true"></span>`
      : "";
    const lrLightning =
      rarity === "LR" ? `<span class="char-tile-lr-lightning" aria-hidden="true"></span>` : "";
    const sezaBadgeImg = isSeza
      ? `<img class="char-tile-seza-badge" src="https://www.dokkandb.com/assets/images/seza-badge-ai-soft-global-small-v1-150.png" alt="SEZA" width="60" height="39" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
      : isEza
        ? `<img class="char-tile-seza-badge" src="https://www.dokkandb.com/assets/images/eza-badge-ai-soft-global-small-v1-150.png" alt="EZA" width="60" height="39" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
        : "";
    const multiCheck = multiSelectMode
      ? `<span class="char-tile-check ${isMultiSelected ? "is-checked" : ""}" aria-hidden="true">${isMultiSelected ? "✓" : ""}</span>`
      : "";

    return `
      <article
        class="char-tile ${!multiSelectMode && isSelected ? "is-selected" : ""} ${isMultiSelected ? "is-multi-selected" : ""} ${isExcluded ? "is-excluded" : ""} ${isSeza ? "is-seza" : ""}"
        data-el="${escapeHtml(el)}"
        data-tile-id="${id}"
        role="listitem"
        tabindex="0"
        aria-selected="${multiSelectMode ? (isMultiSelected ? "true" : "false") : isSelected ? "true" : "false"}"
        aria-label="${escapeHtml(card.name)} ${escapeHtml(el)} ${escapeHtml(rarity)}${isSeza ? " SEZA" : ""} ${potPct}%${isVariant ? " Alternative Art Variant" : hasAltVariants ? " Base Card with Alt Art Variant" : ""}"
        title="${escapeHtml(card.name)}${isSeza ? " (Super EZA)" : ""} — Click to ${isExcluded ? "mark Owned" : "mark Excluded"}"
      >
        <div class="char-tile-icon" aria-hidden="true">
          <span class="char-tile-fallback">
            <span>${escapeHtml(unitMonogram(card))}</span>
            <small>${escapeHtml(el)} ${escapeHtml(rarity)}</small>
          </span>
          ${
            frameUrls
              ? `<img class="char-tile-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="126" height="126" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
              : ""
          }
          ${sezaEffect}
          ${lrLightning}
          ${
            imgSrc
              ? `<img class="char-tile-art" src="${escapeHtml(imgSrc)}" alt="" width="158" height="158" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
              : ""
          }
          ${
            frameUrls
              ? `<img class="char-tile-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="88" height="88" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                 <img class="char-tile-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="54" height="54" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
              : ""
          }
          ${sezaBadgeImg}
        </div>
        ${multiCheck}
        <button
          type="button"
          class="char-tile-ext-btn"
          data-open-dokkandb="${id}"
          title="Open ${escapeHtml(card.name)} details"
          aria-label="Open ${escapeHtml(card.name)} details"
        >↗</button>
        <button
          type="button"
          class="char-tile-hipo-btn ${potPct >= 100 ? "is-rainbow" : ""}"
          data-cycle-hipo="${id}"
          data-hipo="${potPct}"
          ${isExcluded ? "disabled" : ""}
          title="${isExcluded ? "Hidden Potential disabled (card not owned)" : `Click to cycle Hidden Potential (${potPct}%)`}"
          aria-label="${isExcluded ? `${escapeHtml(card.name)} Hidden Potential disabled (not owned)` : `Cycle ${escapeHtml(card.name)} Hidden Potential from ${potPct}%`}"
        >
          <img class="char-tile-hipo-star char-tile-hipo-star-base" src="https://www.dokkandb.com/assets/images/rainbow-star.png" alt="" aria-hidden="true" width="50" height="61" decoding="async" referrerpolicy="no-referrer" />
          <img class="char-tile-hipo-star char-tile-hipo-star-fill" src="https://www.dokkandb.com/assets/images/rainbow-star.png" alt="${potPct >= 100 ? "100% Rainbow" : `${potPct}% Hidden Potential`}" width="50" height="61" decoding="async" referrerpolicy="no-referrer" />
          ${potPct < 100 ? `<span class="char-tile-hipo-pct">${potPct}%</span>` : ""}
        </button>
        <div class="char-tile-caption">
          <span class="char-tile-name">${escapeHtml(card.name)}</span>
        </div>
      </article>
    `;
  }

  /**
   * Binds click/keyboard listeners for tiles inside the provided root element.
   * @param {ParentNode} root
   */
  function bindTileEvents(root) {
    for (const tile of root.querySelectorAll("[data-tile-id]")) {
      const id = Number(tile.getAttribute("data-tile-id"));
      tile.addEventListener("click", (e) => {
        if (e.target instanceof HTMLElement && e.target.closest("button")) return;
        if (multiSelectMode) {
          toggleMultiSelectUnit(id);
        } else {
          selectUnit(id);
        }
      });
      tile.addEventListener("keydown", (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === "Enter" || ke.key === " ") {
          if (e.target instanceof HTMLElement && e.target.closest("button")) return;
          ke.preventDefault();
          if (multiSelectMode) {
            toggleMultiSelectUnit(id);
          } else {
            selectUnit(id);
          }
        }
      });
    }

    for (const btn of root.querySelectorAll("[data-cycle-hipo]")) {
      btn.addEventListener("click", (e) => {
        if (btn.hasAttribute("disabled")) return;
        e.stopPropagation();
        cycleUnitHipo(Number(btn.getAttribute("data-cycle-hipo")));
      });
    }

    for (const btn of root.querySelectorAll("[data-open-dokkandb]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        openCardOnDokkanDb(Number(btn.getAttribute("data-open-dokkandb")));
      });
    }

    for (const btn of root.querySelectorAll("[data-toggle-state]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleOwnedExcluded(Number(btn.getAttribute("data-toggle-state")));
      });
    }
  }

  function render() {
    if (!store.loaded) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">Loading Box…</h2>
          <p class="state-desc">Preparing character roster and link matrices.</p>
        </div>
      `;
      return;
    }

    const excludedSet = new Set(store.box.excludedIds.map(Number));
    const filtered = getFilteredCards(excludedSet);
    const visibleCards = filtered.slice(0, visibleLimit);
    const remaining = Math.max(0, filtered.length - visibleCards.length);

    const excludedCount = excludedSet.size;
    const ownedCount = Math.max(0, store.cards.length - excludedCount);

    const tilesHtml =
      filtered.length === 0
        ? `<div class="v6-card state-card" style="grid-column:1 / -1;"><p class="state-desc">No units match your search and filters.</p></div>`
        : visibleCards.map((card) => renderTileHtml(card, excludedSet)).join("");

    const loadMoreHtml =
      remaining > 0
        ? `
          <div class="box-pagination">
            <button type="button" class="btn-ghost box-load-more-btn" id="btn-box-load-more">
              Load more (${remaining} remaining)
            </button>
          </div>
        `
        : "";

    const categoryOptionsHtml = store.allCategories
      .map(
        (cat) =>
          `<option value="${escapeHtml(cat)}" ${categoryFilter === cat ? "selected" : ""}>${escapeHtml(cat)}</option>`,
      )
      .join("");

    const activeSearch = document.activeElement?.id === "box-search-input";
    const activeCaret =
      activeSearch && document.activeElement instanceof HTMLInputElement
        ? document.activeElement.selectionStart
        : null;

    let ownedSelectedCount = 0;
    if (multiSelectMode) {
      for (const id of multiSelectedIds) {
        if (!excludedSet.has(id)) ownedSelectedCount += 1;
      }
    }
    const hipoBtnsHtml = HIPO_OPTIONS.map(
      (pct) => `
        <button
          type="button"
          class="box-bulk-hipo-btn ${pct >= 100 ? "is-rainbow" : ""}"
          data-bulk-hipo="${pct}"
          ${ownedSelectedCount === 0 ? "disabled" : ""}
          title="${ownedSelectedCount === 0 ? "Select owned cards to set Hidden Potential" : `Set ${ownedSelectedCount} owned card${ownedSelectedCount === 1 ? "" : "s"} to ${pct}%`}"
        >${pct}%${pct >= 100 ? "★" : ""}</button>
      `,
    ).join("");

    const hasActiveFilters = Boolean(
      query.trim() || stateFilter !== "all" || rarityFilter || elementFilter || hipoFilter || categoryFilter,
    );
    const resetBtnHtml = hasActiveFilters
      ? `<button type="button" class="filter-pill box-reset-btn" id="btn-box-reset-filters" title="Reset all filters and search">Reset</button>`
      : "";

    const bulkBarHtml = multiSelectMode
      ? `
        <section class="box-bulk-bar" aria-label="Bulk selection actions">
          <div class="box-bulk-group box-bulk-group-meta">
            <span class="box-bulk-count">${multiSelectedIds.size} selected</span>
            <button type="button" class="filter-pill" id="btn-bulk-select-visible">Select shown (${visibleCards.length})</button>
            <button type="button" class="filter-pill" id="btn-bulk-clear" ${multiSelectedIds.size === 0 ? "disabled" : ""}>Clear</button>
          </div>
          <div class="box-bulk-divider" aria-hidden="true"></div>
          <div class="box-bulk-group" role="group" aria-label="Bulk ownership actions">
            <button type="button" class="char-state-btn is-owned" id="btn-bulk-mark-owned" ${multiSelectedIds.size === 0 ? "disabled" : ""}>Mark Owned</button>
            <button type="button" class="char-state-btn is-excluded" id="btn-bulk-mark-excluded" ${multiSelectedIds.size === 0 ? "disabled" : ""}>Mark Excluded</button>
          </div>
          <div class="box-bulk-divider" aria-hidden="true"></div>
          <div class="box-bulk-group box-bulk-hipo-group" role="group" aria-label="Bulk Hidden Potential">
            <span class="box-bulk-label">HiPo</span>
            ${hipoBtnsHtml}
          </div>
        </section>
      `
      : "";

    container.innerHTML = `
      <div class="view-stack">
        <header class="box-header">
          <div class="box-header-left">
            <h1 class="box-title">Local Box &amp; Roster</h1>
            <p class="box-stats">
              <span class="box-stat-pill is-owned">${ownedCount} owned</span>
              <span class="box-stat-pill is-excluded">${excludedCount} excluded</span>
              <span class="box-stat-pill">${visibleCards.length}/${filtered.length} shown (${store.cards.length} total)</span>
            </p>
          </div>
          <div class="box-header-actions">
            <button
              type="button"
              class="btn-ghost"
              id="btn-box-multiselect"
              aria-pressed="${multiSelectMode ? "true" : "false"}"
            >
              ${multiSelectMode ? "Done Selecting" : "Select Multiple"}
            </button>
            <button type="button" class="btn-ghost" id="btn-export-box">Export JSON</button>
            <button type="button" class="btn-primary" id="btn-import-box-modal">Import box.json</button>
          </div>
        </header>

        <section class="box-toolbar" aria-label="Filter and search box">
          <div class="box-search-wrap">
            <span class="box-search-icon" aria-hidden="true">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
            </span>
            <input
              type="search"
              id="box-search-input"
              class="box-search-input"
              placeholder="Search unit, link, or category…"
              value="${escapeHtml(query)}"
              aria-label="Search units by name, link, or category"
            />
          </div>

          <div class="filter-pills" role="group" aria-label="Ownership state filters">
            ${STATE_FILTERS.map(
              (f) => `
              <button
                type="button"
                class="filter-pill"
                data-state-filter="${f.id}"
                aria-pressed="${stateFilter === f.id ? "true" : "false"}"
              >
                ${f.label}
              </button>
            `,
            ).join("")}
          </div>

          <div class="filter-pills" role="group" aria-label="Rarity filters">
            ${RARITY_FILTERS.map(
              (r) => `
              <button
                type="button"
                class="filter-pill"
                data-rarity-filter="${r}"
                aria-pressed="${rarityFilter === r ? "true" : "false"}"
              >
                ${r}
              </button>
            `,
            ).join("")}
          </div>

          <label class="box-category-field">
            <span class="sr-only">Filter by element</span>
            <select class="box-category-select" id="box-el-select" aria-label="Filter by element">
              <option value="">All Types</option>
              ${ELEMENTS.map(
                (el) =>
                  `<option value="${el}" ${elementFilter === el ? "selected" : ""}>${el}</option>`,
              ).join("")}
            </select>
          </label>

          <label class="box-category-field">
            <span class="sr-only">Filter by Hidden Potential</span>
            <select class="box-category-select" id="box-hipo-select" aria-label="Filter by Hidden Potential">
              <option value="">All HiPo</option>
              ${HIPO_OPTIONS.map(
                (pct) =>
                  `<option value="${pct}" ${hipoFilter === String(pct) ? "selected" : ""}>${pct}%${pct >= 100 ? " ★" : ""}</option>`,
              ).join("")}
            </select>
          </label>

          <label class="box-category-field">
            <span class="sr-only">Filter by category</span>
            <select class="box-category-select" id="box-category-select" aria-label="Filter by category">
              <option value="">All Categories (${store.allCategories.length})</option>
              ${categoryOptionsHtml}
            </select>
          </label>

          ${resetBtnHtml}
        </section>

        ${bulkBarHtml}

        <div class="box-layout">
          <div class="box-grid-wrap">
            <div class="box-grid" role="list" aria-label="Character roster">
              ${tilesHtml}
            </div>
            ${loadMoreHtml}
          </div>
        </div>
      </div>
    `;

    // Bind header actions
    container.querySelector("#btn-box-multiselect")?.addEventListener("click", () => {
      multiSelectMode = !multiSelectMode;
      if (!multiSelectMode) {
        multiSelectedIds.clear();
      }
      render();
    });
    container.querySelector("#btn-bulk-select-visible")?.addEventListener("click", () => {
      for (const card of visibleCards) {
        multiSelectedIds.add(Number(card.id));
      }
      render();
    });
    container.querySelector("#btn-bulk-clear")?.addEventListener("click", () => {
      multiSelectedIds.clear();
      render();
    });
    container.querySelector("#btn-bulk-mark-owned")?.addEventListener("click", () => {
      applyBulkOwnership(false);
    });
    container.querySelector("#btn-bulk-mark-excluded")?.addEventListener("click", () => {
      applyBulkOwnership(true);
    });
    for (const btn of container.querySelectorAll("[data-bulk-hipo]")) {
      btn.addEventListener("click", () => {
        if (btn.hasAttribute("disabled")) return;
        applyBulkHipo(Number(btn.getAttribute("data-bulk-hipo")));
      });
    }
    container.querySelector("#btn-export-box")?.addEventListener("click", () => {
      store.downloadBoxJson("box.json");
    });
    container.querySelector("#btn-import-box-modal")?.addEventListener("click", openImportModal);

    // Bind debounced search input while preserving focus and caret
    const searchInput = container.querySelector("#box-search-input");
    if (searchInput instanceof HTMLInputElement) {
      if (activeSearch) {
        searchInput.focus();
        const pos = activeCaret ?? searchInput.value.length;
        searchInput.setSelectionRange(pos, pos);
      }
      searchInput.addEventListener("input", () => {
        query = searchInput.value;
        if (searchTimer !== null) {
          globalThis.clearTimeout(searchTimer);
        }
        searchTimer = globalThis.setTimeout(() => {
          searchTimer = null;
          resetBatchAndRender();
        }, SEARCH_DEBOUNCE_MS);
      });
    }

    // Bind state, rarity, element & category filters
    for (const btn of container.querySelectorAll("[data-state-filter]")) {
      btn.addEventListener("click", () => {
        stateFilter = btn.getAttribute("data-state-filter") ?? "all";
        resetBatchAndRender();
      });
    }
    for (const btn of container.querySelectorAll("[data-rarity-filter]")) {
      btn.addEventListener("click", () => {
        const next = btn.getAttribute("data-rarity-filter") ?? "";
        rarityFilter = rarityFilter === next ? "" : next;
        resetBatchAndRender();
      });
    }
    const elSelect = container.querySelector("#box-el-select");
    elSelect?.addEventListener("change", () => {
      if (elSelect instanceof HTMLSelectElement) {
        elementFilter = elSelect.value;
        resetBatchAndRender();
      }
    });
    const hipoSelect = container.querySelector("#box-hipo-select");
    hipoSelect?.addEventListener("change", () => {
      hipoFilter = String(/** @type {{ value?: string }} */ (hipoSelect).value ?? "");
      resetBatchAndRender();
    });
    const categorySelect = container.querySelector("#box-category-select");
    categorySelect?.addEventListener("change", () => {
      if (categorySelect instanceof HTMLSelectElement) {
        categoryFilter = categorySelect.value;
        resetBatchAndRender();
      }
    });
    container.querySelector("#btn-box-reset-filters")?.addEventListener("click", () => {
      if (searchTimer !== null) {
        globalThis.clearTimeout(searchTimer);
        searchTimer = null;
      }
      query = "";
      stateFilter = "all";
      rarityFilter = "";
      elementFilter = "";
      hipoFilter = "";
      categoryFilter = "";
      resetBatchAndRender();
    });

    // Bind Load more button (appends next batch incrementally without re-creating existing DOM nodes)
    const loadMoreBtn = container.querySelector("#btn-box-load-more");
    loadMoreBtn?.addEventListener("click", () => {
      const grid = container.querySelector(".box-grid");
      const currentStart = visibleLimit;
      visibleLimit += BATCH_SIZE;
      const nextSlice = filtered.slice(currentStart, visibleLimit);
      if (grid && nextSlice.length > 0) {
        const temp = document.createElement("div");
        temp.innerHTML = nextSlice.map((card) => renderTileHtml(card, excludedSet)).join("");
        const frag = document.createDocumentFragment();
        while (temp.firstElementChild) {
          frag.append(temp.firstElementChild);
        }
        bindTileEvents(frag);
        grid.append(frag);
      }
      const newShown = Math.min(filtered.length, visibleLimit);
      const newRemaining = Math.max(0, filtered.length - newShown);
      const statPill = container.querySelector(".box-stats .box-stat-pill:last-child");
      if (statPill) {
        statPill.textContent = `${newShown}/${filtered.length} shown (${store.cards.length} total)`;
      }
      if (newRemaining > 0) {
        loadMoreBtn.textContent = `Load more (${newRemaining} remaining)`;
      } else {
        loadMoreBtn.closest(".box-pagination")?.remove();
      }
    });

    bindTileEvents(container);
  }

  // Listen for "Find Partners" jump from Modal 01
  globalThis.addEventListener("scouter:box-select", (e) => {
    const custom = /** @type {CustomEvent<{ unitId?: number }>} */ (e);
    const id = Number(custom.detail?.unitId);
    if (Number.isFinite(id) && id > 0) {
      selectedId = id;
      query = "";
      stateFilter = "all";
      rarityFilter = "";
      elementFilter = "";
      categoryFilter = "";
      visibleLimit = BATCH_SIZE;
      store.navigate("box");
      render();
    }
  });

  return { render, selectUnit };
}
