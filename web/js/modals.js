/**
 * Dokkan Scouter — 4 Web Glass Modals (#web-modal) & Command Palette (⌘K)
 *   Modal 01: Unit Inspector (max-width: 620px)
 *   Modal 02: Boss & Playbook (max-width: 580px)
 *   Modal 03: Share Build & Local JSON (max-width: 580px)
 *   Modal 04: Event Missions & Bundles (max-width: 620px)
 * Uses native <dialog closedby="any"> with progressive fallback for light dismiss.
 */

import {
  countDragonStones,
  getSelectedMissionIds,
  renderBundlesMarkup,
  renderMissionsChecklistMarkup,
  resolveMissionEvent,
  setSelectedMissionIds,
} from "./missions.js";
import { getOfficialFrameUrls, toCachedAssetUrl } from "./store.js";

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
function formatStat(num) {
  if (!Number.isFinite(num) || num <= 0) return "—";
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
  if (num >= 1_000) return `${Math.round(num / 1_000)}K`;
  return String(Math.round(num));
}

/** @param {string} element */
function elementClass(element) {
  const normalized = String(element ?? "").toLowerCase();
  return ["agl", "teq", "int", "str", "phy"].includes(normalized) ? `el-${normalized}` : "";
}

/** @param {string} element */
function elementHex(element) {
  switch (String(element ?? "").toUpperCase()) {
    case "AGL":
      return "#38bdf8";
    case "TEQ":
      return "#4ade80";
    case "INT":
      return "#c084fc";
    case "STR":
      return "#f87171";
    case "PHY":
      return "#fbbf24";
    default:
      return "#f97316";
  }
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
 * Generates categorized tactical playbook cards from event gimmicks & phases.
 * @param {Record<string, unknown>} event
 */
function buildPlaybookCards(event) {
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
 * Initializes the 4 Web Glass modals and the global ⌘K Command Palette.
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

  /** @param {Record<string, unknown>} unit */
  function renderUnitInspectorModal(unit) {
    const id = Number(unit.id);
    const el = String(unit.element ?? "").toUpperCase();
    const cardClass = String(unit.card_class ?? "Super");
    const rarity = String(unit.rarity ?? "UR");
    const categories = Array.isArray(unit.categories) ? unit.categories.map(String) : [];
    const tags = Array.isArray(unit.kit_tags) ? unit.kit_tags.map(String) : [];
    const isExcluded = store.box.excludedIds.includes(id);
    const rawFgArtUrl =
      typeof unit.art_url === "string" && unit.art_url
        ? unit.art_url
        : typeof unit.thumb_url === "string" && unit.thumb_url
          ? unit.thumb_url
          : "";
    const rawBgArtUrl =
      typeof unit.bg_url === "string" && unit.bg_url
        ? unit.bg_url
        : rawFgArtUrl.endsWith("_character.png")
          ? rawFgArtUrl.replace(/_character\.png$/, "_bg.png")
          : "";
    const rawFxArtUrl = rawFgArtUrl.endsWith("_character.png")
      ? rawFgArtUrl.replace(/_character\.png$/, "_effect.png")
      : "";
    const rawThumbFallback = typeof unit.thumb_url === "string" ? unit.thumb_url : "";
    const fgArtUrl = toCachedAssetUrl(rawFgArtUrl);
    const bgArtUrl = toCachedAssetUrl(rawBgArtUrl);
    const fxArtUrl = toCachedAssetUrl(rawFxArtUrl);
    const thumbFallback = toCachedAssetUrl(rawThumbFallback);

    const HIPO_OPTIONS = [55, 69, 79, 90, 100];
    let currentHipo = Number(
      store.box.potentialMap?.[String(id)] ?? 55,
    );
    if (!HIPO_OPTIONS.includes(currentHipo)) {
      currentHipo = 100;
    }

    const s1DefText =
      typeof unit.py_slot1_def === "string" && unit.py_slot1_def && unit.py_slot1_def !== "-"
        ? unit.py_slot1_def
        : formatStat(Number(unit.slot1_def ?? 0));
    const s2DefText =
      typeof unit.py_slot2_def === "string" && unit.py_slot2_def && unit.py_slot2_def !== "-"
        ? unit.py_slot2_def
        : formatStat(Number(unit.slot2_def ?? 0));
    const scoreVal = Number(unit.score ?? 0);
    const scoreText = Number.isFinite(scoreVal) && scoreVal > 0 ? scoreVal.toFixed(1) : "—";

    const passiveSummary =
      typeof unit.passive_summary === "string" && unit.passive_summary.trim()
        ? unit.passive_summary.trim()
        : tags.length > 0
          ? `Key mechanics: ${tags.join(" · ")}.`
          : "Standard passive kit.";
    const leaderSkill =
      typeof unit.leader_skill === "string" ? unit.leader_skill.trim() : "";
    const forms = Array.isArray(unit.transformations) ? unit.transformations : [];
    const parentUnit =
      unit._parentUnit && typeof unit._parentUnit === "object"
        ? /** @type {Record<string, unknown>} */ (unit._parentUnit)
        : null;
    const leaderSkillHtml = leaderSkill
      ? `
          <div class="v6-passive-box v6-leader-box">
            <span class="v6-passive-eyebrow">LEADER SKILL</span>
            <p class="v6-passive-text">${escapeHtml(leaderSkill)}</p>
          </div>`
      : "";
    const formsHtml =
      forms.length > 0
        ? `
          <div class="v6-passive-box v6-forms-box">
            <span class="v6-passive-eyebrow">TRANSFORMATIONS / FORMS (${forms.length})</span>
            <div class="v6-forms-list">
              ${forms
                .map((form, fIdx) => {
                  const fId = Number(form?.id ?? 0);
                  const fEl = String(form?.element ?? el).toUpperCase();
                  const fRarity = String(form?.rarity ?? rarity).toUpperCase();
                  const fClass = String(form?.card_class ?? cardClass);
                  const fName = String(form?.name ?? `Form #${fId}`);
                  const fSub = String(form?.subname ?? "");
                  const fLinks = Array.isArray(form?.links) ? form.links.map(String) : [];
                  const fRawThumb =
                    typeof form?.thumb_url === "string" && form.thumb_url
                      ? form.thumb_url
                      : typeof form?.art_url === "string"
                        ? form.art_url
                        : "";
                  const fThumb = toCachedAssetUrl(fRawThumb);
                  const fFrame = getOfficialFrameUrls(fEl, fClass, fRarity);
                  const isCurrent = fId === id;
                  return `
                    <button type="button" class="v6-form-card is-clickable ${isCurrent ? "is-active" : ""}" data-form-index="${fIdx}" aria-label="View form ${escapeHtml(fName)}" aria-pressed="${isCurrent ? "true" : "false"}">
                      <span class="v6-form-icon" aria-hidden="true">
                        ${
                          fFrame
                            ? `<img class="v6-form-bg" src="${escapeHtml(fFrame.bgUrl)}" alt="" width="44" height="44" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                            : ""
                        }
                        ${
                          fThumb
                            ? `<img class="v6-form-thumb" src="${escapeHtml(fThumb)}" alt="" width="55" height="55" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                            : ""
                        }
                        ${
                          fFrame
                            ? `<img class="v6-form-rarity" src="${escapeHtml(fFrame.rarityUrl)}" alt="" width="31" height="31" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />
                               <img class="v6-form-type" src="${escapeHtml(fFrame.typeUrl)}" alt="" width="19" height="19" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                            : ""
                        }
                      </span>
                      <div class="v6-form-info">
                        <span class="v6-form-name">${escapeHtml(fName)}</span>
                        <span class="v6-form-meta">${escapeHtml(fRarity)} · ${escapeHtml(fEl)}${fSub ? ` · ${escapeHtml(fSub)}` : ""}</span>
                        ${
                          fLinks.length > 0
                            ? `<span class="v6-form-links">${escapeHtml(fLinks.slice(0, 4).join(" · "))}${fLinks.length > 4 ? ` +${fLinks.length - 4}` : ""}</span>`
                            : ""
                        }
                      </div>
                    </button>
                  `;
                })
                .join("")}
            </div>
          </div>`
        : "";

    const draw = () => {
      const dupeIndex = Math.max(0, HIPO_OPTIONS.indexOf(currentHipo));
      const dupeLabel =
        currentHipo >= 100
          ? "100% ★"
          : `${currentHipo}% · ${dupeIndex}d`;
      const sliderPct = Math.round((dupeIndex / (HIPO_OPTIONS.length - 1)) * 100);
      const hipoHtml = `
        <div class="v6-hipo-slider-wrap">
          <input
            type="range"
            class="v6-hipo-slider ${currentHipo >= 100 ? "is-rainbow" : ""}"
            id="modal-hipo-slider"
            min="0"
            max="4"
            step="1"
            value="${dupeIndex}"
            style="--hipo-fill: ${sliderPct}%"
            aria-label="Hidden Potential"
            aria-valuetext="${currentHipo}%"
          />
          <div class="v6-hipo-ticks">
            ${HIPO_OPTIONS.map((pct, idx) => {
              const active = pct === currentHipo;
              const isRainbow = pct >= 100;
              return `<button type="button" class="v6-hipo-tick ${active ? "is-active" : ""} ${isRainbow ? "is-rainbow" : ""}" data-hipo="${pct}" aria-pressed="${active ? "true" : "false"}">${pct}${isRainbow ? "★" : ""}</button>`;
            }).join("")}
          </div>
        </div>
      `;

      dialog.innerHTML = `
        <div class="v6-modal-inner v6-unit-modal">
          <div class="v6-modal-header">
            <div class="v6-modal-title-group">
              ${
                parentUnit
                  ? `<button type="button" class="v6-form-back-btn" id="modal-back-to-base">← Back to ${escapeHtml(parentUnit.name)}</button>`
                  : ""
              }
              <h1 id="web-modal-title" class="v6-modal-title">${escapeHtml(unit.name)}</h1>
              <p class="v6-unit-meta-line">${escapeHtml(rarity)}  ·  ${escapeHtml(el || "—")}  ·  ${escapeHtml(cardClass)} Class  ·  #${id}${
                unit.is_art_variant
                  ? `  <span class="badge-variant">ALT ART${Number(unit.base_card_id ?? 0) > 0 ? ` · Base #${Number(unit.base_card_id)}` : ""}</span>`
                  : Array.isArray(unit.variant_card_ids) && unit.variant_card_ids.length > 0
                    ? `  <span class="badge-variant is-base">BASE · Alt ${unit.variant_card_ids.map((v) => `#${Number(v)}`).join(", ")}</span>`
                    : ""
              }</p>
            </div>
            <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 2l8 8M10 2L2 10"/></svg>
            </button>
          </div>

          <div class="v6-unit-scroll-body">
          <div class="v6-unit-body-row">
            <div class="v6-unit-art-col">
              ${formsHtml}
              <div class="v6-unit-portrait" style="--emblem-accent: ${elementHex(el)};">
                <span class="v6-unit-portrait-fallback" aria-hidden="true">${escapeHtml(el || rarity)}</span>
                ${
                  bgArtUrl
                    ? `<img class="v6-unit-portrait-bg" src="${escapeHtml(bgArtUrl)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                    : ""
                }
                ${
                  fgArtUrl
                    ? `<img class="v6-unit-portrait-fg" src="${escapeHtml(fgArtUrl)}" alt="${escapeHtml(unit.name)}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="${thumbFallback && thumbFallback !== fgArtUrl ? `this.onerror=null;this.src='${escapeHtml(thumbFallback)}';this.style.objectFit='cover'` : "this.remove()"}" />`
                    : ""
                }
                ${
                  fxArtUrl
                    ? `<img class="v6-unit-portrait-fx" src="${escapeHtml(fxArtUrl)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()" />`
                    : ""
                }
              </div>

              <div class="v6-hipo-block">
                <div class="v6-hipo-head">
                  <span class="v6-hipo-label">Hidden Potential</span>
                  <span class="v6-hipo-status ${currentHipo >= 100 ? "is-rainbow" : ""}">${escapeHtml(dupeLabel)}</span>
                </div>
                ${hipoHtml}
              </div>

              <div class="v6-passive-box v6-categories-box">
                <span class="v6-passive-eyebrow">CATEGORIES (${categories.length})</span>
                <div class="v6-unit-links-row">
                  ${
                    categories.length > 0
                      ? categories.map((cat) => `<span class="v6-unit-link-pill">${escapeHtml(cat)}</span>`).join("")
                      : `<span class="v6-unit-link-pill">No categories indexed</span>`
                  }
                </div>
              </div>
            </div>

            <div class="v6-unit-stats-col">
              <div class="v6-unit-kpi-row">
                <div class="v6-unit-kpi-box">
                  <span class="v6-unit-kpi-label">SLOT 1 DEF</span>
                  <span class="v6-unit-kpi-value">${escapeHtml(s1DefText)}</span>
                </div>
                <div class="v6-unit-kpi-box">
                  <span class="v6-unit-kpi-label">SLOT 2 DEF</span>
                  <span class="v6-unit-kpi-value">${escapeHtml(s2DefText)}</span>
                </div>
                <div class="v6-unit-kpi-box">
                  <span class="v6-unit-kpi-label">SCORE</span>
                  <span class="v6-unit-kpi-value is-score">${escapeHtml(scoreText)}</span>
                </div>
              </div>

              ${leaderSkillHtml}

              <div class="v6-passive-box">
                <span class="v6-passive-eyebrow">PASSIVE SUMMARY</span>
                <p class="v6-passive-text">${escapeHtml(passiveSummary).replaceAll("[Once] ", `<img class="v6-once-ico" src="./assets/icons/passive_once.png" alt="Once only" title="Once only" />`).replaceAll("[Once]", `<img class="v6-once-ico" src="./assets/icons/passive_once.png" alt="Once only" title="Once only" />`)}</p>
              </div>
            </div>
          </div>
          </div>

          <div class="v6-unit-footer">
            <button type="button" class="v6-btn-exclude" id="modal-toggle-exclude">
              ${isExcluded ? "Restore Unit" : "Don't Own (Exclude)"}
            </button>
            <button type="button" class="v6-btn-partners" id="modal-find-partners">
              Find Partners →
            </button>
          </div>
        </div>
      `;

      dialog.querySelector("[data-modal-close]")?.addEventListener("click", closeModal);
      const scrollBody = dialog.querySelector(".v6-unit-scroll-body");
      dialog.querySelector("#modal-back-to-base")?.addEventListener("click", () => {
        if (parentUnit) {
          renderUnitInspectorModal(parentUnit);
          const nextScroll = dialog.querySelector(".v6-unit-scroll-body");
          if (nextScroll) nextScroll.scrollTop = 0;
        }
      });
      for (const fBtn of dialog.querySelectorAll("[data-form-index]")) {
        fBtn.addEventListener("click", () => {
          const fIdx = Number(fBtn.getAttribute("data-form-index"));
          const form = forms[fIdx];
          if (!form || typeof form !== "object") return;
          const rootBase = parentUnit ?? unit;
          const fId = Number(form.id ?? 0);
          if (fId === id) return;
          renderUnitInspectorModal({
            ...rootBase,
            ...form,
            id: fId,
            categories: rootBase.categories,
            leader_skill: rootBase.leader_skill,
            transformations: rootBase.transformations,
            passive_summary: form.passive_summary ?? rootBase.passive_summary,
            _parentUnit: rootBase,
          });
          const nextScroll = dialog.querySelector(".v6-unit-scroll-body");
          if (nextScroll) nextScroll.scrollTop = 0;
        });
      }
      if (scrollBody) scrollBody.scrollTop = 0;
      const applyHipo = (pct) => {
        if (!Number.isFinite(pct) || pct === currentHipo) return;
        currentHipo = pct;
        store.setBox({
          ...store.box,
          potentialMap: { ...store.box.potentialMap, [String(id)]: pct },
        });
        draw();
      };
      const hipoSlider = dialog.querySelector("#modal-hipo-slider");
      hipoSlider?.addEventListener("change", () => {
        if (hipoSlider instanceof HTMLInputElement) {
          const pct = HIPO_OPTIONS[Number(hipoSlider.value)] ?? 55;
          applyHipo(pct);
        }
      });
      for (const btn of dialog.querySelectorAll("[data-hipo]")) {
        btn.addEventListener("click", () => {
          applyHipo(Number(btn.getAttribute("data-hipo")));
        });
      }
      dialog.querySelector("#modal-toggle-exclude")?.addEventListener("click", () => {
        const nextExcluded = isExcluded
          ? store.box.excludedIds.filter((x) => Number(x) !== id)
          : [...new Set([...store.box.excludedIds, id])];
        store.setBox({ ...store.box, excludedIds: nextExcluded });
        closeModal();
      });
      dialog.querySelector("#modal-find-partners")?.addEventListener("click", () => {
        closeModal();
        globalThis.dispatchEvent(new CustomEvent("scouter:box-select", { detail: { unitId: id } }));
      });
    };

    draw();
    openDialogWithSize("620");
  }

  /** @param {Record<string, unknown>} event */
  function renderBossPlaybookModal(event) {
    const phases = Array.isArray(event?.phases) ? event.phases : [];
    const pyNotes = Array.isArray(event?.py_tactical_notes) ? event.py_tactical_notes : null;
    const playbookCards =
      pyNotes && pyNotes.length > 0
        ? pyNotes.map((n) => ({
            level: String(n?.severity ?? "SAFE").toUpperCase(),
            title: String(n?.title ?? n?.category ?? "Tactical Rule"),
            desc: String(n?.detail ?? ""),
          }))
        : buildPlaybookCards(event);
    let activeTab = "playbook";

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
          image_url: "https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_30505.png",
        },
        {
          id: 1700,
          name: "Ghost Usher",
          effect: "Delay all opponent attacks for 1 turn",
          image_url: "https://cdn.dokkan.fyi/assets/en/item/support/thumb/thumb_support_item_01700.png",
        },
      ],
      memory_allowed: true,
      support_memory: {
        id: 10003,
        name: "Training Complete!",
        duration: "Permanent",
        effect: "All allies' ATK & DEF +4000 and Crit +4% for the entire battle",
        image_url: "https://cdn.dokkan.fyi/assets/en/item/support_memory/thumb/support_memory_thumb_10003.png",
      },
    };
    const itemsAllowed = Boolean(loadout.items_allowed ?? true);
    const maxSlots = Number(loadout.max_item_slots ?? 2);
    const loadoutItems = Array.isArray(loadout.items) ? loadout.items.slice(0, Math.max(1, maxSlots || 2)) : [];
    const memoryAllowed = Boolean(loadout.memory_allowed ?? true);
    const supportMemory =
      memoryAllowed && loadout.support_memory && typeof loadout.support_memory === "object"
        ? /** @type {Record<string, unknown>} */ (loadout.support_memory)
        : null;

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
              <h1 id="web-modal-title" class="v6-modal-title">Boss &amp; Playbook</h1>
              <p class="v6-missions-sub">${playbookCards.length} deterministic rule${playbookCards.length === 1 ? "" : "s"} · ${phases.length} recorded boss phase${phases.length === 1 ? "" : "s"}</p>
            </div>
            <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 2l8 8M10 2L2 10"/></svg>
            </button>
          </div>

          <div class="v6-boss-seg" role="tablist" aria-label="Playbook and boss phases">
            <button
              type="button"
              class="v6-boss-tab ${activeTab === "playbook" ? "is-active" : ""}"
              role="tab"
              id="tab-playbook"
              data-boss-tab="playbook"
              aria-selected="${activeTab === "playbook" ? "true" : "false"}"
              tabindex="${activeTab === "playbook" ? "0" : "-1"}"
            >
              Playbook (${playbookCards.length})
            </button>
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
          </div>

          <div class="v6-phase-strip">
            <span class="v6-phase-strip-lbl">PHASES</span>
            <span class="v6-phase-strip-val">${escapeHtml(phaseStripSummary)}</span>
          </div>

          <div role="tabpanel" aria-labelledby="tab-playbook" ${activeTab === "playbook" ? "" : "hidden"}>
            <div class="v6-playbook-list">
              ${playbookCards
                .map(
                  (c, idx) => `
                <article class="v6-playbook-rule">
                  <span class="v6-playbook-num">${String(idx + 1).padStart(2, "0")}</span>
                  <div class="v6-playbook-copy">
                    <span class="v6-playbook-title">${escapeHtml(c.title)}</span>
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
                      return `
                        <tr class="${isCritical ? "is-critical-phase" : ""}">
                          <td><strong>${idx + 1}.</strong> ${escapeHtml(phaseName)}</td>
                          <td><span class="badge-el ${elementClass(el)}">${escapeHtml(el || "—")}</span></td>
                          <td class="mono">${escapeHtml(fmtVal(p?.hp))}</td>
                          <td class="mono">${escapeHtml(fmtVal(p?.atk))}</td>
                          <td class="mono" style="color:${isCritical ? "var(--status-error)" : "inherit"};">${escapeHtml(saDisplay)}</td>
                          <td><div class="phase-gimmicks-cell">${pGimmicks.map((g) => `<span class="kit-tag">${escapeHtml(g)}</span>`).join("") || "—"}</div></td>
                        </tr>
                      `;
                    })
                    .join("")}
                </tbody>
              </table>
            </div>
          </div>

          <div class="v6-unit-footer">
            <span class="v6-boss-foot-note">${event?.py_live_telemetry ? "Live DokkanDB phase telemetry" : "Derived from stage phase telemetry"}</span>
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

  /**
   * @param {string} shareUrl
   */
  function renderShareImportModal(shareUrl) {
    const resolvedUrl =
      shareUrl ||
      store.buildShareUrl({
        eventId: store.route.eventId ?? store.events[0]?.id ?? "",
        ownedCount: store.box.ownedIds.length,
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
    /** @type {Array<Record<string, unknown>> | null} */
    let pyMissions = null;
    /** @type {Array<Record<string, unknown>> | null} */
    let pyBundles = null;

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
      const selectedIds = getSelectedMissionIds(event);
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
                const bIds = Array.isArray(bundle?.mission_ids) ? bundle.mission_ids.map(String) : [];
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

      const rowsHtml =
        missions.length > 0
          ? missions
              .map((mission) => {
                const mId = String(mission?.id ?? "");
                const checked = selectedIds.has(mId);
                const label = String(mission?.label || mission?.requirement || mId);
                const bTag = missionBundleTag.get(mId);
                const rewardShort = formatShortReward(String(mission?.reward ?? ""));
                return `
                  <label class="v6-mission-row ${checked ? "is-checked" : ""}">
                    <span class="v6-mission-left">
                      <input type="checkbox" class="v6-mission-input" data-mission-check="${escapeHtml(mId)}" ${checked ? "checked" : ""} />
                      <span class="v6-mission-box" aria-hidden="true">
                        <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 6.5 4.8 9.2 10 3"/></svg>
                      </span>
                      <span class="v6-mission-title">${escapeHtml(label)}</span>
                    </span>
                    <span class="v6-mission-right">
                      ${bTag ? `<span class="v6-mission-btag">${escapeHtml(bTag)}</span>` : ""}
                      <span class="v6-mission-reward">${escapeHtml(rewardShort)}</span>
                    </span>
                  </label>
                `;
              })
              .join("")
          : `<div class="v6-mission-empty">${stageNum > 0 ? `No restricted missions for ${escapeHtml(activeStageLabel)} on DokkanDB.` : "No missions registered for this event."}</div>`;

      dialog.innerHTML = `
        <div class="v6-modal-inner v6-missions-modal">
          <div class="v6-modal-header">
            <div class="v6-modal-title-group">
              <h1 id="web-modal-title" class="v6-modal-title">Stage Missions &amp; Bundles</h1>
              <p class="v6-missions-sub">${escapeHtml(event.name)} · ${escapeHtml(activeStageLabel)} · ${missions.length} ${stageNum > 0 ? "restricted " : ""}mission${missions.length === 1 ? "" : "s"}</p>
            </div>
            <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 2l8 8M10 2L2 10"/></svg>
            </button>
          </div>

          <div class="v6-missions-section">
            <span class="v6-missions-eyebrow">RECOMMENDED 1-CLICK BUNDLES</span>
            <div class="v6-bundle-pills">${bundlePillsHtml}</div>
          </div>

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
          const next = getSelectedMissionIds(event);
          if (cb.checked) next.add(mId);
          else next.delete(mId);
          setSelectedMissionIds(evId, next);
          draw();
        });
      }

      for (const btn of dialog.querySelectorAll("[data-pick-bundle]")) {
        btn.addEventListener("click", () => {
          const bId = btn.getAttribute("data-pick-bundle");
          const bundle = bundles.find((b) => String(b?.id ?? "") === bId);
          if (bundle && Array.isArray(bundle.mission_ids)) {
            setSelectedMissionIds(evId, bundle.mission_ids.map(String));
            draw();
          }
        });
      }

      dialog.querySelector("#modal-clear-missions")?.addEventListener("click", () => {
        setSelectedMissionIds(evId, []);
        draw();
      });

      dialog.querySelector("#modal-solve-missions")?.addEventListener("click", () => {
        closeModal();
        store.navigate("solver", evId);
      });
    };

    draw();
    openDialogWithSize("620");

    // Upgrade to live Python MissionBundler batches when Python web server is running
    const q = new URLSearchParams({
      eventId: evId,
      eventName: String(event.name ?? ""),
      stageNum: String(stageNum || 0),
    });
    fetch(`/api/missions?${q.toString()}`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!data || data.ok !== true || !Array.isArray(data.missions)) {
          return;
        }
        if (data.missions.length === 0 && stageNum > 0) {
          pyMissions = [];
          pyBundles = [];
          if (dialog.open) draw();
          return;
        }
        if (data.missions.length === 0) return;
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
        if (dialog.open) draw();
      })
      .catch(() => {
        // Static mode without Python server — keep static exporter bundles.
      });
  }

  // Intercept scouter:modal CustomEvents from solver.js, box.js, and events
  globalThis.addEventListener("scouter:modal", (e) => {
    const ce = /** @type {CustomEvent<Record<string, unknown>>} */ (e);
    const type = String(ce.detail?.modalType ?? "");
    if (type === "unit-inspector" && ce.detail?.unit) {
      e.preventDefault();
      renderUnitInspectorModal(/** @type {Record<string, unknown>} */ (ce.detail.unit));
    } else if (type === "boss-playbook" && ce.detail?.event) {
      e.preventDefault();
      renderBossPlaybookModal(/** @type {Record<string, unknown>} */ (ce.detail.event));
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

    const CMDK_LIMIT = 12;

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

      const evItems = matchedEvents.slice(0, CMDK_LIMIT).map((ev) => ({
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

      const unitItems = matchedUnits.slice(0, CMDK_LIMIT).map((c) => ({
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
        renderUnitInspectorModal(item.payload);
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
        let badgeHtml = "";
        if (item.kind === "event") {
          badgeHtml = `<span class="badge-cat" data-category="${escapeHtml(item.badge)}">${escapeHtml(item.badge)}</span>`;
        } else {
          const el = String(item.payload?.element ?? "").toUpperCase();
          const rarity = String(item.payload?.rarity ?? "UR").toUpperCase();
          badgeHtml = `
            <span class="cmdk-badges">
              ${el ? `<span class="badge-el ${elementClass(el)}">${escapeHtml(el)}</span>` : ""}
              <span class="badge-rarity" data-rarity="${escapeHtml(rarity)}">${escapeHtml(rarity)}</span>
            </span>
          `;
        }
        return `
          <button
            type="button"
            class="cmdk-item ${myIdx === activeIdx ? "is-active" : ""}"
            data-cmdk-idx="${myIdx}"
            role="option"
            aria-selected="${myIdx === activeIdx ? "true" : "false"}"
          >
            <span class="cmdk-item-main">
              <span class="cmdk-item-title">${escapeHtml(item.title)}</span>
              <span class="cmdk-item-sub">${escapeHtml(item.sub)}</span>
            </span>
            ${badgeHtml}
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
        ${unitItems.length ? `<div class="cmdk-group-label">${unitLabel}</div>${unitItems.map(rowHtml).join("")}` : ""}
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

  const plat = String(navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || "").toLowerCase();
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
    openUnitInspector: renderUnitInspectorModal,
    openBossPlaybook: renderBossPlaybookModal,
    openShareImport: renderShareImportModal,
    openMissions: renderMissionsModal,
    openCommandPalette,
  };
}
