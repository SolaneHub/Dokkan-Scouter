/**
 * Dokkan Scouter — Solver Rotations, Floaters & Phase Rail helpers.
 * Pure markup builders and inline rotation phase-tab binding used by ./solver.js.
 */

import { escapeHtml, formatDef } from "./solver_engine.js";
import { renderUnitTile } from "./solver_render.js";

const MECHANIC_CATS = new Set([
  "Active",
  "Transform",
  "Domain",
  "Standby",
  "Switch",
  "Giant Form",
  "Revive",
  "Taunt",
]);

/** @param {unknown} timingStr */
function parseMinTurn(timingStr) {
  const m = String(timingStr || "").match(/T(\d+)/i);
  return m ? Number(m[1]) : 1;
}

/**
 * Resolve shared link skill names from API output or card link arrays.
 * @param {unknown} apiList
 * @param {Record<string, unknown> | undefined} a
 * @param {Record<string, unknown> | undefined} b
 * @returns {string[]}
 */
export function getSharedLinks(apiList, a, b) {
  if (Array.isArray(apiList)) return apiList.filter(Boolean).map(String);
  const aLinks = Array.isArray(a?.links) ? a.links.map(String) : [];
  const bSet = new Set(Array.isArray(b?.links) ? b.links.map(String) : []);
  return aLinks.filter((l) => bSet.has(l));
}

/**
 * Render Lv.10 link skill badges with effect tooltips.
 * @param {string[]} links
 * @param {Record<string, string>} linkEffectsMap
 * @returns {string}
 */
export function renderLinkBadges(links, linkEffectsMap) {
  if (!links.length) return `<span class="rot-links-empty">No active links</span>`;
  return links
    .toSorted((a, b) => String(a).localeCompare(String(b)))
    .map((name) => {
      const desc = linkEffectsMap[name] || "";
      const effectAttr = desc ? ` data-effect="${escapeHtml(desc)}"` : "";
      const safeName = escapeHtml(name);
      const safeDesc = escapeHtml(desc);
      return `<span class="rot-link-badge" tabindex="0" data-link-name="${safeName}"${effectAttr} aria-label="${safeName}${desc ? `: ${safeDesc}` : ""}"><img class="rot-link-badge-bg" src="https://www.dokkandb.com/assets/images/lv10.png" alt="" aria-hidden="true" decoding="async" referrerpolicy="no-referrer" /><span class="rot-link-level" aria-hidden="true"><span class="rot-link-level-cap">Lv</span><span class="rot-link-level-val">10</span></span><span class="rot-link-badge-label">${safeName}</span><span class="rot-link-tooltip" role="tooltip">${safeDesc}</span></span>`;
    })
    .join("");
}

/**
 * Format a slot role label with colored mechanic keyword chips.
 * @param {string} baseRole
 * @param {string | Array<{ label?: string, key?: string }>} mechWord
 * @param {string} [mechKey]
 * @returns {string}
 */
export function formatRoleHtml(baseRole, mechWord, mechKey) {
  if (Array.isArray(mechWord)) {
    const valid = mechWord.filter((c) => c && c.label);
    if (!valid.length) return escapeHtml(baseRole);
    const spans = valid.map(
      (c) =>
        `<span class="mech-word" data-mech="${escapeHtml(String(c.key || c.label).toLowerCase())}">${escapeHtml(c.label)}</span>`,
    );
    return `${escapeHtml(baseRole)} · ${spans.join(" + ")}`;
  }
  if (!mechWord) return escapeHtml(baseRole);
  return `${escapeHtml(baseRole)} · <span class="mech-word" data-mech="${escapeHtml(String(mechKey || mechWord).toLowerCase())}">${escapeHtml(mechWord)}</span>`;
}

/**
 * Extract normalized unit mechanic notes from the solver API response.
 * @param {Record<string, unknown> | null | undefined} apiResult
 */
export function buildUnitMechanics(apiResult) {
  const allTacticalNotes = Array.isArray(apiResult?.tactical_notes)
    ? apiResult.tactical_notes
    : [];
  return allTacticalNotes
    .filter((n) => MECHANIC_CATS.has(String(n?.category ?? "")))
    .map((n) => ({
      cat: String(n.category),
      timing: typeof n?.timing === "string" ? n.timing.trim() : "",
      minTurn: parseMinTurn(n?.timing),
      title: String(n?.title ?? ""),
      detail: String(n?.detail ?? ""),
      search: `${String(n?.title ?? "")} ${String(n?.detail ?? "")}`.toLowerCase(),
    }));
}

