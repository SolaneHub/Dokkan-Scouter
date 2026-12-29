/**
 * Dokkan Scouter — Solver global turn toggle helper.
 * Synchronizes rotation phase panes, floater swaps, transformation form previews,
 * mechanic action chips, and shared link badges when the user switches T1 / T2 / T3 / T4 / T5 / T6 / T7+.
 */

import { toCachedAssetUrl } from "./store.js";

/** @param {string} raw */
function safeImgUrl(raw) {
  const s = String(raw || "").trim();
  if (!s) return "";
  if (s.startsWith("/") || s.startsWith("./") || s.startsWith("../")) return s;
  try {
    const parsed = new URL(s);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : "";
  } catch {
    return "";
  }
}

/**
 * Bind the global turn selector buttons inside the solver view container.
 * @param {HTMLElement} container
 * @param {{
 *   allSlotsForShift: Array<Record<string, any>>,
 *   unitMechanics: Array<{ cat: string, minTurn: number, search: string, title: string, detail: string }>,
 *   formatRoleHtml: (slotPrefix: string, label: string | Array<{ label: string, key: string }>, key?: string) => string,
 *   renderLinkBadges: (links: string[]) => string,
 * }} ctx
 */
/** Default active turn windows when Python doesn't specify duration_turns. */
const DEFAULT_MECH_DURATION = {
  active: 1,
  taunt: 1,
  "giant form": 1,
  domain: 3,
  standby: 3,
};

