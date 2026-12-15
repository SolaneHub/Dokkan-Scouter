async function confirmAllOwned() {
  if (!lastSolve || !lastSolve.unconfirmed_cards) return;
  const ids = lastSolve.unconfirmed_cards.map(u => u.card_id);
  await pywebview.api.confirm_owned(ids);
  document.getElementById('confirm-strip').classList.add('hidden');
}

function renderOwnRow(c, restoreExpr) {
  const thumb = c.thumb_url
    ? `<img src="${esc(c.thumb_url)}" alt="" onerror="this.style.display='none'" />`
    : '';
  const meta = (c.card_type || c.rarity)
    ? `<div class="u-meta">${esc((`${c.card_type || ''} ${c.rarity || ''}`).trim())}</div>`
    : '';
  return `
    <div class="own-row" style="--type-color:${c.color};">
      <div class="own-name-wrap">
        <div class="art">
          ${thumb}
          ${c.rarity ? `<span class="b-rar">${esc(c.rarity)}</span>` : ''}
        </div>
        <div style="min-width:0;">
          <div class="own-name">${esc(c.name)}</div>
          ${meta}
        </div>
      </div>
      <button class="pill click ok" onclick="${restoreExpr}">Restore</button>
    </div>`;
}

function openExcludedModal() {
  if (!excludedCards.length) return;
  const body = document.getElementById('modal-body');
  body.className = 'modal-card';
  body.style.width = '';
  const items = excludedCards.map(c => renderOwnRow(c, `restoreCard(${c.card_id})`)).join('');
  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
      <b style="font-size:16px;">Excluded Units (${excludedCards.length})</b>
      <div class="box-head-actions">
        <button class="pill click ok" onclick="resetBox('missing')">Restore Missing</button>
        <button class="pill click bad" onclick="resetBox('all')">Reset All</button>
        <button class="pill click" onclick="closeModal()" aria-label="Close">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
        </button>
      </div>
    </div>
    <div class="box-list" style="max-height:300px;">${items}</div>
  `;
  document.getElementById('modal').classList.remove('hidden');
}

async function excludeCard(id) {
  const el = document.getElementById('card-' + id);
  if (el) { el.classList.add('dismissing'); await new Promise(r => setTimeout(r, 170)); }
  excludedCards = await pywebview.api.exclude_card(id);
  updateExcludedBadge();
  await runSolve();
}

async function restoreCard(id) {
  excludedCards = await pywebview.api.restore_card(id);
  updateExcludedBadge();
  const modalOpen = !document.getElementById('modal')?.classList.contains('hidden');
  if (modalOpen) {
    if (!excludedCards.length) closeModal();
    else openExcludedModal();
  }
  await runSolve();
}

async function resetBox(scope) {
  excludedCards = await pywebview.api.reset_ownership(scope);
  updateExcludedBadge();
  closeModal();
  await runSolve();
  if (!document.getElementById('view-box')?.classList.contains('hidden')) {
    await loadBoxOverview();
  }
}

async function loadBoxOverview() {
  boxData = await pywebview.api.get_box_overview();
  renderBoxView();
}

function renderBoxView() {
  const title = document.getElementById('box-title');
  const grid = document.getElementById('box-grid');
  const ownTitle = document.getElementById('own-title');
  const ownList = document.getElementById('own-list');
  const q = (document.getElementById('box-filter')?.value || '').toLowerCase().trim();
  const scanned = boxData.scanned_cards || [];
  if (title) title.textContent = `Scanned Box (${boxData.user_box_count || 0})`;
  const filtered = scanned.filter(c => !q || c.name.toLowerCase().includes(q));
  if (grid) {
    if (filtered.length) {
      grid.innerHTML = filtered.slice(0, 60).map((c, idx) => {
        cardsById[c.card_id] = c;
        return `
          <div class="box-unit" style="--type-color:${c.color};animation-delay:${Math.min(idx, 20) * 20}ms" onclick="openCardModal(${c.card_id})">
            <div class="art">
              <img src="${esc(c.thumb_url)}" alt="" onerror="this.style.display='none'" />
              <span class="b-type">${esc(c.card_type)}</span>
              <span class="b-rar">${esc(c.rarity)}</span>
            </div>
            <div class="u-info">
              <div class="u-name">${esc(c.name)}</div>
              <div class="u-stats">${esc(c.card_type)} ${esc(c.rarity)}</div>
            </div>
          </div>`;
      }).join('');
    } else if (!scanned.length) {
      grid.innerHTML = `
        <div class="box-empty" style="grid-column:1/-1;display:flex;flex-direction:column;align-items:center;gap:12px;padding:36px 20px;">
          <svg class="ico-lg" style="width:36px;height:36px;color:var(--accent);opacity:.8;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>
          <div style="font-size:14px;font-weight:800;color:#e2e8f0;">No scanned units yet</div>
          <button class="btn-primary" onclick="goTab('bot')">Scan Box in Auto Bot</button>
        </div>`;
    } else {
      grid.innerHTML = '<div class="box-empty" style="grid-column:1/-1;">No matching scanned units.</div>';
    }
  }
  const excl = boxData.excluded_cards || [];
  if (ownTitle) ownTitle.textContent = 'Box Ownership';
  const ownedPill = document.getElementById('own-owned-pill');
  const missPill = document.getElementById('own-miss-pill');
  if (ownedPill) ownedPill.textContent = `${boxData.owned_count || 0} Owned`;
  if (missPill) missPill.textContent = `${excl.length} Excluded`;
  if (ownList) {
    ownList.innerHTML = excl.length
      ? excl.map(c => renderOwnRow(c, `restoreCard(${c.card_id}).then(loadBoxOverview)`)).join('')
      : '<div class="box-empty">No excluded units.</div>';
  }
}

async function enrichBox(force) {
  const msg = document.getElementById('box-msg');
  msg.textContent = force ? 'Force syncing box from DokkanDB...' : 'Enriching box...';
  const res = await pywebview.api.enrich_box(force);
  msg.textContent = res.ok ? `Synced ${res.count} units.` : (res.error || 'Sync failed');
  if (res.ok) await loadBoxOverview();
}

let partnerTimer = null;
function searchPartnersInline() {
  clearTimeout(partnerTimer);
  partnerTimer = setTimeout(async () => {
    const q = document.getElementById('partner-inp')?.value || '';
    const box = document.getElementById('partner-res');
    if (!q.trim()) { box.innerHTML = ''; return; }
    const cards = await pywebview.api.search_cards(q, 6);
    box.innerHTML = cards.length
      ? cards.map(c => `
          <div class="partner-row" style="--type-color:${c.color};" onclick="openPartnersForCard(${c.card_id})">
            <div class="partner-main">
              <div class="art">
                <img src="${esc(c.thumb_url)}" alt="" onerror="this.style.display='none'" />
              </div>
              <div class="partner-label">
                <span class="partner-type">[${esc(c.card_type)} ${esc(c.rarity)}]</span>${esc(c.name)}
              </div>
            </div>
            <span class="pill click">
              Partners
              <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>
            </span>
          </div>`).join('')
      : '<div class="box-empty">No matching units found.</div>';
  }, 180);
}
