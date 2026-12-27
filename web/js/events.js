/**
 * Dokkan Scouter — View 01 · Events Directory (#view-events)
 * Renders header row, Import box.json action, segmented category tabs,
 * featured spotlight card, and responsive table/card directory.
 */

const CATEGORY_TABS = [
  { id: "All", label: "All" },
  { id: "Red Zone", label: "Red Zone" },
  { id: "Magnificent Battle", label: "Magnificent" },
  { id: "Special & Anniv", label: "Special & Anniv" },
  { id: "SBR & Legends", label: "SBR & Legends" },
  { id: "Challenge", label: "Challenge" },
];

/** @param {unknown} value */
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** @param {Record<string, unknown>} event */
function getPeakSa(event) {
  let maxAtk = 0;
  const stages = Array.isArray(event?.stages) ? event.stages : [];
  if (stages.length > 0) {
    for (const st of stages) {
      const phases = Array.isArray(st?.phases) ? st.phases : [];
      for (const phase of phases) {
        const atk = Number(phase?.atk ?? 0);
        if (Number.isFinite(atk) && atk > maxAtk) {
          maxAtk = atk;
        }
      }
    }
  }
  const phases = Array.isArray(event?.phases) ? event.phases : [];
  for (const phase of phases) {
    const atk = Number(phase?.atk ?? 0);
    if (Number.isFinite(atk) && atk > maxAtk) {
      maxAtk = atk;
    }
  }
  return maxAtk;
}

/** @param {number} atk */
function formatPeakSa(atk) {
  if (!Number.isFinite(atk) || atk <= 0) {
    return "—";
  }
  if (atk >= 1_000_000) {
    return `${(atk / 1_000_000).toFixed(1)}M`;
  }
  if (atk >= 1_000) {
    return `${Math.round(atk / 1_000)}K`;
  }
  return String(Math.round(atk));
}

/** @param {Record<string, unknown>} event */
function getSpotlightEyebrow(event) {
  const category = String(event?.category ?? "Challenge").toUpperCase();
  const stages = Array.isArray(event?.stages) ? event.stages : [];
  const firstStage = stages[0] ?? null;
  const sta = Number(firstStage?.stamina ?? event?.stamina ?? 0);
  const parts = ["LATEST EVENT", category];
  if (Number.isFinite(sta) && sta >= 0) {
    parts.push(`${sta} STA`);
  }
  return parts.join(" · ");
}

/** @param {Record<string, unknown>} event */
function getSpotlightMeta(event) {
  const stages = Array.isArray(event?.stages) ? event.stages : [];
  const stagesCount = stages.length > 0 ? stages.length : 1;
  const stageName = String(event?.stage ?? stages[0]?.stage ?? "").trim();
  const missionsCount = Array.isArray(event?.missions) ? event.missions.length : 0;
  const firstDiffs = Array.isArray(stages[0]?.difficulties) ? stages[0].difficulties : [];
  const diffLabels = firstDiffs
    .map((d) => String(d?.label ?? "").trim())
    .filter(Boolean)
    .slice(0, 3)
    .join(" / ");

  const parts = [];
  if (stagesCount > 1) {
    parts.push(`${stagesCount} stages`);
  } else if (stageName && !/^stage\s+\d+$/i.test(stageName)) {
    parts.push(stageName);
  }
  if (diffLabels) parts.push(diffLabels);
  if (missionsCount > 0) {
    parts.push(`${missionsCount} mission${missionsCount === 1 ? "" : "s"}`);
  }
  return parts.join(" · ");
}

/**
 * Shows a transient toast notification in the bottom-right corner.
 * @param {string} message
 */
function showToast(message) {
  let toast = document.getElementById("scouter-toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "scouter-toast";
    toast.className = "scouter-toast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    document.body.append(toast);
  }
  toast.textContent = message;
  toast.classList.add("is-visible");
  globalThis.clearTimeout(/** @type {number} */ (toast.dataset.timerId ? Number(toast.dataset.timerId) : 0));
  const timerId = globalThis.setTimeout(() => {
    toast?.classList.remove("is-visible");
  }, 2600);
  toast.dataset.timerId = String(timerId);
}

