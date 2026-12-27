/* PRECISION GLASS v6 — VIEWS 04 (Device Mirror) & 05 (Telemetry & Safety) */

const _telState = {
  autoPauseOnDisconnect: true,
};

function _mEsc(val) {
  if (typeof esc === 'function') return esc(val);
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function _classifyAdbTransport(serial) {
  const s = String(serial || '');
  if (!s) return { label: '—', cls: '' };
  if (s.startsWith('emulator-') || s.startsWith('127.0.0.1:') || s.startsWith('localhost:')) {
    return { label: 'Emulator', cls: 'warn' };
  }
  if (s.includes('_adb-tls-connect._tcp') || /^\d+\.\d+\.\d+\.\d+:\d+$/.test(s)) {
    return { label: 'Wi-Fi', cls: 'info' };
  }
  return { label: 'USB', cls: 'ok' };
}

function _setMirrorError(msg) {
  const el = document.getElementById('mirror-err');
  if (!el) return;
  if (!msg) {
    el.classList.add('hidden');
    el.innerHTML = '';
    return;
  }
  el.innerHTML = `<span>${_mEsc(msg)}</span><button type="button" class="inline-err-close" aria-label="Dismiss error" onclick="_setMirrorError('')">×</button>`;
  el.classList.remove('hidden');
}

function _setTelemetryError(msg) {
  const el = document.getElementById('tel-err');
  if (!el) return;
  if (!msg) {
    el.classList.add('hidden');
    el.innerHTML = '';
    return;
  }
  el.innerHTML = `<span>${_mEsc(msg)}</span><button type="button" class="inline-err-close" aria-label="Dismiss error" onclick="_setTelemetryError('')">×</button>`;
  el.classList.remove('hidden');
}

function _updateDeviceRailCard(devices, latencyMs) {
  const chip = document.getElementById('adb-chip');
  if (!chip) return;
  const d0 = Array.isArray(devices) && devices.length ? devices[0] : null;
  const tr = d0 ? _classifyAdbTransport(d0.serial) : { label: 'Disconnected', cls: '' };
  const sub = d0
    ? [tr.label, latencyMs != null ? `${Math.round(latencyMs)} ms` : 'ADB Ready'].join(' · ')
    : 'Disconnected';
  chip.innerHTML = `<span class="device-card-top"><span class="device-card-name">${_mEsc(d0 ? (d0.model || d0.serial) : 'No Device')}</span><span class="status-dot" aria-hidden="true"></span></span><span class="device-card-sub">${_mEsc(sub)}</span>`;
  chip.classList.toggle('online', Boolean(d0));
}

async function refreshAdbPanel() {
  if (!window.pywebview?.api) return;
  try {
    const res = await window.pywebview.api.diagnose_environment();
    const r = res?.report || {};
    const devs = Array.isArray(r.devices) ? r.devices : [];
    let tel = {};
    if (typeof window.pywebview.api.get_device_telemetry === 'function') {
      try {
        const tr = await window.pywebview.api.get_device_telemetry();
        tel = tr?.telemetry || {};
      } catch (_err) { /* ignore telemetry fallback */ }
    }

    const latMs = tel.latency_ms != null ? Math.round(Number(tel.latency_ms)) : null;
    if (typeof studioState !== 'undefined' && latMs != null) {
      studioState.lastLatencyMs = latMs;
    }

    const serial = tel.serial || devs[0]?.serial || '';
    const trInfo = _classifyAdbTransport(serial);

    const hPill = document.getElementById('adb-health-pill');
    if (hPill) {
      hPill.textContent = tel.shell_alive ? `HEALTHY · ${latMs ?? 0}ms` : (devs.length ? 'READY' : 'OFFLINE');
      hPill.className = `status-pill ${tel.shell_alive || devs.length ? 'ok' : 'warn'}`;
    }

    const fpsBadge = document.getElementById('mirror-fps-badge');
    if (fpsBadge) {
      fpsBadge.textContent = r.scrcpy_ok ? '60 FPS · SCRCPY' : 'SCRCPY MISSING';
      fpsBadge.className = `status-pill ${r.scrcpy_ok ? 'info' : 'warn'}`;
    }

    const resEl = document.getElementById('spec-resolution');
    if (resEl) resEl.textContent = tel.resolution || '—';
    const osEl = document.getElementById('spec-os');
    if (osEl) osEl.textContent = tel.android_os || '—';
    const trEl = document.getElementById('spec-transport');
    if (trEl) trEl.textContent = serial ? trInfo.label : 'Disconnected';
    const latEl = document.getElementById('spec-latency');
    if (latEl) latEl.textContent = latMs != null ? `${latMs} ms` : '—';

    const stageSub = document.getElementById('adb-stage-sub');
    if (stageSub) {
      stageSub.textContent = [tel.resolution && tel.resolution !== '—' ? tel.resolution : '', latMs != null ? `${latMs}ms RTT` : ''].filter(Boolean).join(' · ');
    }

    _updateDeviceRailCard(devs, latMs);
    _setMirrorError('');
  } catch (err) {
    _setMirrorError(`Mirror refresh failed: ${err.message}`);
  }
}

async function adbQuickAction(action) {
  const msg = document.getElementById('adb-conn-msg');
  if (msg) msg.textContent = `Running ${action}...`;
  try {
    const res = await window.pywebview.api.adb_quick_action(action);
    if (!res?.ok) {
      if (msg) msg.textContent = '';
      _setMirrorError(res?.error || `Action failed: ${action}`);
      return;
    }
    if (msg) msg.textContent = res.message || 'Done.';
    _setMirrorError('');
    if (action === 'restart_adb') await refreshAdbPanel();
  } catch (err) {
    if (msg) msg.textContent = '';
    _setMirrorError(`Action error: ${err.message}`);
  }
}

async function adbScrcpy(enable) {
  const msg = document.getElementById('screen-msg');
  try {
    const res = await window.pywebview.api.toggle_scrcpy(Boolean(enable));
    if (!res?.ok) {
      _setMirrorError(res?.error || 'scrcpy command failed.');
      return;
    }
    if (msg) msg.textContent = enable ? 'scrcpy mirror started.' : 'scrcpy mirror stopped.';
    const pill = document.getElementById('adb-state-pill');
    if (pill && enable) {
      pill.textContent = 'MIRRORING';
      pill.className = 'status-pill info';
    }
    _setMirrorError('');
  } catch (err) {
    _setMirrorError(`scrcpy error: ${err.message}`);
  }
}

async function adbInspect() {
  const msg = document.getElementById('screen-msg');
  const pill = document.getElementById('adb-state-pill');
  if (msg) msg.textContent = 'Inspecting screen state...';
  try {
    const res = await window.pywebview.api.inspect_screen_state();
    if (!res?.ok) {
      _setMirrorError(res?.error || 'Screen inspection failed.');
      return;
    }
    if (pill) {
      pill.textContent = String(res.state || 'UNKNOWN');
      pill.className = 'status-pill ok';
    }
    if (msg) msg.textContent = `Detected State: ${res.state}`;
    _setMirrorError('');
  } catch (err) {
    _setMirrorError(`Inspect error: ${err.message}`);
  }
}

async function adbScreenshot() {
  const msg = document.getElementById('screen-msg');
  const img = document.getElementById('shot-img');
  const ph = document.getElementById('mirror-placeholder');
  if (msg) msg.textContent = 'Capturing frame...';
  try {
    const res = await window.pywebview.api.capture_screenshot();
    if (!res?.ok || !res.data_url) {
      _setMirrorError(res?.error || 'Screenshot capture failed.');
      return;
    }
    if (img) {
      img.src = res.data_url;
      img.classList.remove('hidden');
    }
    if (ph) ph.classList.add('hidden');
    if (msg) msg.textContent = 'Frame captured.';
    _setMirrorError('');
  } catch (err) {
    _setMirrorError(`Capture error: ${err.message}`);
  }
}

/* ---------------- VIEW 05 · TELEMETRY & SAFETY ---------------- */

function _setDiagRow(idKey, detail, status) {
  const detEl = document.getElementById(`diag-det-${idKey}`);
  const pillEl = document.getElementById(`diag-pill-${idKey}`);
  if (detEl) detEl.textContent = String(detail || '—');
  if (pillEl) {
    const s = String(status || 'MISSING').toUpperCase();
    pillEl.textContent = s;
    pillEl.className = `status-pill ${s === 'READY' ? 'ok' : s === 'WARN' ? 'warn' : 'error'}`;
  }
}

function _applySafetyInputs(cfg) {
  if (!cfg) return;
  const sg = document.getElementById('tel-stone-guard');
  if (sg) sg.checked = Boolean(cfg.stone_guard);
  const mr = document.getElementById('tel-max-runs');
  if (mr) mr.value = String(cfg.max_runs ?? 0);
  const wd = document.getElementById('tel-watchdog-s');
  if (wd) wd.value = String(cfg.watchdog_timeout_s ?? 180);
  const ap = document.getElementById('tel-autopause');
  if (ap) ap.checked = Boolean(_telState.autoPauseOnDisconnect);
}

async function refreshTelemetryView() {
  if (!window.pywebview?.api) return;
  try {
    const sRes = await window.pywebview.api.get_safety_config();
    if (sRes?.config) {
      if (typeof studioState !== 'undefined') {
        studioState.safety = { ...studioState.safety, ...sRes.config };
      }
      _applySafetyInputs(sRes.config);
    }
    _setTelemetryError('');
  } catch (err) {
    _setTelemetryError(`Safety config load failed: ${err.message}`);
  }
  await runTelemetrySelfCheck();
}

async function runTelemetrySelfCheck() {
  if (!window.pywebview?.api) return;
  const btn = document.getElementById('tel-selfcheck-btn');
  if (btn) btn.disabled = true;
  try {
    const res = await window.pywebview.api.diagnose_environment();
    if (!res?.ok) {
      _setTelemetryError(res?.error || 'Self-check failed.');
      return;
    }
    const r = res.report || {};
    const adbVer = r.adb_version || (r.adb_ok ? 'Available' : 'Not found in PATH');
    const scrcpyVer = r.scrcpy_version || (r.scrcpy_ok ? 'Available' : 'Not installed');
    const cvOk = r.opencv_ok !== false;
    const ocrOk = r.ocr_ok !== false && r.rapidocr_ok !== false;
    const hwLabel = r.hw_accel || r.gpu || `Python ${r.python_version || '3.12+'} CPU/ONNX`;

    _setDiagRow('adb', r.adb_ok ? `adb ${adbVer}` : adbVer, r.adb_ok ? 'READY' : 'MISSING');
    _setDiagRow('scrcpy', r.scrcpy_ok ? `scrcpy ${scrcpyVer}` : scrcpyVer, r.scrcpy_ok ? 'READY' : 'WARN');
    _setDiagRow('opencv', r.opencv_version || (cvOk ? 'Template cache active' : 'Unavailable'), cvOk ? 'READY' : 'MISSING');
    _setDiagRow('ocr', r.ocr_version || (ocrOk ? 'ONNX Runtime ready' : 'Unavailable'), ocrOk ? 'READY' : 'WARN');
    _setDiagRow('hw', hwLabel, r.hw_accel_ok === false ? 'WARN' : 'READY');

    const checked = document.getElementById('tel-checked-at');
    if (checked) {
      const now = new Date();
      checked.textContent = `Checked ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`;
    }
    _setTelemetryError('');
  } catch (err) {
    _setTelemetryError(`Diagnostics error: ${err.message}`);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function saveTelemetrySafetyConfig() {
  if (!window.pywebview?.api) return;
  const msg = document.getElementById('tel-safety-msg');
  const payload = {
    stone_guard: Boolean(document.getElementById('tel-stone-guard')?.checked),
    max_runs: Math.max(0, Number(document.getElementById('tel-max-runs')?.value || 0)),
    watchdog_timeout_s: Math.max(0, Number(document.getElementById('tel-watchdog-s')?.value || 0)),
  };
  try {
    const res = await window.pywebview.api.update_safety_config(payload);
    if (!res?.ok) {
      _setTelemetryError(res?.error || 'Safety update rejected.');
      return;
    }
    if (typeof studioState !== 'undefined' && res.config) {
      studioState.safety = { ...studioState.safety, ...res.config };
    }
    if (msg) msg.textContent = 'Safety config saved.';
    _setTelemetryError('');
  } catch (err) {
    _setTelemetryError(`Save failed: ${err.message}`);
  }
}

function saveTelemetryLocalPolicy() {
  _telState.autoPauseOnDisconnect = Boolean(document.getElementById('tel-autopause')?.checked);
  const msg = document.getElementById('tel-safety-msg');
  if (msg) msg.textContent = _telState.autoPauseOnDisconnect ? 'Auto-pause enabled.' : 'Auto-pause disabled.';
}

async function exportDiagnosticsBundle() {
  if (!window.pywebview?.api) return;
  const msg = document.getElementById('tel-export-msg');
  try {
    const bundle = await window.pywebview.api.export_diagnostics_bundle();
    if (!bundle?.ok) {
      _setTelemetryError(bundle?.error || 'Failed to build diagnostics bundle.');
      return;
    }
    const json = JSON.stringify(bundle, null, 2);
    const blob = new Blob([json], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `dokkan-scouter-diagnostics-${Date.now()}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    if (msg) msg.textContent = 'Diagnostics bundle exported as JSON.';
    _setTelemetryError('');
  } catch (err) {
    _setTelemetryError(`Export error: ${err.message}`);
  }
}
