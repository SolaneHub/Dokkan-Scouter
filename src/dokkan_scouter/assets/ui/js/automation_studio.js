/* PRECISION GLASS v6 — AUTOMATION STUDIO (Views 01 Overview, 02 Queue, 03 Live Run) */

const STUDIO_PROFILES = {
  eza_999: {
    mode: 'eza',
    label: 'EZA 999 Climb',
    target: '999',
    runs: '',
    difficulty: '',
    use_boost: false,
    use_meat: false,
    auto_swap_links: false,
    auto_recover: true,
    friend_fallback: false,
    fresh: false,
    max_cards: 0,
  },
  quest_link: {
    mode: 'stage',
    label: 'Quest Link Farm',
    target: '',
    runs: '25',
    difficulty: 'super',
    use_boost: true,
    use_meat: true,
    auto_swap_links: true,
    auto_recover: true,
    friend_fallback: false,
    fresh: false,
    max_cards: 0,
  },
  dokkan_medals: {
    mode: 'stage',
    label: 'Dokkan Medals',
    target: '',
    runs: '10',
    difficulty: 'super2',
    use_boost: false,
    use_meat: false,
    auto_swap_links: false,
    auto_recover: true,
    friend_fallback: false,
    fresh: false,
    max_cards: 0,
  },
  box_scan: {
    mode: 'scan',
    label: 'Box OCR Scan',
    target: '',
    runs: '',
    difficulty: '',
    use_boost: false,
    use_meat: false,
    auto_swap_links: false,
    auto_recover: true,
    friend_fallback: false,
    fresh: false,
    max_cards: 0,
  },
};

const studioState = {
  jobs: [],
  presets: [],
  activeJobId: null,
  queueRunning: false,
  safety: { stone_guard: true, max_runs: 0, watchdog_timeout_s: 180, refill_policy: 'meat_only' },
  localPolicy: { stop_on_box_full: true, auto_advance: true },
  liveLogs: [],
  liveFilter: 'all',
  liveAutoScroll: true,
  livePollTimer: null,
  botRunning: false,
  botPaused: false,
  botStatus: {},
  lastLatencyMs: null,
  recentRuns: [],
  dragJobId: null,
  qrSession: null,
  activeView: 'overview',
};

function _sEsc(val) {
  if (typeof esc === 'function') return esc(val);
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function _apiReady() {
  return Boolean(window.pywebview && window.pywebview.api);
}

function _studioApiCall(methodName, args = [], timeoutMs = 12000) {
  if (!_apiReady() || typeof window.pywebview.api[methodName] !== 'function') {
    return Promise.reject(new Error(`API method unavailable: ${methodName}`));
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`${methodName} timed out`)), timeoutMs);
    Promise.resolve()
      .then(() => window.pywebview.api[methodName](...args))
      .then(res => {
        clearTimeout(timer);
        resolve(res);
      })
      .catch(err => {
        clearTimeout(timer);
        reject(err);
      });
  });
}

function showStudioError(viewPrefix, message) {
  const el = document.getElementById(`${viewPrefix}-err`);
  if (!el) return;
  const text = String(message || 'Unexpected error').trim();
  el.innerHTML = `<span>${_sEsc(text)}</span><button type="button" class="inline-err-close" aria-label="Dismiss error" onclick="clearStudioError('${viewPrefix}')">×</button>`;
  el.classList.remove('hidden');
}

function clearStudioError(viewPrefix) {
  const el = document.getElementById(`${viewPrefix}-err`);
  if (!el) return;
  el.classList.add('hidden');
  el.innerHTML = '';
}

