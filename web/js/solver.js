/**
 * Dokkan Scouter — View 02 · Solver (#view-solver)
 * Client-side constraint solver filtering cards.json by pool (My Box / BiS / F2P),
 * active mission category requirements, and excluded units. Builds 2 synergistic
 * rotations + 3 floaters (with Friend Lead badge).
 */

import { getSelectedMissionIds, setSelectedMissionIds, subscribeMissions } from "./missions.js";
import { getOfficialFrameUrls, toCachedAssetUrl } from "./store.js";

const POOLS = [
  { id: "lazy", label: "Lazy" },
  { id: "bis", label: "BiS" },
  { id: "box", label: "My Box" },
];

const MAX_RANKED_CANDIDATES = 60;
const MAX_SLOT1_CANDIDATES = 24;
const SOLVE_TIMEOUT_MS = 15_000;
const HIPO_OPTIONS = [55, 69, 79, 90, 100];

/** @param {number} current */
function nextHipoValue(current) {
  const idx = HIPO_OPTIONS.indexOf(current);
  return idx === -1 ? HIPO_OPTIONS[0] : HIPO_OPTIONS[(idx + 1) % HIPO_OPTIONS.length];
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

/** @param {number} num */
function formatDef(num) {
  if (!Number.isFinite(num) || num <= 0) {
    return "—";
  }
  if (num >= 1_000_000) {
    return `${(num / 1_000_000).toFixed(2)}M`;
  }
  if (num >= 1_000) {
    return `${Math.round(num / 1_000)}K`;
  }
  return String(Math.round(num));
}

/**
 * Counts shared links between two card objects.
 * @param {Record<string, unknown> | null | undefined} a
 * @param {Record<string, unknown> | null | undefined} b
 */
function countSharedLinks(a, b) {
  if (!a || !b) {
    return 0;
  }
  const linksA = new Set(Array.isArray(a.links) ? a.links.map(String) : []);
  const linksB = Array.isArray(b.links) ? b.links.map(String) : [];
  let shared = 0;
  for (const link of linksB) {
    if (linksA.has(link)) {
      shared += 1;
    }
  }
  return Math.min(7, shared);
}

/**
 * Checks whether a card reads like a strong Slot 1 anchor.
 * @param {Record<string, unknown>} card
 */
function slot1Fitness(card) {
  const tags = Array.isArray(card.kit_tags) ? card.kit_tags.map((t) => String(t).toLowerCase()) : [];
  let bonus = 0;
  if (tags.some((t) => t.includes("slot 1"))) bonus += 240_000;
  if (tags.some((t) => t.includes("guard"))) bonus += 180_000;
  if (tags.some((t) => t.includes("dr "))) bonus += 160_000;
  return Number(card.slot1_def ?? 0) + bonus;
}

/**
 * Extracts category restriction string from an event's missions if present.
 * @param {Record<string, unknown>} event
 * @param {Set<string>} activeMissionIds
 * @returns {string | null}
 */
function extractRequiredCategory(event, activeMissionIds) {
  const missions = Array.isArray(event?.missions) ? event.missions : [];
  for (const mission of missions) {
    const id = String(mission?.id ?? "");
    if (!activeMissionIds.has(id)) {
      continue;
    }
    const req = String(mission?.requirement ?? "");
    const match = req.match(/Clear with 6 (.+?) allies/i);
    if (match && match[1]) {
      return match[1].trim();
    }
  }
  return null;
}

/** @param {string} element */
function elementClass(element) {
  const normalized = String(element ?? "").toLowerCase();
  if (["agl", "teq", "int", "str", "phy"].includes(normalized)) {
    return `el-${normalized}`;
  }
  return "";
}

/**
 * Builds a complete team from eligible cards.
 * Uses bounded top-candidate slices + pre-indexed link Sets to stay well under 50ms on 1,000+ cards.
 * @param {Array<Record<string, unknown>>} eligible
 * @param {import("./store.js").ScouterStore} store
 */
function solveTeam(eligible, store) {
  if (eligible.length === 0) {
    return null;
  }

  const ranked = [...eligible].sort((a, b) => {
    const scoreDiff = Number(b.score ?? 0) - Number(a.score ?? 0);
    if (scoreDiff !== 0) return scoreDiff;
    const defDiff = Number(b.slot2_def ?? 0) - Number(a.slot2_def ?? 0);
    if (defDiff !== 0) return defDiff;
    return (a.is_art_variant ? 1 : 0) - (b.is_art_variant ? 1 : 0);
  });

  // Deduplicate art variants by canonical base ID, keeping the preferred (base) card first.
  /** @type {Set<number>} */
  const seenCanons = new Set();
  const dedupedRanked = ranked.filter((card) => {
    const cid = Number(card.id);
    const canon = Number(card.base_card_id ?? cid) || cid;
    if (seenCanons.has(canon)) return false;
    seenCanons.add(canon);
    return true;
  });

  // Pre-filter top candidate pool for fast O(1) synergy pairing
  const topCandidates = dedupedRanked.slice(0, MAX_RANKED_CANDIDATES);
  const slot1Pool = [...topCandidates]
    .sort((a, b) => slot1Fitness(b) - slot1Fitness(a))
    .slice(0, MAX_SLOT1_CANDIDATES);

  const used = new Set();

  /** @param {Array<Record<string, unknown>>} list */
  const pickBest = (list) => {
    for (const card of list) {
      if (!used.has(Number(card.id))) {
        used.add(Number(card.id));
        return card;
      }
    }
    return null;
  };

  // Pick 2 Slot 1 anchors
  const r1s1 = pickBest(slot1Pool) ?? dedupedRanked[0];
  const r2s1 = pickBest(slot1Pool) ?? r1s1;

  // Pick Slot 2 partners maximizing shared links + slot2_def from top candidates
  /** @param {Record<string, unknown>} anchor */
  const pickPartner = (anchor) => {
    /** @type {Record<string, unknown> | null} */
    let best = null;
    let bestLinks = -1;
    let bestDef = -1;
    for (const cand of topCandidates) {
      if (used.has(Number(cand.id))) continue;
      const links = store.countSharedLinks(cand, anchor);
      const defVal = Number(cand.slot2_def ?? 0);
      if (links > bestLinks || (links === bestLinks && defVal > bestDef)) {
        best = cand;
        bestLinks = links;
        bestDef = defVal;
      }
    }
    if (best) {
      used.add(Number(best.id));
      return best;
    }
    return anchor;
  };

  const r1s2 = pickPartner(r1s1);
  const r2s2 = pickPartner(r2s1);

  // Pick 2 own floaters + 1 Friend Lead (copy of best leader/anchor)
  const f1 = pickBest(topCandidates) ?? r1s1;
  const f2 = pickBest(topCandidates) ?? r2s1;
  const friendLead = dedupedRanked[0];

  const squad = [r1s1, r1s2, r2s1, r2s2, f1, f2, friendLead];

  return { squad };
}

/**
 * Computes live KPI metrics for the current 7-unit squad.
 * @param {Array<Record<string, unknown>>} squad
 * @param {Record<string, unknown> | null} event
 * @param {import("./store.js").ScouterStore} store
 */
function computeSquadMetrics(squad, event, store) {
  const [r1s1, r1s2, r2s1, r2s2, f1, f2, friend] = squad;
  const r1Links = store.countSharedLinks(r1s1, r1s2);
  const r2Links = store.countSharedLinks(r2s1, r2s2);
  const floaterLinks =
    (store.countSharedLinks(r1s2, f1) +
      store.countSharedLinks(r2s2, f2) +
      store.countSharedLinks(r1s2, friend)) /
    3;
  const avgLinks = (r1Links + r2Links + floaterLinks) / 3;

  const avgDef =
    squad.reduce((sum, card, idx) => {
      const defVal = idx === 0 || idx === 2 ? Number(card?.slot1_def ?? 0) : Number(card?.slot2_def ?? 0);
      return sum + defVal;
    }, 0) / Math.max(1, squad.length);

  const phases = Array.isArray(event?.phases) ? event.phases : [];
  const peakAtk = phases.reduce((m, p) => Math.max(m, Number(p?.atk ?? 0)), 1_200_000);
  const avgScore =
    squad.reduce((sum, c) => sum + Number(c?.score ?? 0), 0) / Math.max(1, squad.length);

  // Heuristic clear chance clamped to 45% - 99%
  const defRatio = Math.min(1.25, avgDef / Math.max(800_000, peakAtk));
  const rawClear = Math.round(avgScore * 0.58 + defRatio * 24 + avgLinks * 2.8);
  const clearPct = Math.max(45, Math.min(99, rawClear));

  return {
    r1Links,
    r2Links,
    avgLinks,
    avgDef,
    clearPct,
  };
}

/**
 * Ensures a single reusable native <dialog> fallback exists on body.
 * @returns {HTMLDialogElement}
 */
function ensureDialog() {
  let dialog = document.getElementById("scouter-fallback-dialog");
  if (!(dialog instanceof HTMLDialogElement)) {
    dialog = document.createElement("dialog");
    dialog.id = "scouter-fallback-dialog";
    dialog.className = "scouter-dialog";
    dialog.addEventListener("click", (e) => {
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
function openModal(modalType, detail, renderFallbackHtml) {
  const ev = new CustomEvent("scouter:modal", {
    cancelable: true,
    detail: { modalType, ...detail },
  });
  const notCanceled = globalThis.dispatchEvent(ev);
  if (!notCanceled) {
    return;
  }
  const dialog = ensureDialog();
  dialog.innerHTML = renderFallbackHtml();
  dialog.querySelector("[data-close-dialog]")?.addEventListener("click", () => dialog.close());
  dialog.querySelector("[data-copy-share]")?.addEventListener("click", async (e) => {
    const input = dialog.querySelector("#share-url-field");
    if (input instanceof HTMLInputElement) {
      try {
        await navigator.clipboard.writeText(input.value);
        if (e.currentTarget instanceof HTMLElement) {
          e.currentTarget.textContent = "Copied!";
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
      activeSolveController.abort(new DOMException("Superseded by newer solve request", "AbortError"));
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
  let ignoreCategoryConstraint = false;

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

  /**
   * Normalizes a Python `pack_team_slot` item into our UI card shape.
   * @param {Record<string, unknown>} slot
   */
  function normalizePythonSlot(slot) {
    const cid = Number(slot?.card_id ?? slot?.id ?? 0);
    const localCard = store.getCardById(cid);
    const rawTags = Array.isArray(slot?.tags) ? slot.tags.map(String) : [];
    const localTags = Array.isArray(localCard?.kit_tags) ? localCard.kit_tags.map(String) : [];
    return {
      ...(localCard ?? {}),
      id: cid,
      name: String(slot?.name ?? localCard?.name ?? `Card #${cid}`),
      subname: String(slot?.subtitle ?? localCard?.subname ?? ""),
      element: String(slot?.card_type ?? localCard?.element ?? "").replace(/^(Super|Extreme)\s+/i, "").trim().toUpperCase(),
      rarity: String(slot?.rarity ?? localCard?.rarity ?? "UR"),
      thumb_url: String(slot?.thumb_url ?? localCard?.thumb_url ?? ""),
      art_url: String(slot?.art_url ?? localCard?.art_url ?? ""),
      score: Number(slot?.score ?? localCard?.score ?? 0),
      kit_tags: rawTags.length > 0 ? rawTags : localTags,
      links: Array.isArray(slot?.links) ? slot.links.map(String) : (localCard?.links ?? []),
      py_slot1_def: typeof slot?.slot1_def === "string" ? slot.slot1_def : null,
      py_slot2_def: typeof slot?.slot2_def === "string" ? slot.slot2_def : null,
      py_worst_sa: typeof slot?.worst_sa_dmg === "string" ? slot.worst_sa_dmg : null,
      py_potential: Number(slot?.potential_percent ?? 0) || null,
      is_friend: Boolean(slot?.is_friend || slot?.is_friend_leader || slot?.slot_badge === "Friend Lead"),
      is_leader: Boolean(slot?.is_leader || slot?.slot_badge === "Leader"),
      slot_badge: String(slot?.slot_badge ?? ""),
    };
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
    let didTimeout = false;
    /** @type {ReturnType<typeof setTimeout> | null} */
    let fallbackTimer = null;
    /** @type {AbortSignal} */
    let requestSignal = controller.signal;
    if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function" && typeof AbortSignal.any === "function") {
      requestSignal = AbortSignal.any([controller.signal, AbortSignal.timeout(SOLVE_TIMEOUT_MS)]);
    } else {
      fallbackTimer = globalThis.setTimeout(() => {
        didTimeout = true;
        controller.abort(new DOMException("Solver request timed out", "TimeoutError"));
      }, SOLVE_TIMEOUT_MS);
    }

    try {
      const res = await fetch("/api/solve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: requestSignal,
        body: JSON.stringify({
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
        }),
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
    } catch (err) {
      if (seq !== pythonSolveSeq) return;
      const errName = err && typeof err === "object" && "name" in err ? String(err.name) : "";
      if (didTimeout || errName === "TimeoutError") {
        lastPythonKey = key;
        pythonSolveResult = null;
        solverError = `Solver request timed out after ${Math.round(SOLVE_TIMEOUT_MS / 1000)}s. Click Retry Solve to try again.`;
        return;
      }
      if (controller.signal.aborted || errName === "AbortError") {
        // Navigation or newer request superseded this call — keep Python backend active.
        return;
      }
      pythonBackendAvailable = false;
      pythonSolveResult = null;
    } finally {
      if (fallbackTimer !== null) {
        globalThis.clearTimeout(fallbackTimer);
      }
      if (activeSolveController === controller) {
        activeSolveController = null;
      }
      if (seq === pythonSolveSeq) {
        isComputing = false;
        render(selectedEventId);
      }
    }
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
   * Filters store.cards based on active pool, exclusions, and optional category mission.
   * @param {Record<string, unknown>} event
   */
  function getEligibleCards(event) {
    const ownedSet = new Set(store.box.ownedIds.map(Number));
    const excludedSet = new Set(store.box.excludedIds.map(Number));
    const missionIds = getActiveMissionIds(event);
    const reqCat = ignoreCategoryConstraint ? null : extractRequiredCategory(event, missionIds);

    return store.cards.filter((card) => {
      const id = Number(card.id);
      if (excludedSet.has(id)) return false;
      if (activePool === "box" && ownedSet.size > 0 && !ownedSet.has(id)) return false;
      if (activePool === "box" && ownedSet.size === 0) return false;
      if (reqCat) {
        const cats = store.cardCategoriesMap.get(id);
        if (!cats || !cats.has(reqCat)) return false;
      }
      return true;
    });
  }

  /** @param {Record<string, unknown>} card */
  function inspectUnit(card) {
    const id = Number(card?.id);
    if (Number.isFinite(id) && id > 0) {
      globalThis.open?.(`https://www.dokkandb.com/cards/${id}`, "_blank", "noopener,noreferrer");
    }
  }

  /** @param {Record<string, unknown>} event */
  function openBossPlaybook(event) {
    const pyPhases =
      pythonSolveResult && Array.isArray(pythonSolveResult.phases) && pythonSolveResult.phases.length > 0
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
      "boss-playbook",
      { event: enrichedEvent },
      () => `
        <div class="dialog-inner">
          <div class="dialog-header">
            <div>
              <div class="missions-eyebrow" style="margin-bottom:4px;">BOSS & PLAYBOOK</div>
              <h2 class="dialog-title">${escapeHtml(event.name)}</h2>
              <div style="font-size:13px; color:var(--text-secondary);">${escapeHtml(event.stage ?? "")}</div>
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
                  <span class="badge-el ${elementClass(String(p.element ?? ""))}">${escapeHtml(p.element ?? "")}</span>
                </div>
                <div class="mono" style="font-size:12px; color:var(--text-secondary);">
                  HP ${formatDef(Number(p.hp ?? 0))} · ATK ${formatDef(Number(p.atk ?? 0))} · DEF ${formatDef(Number(p.def_stat ?? 0))}
                </div>
                <div class="dialog-chip-list" style="margin-top:8px;">
                  ${(Array.isArray(p.gimmicks) ? p.gimmicks : []).map((g) => `<span class="badge-cat" data-category="Red Zone">${escapeHtml(g)}</span>`).join("")}
                </div>
              </li>
            `,
              )
              .join("")}
          </ul>
        </div>
      `,
    );
  }

  /**
   * @param {Record<string, unknown>} event
   * @param {Array<Record<string, unknown>>} squad
   */
  function openShareModal(event, squad) {
    const shareUrl = store.buildShareUrl({
      eventId: event.id,
      pool: activePool,
      squadIds: squad.map((c) => c.id),
    });
    openModal(
      "share-url",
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
      `,
    );
  }

  /** @param {Record<string, unknown>} card */
  function thumbSrc(card) {
    if (typeof card.thumb_url === "string" && card.thumb_url) return card.thumb_url;
    if (typeof card.art_url === "string" && card.art_url) return card.art_url;
    return "";
  }

  /** @param {Record<string, unknown>} card */
  function artSrc(card) {
    if (typeof card.art_url === "string" && card.art_url) return card.art_url;
    return thumbSrc(card);
  }

  /** @param {Record<string, unknown>} card */
  function monogram(card) {
    const words = String(card.name ?? "?").trim().split(/\s+/);
    if (words.length >= 2) return `${words[0][0] ?? ""}${words[1][0] ?? ""}`.toUpperCase();
    return String(card.name ?? "?").slice(0, 2).toUpperCase();
  }

  /**
   * Renders a Figma v6 horizontal unit card (96x96 rotation card or 72x72 floater card).
   * @param {Record<string, unknown>} card
   * @param {string} roleLabel
   * @param {boolean} compact
   * @param {number} slotIdx
   */
  function renderUnitTile(card, roleLabel, compact, slotIdx) {
    const id = Number(card.id);
    const el = String(card.element ?? "").toUpperCase();
    const potPct = Number(
      store.box.potentialMap?.[String(id)] ?? 55,
    );
    const defVal = slotIdx === 0 || slotIdx === 2 ? Number(card.slot1_def ?? 0) : Number(card.slot2_def ?? 0);
    const defText =
      (slotIdx === 0 || slotIdx === 2 ? card.py_slot1_def : card.py_slot2_def) ||
      formatDef(defVal);
    const saText =
      (typeof card.py_worst_sa === "string" && card.py_worst_sa !== "-" ? `DMG ${card.py_worst_sa}` : `SA ${formatDef(Math.round(Number(card.slot2_def ?? defVal) * 1.9))}`);
    const tags = Array.isArray(card.kit_tags) && card.kit_tags.length > 0
      ? card.kit_tags.slice(0, compact ? 2 : 3).map(String).join(" · ")
      : `${el} · ${String(card.rarity ?? "UR")}`;
    const url = toCachedAssetUrl(thumbSrc(card));
    const rarity = String(card.rarity ?? "UR").toUpperCase();
    const cardClass = String(card.card_class ?? "Super");
    const frameUrls = getOfficialFrameUrls(el, cardClass, rarity);
    const displayName = String(card.name ?? "");
    const isLeader = Boolean(card.is_leader);
    const isFriend = Boolean(card.is_friend);
    const isVariant = Boolean(card.is_art_variant);
    const hasAltVariants =
      !isVariant && Array.isArray(card.variant_card_ids) && card.variant_card_ids.length > 0;
    const crownBadgeHtml = isLeader
      ? `<span class="v6-role-badge is-leader">LEADER</span>`
      : isFriend
        ? `<span class="v6-role-badge is-friend">FRIEND</span>`
        : "";
    const variantBadgeHtml = isVariant
      ? `<span class="badge-variant is-compact" title="Alternative Art Variant">ALT</span>`
      : hasAltVariants
        ? `<span class="badge-variant is-base is-compact" title="Base card with Alternative Art Variant">BASE</span>`
        : "";
    const artTagHtml = isLeader
      ? `<span class="v6-art-corner-tag is-leader">LEAD</span>`
      : isFriend
        ? `<span class="v6-art-corner-tag is-friend">FRIEND</span>`
        : "";
    const specialCardCls = isLeader ? "is-leader-card" : isFriend ? "is-friend-card" : "";

    if (compact) {
      return `
        <button
          type="button"
          class="v6-floater-card ${specialCardCls} ${selectedUnitId === id ? "is-selected" : ""}"
          data-el="${escapeHtml(el)}"
          data-inspect-id="${id}"
          data-slot-index="${slotIdx}"
          aria-label="Inspect ${escapeHtml(displayName)}${isLeader ? " (Leader)" : isFriend ? " (Friend Leader)" : ""}"
        >
          <span class="v6-unit-art is-floater" aria-hidden="true">
            <span class="v6-unit-icon">
              <span class="v6-unit-fallback">${escapeHtml(monogram(card))}</span>
              ${
                frameUrls
                  ? `<img class="v6-unit-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="56" height="56" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ""
              }
              ${
                url
                  ? `<img class="v6-unit-img" src="${escapeHtml(url)}" alt="" width="70" height="70" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ""
              }
              ${
                frameUrls
                  ? `<img class="v6-unit-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="39" height="39" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                     <img class="v6-unit-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="24" height="24" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ""
              }
            </span>
            ${artTagHtml}
          </span>
          <span class="v6-unit-info is-floater">
            <span class="v6-unit-role-row">
              <span class="v6-unit-role">${escapeHtml(roleLabel)}</span>
              <span
                role="button"
                tabindex="0"
                class="v6-unit-hipo-btn ${potPct >= 100 ? "is-rainbow" : ""}"
                data-cycle-hipo="${id}"
                title="Click to cycle Hidden Potential (${potPct}%)"
                aria-label="Cycle ${escapeHtml(displayName)} Hidden Potential from ${potPct}%"
              >${potPct}%${potPct >= 100 ? "★" : ""}</span>
              ${crownBadgeHtml}
              ${variantBadgeHtml}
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
        class="v6-rot-card ${specialCardCls} ${selectedUnitId === id ? "is-selected" : ""}"
        data-el="${escapeHtml(el)}"
        data-inspect-id="${id}"
        data-slot-index="${slotIdx}"
        aria-label="Inspect ${escapeHtml(displayName)}${isLeader ? " (Leader)" : isFriend ? " (Friend Leader)" : ""}"
      >
        <span class="v6-unit-art" aria-hidden="true">
          <span class="v6-unit-icon">
            <span class="v6-unit-fallback">${escapeHtml(monogram(card))}</span>
            ${
              frameUrls
                ? `<img class="v6-unit-bg" src="${escapeHtml(frameUrls.bgUrl)}" alt="" width="72" height="72" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ""
            }
            ${
              url
                ? `<img class="v6-unit-img" src="${escapeHtml(url)}" alt="" width="90" height="90" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ""
            }
            ${
              frameUrls
                ? `<img class="v6-unit-rarity" src="${escapeHtml(frameUrls.rarityUrl)}" alt="" width="50" height="50" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                   <img class="v6-unit-type" src="${escapeHtml(frameUrls.typeUrl)}" alt="" width="31" height="31" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                : ""
            }
          </span>
          ${artTagHtml}
        </span>
        <span class="v6-unit-info">
          <span class="v6-unit-role-row">
            <span class="v6-unit-role">${escapeHtml(roleLabel)}</span>
            <span
              role="button"
              tabindex="0"
              class="v6-unit-hipo-btn ${potPct >= 100 ? "is-rainbow" : ""}"
              data-cycle-hipo="${id}"
              title="Click to cycle Hidden Potential (${potPct}%)"
              aria-label="Cycle ${escapeHtml(displayName)} Hidden Potential from ${potPct}%"
            >${potPct}%${potPct >= 100 ? "★" : ""}</span>
            ${crownBadgeHtml}
            ${variantBadgeHtml}
          </span>
          <span class="v6-unit-name">${escapeHtml(displayName)}</span>
          <span class="v6-unit-stats">DEF ${escapeHtml(defText)} · ${escapeHtml(saText)}</span>
          <span class="v6-unit-kit">${escapeHtml(tags)}</span>
        </span>
      </button>
    `;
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

    if (solverError) {
      container.innerHTML = `
        <div class="v6-card state-card">
          <h2 class="state-title">Solver Error</h2>
          <p class="state-desc">${escapeHtml(solverError)}</p>
          <button type="button" class="btn-primary" id="btn-solver-retry">Retry Solve</button>
        </div>
      `;
      container.querySelector("#btn-solver-retry")?.addEventListener("click", () => {
        abortInFlightSolve();
        lastPythonKey = null;
        pythonBackendAvailable = true;
        pythonSolveResult = null;
        manualSquad = null;
        solverError = null;
        isComputing = false;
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
    const activeStageIdx = stages.findIndex(
      (s) => String(s?.stage_id ?? "") === effectiveStageId,
    );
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

    /** @param {string} leaderName */
    const buildSubheaderHtml = (leaderName) => `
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
      container.innerHTML = `
        <div class="solver-shell">
          ${buildSubheaderHtml("Auto")}
          <div class="solver-body">
            <div class="v6-card state-card">
              <h2 class="state-title">Solving with Python DokkanConstraintSolver…</h2>
              <p class="state-desc">Evaluating leader coverage, passive mechanics, Slot 1 lethal survival, and link synergy.</p>
            </div>
          </div>
        </div>
      `;
      bindControls(event, []);
      return;
    }

    /** @type {{ squad: Array<Record<string, unknown>> } | null} */
    let solved = null;
    if (pythonSolveResult && pythonSolveResult.ok === true && !manualSquad) {
      const pyRot1 = Array.isArray(pythonSolveResult.rot1) ? pythonSolveResult.rot1.map(normalizePythonSlot) : [];
      const pyRot2 = Array.isArray(pythonSolveResult.rot2) ? pythonSolveResult.rot2.map(normalizePythonSlot) : [];
      const pyFloaters = Array.isArray(pythonSolveResult.floaters) ? pythonSolveResult.floaters.map(normalizePythonSlot) : [];
      if (pyRot1.length >= 2 && pyRot2.length >= 2 && pyFloaters.length >= 3) {
        solved = {
          squad: [pyRot1[0], pyRot1[1], pyRot2[0], pyRot2[1], pyFloaters[0], pyFloaters[1], pyFloaters[2]],
        };
      }
    }
    if (!solved) {
      const eligible = getEligibleCards(event);
      solved = manualSquad ? { squad: manualSquad } : solveTeam(eligible, store);
      if (solved && solved.squad.length >= 7 && !solved.squad.some((c) => c?.is_leader || c?.is_friend)) {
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
          ${buildSubheaderHtml("None")}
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
    const leaderShort = String(r1s1?.name ?? "Auto").split(" (")[0];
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
    const loadoutItemsAllowed = pyLoadout ? Boolean(pyLoadout.items_allowed) : true;
    const loadoutItems = pyLoadout && Array.isArray(pyLoadout.items)
      ? pyLoadout.items.slice(0, Math.max(1, Number(pyLoadout.max_item_slots ?? 2)))
      : [];
    const loadoutMemory =
      pyLoadout && pyLoadout.memory_allowed !== false && pyLoadout.support_memory
        ? /** @type {Record<string, unknown>} */ (pyLoadout.support_memory)
        : null;
    const railLoadoutHtml = pyLoadout
      ? `
        <div class="v6-rail-loadout">
          <div class="rail-eyebrow">LOADOUT</div>
          <div class="v6-rail-loadout-row">
            ${
              loadoutItemsAllowed
                ? loadoutItems
                    .map((it) => {
                      const img = typeof it?.image_url === "string" ? it.image_url : "";
                      const nm = String(it?.name ?? "Item");
                      return `
                        <div class="v6-rail-item" title="${escapeHtml(nm)} — ${escapeHtml(String(it?.effect ?? ""))}">
                          ${
                            img
                              ? `<img src="${escapeHtml(img)}" alt="${escapeHtml(nm)}" width="28" height="28" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />`
                              : ""
                          }
                          <span>${escapeHtml(nm)}</span>
                        </div>
                      `;
                    })
                    .join("")
                : `<span class="v6-rail-disabled">No Items</span>`
            }
            ${
              loadoutMemory
                ? (() => {
                    const img = typeof loadoutMemory.image_url === "string" ? loadoutMemory.image_url : "";
                    const nm = String(loadoutMemory.name ?? "Memory");
                    return `
                      <div class="v6-rail-item is-memory" title="${escapeHtml(nm)} — ${escapeHtml(String(loadoutMemory.effect ?? ""))}">
                        ${
                          img
                            ? `<img src="${escapeHtml(img)}" alt="${escapeHtml(nm)}" width="28" height="28" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />`
                            : ""
                        }
                        <span>${escapeHtml(nm)}</span>
                      </div>
                    `;
                  })()
                : ""
            }
          </div>
        </div>
      `
      : "";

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
              detail: gimmicks.length > 0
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
        ${buildSubheaderHtml(leaderShort)}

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
                  ${renderUnitTile(r1s1, "SLOT 1", false, 0)}
                  ${renderUnitTile(r1s2, "SLOT 2", false, 1)}
                </div>
              </section>

              <section class="v6-card rotation-card" aria-label="Rotation 2">
                <div class="card-header">
                  <h2 class="card-title">ROTATION 2 · NUKE &amp; TANK</h2>
                  <span class="rot-links-meta">${r2LinksCount} / 7 links · +${r2KiCount} Ki</span>
                </div>
                <div class="rotation-pair">
                  ${renderUnitTile(r2s1, "SLOT 1", false, 2)}
                  ${renderUnitTile(r2s2, "SLOT 2", false, 3)}
                </div>
              </section>
            </div>

            <section class="v6-card floaters-card solver-area-floaters" aria-label="Slot 3 Floaters">
              <div class="card-header">
                <h2 class="card-title">SLOT 3 · FLOATERS</h2>
              </div>
              <div class="floaters-row">
                ${renderUnitTile(f1, "FL 1", true, 4)}
                ${renderUnitTile(f2, "FL 2", true, 5)}
                ${renderUnitTile(friend, "FL 3", true, 6)}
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
          activePool = pool;
          manualSquad = null;
          render(selectedEventId);
        }
      });
    }

    container.querySelector("#btn-boss-playbook")?.addEventListener("click", () => {
      openBossPlaybook(event);
    });

    container.querySelector("#btn-share-url")?.addEventListener("click", () => {
      openShareModal(event, squad);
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
