/**
 * Dokkan Scouter — 3 Web Glass Modals (#web-modal) & Command Palette (⌘K)
 *   Modal 01: Boss & Playbook (max-width: 580px) -> ./modal_boss.js
 *   Modal 02: Share Build & Local JSON (max-width: 580px)
 *   Modal 03: Event Missions & Bundles (max-width: 620px)
 * Uses native <dialog closedby="any"> with progressive fallback for light dismiss.
 */

import {
  countDragonStones,
  getSelectedMissionIds,
  resolveMissionEvent,
  setSelectedMissionIds,
} from "./missions.js";
import { elementClass, escapeHtml, renderBossPlaybookModal } from "./modal_boss.js";
import { getOfficialFrameUrls, toCachedAssetUrl } from "./store.js";

/**
 * Installs click backdrop light-dismiss fallback when `closedby` is unsupported.
 * @param {HTMLDialogElement} dialog
 */
function ensureLightDismissFallback(dialog) {
  if ("closedBy" in HTMLDialogElement.prototype) {
    return;
  }
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) {
      return;
    }
    const rect = dialog.getBoundingClientRect();
    const isDialogContent =
      rect.top <= event.clientY &&
      event.clientY <= rect.top + rect.height &&
      rect.left <= event.clientX &&
      event.clientX <= rect.left + rect.width;
    if (isDialogContent) {
      return;
    }
    dialog.close();
  });
}

/**
 * Initializes the 3 Web Glass modals and the global ⌘K Command Palette.
 * @param {import("./store.js").ScouterStore} store
 */
