function renderHeroEvent() {
  if (!selectedEvent) return;
  document.getElementById('hero-title').textContent = selectedEvent.name;
  const img = document.getElementById('hero-banner-img');
  if (selectedEvent.banner_url) {
    img.style.display = 'block';
    img.src = selectedEvent.banner_url;
  } else {
    img.style.display = 'none';
  }
}

function renderStageSelect() {
  const lbl = document.getElementById('stage-btn-lbl');
  const dsel = document.getElementById('diff-select');
  const menu = document.getElementById('stage-menu');
  if (!stagesList.length) {
    lbl.textContent = 'No stages';
    dsel.classList.add('hidden');
    if (menu) menu.innerHTML = '';
    return;
  }
  const cur = stagesList[selectedStageIdx];
  lbl.textContent = cur ? cur.stage_name : 'Select Stage';
  if (menu) {
    menu.innerHTML = stagesList.map((s, idx) => `
      <div class="stage-opt ${idx === selectedStageIdx ? 'active' : ''}" onclick="pickStageFromMenu(${idx})">
        <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(s.stage_name)}</span>
        ${idx === selectedStageIdx ? '<span>✓</span>' : ''}
      </div>`).join('');
  }
  renderDiffSelect();
}

function toggleStageMenu() {
  closeEventMenu();
  closeDiffMenu();
  const menu = document.getElementById('stage-menu');
  if (!menu || !stagesList.length) return;
  menu.classList.toggle('hidden');
  if (!menu.classList.contains('hidden')) {
    const act = menu.querySelector('.stage-opt.active');
    if (act) act.scrollIntoView({ block: 'nearest' });
  }
}

function closeStageMenu() {
  document.getElementById('stage-menu')?.classList.add('hidden');
}

async function pickStageFromMenu(idx) {
  closeStageMenu();
  await onStageSelect(idx);
}

window.addEventListener('click', () => { closeStageMenu(); closeEventMenu(); closeDiffMenu(); });

function getDiffColor(label) {
  const low = String(label || '').toLowerCase();
  if (low.includes('super3') || low.includes('super 3')) return '#c084fc';
  if (low.includes('super2') || low.includes('super 2')) return '#f87171';
  if (low.includes('super')) return '#fb923c';
  if (low.includes('z-hard') || low.includes('zhard')) return '#fbbf24';
  if (low.includes('hard')) return '#4ade80';
  return '#38bdf8';
}

function renderDiffSelect() {
  const stage = stagesList[selectedStageIdx];
  const wrap = document.getElementById('diff-select');
  const btn = document.getElementById('diff-btn');
  const lbl = document.getElementById('diff-btn-lbl');
  const menu = document.getElementById('diff-menu');
  const diffs = stage ? (stage.difficulties || []) : [];
  if (diffs.length <= 1) {
    selectedDiffIdx = 0;
    wrap?.classList.add('hidden');
    if (menu) menu.innerHTML = '';
    return;
  }
  selectedDiffIdx = Math.min(selectedDiffIdx, diffs.length - 1);
  const cur = diffs[selectedDiffIdx];
  const curColor = getDiffColor(cur?.label);
  if (btn) btn.style.setProperty('--diff-color', curColor);
  if (lbl) lbl.textContent = cur ? `${cur.label}${cur.act ? ` (${cur.act} STA)` : ''}` : 'Difficulty';
  if (menu) {
    menu.innerHTML = diffs.map((d, idx) => {
      const col = getDiffColor(d.label);
      const sta = d.act ? `<span class="diff-sta">${d.act} STA</span>` : '';
      return `
        <div class="diff-opt ${idx === selectedDiffIdx ? 'active' : ''}" style="--diff-color:${col}" onclick="pickDiffFromMenu(${idx})">
          <span class="diff-opt-left"><span class="diff-dot"></span><span>${esc(d.label)}</span></span>
          ${sta}
        </div>`;
    }).join('');
  }
  wrap?.classList.remove('hidden');
}

function toggleDiffMenu() {
  closeEventMenu();
  closeStageMenu();
  const menu = document.getElementById('diff-menu');
  if (!menu) return;
  menu.classList.toggle('hidden');
}

function closeDiffMenu() {
  document.getElementById('diff-menu')?.classList.add('hidden');
}

async function pickDiffFromMenu(idx) {
  closeDiffMenu();
  await onDiffSelect(idx);
}

