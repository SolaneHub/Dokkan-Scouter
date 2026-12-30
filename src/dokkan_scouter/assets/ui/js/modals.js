/* PRECISION GLASS v6 — 4 DESKTOP MODALS (⌘K, New Job, Wireless Pair, Device Picker) */

const _JOB_MODE_PRESETS = {
  eza_999: {
    pillLabel: 'EZA 999',
    backendMode: 'eza',
    label: 'EZA 999 Climb',
    target: '999',
    runs: '',
    difficulty: '',
    use_boost: false,
    use_meat: false,
    auto_swap_links: false,
    fresh: false,
    stopCondition: 'target_level',
  },
  stage_link: {
    pillLabel: 'Stage / Link',
    backendMode: 'stage',
    label: 'Quest Link Farm',
    target: '',
    runs: '25',
    difficulty: 'super',
    use_boost: true,
    use_meat: true,
    auto_swap_links: true,
    fresh: false,
    stopCondition: 'max_runs',
  },
  box_scan: {
    pillLabel: 'Box Scan',
    backendMode: 'scan',
    label: 'Box OCR Scan',
    target: '',
    runs: '',
    difficulty: '',
    use_boost: false,
    use_meat: false,
    auto_swap_links: false,
    fresh: false,
    stopCondition: 'end_of_box',
  },
};

const _CMDK_COMMANDS = [
  { id: 'go-overview', label: 'Go to Overview', kbd: 'G O', run: () => goTab('overview') },
  { id: 'go-queue', label: 'Go to Queue Pipeline', kbd: 'G Q', run: () => goTab('queue') },
  { id: 'go-live', label: 'Go to Live Run Cockpit', kbd: 'G L', run: () => goTab('live') },
  { id: 'go-mirror', label: 'Go to Device Mirror', kbd: 'G M', run: () => goTab('mirror') },
  {
    id: 'go-telemetry',
    label: 'Go to Telemetry & Safety',
    kbd: 'G T',
    run: () => goTab('telemetry'),
  },
  { id: 'new-job', label: 'New Automation Job', kbd: 'N', run: () => openNewJobModal() },
  { id: 'pair', label: 'Wireless ADB Pairing', kbd: 'P', run: () => openWirelessPairingModal() },
  {
    id: 'capture',
    label: 'Capture Frame',
    kbd: 'C',
    run: () => {
      goTab('mirror');
      if (typeof adbScreenshot === 'function') adbScreenshot();
    },
  },
  {
    id: 'selfcheck',
    label: 'Run Self-Check',
    kbd: 'D',
    run: () => {
      goTab('telemetry');
      if (typeof runTelemetrySelfCheck === 'function') runTelemetrySelfCheck();
    },
  },
  {
    id: 'stop-bot',
    label: 'Pause / Stop Bot',
    kbd: 'S',
    run: () => {
      if (typeof studioState !== 'undefined' && studioState.botRunning) {
        toggleLivePause();
      } else {
        goTab('live');
      }
    },
  },
];

const _modalState = {
  cmdkQuery: '',
  cmdkIndex: 0,
  jobPresetKey: 'eza_999',
  qrSession: null,
};