export function bindGlobalTurnToggle(container, ctx) {
  const { allSlotsForShift, unitMechanics, formatRoleHtml, renderLinkBadges } = ctx;
  /** @type {WeakMap<Element, string[]>} */
  const baseLinkNamesByEl = new WeakMap();
  /** @type {WeakMap<Element, string>} */
  const baseThumbByImg = new WeakMap();

  /** @param {number} turnNum */
  const applyGlobalTurn = (turnNum) => {
    const phase = turnNum >= 3 ? "later" : "turn1";
    const activeRotIdx = turnNum % 2 === 1 ? 1 : 2;
    const activeFlSlot = ((turnNum - 1) % 3) + 1;
    for (const btn of container.querySelectorAll("[data-global-turn]")) {
      btn.setAttribute(
        "aria-selected",
        Number(btn.getAttribute("data-global-turn")) === turnNum ? "true" : "false",
      );
    }
    // Highlight the active rotation & floater for this battle turn
    for (const rotCard of container.querySelectorAll(".rotation-card[data-rot-index]")) {
      const rotIdx = Number(rotCard.getAttribute("data-rot-index") || 1);
      const isOnTurn = rotIdx === activeRotIdx;
      rotCard.classList.toggle("is-active-turn", isOnTurn);
      rotCard.classList.toggle("is-off-turn", !isOnTurn);
      const pill = rotCard.querySelector("[data-rot-turn-pill]");
      if (pill) {
        if (isOnTurn) {
          const appNum = Math.floor((turnNum - rotIdx) / 2) + 1;
          const elapsed = Math.max(0, turnNum - rotIdx);
          const suffix = elapsed === 0 ? "ENTRY" : `${elapsed}T IN`;
          pill.textContent = `APP #${appNum} · ${suffix}`;
          pill.classList.add("is-on");
        } else {
          const nextTurn = turnNum < rotIdx ? rotIdx : turnNum + 1;
          pill.textContent = `OFF · NEXT T${nextTurn}`;
          pill.classList.remove("is-on");
        }
      }
    }
    for (const flWrap of container.querySelectorAll(".fl-slot-wrap[data-fl-slot]")) {
      const flSlot = Number(flWrap.getAttribute("data-fl-slot") || 0);
      const isFlOn = flSlot === activeFlSlot;
      flWrap.classList.toggle("is-active-turn", isFlOn);
      flWrap.classList.toggle("is-off-turn", !isFlOn);
    }
    for (const cardEl of container.querySelectorAll("[data-dyn-rot]")) {
      const target = cardEl.getAttribute("data-dyn-rot");
      if (!target) continue;
      for (const btn of cardEl.querySelectorAll("[data-rot-phase]")) {
        btn.setAttribute(
          "aria-selected",
          btn.getAttribute("data-rot-phase") === phase ? "true" : "false",
        );
      }
      for (const pane of cardEl.querySelectorAll("[data-rot-pane]")) {
        pane.style.display =
          pane.getAttribute("data-rot-pane") === `${target}-${phase}` ? "" : "none";
      }
      for (const flPane of container.querySelectorAll(`[data-fl-swap-rot="${target}"]`)) {
        flPane.style.display = flPane.getAttribute("data-fl-swap") === phase ? "" : "none";
      }
    }
    const formsByCardId = new Map(
      allSlotsForShift
        .filter((u) => Array.isArray(u?.forms) && u.forms.length > 0)
        .map((u) => [Number(u.id), u.forms]),
    );
    const baseLinksByCardId = new Map(
      allSlotsForShift.map((u) => [
        Number(u.id),
        Array.isArray(u?.links) ? u.links.map(String) : [],
      ]),
    );
    /** @type {WeakMap<Element, string[]>} */
    const activeLinksByTile = new WeakMap();
    const getTileCardId = (tile) =>
      Number(
        tile.getAttribute("data-toggle-own") ||
          tile.getAttribute("data-inspect-id") ||
          tile.querySelector("[data-base-dokkandb]")?.getAttribute("data-base-dokkandb") ||
          tile.querySelector("[data-open-dokkandb]")?.getAttribute("data-open-dokkandb") ||
          tile.querySelector("[data-cycle-hipo]")?.getAttribute("data-cycle-hipo") ||
          0,
      );
    for (const tile of container.querySelectorAll(".v6-rot-card, .v6-floater-card")) {
      const nameEl = tile.querySelector(".v6-unit-name");
      const roleEl = tile.querySelector(".v6-unit-role");
      const thumbImg = tile.querySelector(".v6-unit-img");
      const extBtn = tile.querySelector("[data-open-dokkandb]");
      const cardId = getTileCardId(tile);
      if (!nameEl || !roleEl) continue;
      if (!roleEl.getAttribute("data-base-role")) {
        roleEl.setAttribute("data-base-role", roleEl.textContent || "");
      }
      if (!nameEl.getAttribute("data-base-name")) {
        nameEl.setAttribute("data-base-name", nameEl.textContent || "");
      }
      if (thumbImg && !baseThumbByImg.has(thumbImg)) {
        baseThumbByImg.set(thumbImg, thumbImg.getAttribute("src") || "");
      }
      if (extBtn && !extBtn.getAttribute("data-base-dokkandb")) {
        extBtn.setAttribute("data-base-dokkandb", extBtn.getAttribute("data-open-dokkandb") || "");
      }
      const baseRole = roleEl.getAttribute("data-base-role") || "";
      const baseName = nameEl.getAttribute("data-base-name") || "";
      const baseThumb = thumbImg ? baseThumbByImg.get(thumbImg) || "" : "";
      const baseDokkanDbId = extBtn?.getAttribute("data-base-dokkandb") || "";
      const baseNameLow = baseName.replace(/\n/g, " ").trim().toLowerCase();

      // Determine each unit's effective battle turn and whether it is actually on-field this turn
      const parentRot = tile.closest(".rotation-card[data-rot-index]");
      const parentFl = tile.closest(".fl-slot-wrap[data-fl-slot]");
      const isFloaterTile = Boolean(parentFl);
      const entryTurn = parentRot
        ? Number(parentRot.getAttribute("data-rot-index") || 1)
        : parentFl
          ? Number(parentFl.getAttribute("data-fl-slot") || 1)
          : 1;
      const step = isFloaterTile ? 3 : 2;
      const isUnitOnField = turnNum >= entryTurn && (turnNum - entryTurn) % step === 0;
      // "from the Nth turn from the character's entry turn" => N=1 on entryTurn, N=3 on entryTurn+2, etc.
      const charTurnNum = turnNum < entryTurn ? 0 : turnNum - entryTurn + 1;
      const firstOnFieldFromEntry = (minEntryTurn) => {
        const unlockGlobal = entryTurn + Math.max(1, minEntryTurn) - 1;
        const delta = unlockGlobal - entryTurn;
        return entryTurn + Math.ceil(delta / step) * step;
      };

      // Swap card artwork & name ONLY when the form makes sense (recommended !== false)
      const cardForms = formsByCardId.get(cardId) || [];
      const expiredForms =
        charTurnNum > 0
          ? cardForms.filter((f) => {
              const mt = Number(f?.min_turn ?? 99);
              const dur = Number(f?.duration_turns ?? 0);
              return dur > 0 && mt <= charTurnNum && charTurnNum > mt + dur - 1;
            })
          : [];
      const expiredMechKeys = new Set(
        expiredForms.map((f) => String(f?.mechanic || "").toLowerCase()).filter(Boolean),
      );
      const eligibleForms =
        charTurnNum > 0
          ? cardForms.filter((f) => {
              const mt = Number(f?.min_turn ?? 99);
              if (mt > charTurnNum) return false;
              const mechLow = String(f?.mechanic || "").toLowerCase();
              const rawDur = Number(f?.duration_turns ?? 0);
              const formDur =
                rawDur > 0
                  ? rawDur
                  : mechLow === "standby"
                    ? DEFAULT_MECH_DURATION.standby
                    : mechLow === "giant form"
                      ? DEFAULT_MECH_DURATION["giant form"]
                      : 0;
              // Temporary forms (Standby / Giant Form / explicit duration_turns > 0) revert to previous form
              if (formDur > 0 && charTurnNum > mt + formDur - 1) return false;
              return true;
            })
          : [];
      const sensibleForms = eligibleForms.filter((f) => f?.recommended !== false);
      const activeForm =
        sensibleForms.length > 0
          ? sensibleForms.reduce((a, b) =>
              Number(b?.min_turn ?? 0) >= Number(a?.min_turn ?? 0) ? b : a,
            )
          : null;
      const skippedOptionalForm = !activeForm && eligibleForms.length > 0 ? eligibleForms[0] : null;
      if (activeForm) {
        if (activeForm.name) nameEl.textContent = String(activeForm.name);
        if (thumbImg && activeForm.thumb_url) {
          const safeSrc = safeImgUrl(toCachedAssetUrl(String(activeForm.thumb_url)));
          if (safeSrc) thumbImg.setAttribute("src", safeSrc);
        }
        if (extBtn && activeForm.form_id) {
          extBtn.setAttribute("data-open-dokkandb", String(activeForm.form_id));
          extBtn.setAttribute("title", `Open ${activeForm.name || baseName} details`);
          extBtn.setAttribute("aria-label", `Open ${activeForm.name || baseName} details`);
        }
        if (Array.isArray(activeForm.links) && activeForm.links.length > 0) {
          activeLinksByTile.set(tile, activeForm.links.map(String));
        } else {
          activeLinksByTile.set(tile, baseLinksByCardId.get(cardId) || []);
        }
      } else {
        nameEl.textContent = baseName;
        if (thumbImg && baseThumb) {
          const safeSrc = safeImgUrl(baseThumb);
          if (safeSrc) thumbImg.setAttribute("src", safeSrc);
        }
        if (extBtn && baseDokkanDbId) {
          extBtn.setAttribute("data-open-dokkandb", baseDokkanDbId);
          extBtn.setAttribute("title", `Open ${baseName} details`);
          extBtn.setAttribute("aria-label", `Open ${baseName} details`);
        }
        activeLinksByTile.set(tile, baseLinksByCardId.get(cardId) || []);
      }

      // Only show mechanics consistent with whether the card actually switched/transformed
      const ready =
        charTurnNum > 0
          ? unitMechanics.filter((m) => {
              if (m.minTurn > charTurnNum || !baseNameLow || !m.search.includes(baseNameLow))
                return false;
              if (!activeForm && (m.cat === "Switch" || m.cat === "Transform")) return false;
              return true;
            })
          : [];
      const slotPrefix = baseRole.split(" · ")[0];
      /** @type {Array<{ label: string, key: string, title: string }>} */
      const chips = [];
      const seenKeys = new Set();
      const pushChip = (label, key, title) => {
        const normKey = String(key || label).toLowerCase();
        if (!label || seenKeys.has(normKey)) return;
        seenKeys.add(normKey);
        chips.push({ label, key: normKey, title });
      };

      if (isUnitOnField) {
        if (activeForm) {
          const mechKey = String(activeForm.mechanic || "").toLowerCase();
          const MECH_LABELS = {
            taunt: "TAUNT",
            revive: "REVIVED",
            standby: "STANDBY",
            switch: `SWITCH (T${Number(activeForm.min_turn)}+)`,
            "giant form": "GIANT FORM",
            transform: `T${Number(activeForm.min_turn)}+`,
          };
          const dur = Number(activeForm.duration_turns ?? 0);
          const formFirstTurn = firstOnFieldFromEntry(Number(activeForm.min_turn ?? 1));
          const formBadgeDur = dur > 0 ? dur : mechKey === "taunt" ? 1 : 0;
          const badgeExpired =
            formBadgeDur > 0 &&
            mechKey !== "revive" &&
            turnNum > formFirstTurn + formBadgeDur - 1;
          if (!badgeExpired) {
            const durSuffix = dur > 0 ? ` (${dur}T)` : "";
            const label = `${MECH_LABELS[mechKey] || `T${Number(activeForm.min_turn)}+`}${durSuffix}`;
            const key = mechKey || "transform";
            const why = activeForm.reason ? ` (${activeForm.reason})` : "";
            const durNote = dur > 0 ? ` · lasts ${dur} turn${dur === 1 ? "" : "s"}` : "";
            pushChip(label, key, `${baseName} → ${activeForm.name}${why}${durNote}`);
          }
        } else if (skippedOptionalForm && expiredForms.length === 0) {
          pushChip(
            `KEEP BASE (T${Number(skippedOptionalForm.min_turn)}+)`,
            "hold",
            `Switch to ${skippedOptionalForm.name} unlocks T${Number(skippedOptionalForm.min_turn)}+ — ${skippedOptionalForm.reason || "optional switch"}`,
          );
        }

        const MECH_PRIORITY = {
          revive: 1,
          taunt: 2,
          domain: 3,
          standby: 4,
          "giant form": 5,
          active: 6,
          switch: 7,
          transform: 8,
        };
        const sortedReady = [...ready].sort((a, b) => {
          const pa = MECH_PRIORITY[a.cat.toLowerCase()] ?? 99;
          const pb = MECH_PRIORITY[b.cat.toLowerCase()] ?? 99;
          return pa - pb || b.minTurn - a.minTurn;
        });
        for (const m of sortedReady) {
          const isTauntAct = m.cat === "Active" && m.detail.toLowerCase().includes("taunt");
          const isStandbyAct = m.cat === "Active" && m.detail.toLowerCase().includes("standby");
          const word =
            isTauntAct || m.cat === "Taunt"
              ? "TAUNT"
              : isStandbyAct
                ? "STANDBY"
                : m.cat === "Revive"
                  ? "REVIVED"
                  : m.cat.toUpperCase();
          const key = isTauntAct ? "taunt" : isStandbyAct ? "standby" : m.cat.toLowerCase();
          // Hide mechanics whose temporary turn window has already expired relative to first on-field turn
          if (expiredMechKeys.has(key)) continue;
          const autoDur = DEFAULT_MECH_DURATION[key] ?? 0;
          if (autoDur > 0) {
            const firstReadyTurn = firstOnFieldFromEntry(m.minTurn);
            if (turnNum < firstReadyTurn || turnNum > firstReadyTurn + autoDur - 1) continue;
          }
          // Skip redundant transform/switch chip if activeForm already rendered one
          if (activeForm && (key === "transform" || key === "switch")) continue;
          pushChip(word, key, `${m.title} — ${m.detail}`);
        }
      }

      if (chips.length > 0) {
        roleEl.innerHTML = formatRoleHtml(slotPrefix, chips);
        roleEl.classList.add("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        roleEl.setAttribute("title", chips.map((c) => c.title).join("\n"));
      } else {
        const parts = baseRole.split(" · ");
        if (parts.length === 2 && parts[1]) {
          roleEl.innerHTML = formatRoleHtml(parts[0], parts[1], parts[1].toLowerCase());
        } else {
          roleEl.textContent = baseRole;
        }
        roleEl.classList.remove("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        roleEl.removeAttribute("title");
      }
    }
    // Recompute shared links badges for each visible rotation pair
    for (const rotCard of container.querySelectorAll(".rotation-card")) {
      for (const bEl of rotCard.querySelectorAll(".rot-links-badges")) {
        if (!baseLinkNamesByEl.has(bEl)) {
          baseLinkNamesByEl.set(
            bEl,
            Array.from(bEl.querySelectorAll("[data-link-name]"))
              .map((el) => el.getAttribute("data-link-name") || "")
              .filter(Boolean),
          );
        }
      }
      const visiblePair = Array.from(rotCard.querySelectorAll(".rotation-pair")).find(
        (p) => p.style.display !== "none",
      );
      const badgesEl = Array.from(rotCard.querySelectorAll(".rot-links-badges")).find(
        (b) => b.style.display !== "none",
      );
      if (!visiblePair || !badgesEl) continue;
      const baseNames = baseLinkNamesByEl.get(badgesEl);
      if (turnNum === 1 && baseNames) {
        badgesEl.innerHTML = renderLinkBadges(baseNames);
        continue;
      }
      const pairTiles = Array.from(visiblePair.querySelectorAll(".v6-rot-card"));
      if (pairTiles.length < 2) continue;
      const l1 =
        activeLinksByTile.get(pairTiles[0]) ||
        baseLinksByCardId.get(getTileCardId(pairTiles[0])) ||
        [];
      const l2Set = new Set(
        activeLinksByTile.get(pairTiles[1]) ||
          baseLinksByCardId.get(getTileCardId(pairTiles[1])) ||
          [],
      );
      const shared = l1.filter((lnk) => l2Set.has(lnk));
      if (shared.length === 0 && l1.length === 0 && l2Set.size === 0 && baseNames) {
        badgesEl.innerHTML = renderLinkBadges(baseNames);
      } else {
        badgesEl.innerHTML = renderLinkBadges(shared);
      }
    }
  };

  for (const gBtn of container.querySelectorAll("[data-global-turn]")) {
    gBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      applyGlobalTurn(Number(gBtn.getAttribute("data-global-turn") || 1));
    });
  }
  applyGlobalTurn(1);
}