function updateForcedLeaderBtn() {
  const btn = document.getElementById('lead-lock-btn');
  if (forcedLeader) {
    btn.classList.add('active');
    btn.textContent = `${forcedLeader.name.slice(0, 14)} ✕`;
    btn.onclick = () => { forcedLeader = null; updateForcedLeaderBtn(); runSolve(); };
  } else {
    btn.classList.remove('active');
    btn.textContent = 'Lock Leader';
    btn.onclick = () => openCardSearchModal('leader');
  }
}

function toggleEventMenu() {
  if (!boot) return;
  closeStageMenu();
  const menu = document.getElementById('event-menu');
  if (!menu) return;
  menu.classList.toggle('hidden');
  if (!menu.classList.contains('hidden')) {
    filterEventMenu();
  }
}

function closeEventMenu() {
  document.getElementById('event-menu')?.classList.add('hidden');
}

function filterEventMenu() {
  const grid = document.getElementById('event-menu-list');
  if (!grid || !boot) return;
  grid.innerHTML = boot.events.map(e => {
    const badge = (!e.is_open && e.is_portal)
      ? `<span class="ev-badge" style="color:#bae6fd;border:1px solid rgba(56,189,248,.4);">PORTAL</span>`
      : '';
    const inner = e.banner_url
      ? `<div class="banner-img-wrap"><img src="${esc(e.banner_url)}" loading="lazy" alt="${esc(e.name)}" onerror="this.parentElement.outerHTML='<div class=banner-name>${esc(e.name)}</div>'" /></div>`
      : `<div class="banner-name">${esc(e.name)}</div>`;
    return `
      <div class="banner-card ${selectedEvent && selectedEvent.id === e.id ? 'active' : ''}" title="${esc(e.name)}" onclick="pickEventFromMenu(${e.id})">
        ${badge}
        ${inner}
      </div>`;
  }).join('');
}

async function pickEventFromMenu(eventId) {
  closeEventMenu();
  await chooseEvent(eventId);
}

async function chooseEvent(eventId) {
  selectedEvent = boot.events.find(e => e.id === eventId) || null;
  activeMissionIds = null;
  renderHeroEvent();
  document.getElementById('battlefield').innerHTML = `<div class="overlay-msg"><div class="spinner"></div><div>LOADING STAGES...</div></div>`;
  try {
    const res = await pywebview.api.get_event_stages(eventId);
    stagesList = res.stages || [];
    if (stagesList.length) {
      selectedStageIdx = 0;
      const diffs = stagesList[selectedStageIdx].difficulties || [];
      selectedDiffIdx = Math.max(0, diffs.length - 1);
      renderStageSelect();
      await loadMissionsAndSolve();
    } else {
      renderStageSelect();
      document.getElementById('battlefield').innerHTML = `<div class="overlay-msg" style="color:var(--muted);">No stages available.</div>`;
    }
  } catch (err) {
    document.getElementById('battlefield').innerHTML = `<div class="overlay-msg" style="color:var(--bad);">${esc(err)}</div>`;
  }
}

async function loadMissionsAndSolve() {
  const stage = stagesList[selectedStageIdx];
  if (selectedEvent && stage) {
    try {
      const mRes = await pywebview.api.get_stage_missions(selectedEvent.id, selectedEvent.name, stage.stage_num || 0);
      stageMissions = mRes.missions || [];
      stageBatches = mRes.batches || [];
    } catch (_) {
      stageMissions = [];
      stageBatches = [];
    }
  }
  await runSolve();
}

function renderMissionsStrip() {}

async function selectMissionIds(ids) {
  activeMissionIds = ids;
  renderMissionsStrip();
  await runSolve();
}

