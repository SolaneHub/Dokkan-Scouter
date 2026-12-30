/* PRECISION GLASS v6 — AUTOMATION STUDIO (Views 01 Overview, 03 Live Run) */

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
  safety: {
    stone_guard: true,
    max_runs: 0,
    watchdog_timeout_s: 180,
    refill_policy: 'meat_only',
    stop_on_box_full: true,
    auto_pause_on_disconnect: true,
    video_profile: '60fps_8m',
  },
  localPolicy: { auto_advance: true },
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
  return Boolean(window.pywebview?.api);
}

function _studioApiCall(methodName, args = [], timeoutMs = 12000) {
  if (!_apiReady() || typeof window.pywebview.api[methodName] !== 'function') {
    return Promise.reject(new Error(`API method unavailable: ${methodName}`));
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`${methodName} timed out`)), timeoutMs);
    Promise.resolve()
      .then(() => window.pywebview.api[methodName](...args))
      .then((res) => {
        clearTimeout(timer);
        resolve(res);
      })
      .catch((err) => {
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

function _statusToPill(status) {
  const s = String(status || 'pending').toLowerCase();
  if (s === 'running') return { label: 'RUNNING', cls: 'info' };
  if (s === 'done' || s === 'completed' || s === 'ok') return { label: 'DONE', cls: 'ok' };
  if (s === 'error' || s === 'failed') return { label: 'ERROR', cls: 'error' };
  if (s === 'paused') return { label: 'PAUSED', cls: 'warn' };
  return { label: 'QUEUED', cls: '' };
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
  const statusRuns = Number(studioState.botStatus?.runs_completed || 0);
  const totalRuns = Math.max(completed, statusRuns);
  if (runsVal) runsVal.textContent = String(totalRuns);
  if (runsSub) runsSub.textContent = totalRuns > 0 ? 'Current session' : 'No runs yet';

  const wins = studioState.recentRuns.filter((r) => r.status === 'done').length;
  const totalEntries = studioState.recentRuns.length;
  if (rateVal)
    rateVal.textContent = totalEntries ? `${Math.round((wins / totalEntries) * 100)}%` : '—';
  if (rateSub) {
    rateSub.textContent = totalEntries ? `${wins}/${totalEntries} completed` : 'Awaiting telemetry';
    rateSub.className = `v6-kpi-sub ${totalEntries && wins === totalEntries ? 'ok' : ''}`;
  }

  const staSpent = studioState.recentRuns.reduce((sum, r) => sum + (Number(r.stamina) || 0), 0);
  if (staVal) staVal.textContent = `${staSpent} STA`;

  const hasLatency = studioState.lastLatencyMs !== null && studioState.lastLatencyMs !== undefined;
  if (latVal) latVal.textContent = hasLatency ? `${studioState.lastLatencyMs} ms` : '—';
  if (latSub) {
    latSub.textContent = hasLatency ? 'Persistent shell RTT' : 'Device standby';
    latSub.className = `v6-kpi-sub ${hasLatency ? 'ok' : ''}`;
  }

  const tbody = document.getElementById('ov-runs-tbody');
  const countEl = document.getElementById('ov-runs-count');
  if (countEl)
    countEl.textContent = `${studioState.recentRuns.length} ${studioState.recentRuns.length === 1 ? 'entry' : 'entries'}`;
  if (!tbody) return;
  if (!studioState.recentRuns.length) {
    tbody.innerHTML =
      '<tr class="v6-empty-row"><td colspan="5" class="v6-table-empty">No runs recorded yet</td></tr>';
    return;
  }
  tbody.innerHTML = studioState.recentRuns
    .slice(0, 12)
    .map((r) => {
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
    if (tel.latency_ms !== null && tel.latency_ms !== undefined) {
      studioState.lastLatencyMs = Math.round(Number(tel.latency_ms));
    }
    clearStudioError('ov');
  } catch (err) {
    showStudioError('ov', `Telemetry refresh failed: ${err.message}`);
  }
  renderOverviewView();
}

/* ---------------- LIVE RUN COCKPIT (VIEW 03) ---------------- */

const _LIVE_LOG_LINE_RE = /^(\d{2}:\d{2}:\d{2})\s+(INFO|OK|WARN|ERR|ERROR)\s+(.*)$/i;

function _formatLiveLogLine(line) {
  const text = String(line || '');
  const m = text.match(_LIVE_LOG_LINE_RE);
  if (!m) return `<div class="v6-log-row"><span>${_sEsc(text)}</span></div>`;
  const lvl = m[2].toUpperCase();
  const cls =
    lvl === 'OK'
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
  for (const el of document.querySelectorAll('[data-live-filter]')) {
    el.classList.toggle('active', el === btn);
  }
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
  const filtered = logs.filter((line) => {
    const low = String(line).toLowerCase();
    if (f === 'warn') return low.includes('warn') || low.includes('err') || low.includes('fail');
    if (f === 'ok')
      return (
        low.includes('ok') ||
        low.includes('clear') ||
        low.includes('complete') ||
        low.includes('sync')
      );
    if (f === 'info') return !(low.includes('warn') || low.includes('err') || low.includes('fail'));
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
  const rawState = String(st.current_state || (running ? 'RUNNING' : 'IDLE')).toUpperCase();
  const isError = rawState === 'ERROR' || Boolean(st.last_error);
  const isPaused = Boolean(studioState.botPaused || st.paused || rawState === 'PAUSED');
  const pillState = !running
    ? isError
      ? 'ERROR'
      : 'IDLE'
    : isPaused
      ? 'PAUSED'
      : isError
        ? 'ERROR'
        : 'RUNNING';
  const pillCls = !running
    ? isError
      ? 'error'
      : ''
    : isPaused
      ? 'warn'
      : isError
        ? 'error'
        : 'ok';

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

  const activeJob = studioState.jobs.find((j) => j.id === studioState.activeJobId) || null;
  const taskName = st.task_type && st.task_type !== 'None' ? st.task_type : '';
  const jobNameEl = document.getElementById('live-job-name');
  const jobSubEl = document.getElementById('live-job-sub');
  if (jobNameEl) {
    jobNameEl.textContent =
      activeJob?.label || taskName || (running ? 'Active Automation' : 'No Active Job');
  }
  if (jobSubEl) {
    jobSubEl.textContent = running
      ? isPaused
        ? 'Execution paused by operator'
        : 'Streaming live ticks from BotEngine'
      : 'Start a job from Overview or Queue Pipeline';
  }

  const done = Number(st.runs_completed ?? 0);
  const target = Number(
    st.target_level ?? st.runs_target ?? activeJob?.config?.target ?? activeJob?.config?.runs ?? 0
  );
  const pct = target > 0 ? Math.min(100, Math.round((done / target) * 100)) : running ? 15 : 0;

  const progLbl = document.getElementById('live-progress-label');
  if (progLbl)
    progLbl.textContent =
      target > 0 ? `Level / Run ${done} / ${target}` : `Level / Run ${done} / —`;
  const progBar = document.getElementById('live-progress-bar');
  if (progBar) progBar.setAttribute('aria-valuenow', String(pct));
  const progFill = document.getElementById('live-progress-fill');
  if (progFill) progFill.style.width = `${pct}%`;

  const etaEl = document.getElementById('live-meta-eta');
  if (etaEl)
    etaEl.textContent = `ETA: ${st.eta_seconds !== null && st.eta_seconds !== undefined ? _formatDuration(st.eta_seconds) : '—'}`;
  const zeniVal = Number(st.zeni_per_hour_m);
  const zeniEl = document.getElementById('live-meta-zeni');
  if (zeniEl)
    zeniEl.textContent = `Zeni/hr: ${Number.isFinite(zeniVal) && zeniVal > 0 ? `${st.zeni_per_hour_m}M` : '—'}`;
  const streakEl = document.getElementById('live-meta-streak');
  if (streakEl)
    streakEl.textContent = `Win Streak: ${st.win_streak !== null && st.win_streak !== undefined ? st.win_streak : '—'}`;

  const kState = document.getElementById('live-kpi-state');
  const kStateSub = document.getElementById('live-kpi-state-sub');
  const kDone = document.getElementById('live-kpi-done');
  const kAvg = document.getElementById('live-kpi-avg');
  const kRtt = document.getElementById('live-kpi-rtt');

  if (kState) kState.textContent = pillState;
  if (kStateSub) {
    kStateSub.textContent = running ? 'Active worker loop' : 'Waiting to start';
    kStateSub.className = `v6-kpi-sub ${running ? (isPaused ? 'warn' : isError ? 'error' : 'ok') : isError ? 'error' : ''}`;
  }
  if (kDone) kDone.textContent = String(done);
  if (kAvg)
    kAvg.textContent =
      st.avg_run_seconds !== null && st.avg_run_seconds !== undefined
        ? _formatDuration(st.avg_run_seconds)
        : '—';
  if (kRtt)
    kRtt.textContent =
      studioState.lastLatencyMs !== null && studioState.lastLatencyMs !== undefined
        ? `${studioState.lastLatencyMs} ms`
        : '—';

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
    const st = res?.status && typeof res.status === 'object' ? res.status : {};
    studioState.botRunning = Boolean(res?.running);
    studioState.botStatus = st;
    studioState.botPaused = Boolean(
      st.paused || String(st.current_state || '').toUpperCase() === 'PAUSED'
    );
    if (Array.isArray(res?.logs)) studioState.liveLogs = res.logs;
    if (typeof st.latency_ms === 'number') {
      studioState.lastLatencyMs = Math.round(st.latency_ms);
    }

    const isErrorState =
      String(st.current_state || '').toUpperCase() === 'ERROR' || Boolean(st.last_error);
    let hadAdvError = false;

    if (wasRunning && !studioState.botRunning) {
      stopLivePolling();
      const finishedStatus = isErrorState ? 'error' : 'done';
      const activeJob = studioState.jobs.find((j) => j.id === studioState.activeJobId);
      const taskName = st.task_type && st.task_type !== 'None' ? st.task_type : '';
      studioState.recentRuns.unshift({
        label: activeJob?.label || taskName || 'Automation Job',
        mode: activeJob?.mode || 'job',
        runs: Number(st.runs_completed ?? 0),
        progress: `${Number(st.runs_completed ?? 0)} done`,
        duration_s: Number(st.elapsed_seconds ?? 0),
        stamina: Number(st.stamina_spent ?? 0),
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
          hadAdvError = true;
          showStudioError('live', `Queue auto-advance failed: ${advErr.message}`);
        }
      }
      renderOverviewView();
    } else if (studioState.botRunning) {
      startLivePolling();
    } else {
      stopLivePolling();
    }

    if (st.last_error) {
      showStudioError('live', st.last_error);
    } else if (!hadAdvError) {
      clearStudioError('live');
    }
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
      const activeJob = studioState.jobs.find((j) => j.id === studioState.activeJobId);
      const st = studioState.botStatus || {};
      const taskName = st.task_type && st.task_type !== 'None' ? st.task_type : '';
      studioState.recentRuns.unshift({
        label: activeJob?.label || taskName || 'Automation Job',
        mode: activeJob?.mode || 'job',
        runs: Number(st.runs_completed ?? 0),
        progress: 'Stopped',
        duration_s: Number(st.elapsed_seconds ?? 0),
        stamina: Number(st.stamina_spent ?? 0),
        status: 'error',
      });
      try {
        const adv = await _studioApiCall('advance_queue', [false, false]);
        if (Array.isArray(adv?.jobs)) studioState.jobs = adv.jobs;
        studioState.activeJobId = adv?.active_job_id || null;
        studioState.queueRunning = Boolean(adv?.running);
        renderQueueView();
      } catch {
        /* ignore stop advance sync */
      }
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
  for (const t of document.querySelectorAll('.nav-pill')) {
    t.classList.remove('active');
    t.removeAttribute('aria-current');
  }
  if (activeBtn) {
    activeBtn.classList.add('active');
    activeBtn.setAttribute('aria-current', 'page');
  }

  for (const v of ['overview', 'queue', 'live', 'mirror', 'telemetry']) {
    const node = document.getElementById(`view-${v}`);
    if (node) node.classList.toggle('hidden', v !== resolved);
  }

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