/**
 * Build dynamic rotation swap plans mapping Turn 1 temporary leads to Slot 3 floaters.
 * @param {Record<string, unknown> | null | undefined} apiResult
 * @param {Array<Record<string, unknown> | undefined>} squad
 */
export function buildDynamicSwapPlans(apiResult, squad) {
  const [r1s1, r1s2, r2s1, r2s2, f1, f2, friend] = squad;
  const dynRotations = Array.isArray(apiResult?.dynamic_rotations)
    ? apiResult.dynamic_rotations.filter(
        (sh) => sh?.rotation === "Rotation 1" || sh?.rotation === "Rotation 2",
      )
    : [];
  const allSlotsForShift = [r1s1, r1s2, r2s1, r2s2, f1, f2, friend].filter(Boolean);
  const floaterSlots = [
    { key: "fl3", label: "FL 3", unit: friend, idx: 6 },
    { key: "fl1", label: "FL 1", unit: f1, idx: 4 },
    { key: "fl2", label: "FL 2", unit: f2, idx: 5 },
  ];
  const swapPlanByRot = new Map();
  const swapByFloaterKey = new Map();
  dynRotations.forEach((sh, i) => {
    const rotLabel = String(sh.rotation);
    const isRot1 = rotLabel === "Rotation 1";
    const shId = Number(sh.card_id);
    const tempUnit =
      allSlotsForShift.find((u) => Number(u?.id) === shId) || (isRot1 ? r1s1 : r2s1);
    const targetFl = floaterSlots[i] || floaterSlots[0];
    const safeKey = rotLabel.toLowerCase().replace(/\s+/g, "-");
    const plan = {
      rotLabel,
      safeKey,
      tempUnit,
      tempName: String(tempUnit?.name ?? sh.name ?? "Unit").replace(/\n/g, " "),
      replacementUnit: targetFl.unit || friend || f1 || f2,
      floaterKey: targetFl.key,
      floaterLabel: targetFl.label,
      baseIdx: isRot1 ? 0 : 2,
      rotShort: isRot1 ? "R1" : "R2",
    };
    swapPlanByRot.set(rotLabel, plan);
    swapByFloaterKey.set(targetFl.key, plan);
  });
  return { allSlotsForShift, swapPlanByRot, swapByFloaterKey };
}

/**
 * Determine the primary tactical role label for a floater unit.
 * @param {Record<string, unknown> | undefined} unit
 * @param {Array<{ cat: string, search: string }>} unitMechanics
 */
function getFloaterRoleLabel(unit, unitMechanics) {
  if (!unit) return "SLOT 3";
  const nm = String(unit.name ?? "")
    .replace(/\n/g, " ")
    .trim()
    .toLowerCase();
  const mechs = unitMechanics.filter((m) => nm && m.search.includes(nm));
  const tags = Array.isArray(unit.kit_tags)
    ? unit.kit_tags.map(String).join(" ").toLowerCase()
    : "";
  const pLow = String(unit.passive_summary ?? unit.passive_skill ?? "").toLowerCase();
  if (mechs.some((m) => m.cat === "Domain")) return "DOMAIN";
  if (mechs.some((m) => m.cat === "Revive") || tags.includes("revive")) return "REVIVE";
  if (mechs.some((m) => m.cat === "Taunt")) return "TAUNT";
  if (pLow.includes("changes ki spheres") || pLow.includes("changes spheres")) return "ORBS";
  if (
    pLow.includes("all allies") &&
    (pLow.includes("atk") || pLow.includes("def") || pLow.includes("ki +"))
  ) {
    return "SUPPORT";
  }
  if (tags.includes("dodge")) return "DODGE";
  if (tags.includes("stack")) return "STACK";
  if (tags.includes("guard") || tags.includes("dr ")) return "TANK";
  return "";
}

/**
 * Build HTML for a single rotation card (static or dynamic Turn 1 / After Intro).
 * @param {{
 *   rotLabel: string,
 *   s1: Record<string, unknown> | undefined,
 *   s2: Record<string, unknown> | undefined,
 *   baseLinks: string[],
 *   baseIdx: number,
 *   swapPlanByRot: Map<string, any>,
 *   linkEffectsMap: Record<string, string>,
 *   store: import("./store.js").ScouterStore,
 *   selectedUnitId: number | null,
 * }} opts
 */
