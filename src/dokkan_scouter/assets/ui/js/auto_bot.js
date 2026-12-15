const BOT_ICO_BOLT = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>';
const BOT_ICO_DROP = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z"/></svg>';
const BOT_ICO_SYNC = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>';

const BOT_MODES = {
  eza: { label: 'EZA Climb', color: '#f59e0b' },
  stage: { label: 'Stage Farm', color: '#38bdf8' },
  scan: { label: 'Box Scanner', color: '#a78bfa' },
};

function optGroupHtml(title, chipsHtml) {
  return `<div class="opt-group"><span class="opt-group-lbl">${title}</span><div class="opt-group-items">${chipsHtml}</div></div>`;
}

async function loadBotPresets() {
  try {
    botPresets = await pywebview.api.get_bot_presets();
    renderBotOpts();
  } catch (_) {}
}

function renderBotOpts() {
  const box = document.getElementById('bot-opts');
  if (botTask === 'eza') {
    const lvls = [['', 'Unlimited'], ['100', 'Lv.100'], ['300', 'Lv.300'], ['999', 'Lv.999']].map(([lvl, label]) =>
      `<button class="opt-chip ${botTarget === lvl ? 'active' : ''}" style="--chip-color:#f59e0b" onclick="botTarget='${lvl}';renderBotOpts()">${label}</button>`
    ).join('');
    box.innerHTML = optGroupHtml('Target Level', lvls);
  } else if (botTask === 'stage') {
    const runsHtml = ['', '10', '25'].map(r =>
      `<button class="opt-chip ${botRuns === r ? 'active' : ''}" style="--chip-color:#38bdf8" onclick="botRuns='${r}';renderBotOpts()">${r ? r + ' Runs' : 'Unlimited'}</button>`
    ).join('');
    const diffHtml = [
      ['', 'Auto', '#38bdf8'],
      ['super2', 'Super2', '#f87171'],
      ['super', 'Super', '#fb923c'],
      ['z_hard', 'Z-Hard', '#fbbf24'],
    ].map(([d, l, col]) =>
      `<button class="opt-chip diff-chip ${botDiff === d ? 'active' : ''}" style="--chip-color:${col}" onclick="botDiff='${d}';renderBotOpts()"><span class="chip-dot"></span>${l}</button>`
    ).join('');
    const flagsHtml =
      `<button class="opt-chip ${botBoost ? 'active' : ''}" style="--chip-color:#f59e0b" onclick="botBoost=!botBoost;renderBotOpts()">${BOT_ICO_BOLT} Boost</button>` +
      `<button class="opt-chip ${botMeat ? 'active' : ''}" style="--chip-color:#38bdf8" onclick="botMeat=!botMeat;renderBotOpts()">${BOT_ICO_DROP} Meat</button>` +
      `<button class="opt-chip ${botSwapLinks ? 'active' : ''}" style="--chip-color:#22c55e" onclick="botSwapLinks=!botSwapLinks;renderBotOpts()">Auto-Swap Links</button>`;
    const rarityHtml = botSwapLinks
      ? optGroupHtml(
          'Rarity Filter',
          `<button class="opt-chip ${botFilterUr ? 'active' : ''}" style="--chip-color:#fbbf24" onclick="botFilterUr=!botFilterUr;renderBotOpts()">UR</button>` +
          `<button class="opt-chip ${botFilterLr ? 'active' : ''}" style="--chip-color:#f87171" onclick="botFilterLr=!botFilterLr;renderBotOpts()">LR</button>`
        )
      : '';
    box.innerHTML =
      optGroupHtml('Runs', runsHtml) +
      optGroupHtml('Difficulty', diffHtml) +
      optGroupHtml('Flags', flagsHtml) +
      rarityHtml;
  } else {
    const limitHtml = [[0, 'Full Box'], [50, 'Quick 50'], [100, 'Limit 100']].map(([m, l]) =>
      `<button class="opt-chip ${botMaxCards === m ? 'active' : ''}" style="--chip-color:#a78bfa" onclick="botMaxCards=${m};renderBotOpts()">${l}</button>`
    ).join('');
    const modeHtml = `<button class="opt-chip ${botFresh ? 'active' : ''}" style="--chip-color:#22c55e" onclick="botFresh=!botFresh;renderBotOpts()">${BOT_ICO_SYNC} Fresh Scan</button>`;
    box.innerHTML = optGroupHtml('Scan Limit', limitHtml) + optGroupHtml('Mode', modeHtml);
  }
}

