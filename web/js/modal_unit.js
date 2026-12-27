/**
 * Dokkan Scouter — Modal 01: Unit Inspector & Shared Modal Helpers
 * Shared formatting/dialog helpers + Unit Inspector modal (max-width: 620px).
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

/** @param {string} element */
export function elementHex(element) {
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

/**
 * Installs click backdrop light-dismiss fallback when `closedby` is unsupported.
 * @param {HTMLDialogElement} dialog
 */
export function ensureLightDismissFallback(dialog) {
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
 * Renders Modal 01: Unit Inspector inside the shared `#web-modal` dialog.
 * @param {{
 *   dialog: HTMLDialogElement,
 *   store: import("./store.js").ScouterStore,
 *   closeModal: () => void,
 *   openDialogWithSize: (size: "580" | "620") => void,
 * }} ctx
 * @param {Record<string, unknown>} unit
 */
export function renderUnitInspectorModal(ctx, unit) {
  const { dialog, store, closeModal, openDialogWithSize } = ctx;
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
  let currentHipo = Number(store.box.potentialMap?.[String(id)] ?? 55);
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
  const leaderSkill = typeof unit.leader_skill === "string" ? unit.leader_skill.trim() : "";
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
    const dupeLabel = currentHipo >= 100 ? "100% ★" : `${currentHipo}% · ${dupeIndex}d`;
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
            ${HIPO_OPTIONS.map((pct) => {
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
        renderUnitInspectorModal(ctx, parentUnit);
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
        renderUnitInspectorModal(ctx, {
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
