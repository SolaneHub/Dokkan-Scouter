/* PRECISION GLASS v6 — QUEUE PIPELINE STUDIO (View 02 Queue) */

function _formatJobTarget(job) {
  const cfg = job?.config || {};
  if (job?.mode === 'eza') return cfg.target ? `Target Lv.${cfg.target}` : 'Unlimited EZA';
  if (job?.mode === 'scan') {
    const parts = [cfg.fresh ? 'Fresh scan' : 'Incremental'];
    if (cfg.max_cards) parts.push(`max ${cfg.max_cards} cards`);
    return parts.join(' · ');
  }
  const parts = [cfg.runs ? `${cfg.runs} runs` : 'Unlimited'];
  if (cfg.difficulty) parts.push(String(cfg.difficulty).replace('_', '-').toUpperCase());
  if (cfg.use_boost) parts.push('Boost');
  if (cfg.use_meat) parts.push('Meat');
  return parts.join(' · ');
}

function _reorderChildren(container, orderedNodes) {
  const move = Object.hasOwn(Element.prototype, 'moveBefore')
    ? (node) => container.moveBefore(node, null)
    : (node) => container.append(node);
  for (const node of orderedNodes) move(node);
}

/* ---------------- QUEUE PIPELINE (VIEW 02) ---------------- */