function openMissionPickerModal() {
  if (!stageMissions.length) return;
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '640px';
  const cur = new Set(activeMissionIds || []);
  const batchPills = stageBatches.slice(0, 5).map(b => {
    const isAct = activeMissionIds && JSON.stringify(activeMissionIds) === JSON.stringify(b.mission_ids);
    return `<button class="pill click ${isAct ? 'active' : ''}" onclick='closeModal();selectMissionIds(${JSON.stringify(b.mission_ids)})'><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/></svg> ${esc(b.summary)} (${b.mission_ids.length})</button>`;
  }).join('');
  const rows = stageMissions.map(m => `
    <label style="display:flex;align-items:flex-start;gap:9px;padding:8px 10px;background:rgba(255,255,255,.04);border-radius:10px;cursor:pointer;">
      <input type="checkbox" class="mis-cb" value="${m.id}" ${cur.has(m.id) ? 'checked' : ''} style="margin-top:3px;" />
      <div>
        <div style="font-weight:800;font-size:12.5px;color:#fff;">${esc(m.name)}</div>
        <div style="font-size:11px;color:var(--muted);">${esc(m.description)}</div>
      </div>
    </label>`).join('');
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
      <b style="font-size:16px;">Stage Missions (${stageMissions.length})</b>
      <button class="opt-chip" onclick="closeModal()">✕</button>
    </div>
    ${batchPills ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;">${batchPills}</div>` : ''}
    <div style="display:flex;flex-direction:column;gap:8px;max-height:320px;overflow-y:auto;margin-bottom:14px;">${rows}</div>
    <div style="display:flex;justify-content:flex-end;gap:8px;">
      <button class="btn-ghost" onclick="closeModal();selectMissionIds(null)">Free Run</button>
      <button class="btn-primary" onclick="applyCustomMissions()">Solve Selected</button>
    </div>
  `;
  document.getElementById('modal').classList.remove('hidden');
}

function applyCustomMissions() {
  const checked = Array.from(document.querySelectorAll('.mis-cb:checked')).map(el => Number(el.value));
  closeModal();
  selectMissionIds(checked.length ? checked : null);
}

async function onStageSelect(val) {
  const idx = Number(val);
  if (!Number.isNaN(idx) && stagesList[idx]) {
    selectedStageIdx = idx;
    const diffs = stagesList[idx].difficulties || [];
    selectedDiffIdx = Math.max(0, diffs.length - 1);
    renderStageSelect();
    activeMissionIds = null;
    await loadMissionsAndSolve();
  }
}

async function onDiffSelect(val) {
  const idx = Number(val);
  if (!Number.isNaN(idx)) {
    selectedDiffIdx = idx;
    renderDiffSelect();
    await runSolve();
  }
}

async function stepStage(delta) {
  if (!stagesList.length) return;
  const next = Math.max(0, Math.min(stagesList.length - 1, selectedStageIdx + delta));
  if (next === selectedStageIdx) return;
  selectedStageIdx = next;
  const diffs = stagesList[next].difficulties || [];
  selectedDiffIdx = Math.max(0, diffs.length - 1);
  renderStageSelect();
  activeMissionIds = null;
  await loadMissionsAndSolve();
}

async function setMode(mode) {
  poolMode = mode;
  ['lazy', 'bis', 'scanned'].forEach(m => document.getElementById('btn-' + m).classList.toggle('active', m === mode));
  if (selectedEvent && stagesList[selectedStageIdx]) await runSolve();
}

async function runSolve() {
  const stage = stagesList[selectedStageIdx];
  const diffs = stage ? (stage.difficulties || []) : [];
  const diff = diffs[selectedDiffIdx] || diffs[diffs.length - 1];
  if (!selectedEvent || !stage || !diff) return;

  document.getElementById('battlefield').innerHTML = `<div class="overlay-msg"><div class="spinner"></div><div>SCOUTER AI ANALYZING...</div></div>`;
  try {
    const res = await pywebview.api.solve_stage(
      selectedEvent.id,
      diff.stage_id,
      diff.difficulty,
      stage.stage_name,
      selectedEvent.name,
      poolMode,
      activeMissionIds,
      forcedLeader ? forcedLeader.card_id : null,
      stage.stage_num || 0
    );
    lastSolve = res;
    excludedCards = res.excluded_cards || excludedCards;
    updateExcludedBadge();
    renderSolveResult(res);
  } catch (err) {
    document.getElementById('battlefield').innerHTML = `<div class="overlay-msg" style="color:var(--bad);">${esc(err)}</div>`;
  }
}

function updateExcludedBadge() {
  const btn = document.getElementById('excl-btn');
  if (excludedCards.length) {
    btn.textContent = `${excludedCards.length} Excluded`;
    btn.classList.remove('hidden');
  } else {
    btn.classList.add('hidden');
  }
}

function unitHtml(c, slot, canExclude, idx) {
  cardsById[c.card_id] = c;
  const tags = (c.kit_tags || []).slice(0, 2).map(t => `<span class="tag">${esc(t)}</span>`).join('');
  const s1Badge = c.slot1_viable !== undefined
    ? `<span class="tag ${c.slot1_viable ? 'ok' : 'bad'}">${c.slot1_viable ? 'S1 ✓' : 'S1 ✗'}</span>`
    : '';

  const statLine = c.slot1_def && c.slot1_def !== '-'
    ? `<div class="u-stats">DEF ${esc(c.slot1_def)} • ${c.lead_boost && c.lead_boost !== '-' ? 'Lead ' + esc(c.lead_boost) : ''}</div>`
    : '';

  return `
    <div class="unit" id="card-${c.card_id}" style="--type-color:${c.color};animation-delay:${idx*30}ms" onclick="openCardModal(${c.card_id})">
      ${canExclude && poolMode === 'lazy' ? `<button class="x-btn" title="Don't own" onclick="event.stopPropagation();excludeCard(${c.card_id})">✕</button>` : ''}
      <div class="art">
        <img src="${esc(c.thumb_url)}" alt="" onerror="this.style.display='none'" />
        <span class="b-type">${esc(c.card_type)}</span>
        <span class="b-rar">${esc(c.rarity)}</span>
      </div>
      <div class="u-info">
        <div class="u-role">${esc(slot)}</div>
        <div class="u-name">${esc(c.name)}</div>
        ${statLine}
        <div class="u-tags">${s1Badge}${tags}</div>
      </div>
    </div>`;
}

function renderSolveResult(r) {
  const bf = document.getElementById('battlefield');
  const sb = document.getElementById('sidebar');

  const meta = r.stage_meta || {};
  const phases = r.phases || [];
  const notes = r.tactical_notes || [];
  const bench = r.bench || [];
  const loadout = r.loadout || {};

  const worstSa = meta.worst_sa && meta.worst_sa !== '-' ? `<span class="pill warn"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg> SA ${esc(meta.worst_sa)}</span>` : '';
  const threats = (r.threats || []).slice(0, 4).map(t => {
    const ok = (r.covered_threats || []).includes(t);
    return `<span class="pill ${ok ? 'ok' : 'bad'}">${ok ? '✓' : '!'} ${esc(t)}</span>`;
  }).join('');

  const misBtn = stageMissions.length
    ? `<button class="side-btn ${activeMissionIds ? 'active' : ''}" onclick="openMissionPickerModal()"><span style="display:inline-flex;align-items:center;gap:7px;"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/></svg> Stage Missions</span><span>${activeMissionIds ? activeMissionIds.length + '/' : ''}${stageMissions.length} ▸</span></button>`
    : '';
  const phaseBtn = phases.length
    ? `<button class="side-btn" onclick="openPhaseModal()"><span style="display:inline-flex;align-items:center;gap:7px;"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg> Boss Phases</span><span>${phases.length} ▸</span></button>`
    : '';

  const notesHtml = notes.length
    ? notes.slice(0, 3).map(n => `
        <div class="note-card ${esc(n.severity)}">
          <div class="note-head"><span class="note-cat">${esc(n.category)}</span><span>${esc(n.title)}</span></div>
          <div class="note-detail">${esc(n.detail)}</div>
        </div>`).join('')
    : '<div style="font-size:12.5px;color:var(--muted);">No special warnings for this stage.</div>';

  const itemsHtml = loadout.items_allowed === false
    ? `<span class="pill bad"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="4.93" y1="4.93" x2="19.07" y2="19.07"/></svg> No Items Allowed</span>`
    : (loadout.items || []).slice(0, 3).map(it => `<span class="pill item" title="${esc(it.effect)}"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h6"/><path d="M10 3v6l-4 8a2 2 0 0 0 1.8 3h8.4a2 2 0 0 0 1.8-3l-4-8V3"/></svg> ${esc(it.name)}</span>`).join('');
  const memHtml = loadout.support_memory
    ? `<span class="pill ok" title="${esc(loadout.support_memory.effect)}"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/></svg> ${esc(loadout.support_memory.name)}</span>`
    : '';
  cardsById = {};
  const benchListHtml = bench.slice(0, 4).map(b => {
    cardsById[b.card_id] = b;
    return `
      <div class="bench-mini" onclick="openCardModal(${b.card_id})">
        <div style="display:flex;align-items:center;gap:8px;min-width:0;">
          <div class="art" style="--type-color:${b.color};width:36px;height:36px;border-radius:8px;box-shadow:none;">
            <img src="${esc(b.thumb_url)}" alt="" onerror="this.style.display='none'" />
          </div>
          <div style="min-width:0;">
            <div style="font-size:12.5px;font-weight:800;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(b.name)}</div>
            <div style="font-size:11px;color:var(--muted);">Score ${b.score} • ${b.slot1_viable ? 'S1 ✓' : 'S1 ✗'}</div>
          </div>
        </div>
      </div>`;
  }).join('');

  sb.innerHTML = `
    <div class="side-sec">
      <div class="side-head"><span>Stage & Missions</span>${worstSa}</div>
      <div class="side-row">${threats}</div>
      ${misBtn}${phaseBtn}
    </div>
    <div class="side-sec">
      <div class="side-head"><span>What To Do</span>${notes.length > 3 ? `<button class="pill click" onclick="openAdviceModal()">All (${notes.length})</button>` : ''}</div>
      ${notesHtml}
    </div>
    <div class="side-sec">
      <div class="side-head"><span>Loadout</span></div>
      <div class="side-row">${itemsHtml}${memHtml}</div>
    </div>
    ${bench.length ? `
    <div class="side-sec">
      <div class="side-head"><span>Bench Top ${Math.min(4, bench.length)}</span>${bench.length > 4 ? `<button class="pill click" onclick="openBenchModal()">All (${bench.length})</button>` : ''}</div>
      ${benchListHtml}
    </div>` : ''}
  `;

  if (!r.ok) {
    bf.innerHTML = `<div class="overlay-msg" style="color:var(--bad);">${esc(r.error || 'Solver error')}</div>`;
    return;
  }

  const floatHtml = (r.floaters || [])
    .map((c, idx) => unitHtml(c, c.slot_badge || ('Floater ' + (idx + 1)), !c.is_friend, 4 + idx))
    .join('');

  const ki1 = (r.rot1_shared_ki_links || []).length;
  const ki2 = (r.rot2_shared_ki_links || []).length;
  const timelineHtml = phases.length ? `
    <div class="pod">
      <div class="pod-head"><span class="pod-title">Fight Timeline (${phases.length} Phases)</span><button class="pill click" onclick="openPhaseModal()">Full Telemetry ▸</button></div>
      <div class="timeline-row">
        ${phases.map(p => {
          const hasCrit = (p.gimmicks || []).some(g => g.severity === 'critical') || p.is_new_battle;
          return `<div class="phase-chip ${hasCrit ? 'crit' : ''}" onclick="openPhaseModal()"><b>${esc(p.phase)}</b><span>${esc(p.boss_name)}</span><span style="color:var(--accent);">SA ${esc(p.sa)}</span></div>`;
        }).join('')}
      </div>
    </div>` : '';

  bf.innerHTML = `
    <div class="rot-row">
      <div class="pod">
        <div class="pod-head">
          <span class="pod-title">Rotation 1</span>
          <span class="link-pill" title="${esc((r.rot1_shared_links || []).join(', '))}"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg> ${(r.rot1_shared_links || []).length}/7 Links (${ki1} Ki)</span>
        </div>
        <div class="pair-grid">
          ${unitHtml(r.rot1[0], r.rot1[0].slot_badge || 'Slot 1', !r.rot1[0].is_friend, 0)}
          ${unitHtml(r.rot1[1], r.rot1[1].slot_badge || 'Slot 2', !r.rot1[1].is_friend, 1)}
        </div>
      </div>
      <div class="pod">
        <div class="pod-head">
          <span class="pod-title">Rotation 2</span>
          <span class="link-pill" title="${esc((r.rot2_shared_links || []).join(', '))}"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg> ${(r.rot2_shared_links || []).length}/7 Links (${ki2} Ki)</span>
        </div>
        <div class="pair-grid">
          ${unitHtml(r.rot2[0], r.rot2[0].slot_badge || 'Slot 1', !r.rot2[0].is_friend, 2)}
          ${unitHtml(r.rot2[1], r.rot2[1].slot_badge || 'Slot 2', !r.rot2[1].is_friend, 3)}
        </div>
      </div>
    </div>
    <div class="pod float-pod">
      <div class="pod-head"><span class="pod-title">Floaters</span>${r.mission_summary ? `<span class="pill ok">${esc(r.mission_summary)}</span>` : ''}</div>
      <div class="float-grid">${floatHtml}</div>
    </div>
    ${timelineHtml}
  `;
  renderHomeSquadPreview(r);
}

function renderHomeSquadPreview(r) {
  const box = document.getElementById('home-squad-preview');
  if (!box || !r || !r.ok) return;
  const squad = [...(r.rot1 || []), ...(r.rot2 || []), ...(r.floaters || [])].slice(0, 6);

  const bgImg = document.getElementById('spot-ev-bg');
  if (bgImg) {
    const heroUrl = selectedEvent?.hero_image_url || selectedEvent?.banner_url || '';
    if (heroUrl) {
      bgImg.src = heroUrl;
      bgImg.classList.remove('hidden');
    } else {
      bgImg.classList.add('hidden');
    }
  }
  const charImg = document.getElementById('spot-char-art');
  const leadUnit = squad.find(c => c.art_url) || squad[0];
  if (charImg) {
    if (leadUnit?.art_url) {
      charImg.src = leadUnit.art_url;
      charImg.classList.remove('hidden');
    } else {
      charImg.classList.add('hidden');
    }
  }

  const banner = selectedEvent?.banner_url
    ? `<img class="squad-ev-banner" src="${esc(selectedEvent.banner_url)}" alt="" onclick="goTab('ai')" onerror="this.style.display='none'" />`
    : '';
  const evName = selectedEvent?.short_name || selectedEvent?.name || 'Featured Event';
  box.innerHTML = `
    <div class="squad-head">
      ${banner}
      <div class="squad-ev-meta" onclick="goTab('ai')" style="cursor:pointer;">
        <div class="squad-ev-kicker">AI Recommended Squad</div>
        <div class="squad-ev-name">${esc(evName)}</div>
      </div>
      <button class="pill click item" onclick="goTab('ai')">Inspect Team</button>
    </div>
    <div class="squad-row">
      ${squad.map(c => `
        <div class="squad-thumb" style="--type-color:${c.color}" title="${esc(c.name)} — Click to inspect"
             onmouseenter="swapSpotlightArt('${esc(c.art_url || '')}')"
             onclick="event.stopPropagation();openCardModal(${c.card_id})">
          <img src="${esc(c.thumb_url)}" alt="${esc(c.name)}" onerror="this.style.display='none'" />
          <span class="squad-type">${esc(c.card_type)}</span>
          <span class="squad-rar">${esc(c.rarity)}</span>
        </div>`).join('')}
    </div>
  `;
}

function swapSpotlightArt(url) {
  const charImg = document.getElementById('spot-char-art');
  if (!charImg || !url || charImg.src === url) return;
  charImg.src = url;
  charImg.classList.remove('hidden');
}

function openAdviceModal() {
  if (!lastSolve) return;
  const notes = lastSolve.tactical_notes || [];
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '640px';
  const cards = notes.map(n => `
    <div class="note-card ${esc(n.severity)}" style="padding:10px 12px;">
      <div class="note-head"><span class="note-cat">${esc(n.category)}</span><span>${esc(n.title)}</span></div>
      <div class="note-detail" style="margin-top:3px;">${esc(n.detail)}</div>
    </div>`).join('');
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
      <b style="font-size:16px;">Tactical Playbook (${notes.length})</b>
      <button class="opt-chip" onclick="closeModal()">✕</button>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px;max-height:380px;overflow-y:auto;">${cards}</div>
  `;
  document.getElementById('modal').classList.remove('hidden');
}

function openBenchModal() {
  if (!lastSolve) return;
  const bench = lastSolve.bench || [];
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '640px';
  const rows = bench.map((b, idx) => {
    cardsById[b.card_id] = b;
    return `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 10px;background:rgba(255,255,255,.04);border-radius:10px;cursor:pointer;" onclick="openCardModal(${b.card_id})">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
          <b style="color:var(--accent);width:20px;">#${idx + 1}</b>
          <div class="art" style="--type-color:${b.color};width:44px;height:44px;border-radius:9px;">
            <img src="${esc(b.thumb_url)}" alt="" onerror="this.style.display='none'" />
          </div>
          <div style="min-width:0;">
            <div style="font-weight:800;font-size:13px;color:${b.color};">${esc(b.name)}</div>
            <div style="font-size:11px;color:var(--muted);">${esc((b.highlights || []).join(' • '))}</div>
          </div>
        </div>
        <span class="pill ${b.slot1_viable ? 'ok' : ''}">Score ${b.score} • ${b.slot1_viable ? 'S1 ✓' : 'S1 ✗'}</span>
      </div>`;
  }).join('');
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
      <b style="font-size:16px;">Bench Alternatives (Top ${bench.length})</b>
      <button class="opt-chip" onclick="closeModal()">✕</button>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px;max-height:380px;overflow-y:auto;">${rows}</div>
  `;
  document.getElementById('modal').classList.remove('hidden');
}

function openPhaseModal() {
  if (!lastSolve) return;
  const phases = lastSolve.phases || [];
  const meta = lastSolve.stage_meta || {};
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '780px';
  const rows = phases.map(p => {
    const gims = (p.gimmicks || []).map(g => `<span class="tag ${g.severity === 'critical' ? 'bad' : ''}">${esc(g.label)}</span>`).join(' ');
    return `<tr>
      <td><b>${esc(p.phase)}</b>${p.is_new_battle ? ' <span class="tag bad">Reset</span>' : ''}</td>
      <td>${esc(p.boss_name)}</td>
      <td>${esc(p.hp)}</td>
      <td>${esc(p.atk)} / <b>${esc(p.sa)}</b></td>
      <td>${p.actions || '-'}</td>
      <td><div style="display:flex;flex-wrap:wrap;gap:4px;">${gims || '-'}</div></td>
    </tr>`;
  }).join('');
  const extra = [...(meta.restrictions || []), ...(meta.mechanics || [])].map(s => `<div style="font-size:11.5px;color:#fde047;">• ${esc(s)}</div>`).join('');
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
      <b style="font-size:16px;">Boss Phase Telemetry (${phases.length} Phases)</b>
      <button class="opt-chip" onclick="closeModal()">✕</button>
    </div>
    ${extra ? `<div style="margin-bottom:10px;padding:8px 10px;background:rgba(245,158,11,.1);border-radius:10px;">${extra}</div>` : ''}
    <table class="phase-table">
      <thead><tr><th>Phase</th><th>Boss</th><th>HP</th><th>ATK / Super</th><th>Act</th><th>Gimmicks</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
  `;
  document.getElementById('modal').classList.remove('hidden');
}

function openCardModal(cardId) {
  const c = cardsById[cardId];
  if (!c) return;
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '';
  const links = (c.links || []).map(l => `<span class="link-chip">${esc(l)}</span>`).join('');
  const hasDef = (c.slot1_def && c.slot1_def !== '-') || (c.slot2_def && c.slot2_def !== '-');
  const defLine = hasDef
    ? `<div style="font-size:12px;color:${c.color};font-weight:700;margin-top:3px;">SoT DEF: ${esc(c.slot1_def)} • Post-SA: ${esc(c.slot2_def)} • Worst SA: ${esc(c.worst_sa_dmg || '-')} (${esc(c.worst_phase || '-')})</div>`
    : '';
  const exclBtn = !c.is_friend && poolMode === 'lazy'
    ? `<button class="excl-chip" onclick="closeModal();excludeCard(${c.card_id})">Don't Own</button>`
    : '';
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:14px;">
      <div style="display:flex;gap:14px;align-items:center;min-width:0;">
        <div class="art" style="--type-color:${c.color};width:82px;height:82px;">
          <img src="${esc(c.thumb_url)}" alt="" onerror="this.style.display='none'" />
          <span class="b-type">${esc(c.card_type)}</span>
          <span class="b-rar">${esc(c.rarity)}</span>
        </div>
        <div style="min-width:0;">
          <div style="font-size:17px;font-weight:900;">${esc(c.name)}</div>
          ${defLine}
          <div style="font-size:11px;color:var(--muted);margin-top:3px;">${esc(c.subtitle)}</div>
        </div>
      </div>
      <div style="display:flex;gap:6px;flex-shrink:0;">
        <button class="opt-chip" onclick="openPartnersForCard(${c.card_id})"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg> Partners</button>
        ${exclBtn}
        <button class="opt-chip" onclick="closeModal()">✕</button>
      </div>
    </div>
    <div style="font-size:13.5px;line-height:1.5;margin-bottom:12px;"><b style="color:#fff;">Leader:</b> ${formatDokkanText(c.leader_skill)}</div>
    <div style="font-size:13px;line-height:1.55;color:var(--muted);margin-bottom:16px;max-height:160px;overflow-y:auto;padding-right:6px;"><b style="color:#fff;">Passive:</b> ${formatDokkanText(c.passive_summary)}</div>
    <div style="display:flex;flex-wrap:wrap;gap:6px;">${links}</div>
  `;
  document.getElementById('modal').classList.remove('hidden');
}

function openCardSearchModal(purpose) {
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '680px';
  const title = purpose === 'leader' ? 'Lock Forced Leader' : 'Find Best Linking Partners';
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
      <b style="font-size:16px;">${title}</b>
      <button class="opt-chip" onclick="closeModal()">✕</button>
    </div>
    <input id="card-search-inp" class="gallery-search" placeholder="Type unit name (e.g. Gohan, Gogeta, Broly, Frieza)..." oninput="runCardSearch('${purpose}')" style="margin-bottom:10px;" />
    <div id="card-search-res" style="display:flex;flex-direction:column;gap:8px;max-height:360px;overflow-y:auto;">
      <div style="font-size:12px;color:var(--muted);padding:12px;">Search DokkanDB units above.</div>
    </div>
  `;
  document.getElementById('modal').classList.remove('hidden');
  setTimeout(() => document.getElementById('card-search-inp')?.focus(), 50);
}

let searchTimer = null;
function runCardSearch(purpose) {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const q = document.getElementById('card-search-inp')?.value || '';
    const box = document.getElementById('card-search-res');
    if (!q.trim()) { box.innerHTML = ''; return; }
    const cards = await pywebview.api.search_cards(q, 12);
    if (!cards.length) { box.innerHTML = '<div style="font-size:12px;color:var(--muted);padding:10px;">No matching units found.</div>'; return; }
    box.innerHTML = cards.map(c => `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 10px;background:rgba(255,255,255,.04);border-radius:10px;cursor:pointer;" onclick="${purpose === 'leader' ? `pickForcedLeader(${c.card_id}, '${esc(c.name).replace(/'/g, "\\'")}')` : `openPartnersForCard(${c.card_id})`}">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
          <div class="art" style="--type-color:${c.color};width:44px;height:44px;border-radius:9px;">
            <img src="${esc(c.thumb_url)}" alt="" onerror="this.style.display='none'" />
          </div>
          <div style="min-width:0;">
            <div style="font-weight:800;font-size:13px;color:${c.color};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">[${esc(c.card_type)} ${esc(c.rarity)}] ${esc(c.name)}</div>
            <div style="font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(c.subtitle || c.leader_skill)}</div>
          </div>
        </div>
        <span class="opt-chip active">${purpose === 'leader' ? 'Lock Lead' : 'Find Partners'}</span>
      </div>`).join('');
  }, 180);
}

async function pickForcedLeader(cardId, name) {
  forcedLeader = { card_id: cardId, name };
  updateForcedLeaderBtn();
  closeModal();
  await runSolve();
}

async function openPartnersForCard(cardId) {
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '680px';
  body.innerHTML = `<div class="overlay-msg"><div class="spinner"></div><div>FINDING LINKING PARTNERS...</div></div>`;
  document.getElementById('modal').classList.remove('hidden');
  const res = await pywebview.api.find_partners(cardId, 7);
  if (!res.ok) {
    body.innerHTML = `<div style="color:var(--bad);">${esc(res.error)}</div>`;
    return;
  }
  const rows = (res.partners || []).map((p, idx) => `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 10px;background:rgba(255,255,255,.04);border-radius:10px;">
      <div style="display:flex;align-items:center;gap:10px;min-width:0;">
        <b style="color:var(--accent);width:22px;">#${idx+1}</b>
        <div class="art" style="--type-color:${p.color};width:44px;height:44px;border-radius:9px;">
          <img src="${esc(p.thumb_url)}" alt="" onerror="this.style.display='none'" />
        </div>
        <div style="min-width:0;">
          <div style="font-weight:800;font-size:13px;color:${p.color};">${esc(p.name)}</div>
          <div style="font-size:11px;color:var(--muted);">${esc((p.shared_links || []).join(' · '))}</div>
        </div>
      </div>
      <span class="pill ok">Synergy ${p.synergy_score}</span>
    </div>`).join('');
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
      <b style="font-size:16px;">Best Partners for ${esc(res.target.name)}</b>
      <button class="opt-chip" onclick="closeModal()">✕</button>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px;max-height:380px;overflow-y:auto;">${rows}</div>
  `;
}