/**
 * Initializes and binds the Events Directory view.
 * @param {HTMLElement} container
 * @param {import("./store.js").ScouterStore} store
 */
const EVENTS_SEARCH_DEBOUNCE_MS = 120;

export function initEventsView(container, store) {
  let activeCategory = "All";
  let searchQuery = "";
  /** @type {ReturnType<typeof globalThis.setTimeout> | null} */
  let searchTimer = null;

  /** @param {string} nextCat */
  function selectCategory(nextCat) {
    activeCategory = nextCat;
    render();
  }

  function handleImportFile() {
    const input = container.querySelector("#import-box-input");
    if (!(input instanceof HTMLInputElement)) {
      return;
    }
    input.value = "";
    input.click();
  }

  /** @param {Event} e */
  async function onFileSelected(e) {
    const target = e.target;
    if (!(target instanceof HTMLInputElement) || !target.files || target.files.length === 0) {
      return;
    }
    const file = target.files[0];
    try {
      const text = await file.text();
      const box = store.importBoxJson(text);
      showToast(`Imported box.json · ${box.ownedIds.length} owned units`);
    } catch (err) {
      showToast(`Import failed: ${err instanceof Error ? err.message : "Invalid JSON"}`);
    }
  }

  function render() {
    if (!store.loaded) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">Loading Events Directory…</h2>
          <p class="state-desc">Fetching endgame events, stage phases, and mission telemetry.</p>
        </div>
      `;
      return;
    }

    const events = store.events;
    if (events.length === 0) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">No events loaded</h2>
          <p class="state-desc">Static event telemetry bundle is empty.</p>
        </div>
      `;
      return;
    }

    /** @type {Record<string, number>} */
    const counts = { All: events.length };
    for (const ev of events) {
      const cat = String(ev?.category ?? "Other");
      counts[cat] = (counts[cat] ?? 0) + 1;
    }

    const q = searchQuery.trim().toLowerCase();
    const filtered = events.filter((ev) => {
      if (activeCategory !== "All" && String(ev?.category ?? "") !== activeCategory) {
        return false;
      }
      if (q) {
        const id = String(ev?.id ?? "");
        const haystack =
          store.eventSearchMap.get(id) ??
          `${String(ev?.name ?? "")} ${String(ev?.stage ?? "")} ${String(ev?.category ?? "")}`.toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });

    const spotlight =
      filtered.find((ev) => Boolean(ev?.featured)) ??
      events.find((ev) => Boolean(ev?.featured)) ??
      events[0];

    const spotlightId = String(spotlight?.id ?? "");
    const spotlightAccent = String(spotlight?.banner_accent ?? "#c084fc");
    const spotlightBannerUrl =
      typeof spotlight?.banner_url === "string" ? spotlight.banner_url : "";
    const spotlightMissions = Array.isArray(spotlight?.missions) ? spotlight.missions : [];
    const spotlightPhases = Array.isArray(spotlight?.phases) ? spotlight.phases : [];
    const spotlightGimmicks = Array.isArray(spotlight?.gimmicks) ? spotlight.gimmicks : [];

    const tabsHtml = CATEGORY_TABS.map((tab) => {
      const isSelected = tab.id === activeCategory;
      const count = counts[tab.id] ?? 0;
      return `
        <button
          type="button"
          class="seg-tab"
          role="tab"
          data-category-tab="${escapeHtml(tab.id)}"
          aria-selected="${isSelected ? "true" : "false"}"
          tabindex="${isSelected ? "0" : "-1"}"
        >
          <span>${escapeHtml(tab.label)}</span>
          <span class="seg-count">(${count})</span>
        </button>
      `;
    }).join("");

    const showSearchBar = events.length > 10;
    const inlineSearchHtml = showSearchBar
      ? `
        <div class="events-search-wrap">
          <svg class="events-search-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>
          <input
            type="search"
            id="events-search-input"
            class="events-search-input"
            placeholder="Filter events…"
            value="${escapeHtml(searchQuery)}"
            aria-label="Filter events directory"
          />
        </div>
      `
      : "";

    const rowsHtml =
      filtered.length === 0
        ? `
          <tr class="events-empty-row">
            <td colspan="5" style="text-align:center; padding:32px; color:var(--text-secondary);">
              No events found${activeCategory !== "All" ? ` in "${escapeHtml(activeCategory)}"` : ""}${q ? ` matching "${escapeHtml(searchQuery.trim())}"` : ""}.
            </td>
          </tr>
        `
        : filtered
            .map((ev) => {
              const id = String(ev?.id ?? "");
              const name = String(ev?.name ?? id);
              const stage = String(ev?.stage ?? "");
              const stagesCount = Array.isArray(ev?.stages) && ev.stages.length > 0 ? ev.stages.length : 1;
              const category = String(ev?.category ?? "Challenge");
              const bannerUrl = typeof ev?.banner_url === "string" ? ev.banner_url : "";
              const accent = typeof ev?.banner_accent === "string" ? ev.banner_accent : "";
              const missionsCount = Array.isArray(ev?.missions) ? ev.missions.length : 0;
              const isPinned = Boolean(ev?.featured);
              const fallbackLabel = category;
              return `
                <tr class="events-row" data-event-id="${escapeHtml(id)}" tabindex="0" role="link" aria-label="Solve ${escapeHtml(name)}">
                  <th scope="row">
                    <div class="event-cell-main">
                      <span
                        class="event-thumb-wrap"
                        data-category="${escapeHtml(category)}"
                        ${accent ? `style="--event-accent: ${escapeHtml(accent)};"` : ""}
                        aria-hidden="true"
                      >
                        <span class="event-thumb-fallback">${escapeHtml(fallbackLabel)}</span>
                        ${
                          bannerUrl
                            ? `<img class="event-thumb-img" src="${escapeHtml(bannerUrl)}" alt="" width="176" height="44" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                            : ""
                        }
                      </span>
                      <div class="event-cell-title">
                        <span class="event-name-row">
                          ${isPinned ? `<span class="event-pinned-dot" title="Featured"></span>` : ""}
                          <span class="event-name">${escapeHtml(name)}</span>
                        </span>
                      </div>
                    </div>
                  </th>
                  <td class="col-category" data-label="Category">
                    <span class="badge-cat" data-category="${escapeHtml(category)}">${escapeHtml(category)}</span>
                  </td>
                  <td class="col-stages mono" data-label="Stages">${stagesCount}</td>
                  <td class="col-missions mono" data-label="Mission">${missionsCount}</td>
                  <td class="col-action">
                    <a class="event-solve-link" href="#solver/${encodeURIComponent(id)}" data-solve-id="${escapeHtml(id)}">Solve →</a>
                  </td>
                </tr>
              `;
            })
            .join("");

    const activeSearch = document.activeElement?.id === "events-search-input";
    const activeCaret =
      activeSearch && document.activeElement instanceof HTMLInputElement
        ? document.activeElement.selectionStart
        : null;

    container.innerHTML = `
      <div class="view-stack">
        <header class="events-header">
          <div class="events-header-left">
            <div class="events-title-row">
              <h1 class="events-title">Events Directory</h1>
            </div>
            <p class="events-subtitle">${events.length} active challenge events · synced from DokkanDB</p>
          </div>
        </header>

        <section class="spotlight-card" aria-label="Featured event spotlight" style="--spotlight-accent: ${escapeHtml(spotlightAccent)};">
          <div class="spotlight-bg" aria-hidden="true">
            ${
              spotlightBannerUrl
                ? `<img class="spotlight-banner-img" src="${escapeHtml(spotlightBannerUrl)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ""
            }
          </div>
          <div class="spotlight-overlay" aria-hidden="true"></div>
          <div class="spotlight-content">
            <span class="spotlight-eyebrow">${escapeHtml(getSpotlightEyebrow(spotlight))}</span>
            <h2 class="spotlight-title">${escapeHtml(spotlight?.name ?? "Featured Event")}</h2>
            <p class="spotlight-meta">${escapeHtml(getSpotlightMeta(spotlight))}</p>
          </div>
          <div class="spotlight-actions">
            <button type="button" class="btn-ghost" data-pick-missions="${escapeHtml(spotlightId)}">
              Pick Missions (${spotlightMissions.length})
            </button>
            <button type="button" class="btn-primary" data-solve-spotlight="${escapeHtml(spotlightId)}">
              Solve Stage →
            </button>
          </div>
        </section>

        <div class="events-toolbar" aria-label="Filter and search events">
          ${inlineSearchHtml}
          <div class="segmented-tabs" role="tablist" aria-label="Filter events by category">
            ${tabsHtml}
          </div>
        </div>

        <section class="v6-card events-table-card" aria-label="Endgame events list">
          <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="events-table-caption">
            <table class="events-table">
              <caption id="events-table-caption">Endgame events directory (${filtered.length} shown)</caption>
              <thead>
                <tr>
                  <th scope="col" class="col-event">Event</th>
                  <th scope="col" class="col-category">Category</th>
                  <th scope="col" class="col-stages">Stages</th>
                  <th scope="col" class="col-missions">Mission</th>
                  <th scope="col" class="col-action">Action</th>
                </tr>
              </thead>
              <tbody>
                ${rowsHtml}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    `;

    // Bind import box.json
    const importBtn = container.querySelector("#btn-import-box");
    const importInput = container.querySelector("#import-box-input");
    importBtn?.addEventListener("click", handleImportFile);
    importInput?.addEventListener("change", onFileSelected);

    // Bind debounced directory search
    const searchInput = container.querySelector("#events-search-input");
    if (searchInput instanceof HTMLInputElement) {
      if (activeSearch) {
        searchInput.focus();
        const pos = activeCaret ?? searchInput.value.length;
        searchInput.setSelectionRange(pos, pos);
      }
      searchInput.addEventListener("input", () => {
        searchQuery = searchInput.value;
        if (searchTimer !== null) {
          globalThis.clearTimeout(searchTimer);
        }
        searchTimer = globalThis.setTimeout(() => {
          searchTimer = null;
          render();
        }, EVENTS_SEARCH_DEBOUNCE_MS);
      });
    }

    // Bind category tabs + arrow keyboard navigation
    const tabs = [...container.querySelectorAll("[data-category-tab]")];
    for (const tab of tabs) {
      tab.addEventListener("click", () => {
        const cat = tab.getAttribute("data-category-tab") ?? "All";
        selectCategory(cat);
      });
      tab.addEventListener("keydown", (event) => {
        const ke = /** @type {KeyboardEvent} */ (event);
        const idx = tabs.indexOf(tab);
        let nextIdx = -1;
        if (ke.key === "ArrowRight") {
          nextIdx = (idx + 1) % tabs.length;
        } else if (ke.key === "ArrowLeft") {
          nextIdx = (idx - 1 + tabs.length) % tabs.length;
        } else if (ke.key === "Home") {
          nextIdx = 0;
        } else if (ke.key === "End") {
          nextIdx = tabs.length - 1;
        }
        if (nextIdx >= 0) {
          ke.preventDefault();
          const nextTab = tabs[nextIdx];
          const nextCat = nextTab.getAttribute("data-category-tab") ?? "All";
          selectCategory(nextCat);
          const refreshed = container.querySelector(`[data-category-tab="${CSS.escape(nextCat)}"]`);
          if (refreshed instanceof HTMLElement) {
            refreshed.focus();
          }
        }
      });
    }

    // Bind Spotlight CTAs
    container.querySelector("[data-pick-missions]")?.addEventListener("click", (e) => {
      const id = e.currentTarget instanceof HTMLElement ? e.currentTarget.dataset.pickMissions : null;
      if (id) {
        store.navigate("missions", id);
      }
    });
    container.querySelector("[data-solve-spotlight]")?.addEventListener("click", (e) => {
      const id = e.currentTarget instanceof HTMLElement ? e.currentTarget.dataset.solveSpotlight : null;
      if (id) {
        store.navigate("solver", id);
      }
    });

    // Bind Table Row click & Enter/Space
    for (const row of container.querySelectorAll(".events-row[data-event-id]")) {
      const id = row.getAttribute("data-event-id");
      if (!id) {
        continue;
      }
      row.addEventListener("click", (e) => {
        const target = e.target;
        if (target instanceof HTMLElement && target.closest("a[data-solve-id]")) {
          e.preventDefault();
        }
        store.navigate("solver", id);
      });
      row.addEventListener("keydown", (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === "Enter" || ke.key === " ") {
          ke.preventDefault();
          store.navigate("solver", id);
        }
      });
    }
  }

  return { render };
}