function renderQueueView() {
  const list = document.getElementById('q-list');
  const countEl = document.getElementById('q-job-count');
  const runBtn = document.getElementById('q-run-btn');
  const clearBtn = document.getElementById('q-clear-btn');
  const { jobs } = studioState;

  if (countEl) countEl.textContent = `${jobs.length} ${jobs.length === 1 ? 'job' : 'jobs'}`;
  if (runBtn) runBtn.disabled = jobs.length === 0;
  if (clearBtn) clearBtn.disabled = jobs.length === 0;

  if (list) {
    if (!jobs.length) {
      list.innerHTML = `
        <div class="v6-queue-empty">
          <p class="v6-empty-title">Queue is empty</p>
          <p class="v6-empty-sub">Add an EZA climb, stage farm, or box scan job to build your pipeline.</p>
          <button type="button" class="btn-primary" onclick="openNewJobModal()">+ Add Job</button>
        </div>`;
    } else {
      list.innerHTML = jobs
        .map((job, idx) => {
          const pill = _statusToPill(job.status);
          const idxStr = String(idx + 1).padStart(2, '0');
          return `
            <div class="v6-queue-row" role="listitem" draggable="true" data-job-id="${_sEsc(job.id)}">
              <span class="v6-queue-drag" aria-hidden="true" title="Drag to reorder">⋮⋮</span>
              <span class="v6-queue-idx">${idxStr}</span>
              <div class="v6-queue-meta">
                <span class="v6-queue-name">${_sEsc(job.label)}</span>
                <span class="v6-queue-target">${_sEsc(_formatJobTarget(job))}</span>
              </div>
              <span class="v6-mode-badge">${_sEsc(job.mode)}</span>
              <span class="status-pill ${pill.cls}">${pill.label}</span>
              <div class="v6-queue-actions">
                <button type="button" class="v6-icon-btn" aria-label="Move job up" ${idx === 0 ? 'disabled' : ''} onclick="moveQueueJob('${_sEsc(job.id)}', -1)">↑</button>
                <button type="button" class="v6-icon-btn" aria-label="Move job down" ${idx === jobs.length - 1 ? 'disabled' : ''} onclick="moveQueueJob('${_sEsc(job.id)}', 1)">↓</button>
                <button type="button" class="v6-icon-btn danger" aria-label="Remove job" onclick="removeQueueJob('${_sEsc(job.id)}')">×</button>
              </div>
            </div>`;
        })
        .join('');
      _bindQueueDragHandlers(list);
    }
  }

  const stoneGuardEl = document.getElementById('pol-stone-guard');
  const stoneGuardEnabled = Boolean(studioState.safety?.stone_guard);
  if (stoneGuardEl) stoneGuardEl.checked = stoneGuardEnabled;
  const stoneGuardBadge = document.getElementById('pol-stone-guard-badge');
  if (stoneGuardBadge) stoneGuardBadge.textContent = stoneGuardEnabled ? '0 DS' : 'OFF';

  const refillEl = document.getElementById('pol-refill-mode');
  if (refillEl && studioState.safety?.refill_policy) {
    refillEl.value = studioState.safety.refill_policy;
  }
  const stopBoxEl = document.getElementById('pol-stop-box-full');
  if (stopBoxEl) stopBoxEl.checked = Boolean(studioState.safety?.stop_on_box_full);
  const autoAdvEl = document.getElementById('pol-auto-advance');
  if (autoAdvEl) autoAdvEl.checked = Boolean(studioState.localPolicy.auto_advance);

  const presetsWrap = document.getElementById('q-presets-wrap');
  const presetsList = document.getElementById('q-presets-list');
  if (presetsWrap && presetsList) {
    if (studioState.presets.length) {
      presetsWrap.classList.remove('hidden');
      presetsList.innerHTML = studioState.presets
        .map((p) => {
          const safeName = _sEsc(p.name);
          const jsName = String(p.name || '')
            .replace(/\\/g, '\\\\')
            .replace(/'/g, "\\'");
          return `<span class="v6-preset-chip"><button type="button" class="v6-preset-load" onclick="loadQueuePreset('${_sEsc(jsName)}')" title="Load preset">${safeName} (${(p.jobs || []).length})</button><button type="button" class="v6-preset-del" aria-label="Delete preset ${safeName}" onclick="deleteQueuePreset('${_sEsc(jsName)}')">×</button></span>`;
        })
        .join('');
    } else {
      presetsWrap.classList.add('hidden');
      presetsList.innerHTML = '';
    }
  }
}

function _bindQueueDragHandlers(list) {
  const rows = list.querySelectorAll('.v6-queue-row');
  for (const row of rows) {
    row.addEventListener('dragstart', (e) => {
      studioState.dragJobId = row.dataset.jobId || null;
      row.classList.add('dragging');
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', studioState.dragJobId || '');
      }
    });
    row.addEventListener('dragend', () => {
      studioState.dragJobId = null;
      for (const r of list.querySelectorAll('.v6-queue-row')) {
        r.classList.remove('dragging', 'drag-over');
      }
    });
    row.addEventListener('dragover', (e) => {
      e.preventDefault();
      if (studioState.dragJobId && studioState.dragJobId !== row.dataset.jobId) {
        row.classList.add('drag-over');
      }
    });
    row.addEventListener('dragleave', () => row.classList.remove('drag-over'));
    row.addEventListener('drop', (e) => {
      e.preventDefault();
      row.classList.remove('drag-over');
      const fromId = studioState.dragJobId;
      const toId = row.dataset.jobId;
      if (!(fromId && toId) || fromId === toId) return;
      const ids = studioState.jobs.map((j) => j.id);
      const fromIdx = ids.indexOf(fromId);
      const toIdx = ids.indexOf(toId);
      if (fromIdx < 0 || toIdx < 0) return;
      const [moved] = ids.splice(fromIdx, 1);
      ids.splice(toIdx, 0, moved);
      applyQueueReorder(ids, list, `Moved job to position ${toIdx + 1}`);
    });
  }
}

function _announceReorder(text) {
  const sr = document.getElementById('q-reorder-status');
  if (sr) sr.textContent = text;
}

async function applyQueueReorder(orderedIds, listEl, announcement) {
  const byId = new Map(studioState.jobs.map((j) => [j.id, j]));
  const nextJobs = orderedIds.map((id) => byId.get(id)).filter(Boolean);

  if (listEl) {
    const nodeById = new Map(
      Array.from(listEl.querySelectorAll('.v6-queue-row')).map((el) => [el.dataset.jobId, el])
    );
    const orderedNodes = orderedIds.map((id) => nodeById.get(id)).filter(Boolean);
    const applyDom = () => _reorderChildren(listEl, orderedNodes);
    if (listEl.startViewTransition) listEl.startViewTransition(applyDom);
    else if (document.startViewTransition) document.startViewTransition(applyDom);
    else applyDom();
  }

  studioState.jobs = nextJobs;
  _announceReorder(announcement);

  try {
    const res = await _studioApiCall('reorder_queue_jobs', [orderedIds]);
    if (res && Array.isArray(res.jobs)) {
      studioState.jobs = res.jobs;
      studioState.presets = Array.isArray(res.presets) ? res.presets : studioState.presets;
      studioState.activeJobId = res.active_job_id || null;
      studioState.queueRunning = Boolean(res.running);
    }
    clearStudioError('q');
  } catch (err) {
    showStudioError('q', `Failed to reorder queue: ${err.message}`);
  }
  renderQueueView();
}

