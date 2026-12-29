/**
 * Dokkan Scouter — Boss & Playbook Modal (max-width: 580px) & Shared Modal Helpers
 * Renders deterministic tactical playbook rules, recommended loadout, and phase telemetry.
 */

import { getOfficialFrameUrls, toCachedAssetUrl } from "./store.js";

/** @param {unknown} value */
export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** @param {number} num */
export function formatStat(num) {
  if (!Number.isFinite(num) || num <= 0) return "—";
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
  if (num >= 1_000) return `${Math.round(num / 1_000)}K`;
  return String(Math.round(num));
}

/** @param {string} element */
export function elementClass(element) {
  const normalized = String(element ?? "").toLowerCase();
  return ["agl", "teq", "int", "str", "phy"].includes(normalized) ? `el-${normalized}` : "";
}

/**
 * Generates categorized tactical playbook cards from event gimmicks & phases.
 * @param {Record<string, unknown>} event
 */
export function buildPlaybookCards(event) {
  const gimmicks = Array.isArray(event?.gimmicks) ? event.gimmicks.map(String) : [];
  const missions = Array.isArray(event?.missions) ? event.missions : [];
  const phases = Array.isArray(event?.phases) ? event.phases : [];
  const peakAtk = phases.reduce((m, p) => Math.max(m, Number(p?.atk ?? 0)), 0);
  const hasNoItem = missions.some((m) => String(m?.id ?? "").includes("no_item"));

  /** @type {Array<{ level: "SAFE" | "WARN" | "CRITICAL" | "ITEMS", title: string, desc: string }>} */
  const cards = [];

  if (gimmicks.some((g) => g.toLowerCase().includes("dodge cancel"))) {
    cards.push({
      level: "CRITICAL",
      title: "Dodge Cancel Active",
      desc: "Evasion-reliant floaters are neutralized in final phases. Anchor Slot 1 with unconditional Guard or high Damage Reduction.",
    });
  }
  if (gimmicks.some((g) => g.toLowerCase().includes("slot lock"))) {
    cards.push({
      level: "WARN",
      title: "Rotation Slot Lock",
      desc: "Boss can pin vulnerable floaters in Slot 1. Prioritize bringing Senzu/Whis or units capable of tanking pre-super.",
    });
  }
  if (gimmicks.some((g) => g.toLowerCase().includes("aoe"))) {
    cards.push({
      level: "CRITICAL",
      title: "AoE Super / Normals",
      desc: `Incoming pressure hits all 3 slots (peak ATK ~${formatStat(peakAtk)}). Keep Slot 2 & 3 units above 800K DEF post-super or protected by DR.`,
    });
  }
  cards.push({
    level: "SAFE",
    title: "Slot 1 Anchor Rule",
    desc: "Keep your highest Guard/DR tank in Slot 1 on both rotations and float support units through Slot 3.",
  });
  cards.push({
    level: "ITEMS",
    title: hasNoItem ? "No-Item Mission Available" : "Recommended Support Items",
    desc: hasNoItem
      ? "Skip items when attempting the No Support Items mission; otherwise Whis (40% DR × 2 turns) handles peak phases safely."
      : "Bring Whis + Ghost Usher or Senzu Bean to neutralize phase spikes and slot locks.",
  });

  return cards;
}

/**
 * Renders Modal 02: Boss & Playbook inside the shared `#web-modal` dialog.
 * @param {{
 *   dialog: HTMLDialogElement,
 *   closeModal: () => void,
 *   openDialogWithSize: (size: "580" | "620") => void,
 * }} ctx
 * @param {Record<string, unknown>} event
 */