function _mdEsc(val) {
  if (typeof esc === 'function') return esc(val);
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function _getModalEls() {
  return {
    modal: document.getElementById('modal'),
    body: document.getElementById('modal-body'),
  };
}

function _openModalShell(kind, html, extraClass = '') {
  const { modal, body } = _getModalEls();
  if (!(modal && body)) return false;
  body.dataset.kind = kind;
  body.className = `modal-card v6-modal ${extraClass}`.trim();
  body.innerHTML = html;
  modal.classList.remove('hidden');
  return true;
}

/* ---------------- MODAL 01 · COMMAND PALETTE (⌘K) ---------------- */

function _filteredCmdkItems() {
  const q = _modalState.cmdkQuery.trim().toLowerCase();
  if (!q) return _CMDK_COMMANDS;
  return _CMDK_COMMANDS.filter(
    (item) => item.label.toLowerCase().includes(q) || item.kbd.toLowerCase().includes(q)
  );
}

function _renderCmdkList() {
  const list = document.getElementById('cmdk-list');
  if (!list) return;
  const items = _filteredCmdkItems();
  if (!items.length) {
    list.innerHTML = '<div class="v6-cmdk-empty">No matching commands</div>';
    return;
  }
  if (_modalState.cmdkIndex >= items.length) _modalState.cmdkIndex = 0;
  if (_modalState.cmdkIndex < 0) _modalState.cmdkIndex = items.length - 1;
  list.innerHTML = items
    .map(
      (item, idx) => `
      <button type="button" role="option" aria-selected="${idx === _modalState.cmdkIndex}" class="v6-cmdk-item${idx === _modalState.cmdkIndex ? ' is-active' : ''}" data-cmd-idx="${idx}" onclick="executeCmdkItem(${idx})">
        <span>${_mdEsc(item.label)}</span>
        <kbd class="v6-cmdk-kbd">${_mdEsc(item.kbd)}</kbd>
      </button>`
    )
    .join('');
  list.querySelector('.is-active')?.scrollIntoView?.({ block: 'nearest' });
}

function onCmdkInput(val) {
  _modalState.cmdkQuery = String(val || '');
  _modalState.cmdkIndex = 0;
  _renderCmdkList();
}

function onCmdkKeydown(e) {
  const items = _filteredCmdkItems();
  if (!items.length) return;
  if (e.key === 'ArrowDown') {
    e.preventDefault();
    _modalState.cmdkIndex = (_modalState.cmdkIndex + 1) % items.length;
    _renderCmdkList();
  } else if (e.key === 'ArrowUp') {
    e.preventDefault();
    _modalState.cmdkIndex = (_modalState.cmdkIndex - 1 + items.length) % items.length;
    _renderCmdkList();
  } else if (e.key === 'Enter') {
    e.preventDefault();
    executeCmdkItem(_modalState.cmdkIndex);
  }
}

function executeCmdkItem(idx) {
  const items = _filteredCmdkItems();
  const item = items[idx];
  if (!item) return;
  if (typeof closeModal === 'function') closeModal();
  item.run();
}

function openCommandPalette() {
  const { modal, body } = _getModalEls();
  if (!(modal && body)) return;
  if (!modal.classList.contains('hidden') && body.dataset.kind === 'cmdk') {
    if (typeof closeModal === 'function') closeModal();
    return;
  }
  _modalState.cmdkQuery = '';
  _modalState.cmdkIndex = 0;
  _openModalShell(
    'cmdk',
    `
    <div class="v6-cmdk-search-wrap">
      <svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      <input id="cmdk-input" class="v6-cmdk-input" type="search" placeholder="Type a command or jump to view…" aria-label="Search commands" autocomplete="off" oninput="onCmdkInput(this.value)" onkeydown="onCmdkKeydown(event)" />
      <kbd class="v6-cmdk-kbd">ESC</kbd>
    </div>
    <div id="cmdk-list" class="v6-cmdk-list" role="listbox" aria-label="Quick commands"></div>
  `,
    'is-cmdk'
  );
  _renderCmdkList();
}

/* ---------------- MODAL 02 · NEW AUTOMATION JOB ---------------- */

function _normalizePresetKey(rawKey) {
  if (rawKey === 'quest_link' || rawKey === 'dokkan_medals' || rawKey === 'medals')
    return 'stage_link';
  return _JOB_MODE_PRESETS[rawKey] ? rawKey : 'eza_999';
}

function _renderNewJobFields(presetKey) {
  const p = _JOB_MODE_PRESETS[presetKey] || _JOB_MODE_PRESETS.eza_999;
  const labelInput = document.getElementById('nj-label');
  if (labelInput) labelInput.value = p.label;

  const box = document.getElementById('nj-dynamic-fields');
  if (!box) return;

  if (presetKey === 'eza_999') {
    box.innerHTML = `
      <div class="v6-field-row">
        <div class="v6-field">
          <label class="v6-field-lbl" for="nj-target">Target Level</label>
          <input id="nj-target" class="v6-input v6-mono-input" type="number" min="0" value="${_mdEsc(p.target)}" placeholder="999" />
        </div>
        <div class="v6-field">
          <label class="v6-field-lbl" for="nj-stop">Stop Condition</label>
          <select id="nj-stop" class="v6-select">
            <option value="target_level" selected>Reach Target Level</option>
            <option value="defeat">Stop on First Defeat</option>
          </select>
        </div>
      </div>`;
  } else if (presetKey === 'stage_link' || presetKey === 'medals') {
    box.innerHTML = `
      <div class="v6-field-row">
        <div class="v6-field">
          <label class="v6-field-lbl" for="nj-target">Max Runs</label>
          <input id="nj-target" class="v6-input v6-mono-input" type="number" min="0" value="${_mdEsc(p.runs)}" placeholder="0 = Unlimited" />
        </div>
        <div class="v6-field">
          <label class="v6-field-lbl" for="nj-preset">Stage Preset</label>
          <select id="nj-preset" class="v6-select">
            <option value="" ${!p.difficulty ? 'selected' : ''}>Auto</option>
            <option value="super" ${p.difficulty === 'super' ? 'selected' : ''}>Super (Quest Link)</option>
            <option value="super2" ${p.difficulty === 'super2' ? 'selected' : ''}>Super2 (Dokkan Event)</option>
            <option value="zhard" ${p.difficulty === 'zhard' ? 'selected' : ''}>Z-Hard (Fast)</option>
          </select>
        </div>
      </div>
      <div class="v6-check-row">
        <label class="v6-check-lbl"><input id="nj-boost" type="checkbox" ${p.use_boost ? 'checked' : ''} /> Use Boost</label>
        <label class="v6-check-lbl"><input id="nj-meat" type="checkbox" ${p.use_meat ? 'checked' : ''} /> Aged Meat Only</label>
        <label class="v6-check-lbl"><input id="nj-swap" type="checkbox" ${p.auto_swap_links ? 'checked' : ''} /> Auto-Swap Links</label>
      </div>`;
  } else {
    box.innerHTML = `
      <div class="v6-field-row">
        <div class="v6-field">
          <label class="v6-field-lbl" for="nj-target">Max Cards (0 = All)</label>
          <input id="nj-target" class="v6-input v6-mono-input" type="number" min="0" value="0" placeholder="0 = All" />
        </div>
        <div class="v6-field">
          <label class="v6-field-lbl" for="nj-stop">Stop Condition</label>
          <select id="nj-stop" class="v6-select">
            <option value="end_of_box" selected>End of Character Box</option>
            <option value="max_cards">Reach Card Cap</option>
          </select>
        </div>
      </div>
      <div class="v6-check-row">
        <label class="v6-check-lbl"><input id="nj-fresh" type="checkbox" /> Fresh Full Scan</label>
      </div>`;
  }
}

const _PAIR_PORT_DIGITS_RE = /^\d+$/;
const _PAIR_CODE_6_RE = /^\d{6}$/;

function selectJobPreset(presetKey, btnEl) {
  _modalState.jobPresetKey = _normalizePresetKey(presetKey);
  for (const el of document.querySelectorAll('#nj-mode-pills .v6-mode-pill')) {
    const isActive = el === btnEl || el.dataset.preset === _modalState.jobPresetKey;
    el.classList.toggle('active', isActive);
    el.setAttribute('aria-pressed', String(isActive));
  }
  _renderNewJobFields(_modalState.jobPresetKey);
}

function openNewJobModal(profileKey = '') {
  const key = _normalizePresetKey(profileKey);
  _modalState.jobPresetKey = key;
  const p = _JOB_MODE_PRESETS[key];
  const pillsHtml = Object.entries(_JOB_MODE_PRESETS)
    .map(
      ([k, cfg]) =>
        `<button type="button" class="v6-mode-pill${k === key ? ' active' : ''}" data-preset="${k}" aria-pressed="${k === key}" onclick="selectJobPreset('${k}', this)">${_mdEsc(cfg.pillLabel)}</button>`
    )
    .join('');

  _openModalShell(
    'new-job',
    `
    <div class="v6-m-head">
      <div>
        <h2 class="v6-m-title">New Automation Job</h2>
        <p class="v6-m-sub">Configure parameters, append to queue, or launch immediately</p>
      </div>
      <button type="button" class="v6-m-close" onclick="closeModal()" aria-label="Close">×</button>
    </div>
    <div class="v6-m-body">
      <div id="nj-err" class="inline-err hidden" role="alert"></div>
      <div class="v6-field">
        <span class="v6-field-lbl">Automation Mode</span>
        <div id="nj-mode-pills" class="v6-mode-pills" role="group" aria-label="Automation mode">
          ${pillsHtml}
        </div>
      </div>
      <div class="v6-field">
        <label class="v6-field-lbl" for="nj-label">Job Name</label>
        <input id="nj-label" class="v6-input" type="text" value="${_mdEsc(p.label)}" maxlength="60" />
      </div>
      <div id="nj-dynamic-fields" class="v6-form-grid"></div>
    </div>
    <div class="v6-m-foot">
      <button type="button" class="btn-ghost" onclick="closeModal()">Cancel</button>
      <div class="v6-m-foot-right">
        <button type="button" class="btn-ghost" onclick="submitNewJob(false)">Add to Queue</button>
        <button type="button" class="btn-primary" onclick="submitNewJob(true)">Start Now</button>
      </div>
    </div>
  `
  );
  _renderNewJobFields(key);
}

async function submitNewJob(startNow) {
  const errEl = document.getElementById('nj-err');
  errEl?.classList.add('hidden');
  const p = _JOB_MODE_PRESETS[_modalState.jobPresetKey] || _JOB_MODE_PRESETS.eza_999;
  const mode = p.backendMode;
  const label = String(document.getElementById('nj-label')?.value || p.label).trim();
  const targetVal = String(document.getElementById('nj-target')?.value || '').trim();
  const stopCondition = String(
    document.getElementById('nj-stop')?.value || p.stopCondition || ''
  ).trim();
  const presetEl = document.getElementById('nj-preset');
  const difficulty = presetEl ? presetEl.value || null : p.difficulty || null;
  const config = {
    target: mode === 'eza' ? targetVal : '',
    runs: mode === 'stage' && targetVal ? Number(targetVal) : null,
    difficulty: mode === 'stage' ? difficulty : '',
    max_cards: mode === 'scan' && targetVal ? Number(targetVal) : 0,
    use_boost: Boolean(document.getElementById('nj-boost')?.checked),
    use_meat: Boolean(document.getElementById('nj-meat')?.checked),
    auto_swap_links: Boolean(document.getElementById('nj-swap')?.checked),
    fresh: Boolean(document.getElementById('nj-fresh')?.checked),
  };

  if (mode === 'eza') {
    if (stopCondition === 'defeat') {
      config.auto_recover = false;
      config.stop_condition = 'defeat';
    } else {
      config.auto_recover = true;
      config.stop_condition = 'target_level';
    }
  } else if (mode === 'scan') {
    if (stopCondition === 'end_of_box') {
      config.max_cards = 0;
    } else if (stopCondition === 'max_cards' && config.max_cards <= 0) {
      if (errEl) {
        errEl.textContent = 'Enter a positive card limit for Reach Card Cap.';
        errEl.classList.remove('hidden');
      }
      return;
    }
  }

  try {
    const res = await window.pywebview.api.add_queue_job(mode, label, config);
    if (!res?.ok) {
      if (errEl) {
        errEl.textContent = res?.error || 'Could not queue job.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    if (typeof studioState !== 'undefined') {
      studioState.jobs = Array.isArray(res.jobs) ? res.jobs : studioState.jobs;
    }
    if (typeof renderQueueView === 'function') renderQueueView();
    if (typeof closeModal === 'function') closeModal();

    if (startNow) {
      const startRes = await window.pywebview.api.start_queue_job(res.job.id);
      if (typeof studioState !== 'undefined') {
        if (Array.isArray(startRes?.jobs)) studioState.jobs = startRes.jobs;
        studioState.activeJobId = startRes?.active_job_id ?? null;
        studioState.queueRunning = Boolean(startRes?.running);
      }
      if (!startRes?.ok) {
        const msg = startRes?.error || 'Failed to start queued job';
        goTab('live');
        if (typeof renderLiveView === 'function') renderLiveView();
        if (typeof showStudioError === 'function') showStudioError('live', msg);
        if (typeof pollLiveStatus === 'function') {
          await pollLiveStatus();
          if (typeof showStudioError === 'function') showStudioError('live', msg);
        }
        return;
      }
      if (typeof studioState !== 'undefined') {
        studioState.botRunning = true;
        studioState.botPaused = false;
        studioState.botStatus = startRes.bot_result?.status || {};
        if (typeof startLivePolling === 'function') startLivePolling();
      }
      goTab('live');
      if (typeof renderLiveView === 'function') renderLiveView();
    } else {
      goTab('queue');
    }
  } catch (err) {
    if (errEl) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    }
  }
}

/* ---------------- MODAL 03 · WIRELESS ADB PAIRING ---------------- */

function openWirelessPairingModal() {
  const currentProfile =
    (typeof studioState !== 'undefined' && studioState?.safety?.video_profile) || '60fps_8m';
  _openModalShell(
    'pair',
    `
    <div class="v6-m-head">
      <div>
        <h2 class="v6-m-title">Wireless ADB Pairing</h2>
        <p class="v6-m-sub">Pair over Android Wireless Debugging QR or bridge an active USB session</p>
      </div>
      <button type="button" class="v6-m-close" onclick="closeModal()" aria-label="Close">×</button>
    </div>
    <div class="v6-m-body">
      <div id="pair-modal-err" class="inline-err hidden" role="alert"></div>
      <div class="v6-pair-grid">
        <div class="v6-pair-fields">
          <div class="v6-field">
            <label class="v6-field-lbl" for="pair-ip-port">IP &amp; Port</label>
            <input id="pair-ip-port" class="v6-input v6-pair-input" type="text" placeholder="192.168.1.50:37421" />
          </div>
          <div class="v6-field">
            <label class="v6-field-lbl" for="pair-code">Pairing Code</label>
            <input id="pair-code" class="v6-input v6-pair-input" type="text" placeholder="482910" maxlength="6" />
          </div>
          <div class="v6-field">
            <label class="v6-field-lbl" for="pair-video-profile">Video Profile</label>
            <select id="pair-video-profile" class="v6-select v6-pair-input">
              <option value="60fps_8m" ${currentProfile === '60fps_8m' ? 'selected' : ''}>60 FPS · 8 Mbps (Balanced)</option>
              <option value="60fps_16m" ${currentProfile === '60fps_16m' ? 'selected' : ''}>60 FPS · 16 Mbps (Sharp)</option>
              <option value="30fps_4m" ${currentProfile === '30fps_4m' ? 'selected' : ''}>30 FPS · 4 Mbps (Low Latency)</option>
            </select>
          </div>
          <div id="pair-modal-msg" class="v6-mono-muted" aria-live="polite">Generating pairing QR…</div>
        </div>
        <div class="v6-qr-card">
          <div class="v6-qr-frame">
            <img id="pair-qr-img" class="v6-qr-card-img hidden" alt="Wireless debugging QR code" />
            <svg id="pair-qr-placeholder" class="v6-qr-card-img" viewBox="0 0 21 21" aria-hidden="true">
              <rect width="21" height="21" fill="#ffffff"/>
              <path fill="#08090a" d="M1 1h7v7H1zM2 2v5h5V2zM3 3h3v3H3zM13 1h7v7h-7zM14 2v5h5V2zM15 3h3v3h-3zM1 13h7v7H1zM2 14v5h5v-5zM3 15h3v3H3zM10 1h1v1h-1zM10 3h2v2h-2zM9 6h2v1H9zM1 9h2v2H1zM4 10h2v1H4zM7 9h2v2H7zM10 9h3v2h-3zM14 10h2v1h-2zM18 9h2v2h-2zM10 13h2v2h-2zM13 13h3v1h-3zM17 13h3v2h-3zM10 16h3v1h-3zM14 15h2v3h-2zM17 17h3v3h-3zM10 18h2v2h-2zM14 19h2v1h-2z"/>
            </svg>
          </div>
          <span class="v6-qr-card-cap">Scan to Pair</span>
        </div>
      </div>
    </div>
    <div class="v6-m-foot">
      <span class="v6-ready-ind"><span class="v6-ready-dot" aria-hidden="true"></span><span>ADB ready</span></span>
      <div class="v6-m-foot-right">
        <button type="button" class="btn-ghost" onclick="generatePairingQr()">Refresh QR</button>
        <button id="pair-submit-btn" type="button" class="btn-primary" onclick="submitWirelessPair()">Pair &amp; Save</button>
      </div>
    </div>
  `
  );
  generatePairingQr();
}

async function generatePairingQr() {
  if (!window.pywebview?.api) return;
  const msg = document.getElementById('pair-modal-msg');
  const errEl = document.getElementById('pair-modal-err');
  errEl?.classList.add('hidden');
  try {
    const res = await window.pywebview.api.build_wireless_qr();
    if (!res?.ok) {
      if (msg) msg.textContent = 'QR unavailable — use USB to Wi-Fi bridge.';
      return;
    }
    _modalState.qrSession = { service_name: res.service_name, password: res.password };
    const img = document.getElementById('pair-qr-img');
    const ph = document.getElementById('pair-qr-placeholder');
    if (res.qr_svg && img) {
      img.src = res.qr_svg;
      img.classList.remove('hidden');
      ph?.classList.add('hidden');
    }
    const codeInput = document.getElementById('pair-code');
    if (codeInput && !codeInput.value && res.password) {
      codeInput.placeholder = String(res.password);
    }
    if (msg) msg.textContent = 'Scan QR in Developer Options → Wireless Debugging.';
  } catch (err) {
    if (errEl) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    }
  }
}

