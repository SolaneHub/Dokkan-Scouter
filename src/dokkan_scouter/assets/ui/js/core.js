/* PRECISION GLASS v6 — CORE SHELL, ROUTING, FOCUS & BOOTSTRAP */

let boot = null;
let lastFocusedEl = null;

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

const TAB_VIEW_MAP = {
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

function goTab(name) {
  const mapped = TAB_VIEW_MAP[name] || 'overview';
  const btn = document.getElementById(`nav-${mapped}`);
  switchTab(mapped, btn);
}

function switchTab(tabId, el) {
  const resolved = TAB_VIEW_MAP[tabId] || tabId;
  const activeBtn = el || document.getElementById(`nav-${resolved}`);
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
  if (resolved === 'overview' && typeof refreshOverviewTelemetry === 'function')
    refreshOverviewTelemetry();
  if (resolved === 'queue' && typeof refreshQueueAndSafety === 'function') refreshQueueAndSafety();
  if (resolved === 'mirror' && typeof refreshAdbPanel === 'function') refreshAdbPanel();
  if (resolved === 'telemetry' && typeof refreshTelemetryView === 'function')
    refreshTelemetryView();
}

function windowMinimize() {
  try {
    window.pywebview?.api?.window_minimize?.();
  } catch {
    /* detached */
  }
}

function windowToggleMaximize() {
  try {
    window.pywebview?.api?.window_toggle_maximize?.();
  } catch {
    /* detached */
  }
}

function windowClose() {
  try {
    window.pywebview?.api?.window_close?.();
  } catch {
    /* detached */
  }
}

function closeModal() {
  const modal = document.getElementById('modal');
  if (!modal || modal.classList.contains('hidden')) return;
  const body = document.getElementById('modal-body');
  if (body) {
    delete body.dataset.kind;
    body.className = 'modal-card v6-modal';
  }
  modal.classList.add('hidden');
  if (lastFocusedEl && typeof lastFocusedEl.focus === 'function') {
    lastFocusedEl.focus();
    lastFocusedEl = null;
  }
}

window.addEventListener('DOMContentLoaded', () => {
  const modal = document.getElementById('modal');
  if (!modal) return;
  const obs = new MutationObserver(() => {
    if (!modal.classList.contains('hidden')) {
      if (!modal.contains(document.activeElement)) {
        lastFocusedEl = document.activeElement;
      }
      const focusable = modal.querySelector(
        'input, button, select, [tabindex]:not([tabindex="-1"])'
      );
      if (focusable && typeof focusable.focus === 'function') focusable.focus();
    }
  });
  obs.observe(modal, { attributes: true, attributeFilter: ['class'] });
});

window.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    if (typeof openCommandPalette === 'function') openCommandPalette();
    return;
  }
  if (e.key === 'Escape') {
    closeModal();
  }
});

async function initApp() {
  if (!window.pywebview?.api) return;
  try {
    const plat = await window.pywebview.api.get_platform_info?.();
    if (plat?.os) document.documentElement.dataset.os = plat.os;
  } catch {
    /* ignore when unavailable */
  }

  try {
    boot = await window.pywebview.api.bootstrap();
  } catch {
    boot = {};
  }

  const verText = `v${boot?.version || '5.8.1'} · Local ADB`;
  const verEls = document.querySelectorAll('#ver-lbl, [data-version-label]');
  for (const el of verEls) {
    el.textContent = verText;
  }

  const devs = Array.isArray(boot?.devices) ? boot.devices : [];
  if (typeof _updateDeviceRailCard === 'function') {
    _updateDeviceRailCard(devs, null);
  } else {
    const adb = document.getElementById('adb-chip');
    const d0 = devs[0] || null;
    if (adb) {
      const connMode = d0
        ? String(d0.serial || '').includes(':')
          ? 'Wi-Fi · ADB Ready'
          : 'USB · ADB Ready'
        : 'Disconnected';
      adb.innerHTML = `<span class="device-card-top"><span class="device-card-name">${esc(d0 ? d0.model || d0.serial : 'No Device')}</span><span class="status-dot" aria-hidden="true"></span></span><span class="device-card-sub">${esc(connMode)}</span>`;
      adb.classList.toggle('online', devs.length > 0);
    }
  }
}

window.addEventListener('pywebviewready', initApp);
