/**
 * Dokkan Scouter — Solver global turn toggle helper.
 * Synchronizes rotation phase panes, floater swaps, transformation form previews,
 * mechanic action chips, and shared link badges when the user switches T1-T2 / T3-T4 / T5+.
 */

import { toCachedAssetUrl } from "./store.js";

/**
 * Bind the global turn selector buttons inside the solver view container.
 * @param {HTMLElement} container
 * @param {{
 *   allSlotsForShift: Array<Record<string, any>>,
 *   unitMechanics: Array<{ cat: string, minTurn: number, search: string, title: string, detail: string }>,
 *   formatRoleHtml: (slotPrefix: string, label: string, key: string) => string,
 *   renderLinkBadges: (links: string[]) => string,
 * }} ctx
 */
export function bindGlobalTurnToggle(container, ctx) {
  const { allSlotsForShift, unitMechanics, formatRoleHtml, renderLinkBadges } = ctx;

  /** @param {number} turnNum */
  const applyGlobalTurn = (turnNum) => {
    const phase = turnNum >= 3 ? "later" : "turn1";
    for (const btn of container.querySelectorAll("[data-global-turn]")) {
      btn.setAttribute(
        "aria-selected",
        Number(btn.getAttribute("data-global-turn")) === turnNum ? "true" : "false",
      );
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
    const activeLinksByCardId = new Map(baseLinksByCardId);
    const getTileCardId = (tile) =>
      Number(
        tile.getAttribute("data-toggle-own") ||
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
      if (thumbImg && !thumbImg.getAttribute("data-base-thumb")) {
        thumbImg.setAttribute("data-base-thumb", thumbImg.getAttribute("src") || "");
      }
      if (extBtn && !extBtn.getAttribute("data-base-dokkandb")) {
        extBtn.setAttribute("data-base-dokkandb", extBtn.getAttribute("data-open-dokkandb") || "");
      }
      const baseRole = roleEl.getAttribute("data-base-role") || "";
      const baseName = nameEl.getAttribute("data-base-name") || "";
      const baseThumb = thumbImg?.getAttribute("data-base-thumb") || "";
      const baseDokkanDbId = extBtn?.getAttribute("data-base-dokkandb") || "";
      const baseNameLow = baseName.replace(/\n/g, " ").trim().toLowerCase();

      // Swap card artwork & name ONLY when the form makes sense (recommended !== false)
      const cardForms = formsByCardId.get(cardId) || [];
      const expiredForms =
        turnNum > 1
          ? cardForms.filter((f) => {
              const mt = Number(f?.min_turn ?? 99);
              const dur = Number(f?.duration_turns ?? 0);
              return dur > 0 && f?.mechanic === "giant form" && mt <= turnNum && turnNum > mt + dur - 1;
            })
          : [];
      const eligibleForms =
        turnNum > 1
          ? cardForms.filter((f) => {
              const mt = Number(f?.min_turn ?? 99);
              if (mt > turnNum) return false;
              const dur = Number(f?.duration_turns ?? 0);
              // Temporary forms (e.g. Giant Form) expire back to base after their window
              if (dur > 0 && f?.mechanic === "giant form" && turnNum > mt + dur - 1) return false;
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
          thumbImg.setAttribute("src", toCachedAssetUrl(String(activeForm.thumb_url)));
        }
        if (extBtn && activeForm.form_id) {
          extBtn.setAttribute("data-open-dokkandb", String(activeForm.form_id));
          extBtn.setAttribute("title", `Open ${activeForm.name || baseName} details`);
          extBtn.setAttribute("aria-label", `Open ${activeForm.name || baseName} details`);
        }
        if (Array.isArray(activeForm.links) && activeForm.links.length > 0) {
          activeLinksByCardId.set(cardId, activeForm.links.map(String));
        }
      } else {
        nameEl.textContent = baseName;
        if (thumbImg && baseThumb) thumbImg.setAttribute("src", baseThumb);
        if (extBtn && baseDokkanDbId) {
          extBtn.setAttribute("data-open-dokkandb", baseDokkanDbId);
          extBtn.setAttribute("title", `Open ${baseName} details`);
          extBtn.setAttribute("aria-label", `Open ${baseName} details`);
        }
        activeLinksByCardId.set(cardId, baseLinksByCardId.get(cardId) || []);
      }

      // Only show mechanics consistent with whether the card actually switched/transformed
      const ready = unitMechanics.filter((m) => {
        if (m.minTurn > turnNum || !baseNameLow || !m.search.includes(baseNameLow)) return false;
        if (!activeForm && (m.cat === "Switch" || m.cat === "Transform")) return false;
        return true;
      });
      const reviveReady = ready.find((m) => m.cat === "Revive");
      const slotPrefix = baseRole.split(" · ")[0];
      if (activeForm && turnNum > 1) {
        const mechKey = String(activeForm.mechanic || "").toLowerCase();
        const MECH_LABELS = {
          taunt: "TAUNT",
          revive: "REVIVE",
          standby: "STANDBY",
          switch: `SWITCH (T${Number(activeForm.min_turn)}+)`,
          "giant form": "GIANT FORM",
          transform: `T${Number(activeForm.min_turn)}+`,
        };
        const dur = Number(activeForm.duration_turns ?? 0);
        const durSuffix = dur > 0 ? ` (${dur}T)` : "";
        const label = `${MECH_LABELS[mechKey] || `T${Number(activeForm.min_turn)}+`}${durSuffix}`;
        const key = mechKey || "transform";
        roleEl.innerHTML = formatRoleHtml(slotPrefix, label, key);
        roleEl.classList.add("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        const why = activeForm.reason ? ` (${activeForm.reason})` : "";
        const durNote = dur > 0 ? ` · lasts ${dur} turn${dur === 1 ? "" : "s"}` : "";
        roleEl.setAttribute("title", `${baseName} → ${activeForm.name}${why}${durNote}`);
      } else if (reviveReady && turnNum > 1) {
        roleEl.innerHTML = formatRoleHtml(slotPrefix, "REVIVE", "revive");
        roleEl.classList.add("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        roleEl.setAttribute("title", `${reviveReady.title} — ${reviveReady.detail}`);
      } else if (skippedOptionalForm && turnNum > 1) {
        roleEl.innerHTML = formatRoleHtml(
          slotPrefix,
          `KEEP BASE (T${Number(skippedOptionalForm.min_turn)}+)`,
          "hold",
        );
        roleEl.classList.add("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        roleEl.setAttribute(
          "title",
          `Switch to ${skippedOptionalForm.name} unlocks T${Number(skippedOptionalForm.min_turn)}+ — ${skippedOptionalForm.reason || "optional switch"}`,
        );
      } else if (expiredForms.length > 0 && turnNum > 1) {
        const ex = expiredForms[expiredForms.length - 1];
        const dur = Number(ex.duration_turns ?? 0);
        roleEl.innerHTML = formatRoleHtml(slotPrefix, "USED", "used");
        roleEl.classList.add("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        roleEl.setAttribute("title", `${ex.name} (${dur}T) expired — back on base form`);
      } else if (ready.length > 0 && turnNum > 1) {
        const best = ready.reduce((a, b) => (b.minTurn >= a.minTurn ? b : a));
        const isTauntAct = best.cat === "Active" && best.detail.toLowerCase().includes("taunt");
        const word = isTauntAct ? "TAUNT" : best.cat.toUpperCase();
        const key = isTauntAct ? "taunt" : best.cat.toLowerCase();
        roleEl.innerHTML = formatRoleHtml(slotPrefix, word, key);
        roleEl.classList.add("is-mech-ready");
        roleEl.removeAttribute("data-mech");
        roleEl.setAttribute("title", `${best.title} — ${best.detail}`);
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
      const visiblePair = Array.from(rotCard.querySelectorAll(".rotation-pair")).find(
        (p) => p.style.display !== "none",
      );
      const badgesEl = Array.from(rotCard.querySelectorAll(".rot-links-badges")).find(
        (b) => b.style.display !== "none",
      );
      if (!visiblePair || !badgesEl) continue;
      const pairTiles = Array.from(visiblePair.querySelectorAll(".v6-rot-card"));
      if (pairTiles.length < 2) continue;
      const id1 = getTileCardId(pairTiles[0]);
      const id2 = getTileCardId(pairTiles[1]);
      const l1 = activeLinksByCardId.get(id1) || [];
      const l2Set = new Set(activeLinksByCardId.get(id2) || []);
      const shared = l1.filter((lnk) => l2Set.has(lnk));
      badgesEl.innerHTML = renderLinkBadges(shared);
    }
  };

  for (const gBtn of container.querySelectorAll("[data-global-turn]")) {
    gBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      applyGlobalTurn(Number(gBtn.getAttribute("data-global-turn") || 1));
    });
  }
}