export function initModals(store) {
  let dialog = document.getElementById("web-modal");
  if (!(dialog instanceof HTMLDialogElement)) {
    dialog = document.createElement("dialog");
    dialog.id = "web-modal";
    dialog.className = "v6-modal";
    dialog.setAttribute("closedby", "any");
    dialog.setAttribute("aria-labelledby", "web-modal-title");
    document.body.append(dialog);
  }
  ensureLightDismissFallback(dialog);

  dialog.addEventListener("close", () => {
    dialog.returnValue = "";
  });

  /** @type {Map<string, { missions: Array<Record<string, unknown>>, bundles: Array<Record<string, unknown>> }>} */
  const missionsCache = new Map();
  let activeMissionsRequestId = 0;

  function closeModal() {
    if (dialog.open) {
      dialog.close();
    }
  }

  /** @param {"580" | "620"} size */
  function openDialogWithSize(size) {
    dialog.dataset.modalSize = size;
    if (!dialog.open) {
      dialog.showModal();
      dialog.scrollTop = 0;
      globalThis.requestAnimationFrame?.(() => {
        dialog.scrollTop = 0;
      });
    }
  }

  const modalCtx = { dialog, store, closeModal, openDialogWithSize };

  /** @param {Record<string, unknown>} event */
  function openBossPlaybook(event) {
    renderBossPlaybookModal(modalCtx, event);
  }

  /**
   * @param {string} shareUrl
   */
  function renderShareImportModal(shareUrl) {
    const ownedCount =
      store.box.ownedIds.length > 0
        ? store.box.ownedIds.length
        : Math.max(0, store.cards.length - store.box.excludedIds.length);
    const resolvedUrl =
      shareUrl ||
      store.buildShareUrl({
        eventId: store.route.eventId ?? store.events[0]?.id ?? "",
        ownedCount,
      });

    dialog.innerHTML = `
      <div class="v6-modal-inner">
        <div class="v6-modal-header">
          <div class="v6-modal-title-group">
            <span class="missions-eyebrow">Share &amp; Local Storage</span>
            <h1 id="web-modal-title" class="v6-modal-title">Share Build &amp; Local JSON</h1>
            <p class="v6-modal-subtitle">Copy a shareable link or drop your exported box.json.</p>
          </div>
          <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">✕</button>
        </div>

        <div class="share-box">
          <span class="inspector-section-label">Shareable URL</span>
          <div class="share-input-row">
            <input type="text" class="share-url-mono" id="modal-share-url" readonly value="${escapeHtml(resolvedUrl)}" aria-label="Shareable URL" />
            <button type="button" class="btn-primary" id="modal-copy-url">Copy</button>
          </div>
        </div>

        <label class="dropzone" id="json-dropzone" for="modal-box-file">
          <input type="file" id="modal-box-file" accept=".json,application/json" hidden />
          <span class="dropzone-title">Drop box.json here or click to browse</span>
          <span class="dropzone-sub">Parsed 100% locally — nothing leaves your device.</span>
          <span class="dropzone-status" id="dropzone-status" aria-live="polite"></span>
        </label>

        <div class="v6-modal-footer is-spread">
          <button type="button" class="btn-ghost" id="modal-download-template">Download Template JSON</button>
          <button type="button" class="btn-primary" data-modal-close>Done</button>
        </div>
      </div>
    `;

    for (const closeBtn of dialog.querySelectorAll("[data-modal-close]")) {
      closeBtn.addEventListener("click", closeModal);
    }

    const copyBtn = dialog.querySelector("#modal-copy-url");
    const urlInput = dialog.querySelector("#modal-share-url");
    copyBtn?.addEventListener("click", async () => {
      if (!(urlInput instanceof HTMLInputElement)) return;
      try {
        await navigator.clipboard.writeText(urlInput.value);
        copyBtn.textContent = "Copied!";
        globalThis.setTimeout(() => {
          copyBtn.textContent = "Copy";
        }, 1800);
      } catch {
        urlInput.select();
      }
    });

    const statusEl = dialog.querySelector("#dropzone-status");
    /** @param {File} file */
    const ingestFile = async (file) => {
      if (!statusEl) return;
      try {
        const text = await file.text();
        const box = store.importBoxJson(text);
        statusEl.classList.remove("is-error");
        statusEl.textContent = `Imported ${box.ownedIds.length} owned · ${box.excludedIds.length} excluded units.`;
      } catch (err) {
        statusEl.classList.add("is-error");
        statusEl.textContent = `Invalid JSON: ${err instanceof Error ? err.message : "Parse error"}`;
      }
    };

    const fileInput = dialog.querySelector("#modal-box-file");
    fileInput?.addEventListener("change", () => {
      if (fileInput instanceof HTMLInputElement && fileInput.files?.[0]) {
        ingestFile(fileInput.files[0]);
      }
    });

    const dropzone = dialog.querySelector("#json-dropzone");
    if (dropzone) {
      dropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        dropzone.classList.add("is-dragover");
      });
      dropzone.addEventListener("dragleave", () => {
        dropzone.classList.remove("is-dragover");
      });
      dropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropzone.classList.remove("is-dragover");
        const de = /** @type {DragEvent} */ (e);
        const file = de.dataTransfer?.files?.[0];
        if (file) ingestFile(file);
      });
    }

    dialog.querySelector("#modal-download-template")?.addEventListener("click", () => {
      const template = {
        ownedIds: store.cards.slice(0, 6).map((c) => Number(c.id)),
        excludedIds: [],
        potentialMap: {},
      };
      const blob = new Blob([JSON.stringify(template, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "box_template.json";
      document.body.append(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    });

    openDialogWithSize("580");
  }

  /**
   * @param {string | null | undefined} eventId
   * @param {number} [stageNum]
   * @param {string} [stageName]
   */
  function renderMissionsModal(eventId, stageNum = 0, stageName = "") {
    const event = resolveMissionEvent(store, eventId);
    if (!event) return;
    const evId = String(event.id);
    const activeStageLabel = stageName || String(event.stage ?? "Stage 1");
    const cacheKey = `${evId}:${stageNum || 0}`;
    const cached = missionsCache.get(cacheKey) ?? null;
    let requestId = activeMissionsRequestId;
    /** @type {Array<Record<string, unknown>> | null} */
    let pyMissions = cached ? cached.missions : null;
    /** @type {Array<Record<string, unknown>> | null} */
    let pyBundles = cached ? cached.bundles : null;
    let isLoading = !cached;
    /** @type {string | null} */
    let missionsError = null;
    /** @type {Set<string>} */
    let draftSelectedIds = new Set(getSelectedMissionIds(event));

    /** @param {Array<Record<string, unknown>>} list */
    const filterStaticByStage = (list) => {
      if (!stageNum || stageNum <= 0) return list;
      const stageRe = /\bstage\s+(\d+)\b/i;
      const matched = list.filter((m) => {
        const text = `${String(m?.label ?? "")} ${String(m?.requirement ?? "")}`;
        const hit = text.match(stageRe);
        if (!hit) return true;
        return Number(hit[1]) === stageNum;
      });
      return matched.length > 0 ? matched : list;
    };

    /** @param {string} rewardText */
    const formatShortReward = (rewardText) => {
      const m = String(rewardText ?? "").match(/(\d+)\s*Dragon Stone/i);
      if (m) return `+${m[1]} DS`;
      const trimmed = String(rewardText ?? "").trim();
      return trimmed.length > 14 ? `${trimmed.slice(0, 12)}…` : trimmed || "—";
    };

    const draw = () => {
      const rawStatic = Array.isArray(event.missions) ? event.missions : [];
      const missions = pyMissions ?? filterStaticByStage(rawStatic);
      const visibleIds = new Set(missions.map((m) => String(m?.id ?? "")));
      const rawBundles = pyBundles ?? (Array.isArray(event.bundles) ? event.bundles : []);
      const bundles = pyBundles
        ? rawBundles
        : rawBundles
            .map((b) => ({
              ...b,
              mission_ids: (Array.isArray(b?.mission_ids) ? b.mission_ids.map(String) : []).filter(
                (id) => visibleIds.has(id),
              ),
            }))
            .filter((b) => b.mission_ids.length > 0);
      const selectedIds = draftSelectedIds;
      const selectedMissions = missions.filter((m) => selectedIds.has(String(m?.id ?? "")));
      const totalStones = countDragonStones(selectedMissions);

      /** @type {Map<string, string>} */
      const missionBundleTag = new Map();
      bundles.forEach((b, idx) => {
        const tag = `Bundle ${String.fromCharCode(65 + (idx % 26))}`;
        const ids = Array.isArray(b?.mission_ids) ? b.mission_ids.map(String) : [];
        for (const mid of ids) {
          if (!missionBundleTag.has(mid)) missionBundleTag.set(mid, tag);
        }
      });

      const bundlePillsHtml =
        bundles.length > 0
          ? bundles
              .map((bundle) => {
                const bId = String(bundle?.id ?? "");
                const bIds = Array.isArray(bundle?.mission_ids)
                  ? bundle.mission_ids.map(String)
                  : [];
                const isActive =
                  bIds.length > 0 &&
                  bIds.length === selectedIds.size &&
                  bIds.every((id) => selectedIds.has(id));
                const label = String(bundle?.label ?? bId);
                return `
                  <button
                    type="button"
                    class="v6-bundle-pill ${isActive ? "is-active" : ""}"
                    data-pick-bundle="${escapeHtml(bId)}"
                    aria-pressed="${isActive ? "true" : "false"}"
                  >
                    <span class="v6-bundle-dot" aria-hidden="true"></span>
                    <span>${escapeHtml(label)} (${bIds.length})</span>
                  </button>
                `;
              })
              .join("")
          : `<span class="v6-modal-subtitle">No pre-computed bundles for this stage.</span>`;

      const rowsHtml = isLoading
        ? `<div class="v6-mission-empty">Loading stage missions…</div>`
        : missions.length > 0
          ? missions
              .map((mission) => {
                const mId = String(mission?.id ?? "");
                const checked = selectedIds.has(mId);
                const label = String(mission?.label || mission?.requirement || mId);
                const bTag = missionBundleTag.get(mId);
                const rawReward = String(mission?.reward ?? "").trim();
                const rewardShort = rawReward ? formatShortReward(rawReward) : "";
                return `
                  <label class="v6-mission-row ${checked ? "is-checked" : ""}">
                    <span class="v6-mission-left">
                      <input type="checkbox" class="v6-mission-input" data-mission-check="${escapeHtml(mId)}" ${checked ? "checked" : ""} />
                      <span class="v6-mission-box" aria-hidden="true">
                        <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 6.5 4.8 9.2 10 3"/></svg>
                      </span>
                      <span class="v6-mission-title">${escapeHtml(label)}</span>
                    </span>
                    ${
                      bTag || rewardShort
                        ? `<span class="v6-mission-right">
                      ${bTag ? `<span class="v6-mission-btag">${escapeHtml(bTag)}</span>` : ""}
                      ${rewardShort ? `<span class="v6-mission-reward">${escapeHtml(rewardShort)}</span>` : ""}
                    </span>`
                        : ""
                    }
                  </label>
                `;
              })
              .join("")
          : `<div class="v6-mission-empty">${stageNum > 0 ? `No restricted missions for ${escapeHtml(activeStageLabel)}.` : "No missions registered for this event."}</div>`;

      const subtitleCount = isLoading
        ? "Loading…"
        : `${missions.length} active mission${missions.length === 1 ? "" : "s"}`;

      const errorBannerHtml = missionsError
        ? `<div class="v6-missions-error" role="alert">
            <span class="v6-missions-error-text">${escapeHtml(missionsError)}</span>
            <button type="button" class="v6-btn-retry-missions" id="modal-retry-missions">Retry</button>
          </div>`
        : "";

      dialog.innerHTML = `
        <div class="v6-modal-inner v6-missions-modal">
          <div class="v6-modal-header">
            <div class="v6-modal-title-group">
              <h1 id="web-modal-title" class="v6-modal-title">Stage Missions &amp; Bundles</h1>
              <p class="v6-missions-sub">${escapeHtml(event.name)} · ${escapeHtml(activeStageLabel)} · ${subtitleCount}</p>
            </div>
            <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 2l8 8M10 2L2 10"/></svg>
            </button>
          </div>

          ${errorBannerHtml}

          ${
            isLoading
              ? ""
              : `<div class="v6-missions-section">
            <span class="v6-missions-eyebrow">RECOMMENDED 1-CLICK BUNDLES</span>
            <div class="v6-bundle-pills">${bundlePillsHtml}</div>
          </div>`
          }

          <div class="v6-missions-section">
            <div class="v6-checklist-head">
              <span class="v6-missions-eyebrow">INDIVIDUAL MISSIONS</span>
              <span class="v6-checklist-count">${selectedMissions.length} selected${totalStones > 0 ? ` · +${totalStones} DS` : ""}</span>
            </div>
            <div class="v6-missions-table">
              ${rowsHtml}
            </div>
          </div>

          <div class="v6-unit-footer">
            <button type="button" class="v6-btn-clear-missions" id="modal-clear-missions">Free Run (Clear)</button>
            <button type="button" class="v6-btn-partners" id="modal-solve-missions">
              Apply &amp; Re-Solve (${selectedMissions.length}) →
            </button>
          </div>
        </div>
      `;

      for (const closeBtn of dialog.querySelectorAll("[data-modal-close]")) {
        closeBtn.addEventListener("click", closeModal);
      }

      for (const cb of dialog.querySelectorAll("[data-mission-check]")) {
        cb.addEventListener("change", () => {
          if (!(cb instanceof HTMLInputElement)) return;
          const mId = cb.dataset.missionCheck;
          if (!mId) return;
          if (cb.checked) draftSelectedIds.add(mId);
          else draftSelectedIds.delete(mId);
          draw();
        });
      }

      for (const btn of dialog.querySelectorAll("[data-pick-bundle]")) {
        btn.addEventListener("click", () => {
          const bId = btn.getAttribute("data-pick-bundle");
          const bundle = bundles.find((b) => String(b?.id ?? "") === bId);
          if (bundle && Array.isArray(bundle.mission_ids)) {
            draftSelectedIds = new Set(bundle.mission_ids.map(String));
            draw();
          }
        });
      }

      dialog.querySelector("#modal-retry-missions")?.addEventListener("click", () => {
        missionsError = null;
        isLoading = true;
        draw();
        loadLiveMissions();
      });

      dialog.querySelector("#modal-clear-missions")?.addEventListener("click", () => {
        draftSelectedIds = new Set();
        setSelectedMissionIds(evId, []);
        draw();
      });

      dialog.querySelector("#modal-solve-missions")?.addEventListener("click", () => {
        setSelectedMissionIds(evId, draftSelectedIds);
        closeModal();
        store.navigate("solver", evId);
      });
    };

    const loadLiveMissions = () => {
      requestId = ++activeMissionsRequestId;
      const currentRequestId = requestId;
      // Load live Python MissionBundler batches once per (event, stage) without flashing stale static rows
      const q = new URLSearchParams({
        eventId: evId,
        eventName: String(event.name ?? ""),
        stageNum: String(stageNum || 0),
      });
      fetch(`/api/missions?${q.toString()}`)
        .then(async (res) => {
          let data = null;
          try {
            data = await res.json();
          } catch {
            data = null;
          }
          if (!res.ok) {
            const msg =
              data && typeof data.error === "string" && data.error.trim()
                ? data.error.trim()
                : `Failed to load live missions (HTTP ${res.status}).`;
            throw new Error(msg);
          }
          if (!data || data.ok !== true || !Array.isArray(data.missions)) {
            const msg =
              data && typeof data.error === "string" && data.error.trim()
                ? data.error.trim()
                : "Failed to load live missions.";
            throw new Error(msg);
          }
          return data;
        })
        .then((data) => {
          if (currentRequestId !== activeMissionsRequestId) return;
          isLoading = false;
          missionsError = null;
          if (data.missions.length === 0 && stageNum > 0) {
            pyMissions = [];
            pyBundles = [];
          } else if (data.missions.length > 0) {
            pyMissions = data.missions.map((m) => ({
              id: String(m.id),
              label: String(m.name || m.description || `Mission ${m.id}`),
              requirement: String(m.description || ""),
              reward: "",
            }));
            pyBundles = Array.isArray(data.batches)
              ? data.batches.map((b) => ({
                  id: `py_batch_${b.index}`,
                  label: String(b.summary || `Bundle ${b.index}`),
                  mission_ids: Array.isArray(b.mission_ids) ? b.mission_ids.map(String) : [],
                }))
              : [];
          }
          if (pyMissions !== null && pyBundles !== null) {
            missionsCache.set(cacheKey, { missions: pyMissions, bundles: pyBundles });
          }
          if (dialog.open) draw();
        })
        .catch((err) => {
          if (currentRequestId !== activeMissionsRequestId) return;
          isLoading = false;
          missionsError =
            err instanceof Error && err.message
              ? err.message
              : "Failed to load live missions.";
          if (dialog.open) draw();
        });
    };

    draw();
    openDialogWithSize("680");

    if (cached) return;
    loadLiveMissions();
  }

  // Intercept scouter:modal CustomEvents from solver.js, box.js, and events
  globalThis.addEventListener("scouter:modal", (e) => {
    const ce = /** @type {CustomEvent<Record<string, unknown>>} */ (e);
    const type = String(ce.detail?.modalType ?? "");
    if (type === "boss-playbook" && ce.detail?.event) {
      e.preventDefault();
      openBossPlaybook(/** @type {Record<string, unknown>} */ (ce.detail.event));
    } else if (type === "share-url") {
      e.preventDefault();
      renderShareImportModal(String(ce.detail?.shareUrl ?? ""));
    } else if (type === "missions") {
      e.preventDefault();
      renderMissionsModal(
        ce.detail?.eventId ? String(ce.detail.eventId) : null,
        Number(ce.detail?.stageNum ?? 0) || 0,
        String(ce.detail?.stageName ?? ""),
      );
    }
  });

  // =====================================================================
  // Command Palette (⌘K)
  // =====================================================================
  let cmdk = document.getElementById("command-palette");
  if (!(cmdk instanceof HTMLDialogElement)) {
    cmdk = document.createElement("dialog");
    cmdk.id = "command-palette";
    cmdk.className = "v6-modal v6-cmdk";
    cmdk.setAttribute("closedby", "any");
    cmdk.setAttribute("aria-label", "Quick search events and units");
    document.body.append(cmdk);
  }
  ensureLightDismissFallback(cmdk);

  function openCommandPalette() {
    let q = "";
    let activeIdx = 0;

    const CMDK_EVENTS_LIMIT = 12;
    const CMDK_UNITS_DEFAULT = 24;

    /** @returns {{ items: Array<{ kind: "event" | "unit", title: string, sub: string, badge: string, id: string | number, payload: Record<string, unknown> }>, totalEvents: number, totalUnits: number }} */
    const getItems = () => {
      const needle = q.trim().toLowerCase();
      const matchedEvents = store.events.filter((ev) => {
        if (!needle) return true;
        const id = String(ev.id ?? "");
        const haystack =
          store.eventSearchMap.get(id) ??
          `${String(ev.name ?? "")} ${String(ev.stage ?? "")} ${String(ev.category ?? "")}`.toLowerCase();
        return haystack.includes(needle);
      });

      const evItems = matchedEvents.slice(0, CMDK_EVENTS_LIMIT).map((ev) => ({
        kind: /** @type {const} */ ("event"),
        title: String(ev.name ?? ""),
        sub: String(ev.stage ?? ""),
        badge: String(ev.category ?? "Event"),
        id: String(ev.id ?? ""),
        payload: ev,
      }));

      const matchedUnits = store.cards.filter((c) => {
        if (!needle) return true;
        const id = Number(c.id);
        const haystack =
          store.cardSearchMap.get(id) ??
          `${String(c.name ?? "")} ${String(c.subname ?? "")}`.toLowerCase();
        return haystack.includes(needle);
      });

      const unitLimit = needle ? matchedUnits.length : CMDK_UNITS_DEFAULT;
      const unitItems = matchedUnits.slice(0, unitLimit).map((c) => ({
        kind: /** @type {const} */ ("unit"),
        title: String(c.name ?? ""),
        sub: String(c.subname ?? ""),
        badge: `${String(c.element ?? "")} ${String(c.rarity ?? "")}`,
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
      if (item.kind === "event") {
        store.navigate("solver", String(item.id));
      } else {
        const unitId = Number(item.id);
        if (Number.isFinite(unitId) && unitId > 0) {
          globalThis.open?.(`https://www.dokkandb.com/cards/${unitId}`, "_blank", "noopener,noreferrer");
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

    const input = cmdk.querySelector("#cmdk-search");
    const resultsEl = cmdk.querySelector("#cmdk-results");

    const drawResults = () => {
      if (!resultsEl) return;
      const { items, totalEvents, totalUnits } = getItems();
      if (activeIdx >= items.length) activeIdx = Math.max(0, items.length - 1);

      if (items.length === 0) {
        resultsEl.innerHTML = `<div class="cmdk-empty">No matching events or units.</div>`;
        return;
      }

      const evItems = items.filter((i) => i.kind === "event");
      const unitItems = items.filter((i) => i.kind === "unit");
      let idx = 0;

      const rowHtml = (item) => {
        const myIdx = idx++;
        const bannerUrl = String(item.payload?.banner_url ?? "");
        const thumbHtml = bannerUrl
          ? `<span class="cmdk-thumb is-event"><img src="${escapeHtml(bannerUrl)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.parentElement.classList.add('is-fallback');this.remove()" /></span>`
          : `<span class="cmdk-thumb is-event is-fallback" aria-hidden="true"></span>`;
        const badgeHtml = `<span class="badge-cat" data-category="${escapeHtml(item.badge)}">${escapeHtml(item.badge)}</span>`;
        return `
          <button
            type="button"
            class="cmdk-item ${myIdx === activeIdx ? "is-active" : ""}"
            data-cmdk-idx="${myIdx}"
            role="option"
            aria-selected="${myIdx === activeIdx ? "true" : "false"}"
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
        const myIdx = idx++;
        const el = String(item.payload?.element ?? "").toUpperCase();
        const cardClass = String(item.payload?.card_class ?? "Super");
        const rarity = String(item.payload?.rarity ?? "UR").toUpperCase();
        const isSeza = Boolean(item.payload?.is_seza);
        const isEza = !isSeza && Boolean(item.payload?.is_eza);
        const rawThumb = String(item.payload?.thumb_url ?? item.payload?.art_url ?? "");
        const thumbUrl = toCachedAssetUrl(rawThumb);
        const frameUrls = getOfficialFrameUrls(el, cardClass, rarity);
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
        return `
          <button
            type="button"
            class="char-tile cmdk-unit-tile ${isSeza ? "is-seza" : ""} ${myIdx === activeIdx ? "is-active" : ""}"
            data-el="${escapeHtml(el)}"
            data-cmdk-idx="${myIdx}"
            role="option"
            aria-selected="${myIdx === activeIdx ? "true" : "false"}"
            aria-label="${escapeHtml(item.title)}"
            title="${escapeHtml(item.title)}${item.sub ? ` — ${escapeHtml(item.sub)}` : ""}"
          >
            <div class="char-tile-icon" aria-hidden="true">
              ${frameUrls ? `<img class="char-tile-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="126" height="126" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />` : ""}
              ${sezaEffect}
              ${lrLightning}
              ${thumbUrl ? `<img class="char-tile-art" src="${escapeHtml(thumbUrl)}" alt="" width="158" height="158" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />` : ""}
              ${
                frameUrls
                  ? `<img class="char-tile-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="88" height="88" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                     <img class="char-tile-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="54" height="54" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ""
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
        ${evItems.length ? `<div class="cmdk-group-label">${evLabel}</div>${evItems.map(rowHtml).join("")}` : ""}
        ${unitItems.length ? `<div class="cmdk-group-label">${unitLabel}</div><div class="cmdk-unit-grid">${unitItems.map(unitTileHtml).join("")}</div>` : ""}
      `;

      for (const btn of resultsEl.querySelectorAll("[data-cmdk-idx]")) {
        btn.addEventListener("click", () => {
          const i = Number(btn.getAttribute("data-cmdk-idx"));
          if (items[i]) activate(items[i]);
        });
      }
    };

    input?.addEventListener("input", () => {
      if (input instanceof HTMLInputElement) {
        q = input.value;
        activeIdx = 0;
        drawResults();
      }
    });

    input?.addEventListener("keydown", (e) => {
      const ke = /** @type {KeyboardEvent} */ (e);
      const { items } = getItems();
      if (ke.key === "ArrowDown") {
        ke.preventDefault();
        activeIdx = Math.min(items.length - 1, activeIdx + 1);
        drawResults();
      } else if (ke.key === "ArrowUp") {
        ke.preventDefault();
        activeIdx = Math.max(0, activeIdx - 1);
        drawResults();
      } else if (ke.key === "Enter" && items[activeIdx]) {
        ke.preventDefault();
        activate(items[activeIdx]);
      }
    });

    drawResults();
    if (!cmdk.open) cmdk.showModal();
    if (input instanceof HTMLInputElement) input.focus();
  }

  const plat = String(
    navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || "",
  ).toLowerCase();
  const isMac = plat.includes("mac") || plat.includes("iphone") || plat.includes("ipad");
  document.querySelectorAll(".search-kbd .kbd-sym").forEach((el) => {
    el.textContent = isMac ? "⌘" : "Ctrl";
    el.classList.toggle("is-text", !isMac);
  });

  document.getElementById("search-trigger")?.addEventListener("click", openCommandPalette);
  globalThis.addEventListener("keydown", (e) => {
    const ke = /** @type {KeyboardEvent} */ (e);
    if ((ke.metaKey || ke.ctrlKey) && ke.key.toLowerCase() === "k") {
      ke.preventDefault();
      if (cmdk.open) cmdk.close();
      else openCommandPalette();
    }
  });

  return {
    openBossPlaybook,
    openShareImport: renderShareImportModal,
    openMissions: renderMissionsModal,
    openCommandPalette,
  };
}