function _formatDuration(secs) {
  const n = Number(secs);
  if (!Number.isFinite(n) || n <= 0) return '—';
  const total = Math.round(n);
  if (total < 60) return `${total}s`;
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}m ${String(s).padStart(2, '0')}s`;
}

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

function _statusToPill(status) {
  const s = String(status || 'pending').toLowerCase();
  if (s === 'running') return { label: 'RUNNING', cls: 'info' };
  if (s === 'done' || s === 'completed' || s === 'ok') return { label: 'DONE', cls: 'ok' };
  if (s === 'error' || s === 'failed') return { label: 'ERROR', cls: 'error' };
  if (s === 'paused') return { label: 'PAUSED', cls: 'warn' };
  return { label: 'QUEUED', cls: '' };
}

function _reorderChildren(container, orderedNodes) {
  const move = Object.hasOwn(Element.prototype, 'moveBefore')
    ? node => container.moveBefore(node, null)
    : node => container.append(node);
  for (const node of orderedNodes) move(node);
}

/* ---------------- OVERVIEW (VIEW 01) ---------------- */

function renderOverviewView() {
  const runsVal = document.getElementById('ov-kpi-runs');
  const runsSub = document.getElementById('ov-kpi-runs-sub');
  const rateVal = document.getElementById('ov-kpi-rate');
  const rateSub = document.getElementById('ov-kpi-rate-sub');
  const staVal = document.getElementById('ov-kpi-sta');
  const latVal = document.getElementById('ov-kpi-lat');
  const latSub = document.getElementById('ov-kpi-lat-sub');

  const completed = studioState.recentRuns.reduce((sum, r) => sum + (Number(r.runs) || 0), 0);
  const statusRuns = Number(studioState.botStatus?.runs_completed || studioState.botStatus?.completed || 0);
  const totalRuns = Math.max(completed, statusRuns);
  if (runsVal) runsVal.textContent = String(totalRuns);
  if (runsSub) runsSub.textContent = totalRuns > 0 ? 'Current session' : 'No runs yet';

  const wins = studioState.recentRuns.filter(r => r.status === 'done').length;
  const totalEntries = studioState.recentRuns.length;
  if (rateVal) rateVal.textContent = totalEntries ? `${Math.round((wins / totalEntries) * 100)}%` : '—';
  if (rateSub) {
    rateSub.textContent = totalEntries ? `${wins}/${totalEntries} completed` : 'Awaiting telemetry';
    rateSub.className = `v6-kpi-sub ${totalEntries && wins === totalEntries ? 'ok' : ''}`;
  }

  const staSpent = studioState.recentRuns.reduce((sum, r) => sum + (Number(r.stamina) || 0), 0);
  if (staVal) staVal.textContent = `${staSpent} STA`;

  if (latVal) latVal.textContent = studioState.lastLatencyMs != null ? `${studioState.lastLatencyMs} ms` : '—';
  if (latSub) {
    latSub.textContent = studioState.lastLatencyMs != null ? 'Persistent shell RTT' : 'Device standby';
    latSub.className = `v6-kpi-sub ${studioState.lastLatencyMs != null ? 'ok' : ''}`;
  }

  const tbody = document.getElementById('ov-runs-tbody');
  const countEl = document.getElementById('ov-runs-count');
  if (countEl) countEl.textContent = `${studioState.recentRuns.length} ${studioState.recentRuns.length === 1 ? 'entry' : 'entries'}`;
  if (!tbody) return;
  if (!studioState.recentRuns.length) {
    tbody.innerHTML = '<tr class="v6-empty-row"><td colspan="5" class="v6-table-empty">No runs recorded yet</td></tr>';
    return;
  }
  tbody.innerHTML = studioState.recentRuns
    .slice(0, 12)
    .map(r => {
      const pill = _statusToPill(r.status);
      return `
        <tr>
          <td data-label="Job">${_sEsc(r.label || 'Automation Job')}</td>
          <td data-label="Mode"><span class="v6-mode-badge">${_sEsc(r.mode || 'job')}</span></td>
          <td data-label="Runs / Level" style="font-family:var(--font-mono);font-size:12px;">${_sEsc(r.progress || `${r.runs || 0} runs`)}</td>
          <td data-label="Duration" style="font-family:var(--font-mono);font-size:12px;">${_sEsc(_formatDuration(r.duration_s))}</td>
          <td data-label="Status" class="v6-col-end"><span class="status-pill ${pill.cls}">${pill.label}</span></td>
        </tr>`;
    })
    .join('');
}

async function refreshOverviewTelemetry() {
  if (!_apiReady()) return;
  try {
    const res = await _studioApiCall('get_device_telemetry');
    const tel = res?.telemetry || {};
    if (tel.latency_ms != null) {
      studioState.lastLatencyMs = Math.round(Number(tel.latency_ms));
    }
    clearStudioError('ov');
  } catch (err) {
    showStudioError('ov', `Telemetry refresh failed: ${err.message}`);
  }
  renderOverviewView();
}

/* ---------------- QUEUE PIPELINE (VIEW 02) ---------------- */

function renderQueueView() {
  const list = document.getElementById('q-list');
  const countEl = document.getElementById('q-job-count');
  const runBtn = document.getElementById('q-run-btn');
  const clearBtn = document.getElementById('q-clear-btn');
  const jobs = studioState.jobs;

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

  const refillEl = document.getElementById('pol-refill-mode');
  if (refillEl && studioState.safety?.refill_policy) {
    refillEl.value = studioState.safety.refill_policy;
  }
  const stopBoxEl = document.getElementById('pol-stop-box-full');
  if (stopBoxEl) stopBoxEl.checked = Boolean(studioState.localPolicy.stop_on_box_full);
  const autoAdvEl = document.getElementById('pol-auto-advance');
  if (autoAdvEl) autoAdvEl.checked = Boolean(studioState.localPolicy.auto_advance);

  const presetsWrap = document.getElementById('q-presets-wrap');
  const presetsList = document.getElementById('q-presets-list');
  if (presetsWrap && presetsList) {
    if (studioState.presets.length) {
      presetsWrap.classList.remove('hidden');
      presetsList.innerHTML = studioState.presets
        .map(p => {
          const safeName = _sEsc(p.name);
          const jsName = String(p.name || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");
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
  rows.forEach(row => {
    row.addEventListener('dragstart', e => {
      studioState.dragJobId = row.dataset.jobId || null;
      row.classList.add('dragging');
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', studioState.dragJobId || '');
      }
    });
    row.addEventListener('dragend', () => {
      studioState.dragJobId = null;
      list.querySelectorAll('.v6-queue-row').forEach(r => r.classList.remove('dragging', 'drag-over'));
    });
    row.addEventListener('dragover', e => {
      e.preventDefault();
      if (studioState.dragJobId && studioState.dragJobId !== row.dataset.jobId) {
        row.classList.add('drag-over');
      }
    });
    row.addEventListener('dragleave', () => row.classList.remove('drag-over'));
    row.addEventListener('drop', e => {
      e.preventDefault();
      row.classList.remove('drag-over');
      const fromId = studioState.dragJobId;
      const toId = row.dataset.jobId;
      if (!fromId || !toId || fromId === toId) return;
      const ids = studioState.jobs.map(j => j.id);
      const fromIdx = ids.indexOf(fromId);
      const toIdx = ids.indexOf(toId);
      if (fromIdx < 0 || toIdx < 0) return;
      const [moved] = ids.splice(fromIdx, 1);
      ids.splice(toIdx, 0, moved);
      applyQueueReorder(ids, list, `Moved job to position ${toIdx + 1}`);
    });
  });
}

function _announceReorder(text) {
  const sr = document.getElementById('q-reorder-status');
  if (sr) sr.textContent = text;
}

async function applyQueueReorder(orderedIds, listEl, announcement) {
  const byId = new Map(studioState.jobs.map(j => [j.id, j]));
  const nextJobs = orderedIds.map(id => byId.get(id)).filter(Boolean);

  if (listEl) {
    const nodeById = new Map(
      Array.from(listEl.querySelectorAll('.v6-queue-row')).map(el => [el.dataset.jobId, el])
    );
    const orderedNodes = orderedIds.map(id => nodeById.get(id)).filter(Boolean);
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
  const ids = studioState.jobs.map(j => j.id);
  const idx = ids.indexOf(jobId);
  const nextIdx = idx + delta;
  if (idx < 0 || nextIdx < 0 || nextIdx >= ids.length) return;
  const [item] = ids.splice(idx, 1);
  ids.splice(nextIdx, 0, item);
  const listEl = document.getElementById('q-list');
  applyQueueReorder(ids, listEl, `Queue updated: job moved to position ${nextIdx + 1} of ${ids.length}`);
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
      studioState.safety = { ...studioState.safety, ...sRes.config, stone_guard: true };
    }
    clearStudioError('q');
  } catch (err) {
    showStudioError('q', `Queue sync failed: ${err.message}`);
  }
  renderQueueView();
}

async function saveQueueSafetyPolicy() {
  const refillEl = document.getElementById('pol-refill-mode');
  const refillPolicy = refillEl?.value === 'no_refill' ? 'no_refill' : 'meat_only';
  try {
    const res = await _studioApiCall('update_safety_config', [
      { stone_guard: true, refill_policy: refillPolicy },
    ]);
    if (res && !res.ok) {
      showStudioError('q', res.error || 'Safety config update rejected');
      return;
    }
    if (res?.config) studioState.safety = { ...studioState.safety, ...res.config, stone_guard: true };
    clearStudioError('q');
  } catch (err) {
    showStudioError('q', `Policy update failed: ${err.message}`);
  }
}

function saveQueueLocalPolicy() {
  const stopBoxEl = document.getElementById('pol-stop-box-full');
  const autoAdvEl = document.getElementById('pol-auto-advance');
  studioState.localPolicy.stop_on_box_full = Boolean(stopBoxEl?.checked);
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
  if (!modal || !body) return;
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
    if (errEl) { errEl.textContent = 'Preset name is required.'; errEl.classList.remove('hidden'); }
    return;
  }
  try {
    const res = await _studioApiCall('save_queue_preset', [name]);
    if (!res?.ok) {
      if (errEl) { errEl.textContent = res?.error || 'Failed to save preset.'; errEl.classList.remove('hidden'); }
      return;
    }
    studioState.presets = Array.isArray(res.presets) ? res.presets : studioState.presets;
    renderQueueView();
    if (typeof closeModal === 'function') closeModal();
  } catch (err) {
    if (errEl) { errEl.textContent = err.message; errEl.classList.remove('hidden'); }
  }
}

/* ---------------- LIVE RUN COCKPIT (VIEW 03) ---------------- */

function _formatLiveLogLine(line) {
  const text = String(line || '');
  const m = text.match(/^(\d{2}:\d{2}:\d{2})\s+(INFO|OK|WARN|ERR|ERROR)\s+(.*)$/i);
  if (!m) return `<div class="v6-log-row"><span>${_sEsc(text)}</span></div>`;
  const lvl = m[2].toUpperCase();
  const cls = lvl === 'OK'
    ? 'v6-log-lvl-ok'
    : lvl === 'INFO'
      ? 'v6-log-lvl-info'
      : lvl === 'WARN'
        ? 'v6-log-lvl-warn'
        : 'v6-log-lvl-err';
  return `<div class="v6-log-row"><span class="v6-log-ts">${_sEsc(m[1])}</span><span class="${cls}">${_sEsc(lvl)}</span><span>${_sEsc(m[3])}</span></div>`;
}

function setLiveLogFilter(level, btn) {
  studioState.liveFilter = level || 'all';
  document.querySelectorAll('[data-live-filter]').forEach(el => {
    el.classList.toggle('active', el === btn);
  });
  renderLiveLogs();
}

function toggleLiveAutoScroll(enabled) {
  studioState.liveAutoScroll = Boolean(enabled);
}

function renderLiveLogs() {
  const box = document.getElementById('live-event-stream');
  if (!box) return;
  const logs = studioState.liveLogs;
  if (!logs.length) {
    box.textContent = 'Ready. No events streamed yet.';
    return;
  }
  const f = studioState.liveFilter;
  const filtered = logs.filter(line => {
    const low = String(line).toLowerCase();
    if (f === 'warn') return low.includes('warn') || low.includes('err') || low.includes('fail');
    if (f === 'ok') return low.includes('ok') || low.includes('clear') || low.includes('complete') || low.includes('sync');
    if (f === 'info') return !low.includes('warn') && !low.includes('err') && !low.includes('fail');
    return true;
  });
  box.innerHTML = filtered.length
    ? filtered.map(_formatLiveLogLine).join('')
    : 'No events matching selected filter.';
  if (studioState.liveAutoScroll) {
    box.scrollTop = box.scrollHeight;
  }
}

function renderLiveView() {
  const st = studioState.botStatus || {};
  const running = studioState.botRunning;
  const rawState = String(st.state || (running ? 'RUNNING' : 'IDLE')).toUpperCase();
  const isPaused = Boolean(studioState.botPaused || rawState === 'PAUSED');
  const pillState = !running ? 'IDLE' : isPaused ? 'PAUSED' : 'RUNNING';
  const pillCls = !running ? '' : isPaused ? 'warn' : 'ok';

  const pill = document.getElementById('live-status-pill');
  if (pill) {
    pill.textContent = pillState;
    pill.className = `status-pill ${pillCls}`;
  }

  const pauseBtn = document.getElementById('live-pause-btn');
  if (pauseBtn) {
    pauseBtn.disabled = !running;
    pauseBtn.textContent = isPaused ? 'Resume' : 'Pause';
  }
  const stopBtn = document.getElementById('live-stop-btn');
  if (stopBtn) stopBtn.disabled = !running;

  const activeJob = studioState.jobs.find(j => j.id === studioState.activeJobId) || null;
  const jobNameEl = document.getElementById('live-job-name');
  const jobSubEl = document.getElementById('live-job-sub');
  if (jobNameEl) {
    jobNameEl.textContent = activeJob?.label || st.task || (running ? 'Active Automation' : 'No Active Job');
  }
  if (jobSubEl) {
    jobSubEl.textContent = running
      ? (isPaused ? 'Execution paused by operator' : 'Streaming live ticks from BotEngine')
      : 'Start a job from Overview or Queue Pipeline';
  }

  const done = Number(st.runs_completed ?? st.level ?? st.completed ?? 0);
  const target = Number(st.target_level ?? st.target_runs ?? activeJob?.config?.target ?? activeJob?.config?.runs ?? 0);
  const pct = target > 0 ? Math.min(100, Math.round((done / target) * 100)) : (running ? 15 : 0);

  const progLbl = document.getElementById('live-progress-label');
  if (progLbl) progLbl.textContent = target > 0 ? `Level / Run ${done} / ${target}` : `Level / Run ${done} / —`;
  const progBar = document.getElementById('live-progress-bar');
  if (progBar) progBar.setAttribute('aria-valuenow', String(pct));
  const progFill = document.getElementById('live-progress-fill');
  if (progFill) progFill.style.width = `${pct}%`;

  const etaEl = document.getElementById('live-meta-eta');
  if (etaEl) etaEl.textContent = `ETA: ${st.eta || '—'}`;
  const zeniEl = document.getElementById('live-meta-zeni');
  if (zeniEl) zeniEl.textContent = `Zeni/hr: ${st.zeni_per_hour || '—'}`;
  const streakEl = document.getElementById('live-meta-streak');
  if (streakEl) streakEl.textContent = `Win Streak: ${st.win_streak != null ? st.win_streak : '—'}`;

  const kState = document.getElementById('live-kpi-state');
  const kStateSub = document.getElementById('live-kpi-state-sub');
  const kDone = document.getElementById('live-kpi-done');
  const kAvg = document.getElementById('live-kpi-avg');
  const kRtt = document.getElementById('live-kpi-rtt');

  if (kState) kState.textContent = pillState;
  if (kStateSub) {
    kStateSub.textContent = running ? 'Active worker loop' : 'Waiting to start';
    kStateSub.className = `v6-kpi-sub ${running ? (isPaused ? 'warn' : 'ok') : ''}`;
  }
  if (kDone) kDone.textContent = String(done);
  if (kAvg) kAvg.textContent = st.avg_time_s ? _formatDuration(st.avg_time_s) : '—';
  if (kRtt) kRtt.textContent = studioState.lastLatencyMs != null ? `${studioState.lastLatencyMs} ms` : '—';

  renderLiveLogs();
}

function stopLivePolling() {
  if (studioState.livePollTimer !== null) {
    clearInterval(studioState.livePollTimer);
    studioState.livePollTimer = null;
  }
}

function startLivePolling() {
  if (studioState.livePollTimer !== null) return;
  studioState.livePollTimer = setInterval(() => {
    if (!studioState.botRunning) {
      stopLivePolling();
      return;
    }
    pollLiveStatus();
  }, 1000);
}

async function pollLiveStatus() {
  if (!_apiReady()) return;
  try {
    const res = await _studioApiCall('get_bot_status');
    const wasRunning = studioState.botRunning;
    studioState.botRunning = Boolean(res?.running);
    studioState.botStatus = res?.status && typeof res.status === 'object' ? res.status : {};
    studioState.botPaused = String(studioState.botStatus.state || '').toUpperCase() === 'PAUSED';
    if (Array.isArray(res?.logs)) studioState.liveLogs = res.logs;
    if (typeof res?.status?.latency_ms === 'number') {
      studioState.lastLatencyMs = Math.round(res.status.latency_ms);
    }

    if (wasRunning && !studioState.botRunning) {
      stopLivePolling();
      const finishedStatus = String(studioState.botStatus.state || '').toUpperCase() === 'ERROR' ? 'error' : 'done';
      const activeJob = studioState.jobs.find(j => j.id === studioState.activeJobId);
      studioState.recentRuns.unshift({
        label: activeJob?.label || studioState.botStatus.task || 'Automation Job',
        mode: activeJob?.mode || 'job',
        runs: Number(studioState.botStatus.runs_completed ?? studioState.botStatus.completed ?? 1),
        progress: `${Number(studioState.botStatus.runs_completed ?? studioState.botStatus.completed ?? 0)} done`,
        duration_s: Number(studioState.botStatus.elapsed_s ?? 0),
        stamina: Number(studioState.botStatus.stamina_spent ?? 0),
        status: finishedStatus,
      });
      if (studioState.queueRunning && studioState.activeJobId) {
        try {
          const adv = await _studioApiCall('advance_queue', [
            finishedStatus === 'done',
            Boolean(studioState.localPolicy.auto_advance),
          ]);
          if (Array.isArray(adv?.jobs)) studioState.jobs = adv.jobs;
          studioState.activeJobId = adv?.active_job_id || null;
          studioState.queueRunning = Boolean(adv?.running);
          if (adv?.advanced) {
            studioState.botRunning = true;
            studioState.botPaused = false;
            startLivePolling();
          }
          renderQueueView();
        } catch (advErr) {
          showStudioError('live', `Queue auto-advance failed: ${advErr.message}`);
        }
      }
      renderOverviewView();
    } else if (studioState.botRunning) {
      startLivePolling();
    } else {
      stopLivePolling();
    }

    clearStudioError('live');
  } catch (err) {
    showStudioError('live', `Status polling error: ${err.message}`);
    stopLivePolling();
  }
  renderLiveView();
}

async function toggleLivePause() {
  if (!studioState.botRunning) return;
  const method = studioState.botPaused ? 'resume_bot' : 'pause_bot';
  try {
    const res = await _studioApiCall(method);
    if (res?.status) studioState.botStatus = res.status;
    studioState.botPaused = !studioState.botPaused;
    clearStudioError('live');
  } catch (err) {
    showStudioError('live', `Pause/resume failed: ${err.message}`);
  }
  renderLiveView();
}

async function stopLiveRun() {
  if (!studioState.botRunning) return;
  try {
    const res = await _studioApiCall('stop_bot');
    studioState.botRunning = false;
    studioState.botPaused = false;
    if (res?.status) studioState.botStatus = res.status;
    stopLivePolling();
    if (studioState.queueRunning && studioState.activeJobId) {
      const activeJob = studioState.jobs.find(j => j.id === studioState.activeJobId);
      studioState.recentRuns.unshift({
        label: activeJob?.label || studioState.botStatus.task || 'Automation Job',
        mode: activeJob?.mode || 'job',
        runs: Number(studioState.botStatus.runs_completed ?? studioState.botStatus.completed ?? 0),
        progress: 'Stopped',
        duration_s: Number(studioState.botStatus.elapsed_s ?? 0),
        stamina: Number(studioState.botStatus.stamina_spent ?? 0),
        status: 'error',
      });
      try {
        const adv = await _studioApiCall('advance_queue', [false, false]);
        if (Array.isArray(adv?.jobs)) studioState.jobs = adv.jobs;
        studioState.activeJobId = adv?.active_job_id || null;
        studioState.queueRunning = Boolean(adv?.running);
        renderQueueView();
      } catch (_err) { /* ignore stop advance sync */ }
      renderOverviewView();
    }
    clearStudioError('live');
  } catch (err) {
    showStudioError('live', `Stop run failed: ${err.message}`);
  }
  renderLiveView();
}

/* ---------------- TAB ROUTING & INIT ---------------- */

const _V6_VIEW_ID_MAP = {
  overview: 'overview',
  queue: 'queue',
  live: 'live',
  mirror: 'mirror',
  telemetry: 'telemetry',
  home: 'overview',
  ai: 'queue',
  bot: 'live',
  adb: 'mirror',
  box: 'telemetry',
};

function _showStudioView(tabId, btnEl) {
  const resolved = _V6_VIEW_ID_MAP[tabId] || tabId;
  studioState.activeView = resolved;

  const activeBtn = btnEl || document.getElementById(`nav-${resolved}`);
  document.querySelectorAll('.nav-pill').forEach(t => {
    t.classList.remove('active');
    t.removeAttribute('aria-current');
  });
  if (activeBtn) {
    activeBtn.classList.add('active');
    activeBtn.setAttribute('aria-current', 'page');
  }

  ['overview', 'queue', 'live', 'mirror', 'telemetry'].forEach(v => {
    const node = document.getElementById(`view-${v}`);
    if (node) node.classList.toggle('hidden', v !== resolved);
  });

  if (resolved === 'overview') {
    refreshOverviewTelemetry();
  } else if (resolved === 'queue') {
    refreshQueueAndSafety();
  } else if (resolved === 'live') {
    pollLiveStatus();
  } else if (resolved === 'mirror' && typeof refreshAdbPanel === 'function') {
    refreshAdbPanel();
  } else if (resolved === 'telemetry' && typeof refreshTelemetryView === 'function') {
    refreshTelemetryView();
  }
}

if (typeof switchTab === 'function') {
  switchTab = _showStudioView;
}

window.addEventListener('DOMContentLoaded', () => {
  _showStudioView('overview', document.getElementById('nav-overview'));
  renderOverviewView();
  renderQueueView();
  renderLiveView();
});

window.addEventListener('pywebviewready', () => {
  refreshOverviewTelemetry();
  refreshQueueAndSafety();
  pollLiveStatus();
});
