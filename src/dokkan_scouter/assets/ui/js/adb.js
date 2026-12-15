const _ADB_ICONS = {
  play: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="6 3 20 12 6 21 6 3"/></svg>',
  stop: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="5" width="14" height="14" rx="2"/></svg>',
  eye: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>',
  close: '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
};

function _renderAdbDeviceRow(d, fnName) {
  return `
    <div class="adb-dev-row">
      <div class="adb-dev-meta">
        <span class="adb-dev-serial">${esc(d.serial)}</span>
        ${d.model ? `<span class="adb-dev-model">${esc(d.model)}</span>` : ''}
      </div>
      <button class="pill click ok" onclick="${fnName}('${esc(d.serial)}')">Connect</button>
    </div>`;
}

async function openDeviceModal() {
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '640px';
  body.innerHTML = `<div class="overlay-msg"><div class="spinner"></div><div>CHECKING ADB &amp; ENVIRONMENT...</div></div>`;
  document.getElementById('modal').classList.remove('hidden');
  const diag = await pywebview.api.diagnose_environment();
  const r = diag.report || {};
  const devs = (r.devices || []).map(d => _renderAdbDeviceRow(d, 'connectAdb')).join('')
    || '<div class="adb-empty">No ADB devices detected.</div>';
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
      <b style="font-size:16px;">ADB Devices &amp; Doctor</b>
      <button class="opt-chip" onclick="closeModal()" aria-label="Close">${_ADB_ICONS.close}</button>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
      <span class="pill ${r.adb_ok ? 'ok' : 'bad'}">ADB: ${esc(r.adb_version || (r.adb_ok ? 'OK' : 'Missing'))}</span>
      <span class="pill ${r.scrcpy_ok ? 'ok' : 'warn'}">scrcpy: ${esc(r.scrcpy_version || (r.scrcpy_ok ? 'OK' : 'Missing'))}</span>
      <span class="pill ok">Python: ${esc(r.python_version || '3.12+')}</span>
    </div>
    <div class="adb-dev-list" style="margin-bottom:14px;">${devs}</div>
    <div class="adb-btn-row" style="align-items:center;">
      <button class="btn-ghost" onclick="pywebview.api.toggle_scrcpy(true)">${_ADB_ICONS.play} Start scrcpy</button>
      <button class="btn-ghost" onclick="pywebview.api.toggle_scrcpy(false)">${_ADB_ICONS.stop} Stop scrcpy</button>
      <button class="btn-ghost" onclick="inspectScreen()">${_ADB_ICONS.eye} Inspect Screen</button>
      <span id="diag-msg" class="adb-msg" style="min-height:auto;"></span>
    </div>
  `;
}

async function connectAdb(serial) {
  const res = await pywebview.api.connect_device(serial);
  document.getElementById('diag-msg').textContent = res.ok ? `Connected: ${res.serial}` : res.error;
}

async function inspectScreen() {
  const res = await pywebview.api.inspect_screen_state();
  document.getElementById('diag-msg').textContent = res.ok ? `State: ${res.state}` : res.error;
}

async function refreshAdbPanel() {
  const res = await pywebview.api.diagnose_environment();
  const r = res.report || {};
  const devs = r.devices || [];
  const badges = document.getElementById('adb-doctor-badges');
  const list = document.getElementById('adb-dev-list');
  if (badges) {
    badges.innerHTML = `
      <span class="pill ${r.adb_ok ? 'ok' : 'bad'}">ADB: ${esc(r.adb_version || (r.adb_ok ? 'OK' : 'Missing'))}</span>
      <span class="pill ${r.scrcpy_ok ? 'ok' : 'warn'}">scrcpy: ${esc(r.scrcpy_version || (r.scrcpy_ok ? 'OK' : 'Missing'))}</span>
      <span class="pill ok">Python: ${esc(r.python_version || '3.12+')}</span>
      <span class="pill ${devs.length ? 'ok' : ''}">${devs.length} Device${devs.length === 1 ? '' : 's'}</span>
    `;
  }
  if (list) {
    list.innerHTML = devs.length
      ? devs.map(d => _renderAdbDeviceRow(d, 'adbConnect')).join('')
      : '<div class="adb-empty">No ADB devices detected.</div>';
  }
}

async function adbConnect(serial) {
  const msg = document.getElementById('adb-conn-msg');
  const res = await pywebview.api.connect_device(serial);
  msg.textContent = res.ok ? `Connected: ${res.serial}` : res.error;
}

async function enableWifiAdb() {
  const msg = document.getElementById('pair-msg');
  msg.textContent = 'Enabling Wi-Fi ADB (tcpip 5555)...';
  const res = await pywebview.api.enable_wifi_adb();
  msg.textContent = res.ok ? `Wi-Fi ADB ready: ${res.serial}` : res.error;
  if (res.ok) await refreshAdbPanel();
}

async function startQrPairing() {
  const msg = document.getElementById('pair-msg');
  const res = await pywebview.api.build_wireless_qr();
  if (!res.ok) { msg.textContent = res.error; return; }
  qrSession = { service_name: res.service_name, password: res.password };
  document.getElementById('qr-pre').textContent = res.qr_text;
  document.getElementById('qr-wrap').classList.remove('hidden');
  msg.textContent = 'Scan QR in Developer Options -> Wireless Debugging.';
}

async function confirmQrPairing() {
  if (!qrSession) return;
  const msg = document.getElementById('pair-msg');
  msg.textContent = 'Waiting for QR pairing...';
  const res = await pywebview.api.complete_wireless_qr(qrSession.service_name, qrSession.password);
  msg.textContent = res.ok ? `Paired: ${res.serial}` : res.error;
  if (res.ok) {
    document.getElementById('qr-wrap').classList.add('hidden');
    await refreshAdbPanel();
  }
}

async function adbScrcpy(enable) {
  const res = await pywebview.api.toggle_scrcpy(enable);
  document.getElementById('screen-msg').textContent = res.ok ? (enable ? 'scrcpy started.' : 'scrcpy stopped.') : res.error;
}

async function adbInspect() {
  const msg = document.getElementById('screen-msg');
  msg.textContent = 'Inspecting screen...';
  const res = await pywebview.api.inspect_screen_state();
  msg.textContent = res.ok ? `Detected State: ${res.state}` : res.error;
}

async function adbScreenshot() {
  const msg = document.getElementById('screen-msg');
  const img = document.getElementById('shot-img');
  msg.textContent = 'Capturing screenshot...';
  const res = await pywebview.api.capture_screenshot();
  if (!res.ok) { msg.textContent = res.error; return; }
  img.src = res.data_url;
  img.classList.remove('hidden');
  msg.textContent = 'Screenshot captured.';
}