export function renderBossPlaybookModal(ctx, event) {
  const { dialog, closeModal, openDialogWithSize } = ctx;
  const phases = Array.isArray(event?.phases) ? event.phases : [];
  const pyNotes = Array.isArray(event?.py_tactical_notes) ? event.py_tactical_notes : null;
  const CARD_LEVEL_CATS = new Set([
    "Active",
    "Transform",
    "Domain",
    "Standby",
    "Switch",
    "Revive",
    "Taunt",
    "Giant Form",
  ]);
  const globalNotes = pyNotes
    ? pyNotes.filter((n) => {
        const cat = String(n?.category ?? "");
        const sev = String(n?.severity ?? "").toLowerCase();
        // Keep all global warnings/item timings; drop per-unit mechanics already on cards
        if (sev === "critical" || sev === "warn" || cat === "Item Timing") return true;
        return !CARD_LEVEL_CATS.has(cat);
      })
    : null;
  const playbookCards =
    globalNotes && globalNotes.length > 0
      ? globalNotes.map((n) => ({
          level: String(n?.severity ?? "SAFE").toUpperCase(),
          title: String(n?.title ?? n?.category ?? "Alert"),
          desc: String(n?.detail ?? ""),
          timing: typeof n?.timing === "string" ? n.timing.trim() : "",
        }))
      : buildPlaybookCards(event);
  let activeTab = "phases";

  /** @param {unknown} v */
  const fmtVal = (v) => {
    if (typeof v === "string" && v.trim()) return v.trim();
    return formatStat(Number(v ?? 0));
  };

  /** @param {unknown} v */
  const parseApproxNum = (v) => {
    if (typeof v === "number") return v;
    const s = String(v ?? "").trim().toUpperCase();
    const m = s.match(/([\d.]+)\s*([KM])?/);
    if (!m) return 0;
    const n = Number(m[1]);
    if (m[2] === "M") return n * 1_000_000;
    if (m[2] === "K") return n * 1_000;
    return n;
  };

  /** @param {unknown} g */
  const gimmickLabel = (g) => {
    if (typeof g === "string") return g;
    if (g && typeof g === "object") {
      const obj = /** @type {Record<string, unknown>} */ (g);
      return String(obj.label ?? obj.text ?? obj.name ?? "");
    }
    return "";
  };

  const phaseStripSummary =
    phases.length > 0
      ? phases
          .map((p, idx) => {
            const el = String(p?.element ?? "—").toUpperCase();
            const saText =
              typeof p?.sa === "string" && p.sa
                ? p.sa
                : formatStat(Math.round(Number(p?.atk ?? 0) * 2.6));
            const gList = Array.isArray(p?.gimmicks)
              ? p.gimmicks.map(gimmickLabel).filter(Boolean)
              : [];
            const hasAoe = gList.some((g) => g.toLowerCase().includes("aoe"));
            const isLast = idx === phases.length - 1;
            const suffix = hasAoe
              ? " AoE"
              : isLast && saText !== "—" && saText !== "-"
                ? ` ${saText} SA`
                : "";
            return `F${idx + 1} ${el}${suffix}`;
          })
          .join(" · ")
      : "No recorded phases";

  const pyLoadout =
    event?.py_loadout && typeof event.py_loadout === "object"
      ? /** @type {Record<string, unknown>} */ (event.py_loadout)
      : null;
  const loadout = pyLoadout ?? {
    items_allowed: true,
    max_item_slots: 2,
    items: [
      {
        id: 30505,
        name: "Whis",
        effect: "Damage received reduced by 40% for 2 turns",
        image_url:
          "https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_30505.png",
      },
      {
        id: 1700,
        name: "Ghost Usher",
        effect: "Delay all opponent attacks for 1 turn",
        image_url:
          "https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_01700.png",
      },
    ],
    memory_allowed: true,
    support_memory: {
      id: 10003,
      name: "Training Complete!",
      duration: "Permanent",
      effect: "All allies' ATK & DEF +4000 and Crit +4% for the entire battle",
      image_url:
        "https://cdn.dokkan.fyi/assets/en/item/support_memory/thumb/support_memory_thumb_10003.png",
    },
  };
  const itemsAllowed = Boolean(loadout.items_allowed ?? true);
  const maxSlots = Number(loadout.max_item_slots ?? 2);
  const loadoutItems = Array.isArray(loadout.items)
    ? loadout.items.slice(0, Math.max(1, maxSlots || 2))
    : [];
  const memoryAllowed = Boolean(loadout.memory_allowed ?? true);
  const supportMemory =
    memoryAllowed && loadout.support_memory && typeof loadout.support_memory === "object"
      ? /** @type {Record<string, unknown>} */ (loadout.support_memory)
      : null;

  /**
   * Renders a boss phase thumbnail with official Dokkan background, frame, rarity & type badges.
   * @param {Record<string, unknown>} p
   * @param {number} idx
   * @param {number} size
   */
  const renderBossIconHtml = (p, idx, size) => {
    const tUrl = typeof p?.thumb_url === "string" ? toCachedAssetUrl(p.thumb_url) : "";
    const pName = String(p?.boss_name ?? p?.name ?? `Phase ${idx + 1}`);
    if (!tUrl) return `<span class="v6-phase-thumb-fallback mono">F${idx + 1}</span>`;
    const el = String(p?.element ?? "").toUpperCase();
    const cls = String(p?.card_class ?? p?.class_type ?? "Extreme");
    const rar = String(p?.rarity ?? "UR").toUpperCase();
    const fUrls = el ? getOfficialFrameUrls(el, cls, rar) : null;
    const bgPx = Math.round(size * 0.78);
    const rarPx = Math.round(size * 0.44);
    const typePx = Math.round(size * 0.34);
    return `
      <span class="phase-boss-frame" style="inline-size:${size}px;block-size:${size}px;" title="${escapeHtml(`${idx + 1}. ${pName}`)}">
        ${fUrls ? `<img class="phase-boss-bg" src="${escapeHtml(fUrls.bgUrl)}" alt="" width="${bgPx}" height="${bgPx}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />` : ""}
        <img class="phase-boss-art" src="${escapeHtml(tUrl)}" alt="${escapeHtml(pName)}" width="${size}" height="${size}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
        ${fUrls ? `<img class="phase-boss-rarity" src="${escapeHtml(fUrls.rarityUrl)}" alt="" width="${rarPx}" height="${rarPx}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" /><img class="phase-boss-type" src="${escapeHtml(fUrls.typeUrl)}" alt="" width="${typePx}" height="${typePx}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />` : ""}
      </span>
    `;
  };

  const renderLoadoutSection = () => {
    const itemsHtml = itemsAllowed
      ? loadoutItems
          .map((it) => {
            const itemId = Number(it?.id ?? 0);
            const imgUrl =
              typeof it?.image_url === "string" && it.image_url
                ? it.image_url
                : itemId > 0
                  ? `https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_${String(itemId).padStart(5, "0")}.png`
                  : "";
            return `
                <div class="v6-loadout-card">
                  <div class="v6-loadout-thumb">
                    ${
                      imgUrl
                        ? `<img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(String(it?.name ?? "Support Item"))}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                        : ""
                    }
                  </div>
                  <div class="v6-loadout-copy">
                    <span class="v6-loadout-name">${escapeHtml(String(it?.name ?? "Item"))}</span>
                    <span class="v6-loadout-desc">${escapeHtml(String(it?.effect ?? ""))}</span>
                  </div>
                </div>
              `;
          })
          .join("")
      : `<div class="v6-loadout-disabled">No Support Items allowed in this stage</div>`;

    const memId = Number(supportMemory?.id ?? 0);
    const memImgUrl =
      typeof supportMemory?.image_url === "string" && supportMemory.image_url
        ? supportMemory.image_url
        : memId > 0
          ? `https://cdn.dokkan.fyi/assets/en/item/support_memory/thumb/support_memory_thumb_${memId}.png`
          : "";

    const memoryHtml = supportMemory
      ? `
          <div class="v6-loadout-card is-memory">
            <div class="v6-loadout-thumb is-memory">
              ${
                memImgUrl
                  ? `<img src="${escapeHtml(memImgUrl)}" alt="${escapeHtml(String(supportMemory.name ?? "Support Memory"))}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                  : ""
              }
            </div>
            <div class="v6-loadout-copy">
              <div class="v6-loadout-name-row">
                <span class="v6-loadout-name">${escapeHtml(String(supportMemory.name ?? "Support Memory"))}</span>
                <span class="v6-loadout-badge">MEMORY</span>
              </div>
              <span class="v6-loadout-desc">${escapeHtml(String(supportMemory.effect ?? ""))}</span>
            </div>
          </div>
        `
      : `<div class="v6-loadout-disabled">Support Memory disabled in this stage</div>`;

    return `
        <section class="v6-loadout-section" aria-label="Recommended Support Items and Memory">
          <div class="v6-loadout-head">
            <span class="v6-loadout-eyebrow">RECOMMENDED LOADOUT</span>
            <span class="v6-loadout-slots">${itemsAllowed ? `${maxSlots} Item Slot${maxSlots === 1 ? "" : "s"}` : "0 Item Slots"}</span>
          </div>
          <div class="v6-loadout-items-grid">
            ${itemsHtml}
          </div>
          ${memoryHtml}
        </section>
      `;
  };

  const draw = () => {
    const peakSaNum = phases.reduce(
      (m, p) => Math.max(m, parseApproxNum(p?.sa ?? Number(p?.atk ?? 0) * 2.6)),
      0,
    );

    dialog.innerHTML = `
        <div class="v6-modal-inner v6-boss-modal">
          <div class="v6-modal-header">
            <div class="v6-modal-title-group">
              <h1 id="web-modal-title" class="v6-modal-title">Boss Details &amp; Alerts</h1>
              <p class="v6-missions-sub"></p>
            </div>
            <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 2l8 8M10 2L2 10"/></svg>
            </button>
          </div>

          <div class="v6-boss-seg" role="tablist" aria-label="Boss phases and alerts">
            <button
              type="button"
              class="v6-boss-tab ${activeTab === "phases" ? "is-active" : ""}"
              role="tab"
              id="tab-phases"
              data-boss-tab="phases"
              aria-selected="${activeTab === "phases" ? "true" : "false"}"
              tabindex="${activeTab === "phases" ? "0" : "-1"}"
            >
              Boss Phases (${phases.length})
            </button>
            <button
              type="button"
              class="v6-boss-tab ${activeTab === "playbook" ? "is-active" : ""}"
              role="tab"
              id="tab-playbook"
              data-boss-tab="playbook"
              aria-selected="${activeTab === "playbook" ? "true" : "false"}"
              tabindex="${activeTab === "playbook" ? "0" : "-1"}"
            >
              Alerts &amp; Loadout (${playbookCards.length})
            </button>
          </div>

          ${
            activeTab === "playbook" &&
            phases.some((p) => typeof p?.thumb_url === "string" && p.thumb_url)
              ? `<div class="v6-phase-strip v6-phase-thumbs-strip" aria-label="Boss phases">
                  ${phases
                    .map((p, idx) => {
                      const tUrl = typeof p?.thumb_url === "string" ? p.thumb_url : "";
                      const pName = String(p?.boss_name ?? p?.name ?? `Phase ${idx + 1}`);
                      const arrow = idx < phases.length - 1 ? `<span class="v6-phase-arrow" aria-hidden="true">→</span>` : "";
                      return `
                        <span class="v6-phase-thumb-item">
                          ${renderBossIconHtml(p, idx, 46)}
                        </span>${arrow}`;
                    })
                    .join("")}
                 </div>`
              : `<div class="v6-phase-strip">
                  <span class="v6-phase-strip-lbl">PHASES</span>
                  <span class="v6-phase-strip-val">${escapeHtml(phaseStripSummary)}</span>
                 </div>`
          }

          <div role="tabpanel" aria-labelledby="tab-playbook" ${activeTab === "playbook" ? "" : "hidden"}>
            <div class="v6-playbook-list">
              ${playbookCards
                .map(
                  (c, idx) => `
                <article class="v6-playbook-rule">
                  <span class="v6-playbook-num">${String(idx + 1).padStart(2, "0")}</span>
                  <div class="v6-playbook-copy">
                    <div class="v6-playbook-head">
                      <span class="v6-playbook-title">${escapeHtml(c.title)}</span>
                      ${c.timing ? `<span class="v6-loadout-badge mono">${escapeHtml(c.timing)}</span>` : ""}
                    </div>
                    <p class="v6-playbook-desc">${escapeHtml(c.desc)}</p>
                  </div>
                </article>
              `,
                )
                .join("")}
            </div>
            ${renderLoadoutSection()}
          </div>

          <div role="tabpanel" aria-labelledby="tab-phases" ${activeTab === "phases" ? "" : "hidden"}>
            <div class="phases-table-wrap">
              <table class="phases-table">
                <thead>
                  <tr>
                    <th scope="col">Phase</th>
                    <th scope="col">Type</th>
                    <th scope="col">HP</th>
                    <th scope="col">Normal</th>
                    <th scope="col">Super ATK</th>
                    <th scope="col">Gimmicks</th>
                  </tr>
                </thead>
                <tbody>
                  ${phases
                    .map((p, idx) => {
                      const phaseName = String(p?.boss_name ?? p?.name ?? `Phase ${idx + 1}`);
                      const saNum = parseApproxNum(p?.sa ?? Number(p?.atk ?? 0) * 2.6);
                      const isCritical = peakSaNum > 0 && saNum === peakSaNum && phases.length > 1;
                      const saDisplay =
                        typeof p?.sa_range === "string" && p.sa_range
                          ? p.sa_range
                          : typeof p?.sa === "string" && p.sa
                            ? p.sa
                            : formatStat(Math.round(Number(p?.atk ?? 0) * 2.6));
                      const el = String(p?.element ?? "");
                      const pGimmicks = Array.isArray(p?.gimmicks)
                        ? p.gimmicks.map(gimmickLabel).filter(Boolean)
                        : [];
                      const pThumb = typeof p?.thumb_url === "string" ? p.thumb_url : "";
                      return `
                        <tr class="${isCritical ? "is-critical-phase" : ""}">
                          <td data-label="Phase">${
                            pThumb
                              ? renderBossIconHtml(p, idx, 48)
                              : `<strong>${idx + 1}.</strong> ${escapeHtml(phaseName)}`
                          }</td>
                          <td data-label="Type"><span class="badge-el ${elementClass(el)}">${escapeHtml(el || "—")}</span></td>
                          <td data-label="HP" class="mono">${escapeHtml(fmtVal(p?.hp))}</td>
                          <td data-label="Normal" class="mono">${escapeHtml(fmtVal(p?.atk))}</td>
                          <td data-label="Super ATK" class="mono" style="color:${isCritical ? "var(--status-error)" : "inherit"};">${escapeHtml(saDisplay)}</td>
                          <td data-label="Gimmicks"><div class="phase-gimmicks-cell">${pGimmicks.map((g) => `<span class="kit-tag">${escapeHtml(g)}</span>`).join("") || "—"}</div></td>
                        </tr>
                      `;
                    })
                    .join("")}
                </tbody>
              </table>
            </div>
          </div>

          <div class="v6-unit-footer">
            <button type="button" class="v6-btn-partners" data-modal-close>Got It</button>
          </div>
        </div>
      `;

    for (const closeBtn of dialog.querySelectorAll("[data-modal-close]")) {
      closeBtn.addEventListener("click", closeModal);
    }

    const tabs = [...dialog.querySelectorAll("[data-boss-tab]")];
    for (const tab of tabs) {
      tab.addEventListener("click", () => {
        const next = tab.getAttribute("data-boss-tab");
        if (next === "playbook" || next === "phases") {
          activeTab = next;
          draw();
          const focused = dialog.querySelector(`[data-boss-tab="${next}"]`);
          if (focused instanceof HTMLElement) focused.focus();
        }
      });
      tab.addEventListener("keydown", (e) => {
        const ke = /** @type {KeyboardEvent} */ (e);
        if (ke.key === "ArrowRight" || ke.key === "ArrowLeft") {
          ke.preventDefault();
          activeTab = activeTab === "playbook" ? "phases" : "playbook";
          draw();
          const focused = dialog.querySelector(`[data-boss-tab="${activeTab}"]`);
          if (focused instanceof HTMLElement) focused.focus();
        }
      });
    }
  };

  draw();
  openDialogWithSize("580");
}