function buildRotationCardHtml({
  rotLabel,
  s1,
  s2,
  baseLinks,
  baseIdx,
  swapPlanByRot,
  linkEffectsMap,
  store,
  selectedUnitId,
}) {
  const rotIdx = baseIdx === 0 ? 1 : 2;
  const plan = swapPlanByRot.get(rotLabel);
  if (!plan) {
    return `
              <section class="v6-card rotation-card" data-rot-index="${rotIdx}" aria-label="${escapeHtml(rotLabel)}">
                <div class="card-header rot-card-header">
                  <div class="rot-phase-group">
                    <h2 class="card-title">${escapeHtml(rotLabel.toUpperCase())}</h2>
                    <span class="rot-turn-pill" data-rot-turn-pill></span>
                  </div>
                  <div class="rot-links-badges">${renderLinkBadges(baseLinks, linkEffectsMap)}</div>
                </div>
                <div class="rotation-pair">
                  ${renderUnitTile(s1, "SLOT 1", false, baseIdx, store, selectedUnitId)}
                  ${renderUnitTile(s2, "SLOT 2", false, baseIdx + 1, store, selectedUnitId)}
                </div>
              </section>`;
  }
  const newS1 = s2;
  const newS2 = plan.replacementUnit;
  const newLinks = getSharedLinks(null, newS1, newS2);
  const safeKey = escapeHtml(plan.safeKey);
  const tempName = escapeHtml(plan.tempName);
  return `
              <section class="v6-card rotation-card" data-rot-index="${rotIdx}" data-dyn-rot="${safeKey}" aria-label="${escapeHtml(rotLabel)}">
                <div class="card-header rot-card-header">
                  <div class="rot-phase-group">
                    <h2 class="card-title">${escapeHtml(rotLabel.toUpperCase())}</h2>
                    <span class="rot-turn-pill" data-rot-turn-pill></span>
                    <div class="rot-phase-tabs" role="tablist" aria-label="${escapeHtml(rotLabel)} phase">
                      <button type="button" class="rot-phase-btn" role="tab" aria-selected="true" data-rot-phase="turn1" data-rot-target="${safeKey}">TURN 1</button>
                      <button type="button" class="rot-phase-btn" role="tab" aria-selected="false" data-rot-phase="later" data-rot-target="${safeKey}">AFTER INTRO</button>
                    </div>
                  </div>
                  <div class="rot-links-badges" data-rot-pane="${safeKey}-turn1">${renderLinkBadges(baseLinks, linkEffectsMap)}</div>
                  <div class="rot-links-badges" data-rot-pane="${safeKey}-later" style="display: none;">${renderLinkBadges(newLinks, linkEffectsMap)}</div>
                </div>
                <div class="rotation-pair" data-rot-pane="${safeKey}-turn1">
                  ${renderUnitTile(s1, "SLOT 1 · T1", false, baseIdx, store, selectedUnitId)}
                  ${renderUnitTile(s2, "SLOT 2", false, baseIdx + 1, store, selectedUnitId)}
                </div>
                <div class="rotation-pair" data-rot-pane="${safeKey}-later" style="display: none;">
                  ${renderUnitTile(newS1, "SLOT 1", false, baseIdx + 1, store, selectedUnitId)}
                  ${renderUnitTile(newS2, "SLOT 2", false, 6, store, selectedUnitId)}
                </div>
                <div class="rot-phase-note" data-rot-pane="${safeKey}-later" style="display: none;">
                  <span class="v6-rule-dot is-warn" aria-hidden="true"></span>
                  <span><strong>${tempName}</strong> moves to Slot 3 after its temporary Guard/DR expires.</span>
                </div>
              </section>`;
}

/**
 * Build HTML for a single Slot 3 floater card (with optional dynamic swap pane).
 * @param {{
 *   flKey: string,
 *   label: string,
 *   unit: Record<string, unknown> | undefined,
 *   idx: number,
 *   unitMechanics: Array<{ cat: string, search: string }>,
 *   swapByFloaterKey: Map<string, any>,
 *   store: import("./store.js").ScouterStore,
 *   selectedUnitId: number | null,
 * }} opts
 */
