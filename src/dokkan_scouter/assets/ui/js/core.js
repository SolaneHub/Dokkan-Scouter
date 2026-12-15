let boot = null;
let selectedEvent = null;
let stagesList = [];
let selectedStageIdx = 0;
let selectedDiffIdx = 0;
let poolMode = 'lazy';
let excludedCards = [];
let cardsById = {};
let lastSolve = null;

let stageMissions = [];
let stageBatches = [];
let activeMissionIds = null; // null = All / Any
let forcedLeader = null; // {card_id, name}

let botPresets = { link_stages: [] };
let botTask = 'eza';
let botTarget = '';
let botRuns = '';
let botDiff = '';
let botBoost = false;
let botMeat = false;
let botFresh = false;
let botSwapLinks = false;
let botFilterUr = false;
let botFilterLr = false;
let botMaxCards = 0;
let botRunning = false;
let botPaused = false;

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatDokkanText(val) {
  let clean = String(val ?? '')
    .replace(/\{passiveImg:up_g\}/g, '▲')
    .replace(/\{passiveImg:down_r\}/g, '▼')
    .replace(/\{passiveImg:once\}/g, '[1x]')
    .replace(/\{passiveImg:forever\}/g, '[∞]')
    .replace(/\{passiveImg:[^}]+\}/g, '');
  return esc(clean).replace(/\*([^*]+)\*/g, '<b style="color:#e2e8f0;">$1</b>');
}

function goTab(name) {
  const btn = document.getElementById('nav-' + name);
  if (btn) switchTab(name, btn);
}

function switchTab(name, el) {
  document.querySelectorAll('.nav-pill').forEach(t => t.classList.remove('active'));
  el.classList.add('active');
  ['home', 'ai', 'bot', 'box', 'adb'].forEach(v => {
    document.getElementById('view-' + v)?.classList.toggle('hidden', name !== v);
  });
  if (name === 'bot' && !botPresets.link_stages.length) loadBotPresets();
  if (name === 'box') loadBoxOverview();
  if (name === 'adb') refreshAdbPanel();
}

function closeModal() { document.getElementById('modal').classList.add('hidden'); }
window.addEventListener('keydown', e => { if (e.key === 'Escape') { closeModal(); closeStageMenu(); closeEventMenu(); closeDiffMenu(); } });


let boxData = { user_box_count: 0, scanned_cards: [], owned_count: 0, excluded_cards: [] };
let qrSession = null;

async function runHomeDoctor() {
  const el = document.getElementById('home-doctor');
  if (!el) return;
  el.innerHTML = '<span class="pill">Checking environment...</span>';
  const res = await pywebview.api.diagnose_environment();
  const r = res.report || {};
  const devs = (r.devices || []).map(d => d.model || d.serial).join(', ') || 'None';
  el.innerHTML = `
    <span class="pill ok">Python ${esc(r.python_version || '3.12+')}</span>
    <span class="pill ${r.adb_ok ? 'ok' : 'bad'}">ADB: ${esc(r.adb_version || (r.adb_ok ? 'OK' : 'Missing'))}</span>
    <span class="pill ${r.scrcpy_ok ? 'ok' : 'warn'}">scrcpy: ${esc(r.scrcpy_version || (r.scrcpy_ok ? 'OK' : 'Missing'))}</span>
    <span class="pill ${(r.devices || []).length ? 'ok' : ''}">Devices: ${esc(devs)}</span>
  `;
}

function quickBotGo(mode) {
  goTab('bot');
  const cards = document.querySelectorAll('#view-bot .mode-card');
  const idxMap = { eza: 0, stage: 1, scan: 2 };
  const target = cards[idxMap[mode]];
  if (target) pickBotMode(target, mode);
}

function renderHomeEventsStrip(events) {
  const strip = document.getElementById('home-events-strip');
  if (!strip) return;
  const withBanner = (events || []).filter(e => e.banner_url).slice(0, 18);
  strip.innerHTML = withBanner.map(e => `
    <div class="ev-tile" title="${esc(e.name)} — Click to preview squad" onclick="previewHomeEvent(${e.id})">
      <img src="${esc(e.banner_url)}" loading="lazy" alt="${esc(e.short_name)}" onerror="this.style.display='none'" />
      <div class="ev-tile-foot">
        <div class="ev-tile-name">${esc(e.short_name || e.name)}</div>
        ${e.is_portal ? '<span class="pill item" style="font-size:10px;padding:2px 7px;">PORTAL</span>' : ''}
      </div>
    </div>`).join('');
}

async function previewHomeEvent(eventId) {
  const box = document.getElementById('home-squad-preview');
  if (box) box.innerHTML = '<div class="squad-empty">Scouting event squad...</div>';
  await chooseEvent(eventId);
}

async function initApp() {
  boot = await pywebview.api.bootstrap();
  document.getElementById('ver-lbl').textContent = 'v' + (boot.version || '');
  const devs = boot.devices || [];
  const adb = document.getElementById('adb-chip');
  adb.innerHTML = `<span class="status-dot"></span><span>${devs.length} ADB</span>`;
  adb.classList.toggle('online', devs.length > 0);
  document.getElementById('kpi-dev').textContent = devs.length;

  const hp = document.getElementById('home-status-pills');
  if (hp) {
    hp.innerHTML = `
      <span class="pill ${devs.length ? 'ok' : ''}">${devs.length} Device${devs.length === 1 ? '' : 's'}</span>
      <span class="pill item">${(boot.events || []).length} Events</span>
      <span class="pill ${boot.user_box_count ? 'ok' : 'warn'}">${boot.user_box_count || 0} Scanned</span>
      <span class="pill ${(boot.excluded_cards || []).length ? 'bad' : ''}">${(boot.excluded_cards || []).length} Excluded</span>
    `;
  }
  const tAi = document.getElementById('tile-ai-stat');
  if (tAi) tAi.textContent = `${(boot.events || []).length} Events`;
  const tBox = document.getElementById('tile-box-stat');
  if (tBox) tBox.textContent = `${boot.user_box_count || 0} Units`;
  const tAdb = document.getElementById('tile-adb-stat');
  if (tAdb) {
    tAdb.textContent = `${devs.length} ADB`;
    tAdb.className = `pill ${devs.length ? 'ok' : ''}`;
  }

  renderHomeEventsStrip(boot.events || []);

  const scanBtn = document.getElementById('btn-scanned');
  if (boot.has_user_box) {
    scanBtn.disabled = false;
    scanBtn.textContent = `Scanned Box (${boot.user_box_count || 0})`;
  }
  excludedCards = boot.excluded_cards || [];
  updateExcludedBadge();
  renderBotOpts();
  runHomeDoctor();

  if (boot.events && boot.events.length) {
    await chooseEvent(boot.events[0].id);
  }
  setInterval(refreshBotStatus, 1800);
}

window.addEventListener('pywebviewready', initApp);
