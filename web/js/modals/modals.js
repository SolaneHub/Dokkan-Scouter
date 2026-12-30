/**
 * Dokkan Scouter — 3 Web Glass Modals (#web-modal) & Command Palette (⌘K)
 *   Modal 01: Boss & Playbook (max-width: 580px) -> ./modal_boss.js
 *   Modal 02: Share Build & Local JSON (max-width: 580px) -> ./modal_share.js
 *   Modal 03: Event Missions & Bundles (max-width: 680px) -> ./modal_missions.js
 *   Command Palette (⌘K) -> ./modal_cmdk.js
 * Uses native <dialog closedby="any"> with progressive fallback for light dismiss.
 */

import { renderBossPlaybookModal } from './modal_boss.js';
import { renderCommandPalette } from './modal_cmdk.js';
import { createMissionsModalRenderer } from './modal_missions.js';
import { renderShareImportModal } from './modal_share.js';

/**
 * Installs click backdrop light-dismiss fallback when `closedby` is unsupported.
 * @param {HTMLDialogElement} dialog
 */
function ensureLightDismissFallback(dialog) {
  if ('closedBy' in HTMLDialogElement.prototype) {
    return;
  }
  dialog.addEventListener('click', (event) => {
    if (event.target !== dialog) {
      return;
    }
    const rect = dialog.getBoundingClientRect();
    const isDialogContent =
      rect.top <= event.clientY &&
      event.clientY <= rect.top + rect.height &&
      rect.left <= event.clientX &&
      event.clientX <= rect.left + rect.width;
    if (isDialogContent) {
      return;
    }
    dialog.close();
  });
}

/**
 * Initializes the 3 Web Glass modals and the global ⌘K Command Palette.
 * @param {import("../store.js").ScouterStore} store
 */
export function initModals(store) {
  let dialog = document.getElementById('web-modal');
  if (!(dialog instanceof HTMLDialogElement)) {
    dialog = document.createElement('dialog');
    dialog.id = 'web-modal';
    dialog.className = 'v6-modal';
    dialog.setAttribute('closedby', 'any');
    dialog.setAttribute('aria-labelledby', 'web-modal-title');
    document.body.append(dialog);
  }
  ensureLightDismissFallback(dialog);

  dialog.addEventListener('close', () => {
    dialog.returnValue = '';
  });

  function closeModal() {
    if (dialog.open) {
      dialog.close();
    }
  }

  /** @param {"580" | "620" | "680"} size */
  function openDialogWithSize(size) {
    dialog.dataset.modalSize = size;
    if (!dialog.open) {
      dialog.showModal();
      dialog.scrollTop = 0;
      globalThis.requestAnimationFrame?.(() => {
        dialog.scrollTop = 0;
      });
    }
  }

  const modalCtx = { dialog, store, closeModal, openDialogWithSize };
  const openBossPlaybook = (event) => renderBossPlaybookModal(modalCtx, event);
  const openShareImport = (shareUrl) => renderShareImportModal(modalCtx, shareUrl);
  const openMissions = createMissionsModalRenderer(modalCtx);

  globalThis.addEventListener('scouter:modal', (e) => {
    const ce = /** @type {CustomEvent<Record<string, unknown>>} */ (e);
    const type = String(ce.detail?.modalType ?? '');
    if (type === 'boss-playbook' && ce.detail?.event) {
      e.preventDefault();
      openBossPlaybook(/** @type {Record<string, unknown>} */ (ce.detail.event));
    } else if (type === 'share-url') {
      e.preventDefault();
      openShareImport(String(ce.detail?.shareUrl ?? ''));
    } else if (type === 'missions') {
      e.preventDefault();
      openMissions(
        ce.detail?.eventId ? String(ce.detail.eventId) : null,
        Number(ce.detail?.stageNum ?? 0) || 0,
        String(ce.detail?.stageName ?? '')
      );
    }
  });

  let cmdk = document.getElementById('command-palette');
  if (!(cmdk instanceof HTMLDialogElement)) {
    cmdk = document.createElement('dialog');
    cmdk.id = 'command-palette';
    cmdk.className = 'v6-modal v6-cmdk';
    cmdk.setAttribute('closedby', 'any');
    cmdk.setAttribute('aria-label', 'Quick search events and units');
    document.body.append(cmdk);
  }
  ensureLightDismissFallback(cmdk);

  const openCommandPalette = () => renderCommandPalette(cmdk, store);

  const plat = String(
    navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || ''
  ).toLowerCase();
  const isMac = plat.includes('mac') || plat.includes('iphone') || plat.includes('ipad');
  for (const el of document.querySelectorAll('.search-kbd .kbd-sym')) {
    el.textContent = isMac ? '⌘' : 'Ctrl';
    el.classList.toggle('is-text', !isMac);
  }

  document.getElementById('search-trigger')?.addEventListener('click', openCommandPalette);
  globalThis.addEventListener('keydown', (e) => {
    const ke = /** @type {KeyboardEvent} */ (e);
    if ((ke.metaKey || ke.ctrlKey) && ke.key.toLowerCase() === 'k') {
      ke.preventDefault();
      if (cmdk.open) cmdk.close();
      else openCommandPalette();
    }
  });

  return {
    openBossPlaybook,
    openShareImport,
    openMissions,
    openCommandPalette,
  };
}