function renderFloaterSlotHtml({
  flKey,
  label,
  unit,
  idx,
  unitMechanics,
  swapByFloaterKey,
  store,
  selectedUnitId,
}) {
  const role = getFloaterRoleLabel(unit, unitMechanics);
  const roleText = role ? `${label} · ${role}` : label;
  const plan = swapByFloaterKey.get(flKey);
  const applyColor = (html) => {
    if (!role) return html;
    return html.replace(`>${escapeHtml(roleText)}<`, `>${formatRoleHtml(label, role, role)}<`);
  };
  const flNum = idx - 3; // 1, 2, or 3
  const wrap = (inner) => `<div class="fl-slot-wrap" data-fl-slot="${flNum}">${inner}</div>`;
  if (!plan) {
    return wrap(applyColor(renderUnitTile(unit, roleText, true, idx, store, selectedUnitId)));
  }
  const rk = escapeHtml(plan.safeKey);
  return wrap(
    `<div data-fl-swap-rot="${rk}" data-fl-swap="turn1">${applyColor(renderUnitTile(unit, roleText, true, idx, store, selectedUnitId))}</div><div data-fl-swap-rot="${rk}" data-fl-swap="later" style="display: none;">${renderUnitTile(plan.tempUnit, `${label} · FROM ${plan.rotShort}`, true, plan.baseIdx, store, selectedUnitId)}</div>`,
  );
}

/**
 * Build HTML for the Boss Phases rail list.
 * @param {Record<string, unknown> | null | undefined} apiResult
 * @param {Record<string, unknown> | null | undefined} event
 */
function renderBossPhasesRailHtml(apiResult, event) {
  const rawPhases =
    Array.isArray(apiResult?.phases) && apiResult.phases.length > 0
      ? apiResult.phases
      : Array.isArray(event?.phases)
        ? event.phases
        : [];
  return rawPhases
    .slice(0, 6)
    .map((p, idx) => {
      const pLabel = escapeHtml(String(p?.phase ?? `F${idx + 1}`));
      const el = escapeHtml(String(p?.element ?? "").toUpperCase());
      const elColor = escapeHtml(String(p?.element_color ?? "#94a3b8"));
      const bossName = escapeHtml(String(p?.boss_name ?? p?.name ?? `Phase ${idx + 1}`));
      const hp = escapeHtml(typeof p?.hp === "string" ? p.hp : formatDef(Number(p?.hp ?? 0)));
      const sa = escapeHtml(
        typeof p?.sa === "string" && p.sa
          ? p.sa
          : formatDef(Math.round(Number(p?.atk ?? 0) * 2.6)),
      );
      const gims = Array.isArray(p?.gimmicks)
        ? p.gimmicks
            .map((g) =>
              typeof g === "string"
                ? { label: g, severity: "warn" }
                : {
                    label: String(g?.label ?? g?.text ?? ""),
                    severity: String(g?.severity ?? "info"),
                  },
            )
            .filter((g) => g.label)
            .slice(0, 3)
        : [];
      return `
                  <div class="v6-phase-rail-item">
                    <div class="v6-phase-rail-head">
                      <span class="v6-phase-rail-tag mono">${pLabel}</span>
                      ${el ? `<span class="v6-phase-rail-el mono" style="color:${elColor};">${el}</span>` : ""}
                      <span class="v6-phase-rail-name">${bossName}</span>
                    </div>
                    <div class="v6-phase-rail-stats mono">HP ${hp} · SA ${sa}</div>
                    ${
                      gims.length
                        ? `<div class="v6-phase-rail-gims">${gims
                            .map(
                              (g) =>
                                `<span class="v6-phase-gim is-${escapeHtml(g.severity)}">${escapeHtml(g.label)}</span>`,
                            )
                            .join("")}</div>`
                        : ""
                    }
                  </div>`;
    })
    .join("");
}

/**
 * Render the main Solver grid (missions bar, global turn bar, rotations, floaters, boss rail).
 * @param {{
 *   missionsBarHtml: string,
 *   squad: Array<Record<string, unknown> | undefined>,
 *   r1SharedLinks: string[],
 *   r2SharedLinks: string[],
 *   swapPlanByRot: Map<string, any>,
 *   swapByFloaterKey: Map<string, any>,
 *   unitMechanics: Array<{ cat: string, search: string }>,
 *   linkEffectsMap: Record<string, string>,
 *   metrics: { clearPct: number, avgDef: number },
 *   totalLinksActive: number,
 *   apiResult: Record<string, unknown> | null | undefined,
 *   event: Record<string, unknown>,
 *   railLoadoutHtml: string,
 *   store: import("./store.js").ScouterStore,
 *   selectedUnitId: number | null,
 * }} opts
 */