function moveQueueJob(jobId, delta) {
  const ids = studioState.jobs.map((j) => j.id);
  const idx = ids.indexOf(jobId);
  const nextIdx = idx + delta;
  if (idx < 0 || nextIdx < 0 || nextIdx >= ids.length) return;
  const [item] = ids.splice(idx, 1);
  ids.splice(nextIdx, 0, item);
  const listEl = document.getElementById('q-list');
  applyQueueReorder(
    ids,
    listEl,
    `Queue updated: job moved to position ${nextIdx + 1} of ${ids.length}`
  );
}

async function removeQueueJob(jobId) {
  try {
    const res = await _studioApiCall('remove_queue_job', [jobId]);
    if (res && !res.ok) {
      showStudioError('q', res.error || 'Could not remove job');
      return;
    }
    studioState.jobs = Array.isArray(res?.jobs) ? res.jobs : [];
    studioState.activeJobId = res?.active_job_id || null;
    studioState.queueRunning = Boolean(res?.running);
    clearStudioError('q');
    renderQueueView();
  } catch (err) {
    showStudioError('q', `Remove job failed: ${err.message}`);
  }
}

async function refreshQueueAndSafety() {
  if (!_apiReady()) return;
  try {
    const [qRes, sRes] = await Promise.all([
      _studioApiCall('get_queue_state'),
      _studioApiCall('get_safety_config'),
    ]);
    if (qRes && Array.isArray(qRes.jobs)) {
      studioState.jobs = qRes.jobs;
      studioState.presets = Array.isArray(qRes.presets) ? qRes.presets : [];
      studioState.activeJobId = qRes.active_job_id || null;
      studioState.queueRunning = Boolean(qRes.running);
    }
    if (sRes?.config) {
      studioState.safety = { ...studioState.safety, ...sRes.config };
    }
    clearStudioError('q');
  } catch (err) {
    showStudioError('q', `Queue sync failed: ${err.message}`);
  }
  renderQueueView();
}

async function saveQueueSafetyPolicy() {
  const stoneGuardEl = document.getElementById('pol-stone-guard');
  const refillEl = document.getElementById('pol-refill-mode');
  const stopBoxEl = document.getElementById('pol-stop-box-full');
  const stoneGuard = Boolean(stoneGuardEl?.checked);
  const refillPolicy = refillEl?.value === 'no_refill' ? 'no_refill' : 'meat_only';
  const stopOnBoxFull = Boolean(stopBoxEl?.checked);
  try {
    const res = await _studioApiCall('update_safety_config', [
      {
        stone_guard: stoneGuard,
        refill_policy: refillPolicy,
        stop_on_box_full: stopOnBoxFull,
      },
    ]);
    if (res && !res.ok) {
      showStudioError('q', res.error || 'Safety config update rejected');
      return;
    }
    if (res?.config) studioState.safety = { ...studioState.safety, ...res.config };
    const stoneGuardBadge = document.getElementById('pol-stone-guard-badge');
    if (stoneGuardBadge)
      stoneGuardBadge.textContent = studioState.safety?.stone_guard ? '0 DS' : 'OFF';
    clearStudioError('q');
  } catch (err) {
    showStudioError('q', `Policy update failed: ${err.message}`);
  }
}

function saveQueueLocalPolicy() {
  const autoAdvEl = document.getElementById('pol-auto-advance');
  studioState.localPolicy.auto_advance = Boolean(autoAdvEl?.checked);
}

