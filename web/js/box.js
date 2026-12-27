/**
 * Dokkan Scouter — View 03 · Box & Link Inspector (#view-box)
 * Search/filter owned, LR/UR, excluded, and element rosters. Clicking a
 * CharacterTile updates the side Link Inspector with top 7 link partners.
 */

const BATCH_SIZE = 60;
const SEARCH_DEBOUNCE_MS = 120;

const STATE_FILTERS = [
  { id: "all", label: "All" },
  { id: "owned", label: "Owned" },
  { id: "excluded", label: "Excluded" },
];

const RARITY_FILTERS = ["LR", "UR"];

const ELEMENTS = ["AGL", "TEQ", "INT", "STR", "PHY"];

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

/**
 * Renders a unit thumbnail with an element emblem fallback (used in Link Inspector).
 * @param {Record<string, unknown>} card
 * @param {string} el
 * @param {string} rarity
 * @param {string} [sizeClass]
 */
function renderCardThumb(card, el, rarity, sizeClass = "") {
  const url =
    typeof card?.thumb_url === "string" && card.thumb_url
      ? card.thumb_url
      : typeof card?.art_url === "string" && card.art_url
        ? card.art_url
        : "";
  return `
    <div class="char-thumb-wrap ${sizeClass}" aria-hidden="true">
      <span class="char-thumb-fallback ${elementClass(el)}">${escapeHtml(el || rarity || "?")}</span>
      ${
        url
          ? `<img class="char-thumb-img" src="${escapeHtml(url)}" alt="" width="36" height="36" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
          : ""
      }
    </div>
  `;
}

/** @param {Record<string, unknown>} card */
function unitMonogram(card) {
  const words = String(card?.name ?? "?").trim().split(/\s+/);
  if (words.length >= 2) return `${words[0][0] ?? ""}${words[1][0] ?? ""}`.toUpperCase();
  return String(card?.name ?? "?").slice(0, 2).toUpperCase();
}

/**
 * Computes top 7 linking partners for the selected card using pre-indexed link Sets in store.
 * @param {Record<string, unknown>} selected
 * @param {import("./store.js").ScouterStore} store
 */
function getTopPartners(selected, store) {
  const selId = Number(selected?.id);
  const selLinks = store.getCardLinkSet(selId);
  if (!selLinks || selLinks.size === 0) {
    return [];
  }
  /** @type {Array<{ partner: Record<string, unknown>, shared: string[], count: number }>} */
  const matches = [];
  for (const partner of store.cards) {
    const pId = Number(partner.id);
    if (pId === selId) continue;
    const shared = store.getSharedLinks(selected, partner);
    if (shared.length === 0) continue;
    matches.push({ partner, shared, count: Math.min(7, shared.length) });
  }
  matches.sort((a, b) => {
    if (b.count !== a.count) return b.count - a.count;
    return Number(b.partner.score ?? 0) - Number(a.partner.score ?? 0);
  });
  return matches.slice(0, 7);
}

/**
 * Initializes and binds View 03 · Box & Link Inspector.
 * @param {HTMLElement} container
 * @param {import("./store.js").ScouterStore} store
 */
export function initBoxView(container, store) {
  let query = "";
  let stateFilter = "all";
  let rarityFilter = "";
  let elementFilter = "";
  let categoryFilter = "";
  let visibleLimit = BATCH_SIZE;
  /** @type {number | null} */
  let selectedId = null;
  /** @type {ReturnType<typeof globalThis.setTimeout> | null} */
  let searchTimer = null;

  /** @param {number} unitId */
  function selectUnit(unitId) {
    selectedId = unitId;
    render();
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

  /** @param {Array<Record<string, unknown>>} filtered */
  function renderInspector(filtered) {
    const selectedCard =
      (selectedId !== null ? store.getCardById(selectedId) : null) ??
      filtered[0] ??
      store.cards[0] ??
      null;

    if (!selectedCard) {
      return `
        <aside class="link-inspector" aria-label="Link Inspector">
          <div class="inspector-empty">Select a unit to inspect its top 7 link partners.</div>
        </aside>
      `;
    }

    const selId = Number(selectedCard.id);
    selectedId = selId;
    const links = Array.isArray(selectedCard.links) ? selectedCard.links.map(String) : [];
    const partners = getTopPartners(selectedCard, store);
    const el = String(selectedCard.element ?? "");
    const rarity = String(selectedCard.rarity ?? "");
    const isExcluded = store.box.excludedIds.map(Number).includes(selId);
    const stateLabel = isExcluded ? "Excluded" : "Owned";
    const stateClass = isExcluded ? "is-excluded" : "is-owned";

    return `
      <aside class="link-inspector" aria-label="Link Inspector">
        <div class="inspector-header">
          <div class="inspector-identity-row">
            ${renderCardThumb(selectedCard, el, rarity, "is-lg")}
            <div style="min-inline-size:0; flex:1;">
              <span class="inspector-eyebrow">Link Inspector</span>
              <h2 class="inspector-unit-name" title="${escapeHtml(selectedCard.name)}">${escapeHtml(selectedCard.name)}</h2>
              <div class="inspector-unit-meta">
                <span class="badge-el ${elementClass(el)}">${escapeHtml(el)}</span>
                <span class="badge-rarity" data-rarity="${escapeHtml(rarity)}">${escapeHtml(rarity)}</span>
                <span class="mono">Score ${escapeHtml(selectedCard.score ?? "—")}</span>
              </div>
            </div>
          </div>
          <div class="inspector-actions-row">
            <button type="button" class="char-inspect-btn" data-inspector-open="${selId}">Inspect Unit</button>
            <button
              type="button"
              class="char-state-btn ${stateClass}"
              data-inspector-toggle-state="${selId}"
              aria-label="Toggle ${escapeHtml(selectedCard.name)} ownership"
            >
              ${stateLabel}
            </button>
          </div>
        </div>

        <div class="inspector-links-block">
          <span class="inspector-section-label">Active Links (${links.length}/7)</span>
          <div class="chip-list">
            ${links.map((l) => `<span class="link-chip">${escapeHtml(l)}</span>`).join("")}
          </div>
        </div>

        <div class="inspector-links-block">
          <span class="inspector-section-label">Best Linking Partners (${partners.length})</span>
          ${
            partners.length === 0
              ? `<div class="inspector-empty">No linking partners found.</div>`
              : `
            <ul class="partner-list">
              ${partners
                .map(
                  ({ partner, shared, count }) => `
                <li class="partner-item" data-partner-id="${Number(partner.id)}" tabindex="0" role="button" aria-label="Select partner ${escapeHtml(partner.name)}">
                  <div class="partner-item-top">
                    ${renderCardThumb(partner, String(partner.element ?? ""), String(partner.rarity ?? ""))}
                    <div class="partner-item-info">
                      <span class="partner-name">${escapeHtml(partner.name)}</span>
                      <span class="partner-score-badge">${count}/7 Links</span>
                    </div>
                  </div>
                  <div class="partner-shared-links">
                    ${shared.slice(0, 4).map((s) => `<span class="link-chip is-shared">${escapeHtml(s)}</span>`).join("")}
                    ${shared.length > 4 ? `<span class="link-chip">+${shared.length - 4}</span>` : ""}
                  </div>
                </li>
              `,
                )
                .join("")}
            </ul>
          `
          }
        </div>
      </aside>
    `;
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
   * Builds HTML for a single 142×142px full-bleed artwork CharacterTile (1:1 Figma 33:2).
   * @param {Record<string, unknown>} card
   * @param {Set<number>} excludedSet
   */
  function renderTileHtml(card, excludedSet) {
    const id = Number(card.id);
    const el = String(card.element ?? "").toUpperCase();
    const rarity = String(card.rarity ?? "").toUpperCase();
    const isExcluded = excludedSet.has(id);
    const isSelected = id === selectedId;
    const potPct = Number(store.box.potentialMap?.[String(id)] ?? 55);
    const imgSrc =
      typeof card.thumb_url === "string" && card.thumb_url
        ? card.thumb_url
        : typeof card.art_url === "string" && card.art_url
          ? card.art_url
          : "";
    const statusDot = isExcluded
      ? `<span class="char-tile-status-dot is-excluded" title="Excluded"></span>`
      : "";

    return `
      <article
        class="char-tile ${isSelected ? "is-selected" : ""} ${isExcluded ? "is-excluded" : ""}"
        data-el="${escapeHtml(el)}"
        data-tile-id="${id}"
        role="listitem"
        tabindex="0"
        aria-selected="${isSelected ? "true" : "false"}"
        aria-label="${escapeHtml(card.name)} ${escapeHtml(el)} ${escapeHtml(rarity)} ${potPct}%"
        title="${escapeHtml(card.name)}"
      >
        <span class="char-tile-fallback" aria-hidden="true">
          <span>${escapeHtml(unitMonogram(card))}</span>
          <small>${escapeHtml(el)} ${escapeHtml(rarity)}</small>
        </span>
        ${
          imgSrc
            ? `<img class="char-tile-art" src="${escapeHtml(imgSrc)}" alt="" width="142" height="142" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
            : ""
        }
        ${statusDot}
        <div class="char-tile-caption">
          <span class="char-tile-name">${escapeHtml(card.name)}</span>
          <span class="char-tile-meta ${isSelected ? "is-selected" : ""}">${potPct}%</span>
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
        selectUnit(id);
      });
      tile.addEventListener("keydown", (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === "Enter" || ke.key === " ") {
          if (e.target instanceof HTMLElement && e.target.closest("button")) return;
          ke.preventDefault();
          selectUnit(id);
        }
      });
    }

    for (const btn of root.querySelectorAll("[data-toggle-state]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleOwnedExcluded(Number(btn.getAttribute("data-toggle-state")));
      });
    }

    for (const btn of root.querySelectorAll("[data-inspect-card]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const id = Number(btn.getAttribute("data-inspect-card"));
        const card = store.getCardById(id);
        if (card) openUnitInspector(card);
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
    if (selectedId === null) {
      const initialCard = filtered[0] ?? store.cards[0] ?? null;
      if (initialCard) selectedId = Number(initialCard.id);
    }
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
            <span class="sr-only">Filter by category</span>
            <select class="box-category-select" id="box-category-select" aria-label="Filter by category">
              <option value="">All Categories (${store.allCategories.length})</option>
              ${categoryOptionsHtml}
            </select>
          </label>
        </section>

        <div class="box-layout">
          <div class="box-grid-wrap">
            <div class="box-grid" role="list" aria-label="Character roster">
              ${tilesHtml}
            </div>
            ${loadMoreHtml}
          </div>
          ${renderInspector(filtered)}
        </div>
      </div>
    `;

    // Bind header actions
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
    const categorySelect = container.querySelector("#box-category-select");
    categorySelect?.addEventListener("change", () => {
      if (categorySelect instanceof HTMLSelectElement) {
        categoryFilter = categorySelect.value;
        resetBatchAndRender();
      }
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

    const inspOpen = container.querySelector("[data-inspector-open]");
    inspOpen?.addEventListener("click", () => {
      const id = Number(inspOpen.getAttribute("data-inspector-open"));
      const card = store.getCardById(id);
      if (card) openUnitInspector(card);
    });

    const inspToggle = container.querySelector("[data-inspector-toggle-state]");
    inspToggle?.addEventListener("click", () => {
      toggleOwnedExcluded(Number(inspToggle.getAttribute("data-inspector-toggle-state")));
    });

    for (const pItem of container.querySelectorAll("[data-partner-id]")) {
      const id = Number(pItem.getAttribute("data-partner-id"));
      pItem.addEventListener("click", () => selectUnit(id));
      pItem.addEventListener("keydown", (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === "Enter" || ke.key === " ") {
          ke.preventDefault();
          selectUnit(id);
        }
      });
    }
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
