/**
 * Dokkan Scouter — Stage Missions & Bundles Modal
 * Loads live Python MissionBundler batches via /api/missions with per-(event, stage) caching.
 */

import {
  countDragonStones,
  getSelectedMissionIds,
  resolveMissionEvent,
  setSelectedMissionIds,
} from '../views/missions.js';
import { escapeHtml } from './modal_boss.js';

const MODAL_STAGE_NUM_RE = /\bstage\s+(\d+)\b/i;
const MODAL_DRAGON_STONE_RE = /(\d+)\s*Dragon Stone/i;

/**
 * Creates a stateful renderer for the Stage Missions & Bundles modal.
 * @param {{ dialog: HTMLDialogElement, store: import("../store.js").ScouterStore, closeModal: () => void, openDialogWithSize: (size: "580" | "620" | "680") => void }} ctx
 */
export function createMissionsModalRenderer({ dialog, store, closeModal, openDialogWithSize }) {
  /** @type {Map<string, { missions: Array<Record<string, unknown>>, bundles: Array<Record<string, unknown>> }>} */
  const missionsCache = new Map();
  let activeMissionsRequestId = 0;

  /**
   * @param {string | null | undefined} eventId
   * @param {number} [stageNum]
   * @param {string} [stageName]
   */
  return function renderMissionsModal(eventId, stageNum = 0, stageName = '') {
    const event = resolveMissionEvent(store, eventId);
    if (!event) return;
    const evId = String(event.id);
    const activeStageLabel = stageName || String(event.stage ?? 'Stage 1');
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
      const matched = list.filter((m) => {
        const text = `${String(m?.label ?? '')} ${String(m?.requirement ?? '')}`;
        const hit = text.match(MODAL_STAGE_NUM_RE);
        if (!hit) return true;
        return Number(hit[1]) === stageNum;
      });
      return matched.length > 0 ? matched : list;
    };

    /** @param {string} rewardText */
    const formatShortReward = (rewardText) => {
      const m = String(rewardText ?? '').match(MODAL_DRAGON_STONE_RE);
      if (m) return `+${m[1]} DS`;
      const trimmed = String(rewardText ?? '').trim();
      return trimmed.length > 14 ? `${trimmed.slice(0, 12)}…` : trimmed || '—';
    };

    const draw = () => {
      const rawStatic = Array.isArray(event.missions) ? event.missions : [];
      const missions = pyMissions ?? filterStaticByStage(rawStatic);
      const visibleIds = new Set(missions.map((m) => String(m?.id ?? '')));
      const rawBundles = pyBundles ?? (Array.isArray(event.bundles) ? event.bundles : []);
      const bundles = pyBundles
        ? rawBundles
        : rawBundles
            .map((b) => ({
              ...b,
              mission_ids: (Array.isArray(b?.mission_ids) ? b.mission_ids.map(String) : []).filter(
                (id) => visibleIds.has(id)
              ),
            }))
            .filter((b) => b.mission_ids.length > 0);
      const selectedIds = draftSelectedIds;
      const selectedMissions = missions.filter((m) => selectedIds.has(String(m?.id ?? '')));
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
                const bId = String(bundle?.id ?? '');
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
                    class="v6-bundle-pill ${isActive ? 'is-active' : ''}"
                    data-pick-bundle="${escapeHtml(bId)}"
                    aria-pressed="${isActive ? 'true' : 'false'}"
                  >
                    <span class="v6-bundle-dot" aria-hidden="true"></span>
                    <span>${escapeHtml(label)} (${bIds.length})</span>
                  </button>
                `;
              })
              .join('')
          : `<span class="v6-modal-subtitle">No pre-computed bundles for this stage.</span>`;

      const rowsHtml = isLoading
        ? `<div class="v6-mission-empty">Loading stage missions…</div>`
        : missions.length > 0
          ? missions
              .map((mission) => {
                const mId = String(mission?.id ?? '');
                const checked = selectedIds.has(mId);
                const label = String(mission?.label || mission?.requirement || mId);
                const bTag = missionBundleTag.get(mId);
                const rawReward = String(mission?.reward ?? '').trim();
                const rewardShort = rawReward ? formatShortReward(rawReward) : '';
                return `
                  <label class="v6-mission-row ${checked ? 'is-checked' : ''}">
                    <span class="v6-mission-left">
                      <input type="checkbox" class="v6-mission-input" data-mission-check="${escapeHtml(mId)}" ${checked ? 'checked' : ''} />
                      <span class="v6-mission-box" aria-hidden="true">
                        <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 6.5 4.8 9.2 10 3"/></svg>
                      </span>
                      <span class="v6-mission-title">${escapeHtml(label)}</span>
                    </span>
                    ${
                      bTag || rewardShort
                        ? `<span class="v6-mission-right">
                      ${bTag ? `<span class="v6-mission-btag">${escapeHtml(bTag)}</span>` : ''}
                      ${rewardShort ? `<span class="v6-mission-reward">${escapeHtml(rewardShort)}</span>` : ''}
                    </span>`
                        : ''
                    }
                  </label>
                `;
              })
              .join('')
          : `<div class="v6-mission-empty">${stageNum > 0 ? `No restricted missions for ${escapeHtml(activeStageLabel)}.` : 'No missions registered for this event.'}</div>`;

      const subtitleCount = isLoading
        ? 'Loading…'
        : `${missions.length} active mission${missions.length === 1 ? '' : 's'}`;

      const errorBannerHtml = missionsError
        ? `<div class="v6-missions-error" role="alert">
            <span class="v6-missions-error-text">${escapeHtml(missionsError)}</span>
            <button type="button" class="v6-btn-retry-missions" id="modal-retry-missions">Retry</button>
          </div>`
        : '';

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
              ? ''
              : `<div class="v6-missions-section">
            <span class="v6-missions-eyebrow">RECOMMENDED 1-CLICK BUNDLES</span>
            <div class="v6-bundle-pills">${bundlePillsHtml}</div>
          </div>`
          }

          <div class="v6-missions-section">
            <div class="v6-checklist-head">
              <span class="v6-missions-eyebrow">INDIVIDUAL MISSIONS</span>
              <span class="v6-checklist-count">${selectedMissions.length} selected${totalStones > 0 ? ` · +${totalStones} DS` : ''}</span>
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

      for (const closeBtn of dialog.querySelectorAll('[data-modal-close]')) {
        closeBtn.addEventListener('click', closeModal);
      }

      for (const cb of dialog.querySelectorAll('[data-mission-check]')) {
        cb.addEventListener('change', () => {
          if (!(cb instanceof HTMLInputElement)) return;
          const mId = cb.dataset.missionCheck;
          if (!mId) return;
          if (cb.checked) draftSelectedIds.add(mId);
          else draftSelectedIds.delete(mId);
          draw();
        });
      }

      for (const btn of dialog.querySelectorAll('[data-pick-bundle]')) {
        btn.addEventListener('click', () => {
          const bId = btn.getAttribute('data-pick-bundle');
          const bundle = bundles.find((b) => String(b?.id ?? '') === bId);
          if (bundle && Array.isArray(bundle.mission_ids)) {
            draftSelectedIds = new Set(bundle.mission_ids.map(String));
            draw();
          }
        });
      }

      dialog.querySelector('#modal-retry-missions')?.addEventListener('click', () => {
        missionsError = null;
        isLoading = true;
        draw();
        loadLiveMissions();
      });

      dialog.querySelector('#modal-clear-missions')?.addEventListener('click', () => {
        draftSelectedIds = new Set();
        setSelectedMissionIds(evId, []);
        draw();
      });

      dialog.querySelector('#modal-solve-missions')?.addEventListener('click', () => {
        setSelectedMissionIds(evId, draftSelectedIds);
        closeModal();
        store.navigate('solver', evId);
      });
    };

    const loadLiveMissions = () => {
      activeMissionsRequestId += 1;
      requestId = activeMissionsRequestId;
      const currentRequestId = requestId;
      // Load live Python MissionBundler batches once per (event, stage) without flashing stale static rows
      const q = new URLSearchParams({
        eventId: evId,
        eventName: String(event.name ?? ''),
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
              data && typeof data.error === 'string' && data.error.trim()
                ? data.error.trim()
                : `Failed to load live missions (HTTP ${res.status}).`;
            throw new Error(msg);
          }
          if (data?.ok !== true || !Array.isArray(data.missions)) {
            const msg =
              data && typeof data.error === 'string' && data.error.trim()
                ? data.error.trim()
                : 'Failed to load live missions.';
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
              requirement: String(m.description || ''),
              reward: '',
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
            err instanceof Error && err.message ? err.message : 'Failed to load live missions.';
          if (dialog.open) draw();
        });
    };

    draw();
    openDialogWithSize('680');

    if (cached) return;
    loadLiveMissions();
  };
}