async function clearQueuePipeline() {
  if (!studioState.jobs.length) return;
  try {
    const res = await _studioApiCall('clear_queue');
    studioState.jobs = Array.isArray(res?.jobs) ? res.jobs : [];
    studioState.activeJobId = null;
    studioState.queueRunning = false;
    clearStudioError('q');
    renderQueueView();
  } catch (err) {
    showStudioError('q', `Clear queue failed: ${err.message}`);
  }
}

async function loadQueuePreset(name) {
  try {
    const res = await _studioApiCall('load_queue_preset', [name]);
    if (!res?.ok) {
      showStudioError('q', res?.error || 'Could not load preset');
      return;
    }
    studioState.jobs = Array.isArray(res.jobs) ? res.jobs : [];
    studioState.activeJobId = res.active_job_id || null;
    studioState.queueRunning = Boolean(res.running);
    clearStudioError('q');
    renderQueueView();
  } catch (err) {
    showStudioError('q', `Load preset failed: ${err.message}`);
  }
}

async function deleteQueuePreset(name) {
  try {
    const res = await _studioApiCall('delete_queue_preset', [name]);
    if (!res?.ok) {
      showStudioError('q', res?.error || 'Could not delete preset');
      return;
    }
    studioState.presets = Array.isArray(res.presets) ? res.presets : [];
    clearStudioError('q');
    renderQueueView();
  } catch (err) {
    showStudioError('q', `Delete preset failed: ${err.message}`);
  }
}

async function runQueuePipeline() {
  if (!studioState.jobs.length) {
    showStudioError('q', 'Add at least one job before starting the queue.');
    return;
  }
  try {
    const res = await _studioApiCall('start_queue');
    if (!res?.ok) {
      showStudioError('q', res?.error || 'Could not start queue');
      if (Array.isArray(res?.jobs)) studioState.jobs = res.jobs;
      renderQueueView();
      return;
    }
    studioState.jobs = Array.isArray(res.jobs) ? res.jobs : studioState.jobs;
    studioState.activeJobId = res.active_job_id || null;
    studioState.queueRunning = Boolean(res.running);
    studioState.botRunning = true;
    studioState.botPaused = false;
    clearStudioError('q');
    renderQueueView();
    if (typeof goTab === 'function') goTab('live');
    startLivePolling();
  } catch (err) {
    showStudioError('q', `Queue start failed: ${err.message}`);
  }
}

function openSavePresetModal() {
  const modal = document.getElementById('modal');
  const body = document.getElementById('modal-body');
  if (!(modal && body)) return;
  body.dataset.kind = 'preset';
  body.className = 'modal-card v6-modal';
  body.innerHTML = `
    <div class="dc-m-head">
      <div><div class="dc-m-title">Save Queue Preset</div><div class="dc-m-sub">Snapshot current ${studioState.jobs.length} queued job(s)</div></div>
      <button type="button" class="dc-m-x" onclick="closeModal()" aria-label="Close">×</button>
    </div>
    <div class="dc-m-body">
      <div id="preset-err" class="inline-err hidden" role="alert"></div>
      <div class="v6-field">
        <label class="v6-field-lbl" for="preset-name-input">Preset Name</label>
        <input id="preset-name-input" class="v6-input" type="text" placeholder="Daily Farming Loop" maxlength="48" />
      </div>
    </div>
    <div class="dc-m-foot">
      <button type="button" class="btn-ghost" onclick="closeModal()">Cancel</button>
      <button type="button" class="btn-primary" onclick="submitSavePresetModal()">Save Preset</button>
    </div>`;
  modal.classList.remove('hidden');
}

async function submitSavePresetModal() {
  const input = document.getElementById('preset-name-input');
  const name = String(input?.value || '').trim();
  const errEl = document.getElementById('preset-err');
  if (!name) {
    if (errEl) {
      errEl.textContent = 'Preset name is required.';
      errEl.classList.remove('hidden');
    }
    return;
  }
  try {
    const res = await _studioApiCall('save_queue_preset', [name]);
    if (!res?.ok) {
      if (errEl) {
        errEl.textContent = res?.error || 'Failed to save preset.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    studioState.presets = Array.isArray(res.presets) ? res.presets : studioState.presets;
    renderQueueView();
    if (typeof closeModal === 'function') closeModal();
  } catch (err) {
    if (errEl) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    }
  }
}