function pickBotMode(el, mode) {
  botTask = mode;
  botTarget = '';
  document.querySelectorAll('.mode-card').forEach(c => c.classList.remove('active'));
  el.classList.add('active');
  const meta = BOT_MODES[mode] || { label: mode, color: '#38bdf8' };
  const modePill = document.getElementById('bot-mode-pill');
  if (modePill) {
    modePill.textContent = meta.label;
    modePill.style.setProperty('--mode-color', meta.color);
  }
  renderBotOpts();
}

async function toggleBot() {
  const errEl = document.getElementById('bot-err');
  errEl.textContent = '';
  try {
    if (botRunning) {
      await pywebview.api.stop_bot();
      botRunning = false;
      botPaused = false;
    } else {
      const res = await pywebview.api.start_bot(
        botTask, botTarget, botBoost, botMeat, botFresh,
        botRuns ? Number(botRuns) : null, botFilterUr, botFilterLr,
        botDiff || null, botMaxCards, botSwapLinks
      );
      if (!res.ok) { errEl.textContent = res.error || 'Failed to start ADB task'; return; }
      botRunning = true;
      botPaused = false;
    }
    await refreshBotStatus();
  } catch (err) {
    errEl.textContent = String(err);
  }
}

async function pauseResumeBot() {
  if (!botRunning) return;
  if (botPaused) {
    await pywebview.api.resume_bot();
    botPaused = false;
  } else {
    await pywebview.api.pause_bot();
    botPaused = true;
  }
  await refreshBotStatus();
}

async function refreshBotStatus() {
  const s = await pywebview.api.get_bot_status();
  botRunning = Boolean(s.running);
  const info = s.status || {};
  const cta = document.getElementById('bot-cta');
  const pauseBtn = document.getElementById('bot-pause');
  const ring = document.getElementById('hud-ring');
  cta.textContent = botRunning ? 'STOP SCOUTER' : 'START SCOUTER';
  cta.classList.toggle('stop', botRunning);
  pauseBtn.classList.toggle('hidden', !botRunning);
  pauseBtn.textContent = botPaused ? 'Resume' : 'Pause';
  document.getElementById('hud-state').textContent = botRunning ? (botPaused ? 'PAUSED' : 'ACTIVE') : 'READY';
  document.getElementById('hud-sub').textContent = info.task_type && info.task_type !== 'None' ? info.task_type : 'Standby';
  document.getElementById('kpi-task').textContent = info.current_state || (botRunning ? 'RUNNING' : 'IDLE');
  document.getElementById('kpi-runs').textContent = info.runs_completed ?? 0;
  ring.style.strokeDashoffset = botRunning ? '82' : '326.7';
  ring.style.stroke = botRunning ? (botPaused ? '#f59e0b' : '#22c55e') : '#38bdf8';

  const statusPill = document.getElementById('bot-status-pill');
  const st = info.current_state || (botRunning ? (botPaused ? 'PAUSED' : 'RUNNING') : 'IDLE');
  if (statusPill) {
    statusPill.innerHTML = `<span class="status-dot"></span><span>${esc(st)}</span>`;
    statusPill.className = `pill ${botRunning ? (botPaused ? 'warn' : 'ok') : ''}`;
  }

  if (s.logs && s.logs.length) {
    const lb = document.getElementById('bot-logs');
    lb.innerHTML = s.logs.map(l => esc(l)).join('<br>');
    lb.scrollTop = lb.scrollHeight;
  }
  const tileStat = document.getElementById('tile-bot-stat');
  if (tileStat) {
    tileStat.textContent = st;
    tileStat.className = `pill ${botRunning ? 'ok' : ''}`;
  }
}