export function renderSolverMainGridHtml({
  missionsBarHtml,
  squad,
  r1SharedLinks,
  r2SharedLinks,
  swapPlanByRot,
  swapByFloaterKey,
  unitMechanics,
  linkEffectsMap,
  metrics,
  totalLinksActive,
  apiResult,
  event,
  railLoadoutHtml,
  store,
  selectedUnitId,
}) {
  const [r1s1, r1s2, r2s1, r2s2, f1, f2, friend] = squad;
  return `
          <div class="solver-grid">
            ${missionsBarHtml}

            <div class="solver-area-rotations">
              <div class="rot-global-turnbar" role="region" aria-label="Turn-based rotation view">
                <div class="rot-global-left">
                  <span class="rot-global-lbl">TURN VIEW</span>
                  <div class="rot-phase-tabs" role="tablist" aria-label="Select battle turn">
                    ${[1, 2, 3, 4, 5, 6, 7].map((t) => `<button type="button" class="rot-phase-btn" role="tab" aria-selected="${t === 1}" data-global-turn="${t}">T${t}${t === 7 ? "+" : ""}</button>`).join("")}
                  </div>
                </div>
              </div>
              ${buildRotationCardHtml({
                rotLabel: "Rotation 1",
                s1: r1s1,
                s2: r1s2,
                baseLinks: r1SharedLinks,
                baseIdx: 0,
                swapPlanByRot,
                linkEffectsMap,
                store,
                selectedUnitId,
              })}
              ${buildRotationCardHtml({
                rotLabel: "Rotation 2",
                s1: r2s1,
                s2: r2s2,
                baseLinks: r2SharedLinks,
                baseIdx: 2,
                swapPlanByRot,
                linkEffectsMap,
                store,
                selectedUnitId,
              })}
            </div>

            <section class="v6-card floaters-card solver-area-floaters" aria-label="Slot 3 Floaters">
              <div class="card-header">
                <h2 class="card-title">SLOT 3 · FLOATERS</h2>
              </div>
              <div class="floaters-row">
                ${renderFloaterSlotHtml({ flKey: "fl1", label: "FL 1", unit: f1, idx: 4, unitMechanics, swapByFloaterKey, store, selectedUnitId })}
                ${renderFloaterSlotHtml({ flKey: "fl2", label: "FL 2", unit: f2, idx: 5, unitMechanics, swapByFloaterKey, store, selectedUnitId })}
                ${renderFloaterSlotHtml({ flKey: "fl3", label: "FL 3", unit: friend, idx: 6, unitMechanics, swapByFloaterKey, store, selectedUnitId })}
              </div>
            </section>

            <aside class="v6-card solver-rail-card" aria-label="Boss phases and loadout">
              <div class="rail-eyebrow">BOSS PHASES</div>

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

              <div class="v6-phases-rail">
                ${renderBossPhasesRailHtml(apiResult, event)}
              </div>

              ${railLoadoutHtml}

              <button type="button" class="v6-playbook-link" id="btn-boss-playbook">Boss Details &amp; Alerts →</button>
            </aside>
          </div>`;
}

/**
 * Bind inline TURN 1 / AFTER INTRO tabs inside dynamic rotation cards.
 * @param {HTMLElement} container
 */
export function bindRotationPhaseTabs(container) {
  for (const tabBtn of container.querySelectorAll("[data-rot-phase]")) {
    tabBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const phase = tabBtn.getAttribute("data-rot-phase");
      const target = tabBtn.getAttribute("data-rot-target");
      if (!phase || !target) return;
      const cardEl = tabBtn.closest("[data-dyn-rot]");
      if (!cardEl) return;
      for (const btn of cardEl.querySelectorAll("[data-rot-phase]")) {
        const active = btn.getAttribute("data-rot-phase") === phase;
        btn.setAttribute("aria-selected", active ? "true" : "false");
      }
      for (const pane of cardEl.querySelectorAll("[data-rot-pane]")) {
        pane.style.display =
          pane.getAttribute("data-rot-pane") === `${target}-${phase}` ? "" : "none";
      }
      for (const flPane of container.querySelectorAll(`[data-fl-swap-rot="${target}"]`)) {
        flPane.style.display = flPane.getAttribute("data-fl-swap") === phase ? "" : "none";
      }
    });
  }
}