async function submitWirelessPair() {
  if (!window.pywebview?.api) return;
  const msg = document.getElementById('pair-modal-msg');
  const errEl = document.getElementById('pair-modal-err');
  const submitBtn = document.getElementById('pair-submit-btn');
  errEl?.classList.add('hidden');
  if (submitBtn) submitBtn.disabled = true;
  try {
    const ipPortInput = document.getElementById('pair-ip-port');
    const ipPortVal = String(ipPortInput?.value || '').trim();
    const codeVal = String(document.getElementById('pair-code')?.value || '').trim();
    if (ipPortVal) {
      const colonIdx = ipPortVal.lastIndexOf(':');
      const host = colonIdx > 0 ? ipPortVal.slice(0, colonIdx).trim() : '';
      const port = colonIdx > 0 ? ipPortVal.slice(colonIdx + 1).trim() : '';
      const portNum = Number(port);
      if (!(host && _PAIR_PORT_DIGITS_RE.test(port)) || portNum < 1 || portNum > 65535) {
        if (errEl) {
          errEl.textContent = 'Enter IP & Port in host:port format.';
          errEl.classList.remove('hidden');
        }
        ipPortInput?.setAttribute('aria-invalid', 'true');
        ipPortInput?.focus?.();
        return;
      }
      ipPortInput?.setAttribute('aria-invalid', 'false');
      if (!_PAIR_CODE_6_RE.test(codeVal)) {
        if (errEl) {
          errEl.textContent = 'Pairing code must be 6 digits when pairing by IP & Port.';
          errEl.classList.remove('hidden');
        }
        return;
      }
    } else {
      ipPortInput?.setAttribute('aria-invalid', 'false');
    }

    const videoProfile = String(document.getElementById('pair-video-profile')?.value || '60fps_8m');
    const safetyRes = await window.pywebview.api.update_safety_config({
      video_profile: videoProfile,
    });
    if (safetyRes?.config && typeof studioState !== 'undefined') {
      studioState.safety = { ...studioState.safety, ...safetyRes.config };
    }

    let res;
    if (ipPortVal) {
      res = await window.pywebview.api.pair_wireless(ipPortVal, codeVal);
    } else if (_modalState.qrSession) {
      res = await window.pywebview.api.complete_wireless_qr(
        _modalState.qrSession.service_name,
        codeVal || _modalState.qrSession.password
      );
    } else {
      res = await window.pywebview.api.enable_wifi_adb();
    }
    if (!res?.ok) {
      if (errEl) {
        errEl.textContent = res?.error || 'Pairing failed.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    if (msg) msg.textContent = `Paired: ${res.serial}`;
    if (typeof refreshAdbPanel === 'function') await refreshAdbPanel();
    if (typeof closeModal === 'function') closeModal();
  } catch (err) {
    if (errEl) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    }
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
}

/* ---------------- MODAL 04 · ADB DEVICE PICKER ---------------- */

function _renderPickerDeviceRow(d, activeSerial) {
  const s = String(d.serial || '');
  const status = String(d.status || 'device');
  const authorized = status === 'device';
  const isActive = authorized && activeSerial && s === activeSerial;
  const tr =
    typeof _classifyAdbTransport === 'function'
      ? _classifyAdbTransport(s)
      : { label: s.includes(':') ? 'Wi-Fi' : 'USB', cls: 'info' };

  const btn = isActive
    ? `<button type="button" class="btn-ghost v6-btn-sm" onclick="pickerConnectDevice('${_mdEsc(s)}')">Active</button>`
    : authorized
      ? `<button type="button" class="btn-primary v6-btn-sm" onclick="pickerConnectDevice('${_mdEsc(s)}')">Connect</button>`
      : `<button type="button" class="btn-ghost v6-btn-sm" disabled>${_mdEsc(status)}</button>`;

  return `
    <div class="v6-dev-row${isActive ? ' is-active' : ''}">
      <div class="v6-dev-left">
        <span class="v6-dev-dot${authorized ? ' ok' : ''}" aria-hidden="true"></span>
        <div class="v6-dev-meta">
          <span class="v6-dev-model">${_mdEsc(d.model || s)}</span>
          <span class="v6-dev-serial">${_mdEsc(s)}</span>
        </div>
      </div>
      <div class="v6-dev-right">
        <span class="status-pill ${tr.cls}">${_mdEsc(tr.label)}</span>
        ${btn}
      </div>
    </div>`;
}

async function openDeviceModal() {
  _openModalShell(
    'devices',
    `
    <div class="v6-m-head">
      <div>
        <h2 class="v6-m-title">ADB Device Picker</h2>
        <p class="v6-m-sub">Scanning attached USB, Wi-Fi, and emulator targets…</p>
      </div>
      <button type="button" class="v6-m-close" onclick="closeModal()" aria-label="Close">×</button>
    </div>
    <div class="v6-m-body">
      <div class="v6-mono-muted">Checking environment…</div>
    </div>
  `
  );
  if (!window.pywebview?.api) return;
  try {
    const diag = await window.pywebview.api.diagnose_environment();
    const r = diag?.report || {};
    const devs = Array.isArray(r.devices) ? r.devices : [];
    let activeSerial = '';
    if (typeof window.pywebview.api.get_device_telemetry === 'function') {
      try {
        const tr = await window.pywebview.api.get_device_telemetry();
        activeSerial = tr?.telemetry?.serial || '';
      } catch {
        /* ignore */
      }
    }
    const rowsHtml = devs.length
      ? devs.map((d) => _renderPickerDeviceRow(d, activeSerial)).join('')
      : '<div class="v6-dev-empty">No ADB devices detected. Connect via USB or Wireless Pairing.</div>';

    _openModalShell(
      'devices',
      `
      <div class="v6-m-head">
        <div>
          <h2 class="v6-m-title">ADB Device Picker</h2>
          <p class="v6-m-sub">${devs.length} device${devs.length === 1 ? '' : 's'} detected</p>
        </div>
        <button type="button" class="v6-m-close" onclick="closeModal()" aria-label="Close">×</button>
      </div>
      <div class="v6-m-body">
        <div class="side-row">
          <span class="status-pill ${r.adb_ok ? 'ok' : 'error'}">ADB ${_mdEsc(r.adb_version || (r.adb_ok ? 'OK' : 'Missing'))}</span>
          <span class="status-pill ${r.scrcpy_ok ? 'ok' : 'warn'}">scrcpy ${_mdEsc(r.scrcpy_version || (r.scrcpy_ok ? 'OK' : 'Missing'))}</span>
          <span class="status-pill ok">Python ${_mdEsc(r.python_version || '3.12+')}</span>
        </div>
        <div class="v6-dev-list">${rowsHtml}</div>
        <div id="diag-msg" class="v6-mono-muted" aria-live="polite"></div>
      </div>
      <div class="v6-m-foot">
        <button type="button" class="btn-primary v6-btn-sm" onclick="pickerConnectUsb()">Connect USB</button>
        <div class="v6-m-foot-right">
          <button type="button" class="btn-ghost v6-btn-sm" onclick="pickerInspectScreen()">Inspect Screen</button>
          <button type="button" class="btn-ghost v6-btn-sm" onclick="pickerStartScrcpy()">Start scrcpy</button>
        </div>
      </div>
    `
    );
  } catch (err) {
    _openModalShell(
      'devices',
      `
      <div class="v6-m-head">
        <div><h2 class="v6-m-title">ADB Device Picker</h2></div>
        <button type="button" class="v6-m-close" onclick="closeModal()" aria-label="Close">×</button>
      </div>
      <div class="inline-err">${_mdEsc(err.message)}</div>
    `
    );
  }
}

async function pickerConnectDevice(serial) {
  const msg = document.getElementById('diag-msg');
  try {
    const res = await window.pywebview.api.connect_device(serial);
    if (msg) msg.textContent = res?.ok ? `Connected: ${res.serial}` : res?.error || 'Failed';
    if (res?.ok && typeof refreshAdbPanel === 'function') await refreshAdbPanel();
  } catch (err) {
    if (msg) msg.textContent = err.message;
  }
}

async function pickerConnectUsb() {
  const msg = document.getElementById('diag-msg');
  if (msg) msg.textContent = 'Connecting via USB…';
  try {
    const res = await window.pywebview.api.connect_usb();
    if (msg)
      msg.textContent = res?.ok
        ? `USB Connected: ${res.serial}`
        : res?.error || 'USB connect failed';
    if (res?.ok && typeof refreshAdbPanel === 'function') await refreshAdbPanel();
  } catch (err) {
    if (msg) msg.textContent = err.message;
  }
}

async function pickerInspectScreen() {
  const msg = document.getElementById('diag-msg');
  try {
    const res = await window.pywebview.api.inspect_screen_state();
    if (msg)
      msg.textContent = res?.ok ? `Detected State: ${res.state}` : res?.error || 'Inspect failed';
  } catch (err) {
    if (msg) msg.textContent = err.message;
  }
}

async function pickerStartScrcpy() {
  const msg = document.getElementById('diag-msg');
  try {
    const res = await window.pywebview.api.toggle_scrcpy(true);
    if (msg) msg.textContent = res?.ok ? 'scrcpy started.' : res?.error || 'scrcpy failed';
  } catch (err) {
    if (msg) msg.textContent = err.message;
  }
}

function _applyPlatformShortcutHints() {
  const plat = String(
    navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || ''
  ).toLowerCase();
  const isMac = plat.includes('mac') || plat.includes('iphone') || plat.includes('ipad');
  for (const el of document.querySelectorAll('.cmdk-kbd .kbd-sym')) {
    el.textContent = isMac ? '⌘' : 'Ctrl';
    el.classList.toggle('is-text', !isMac);
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _applyPlatformShortcutHints, { once: true });
} else {
  _applyPlatformShortcutHints();
}
