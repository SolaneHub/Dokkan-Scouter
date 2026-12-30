/**
 * Dokkan Scouter — Share Build & Local JSON Modal
 * Renders the shareable URL copy box and local box.json import dropzone.
 */

import { escapeHtml } from './modal_boss.js';

/**
 * Renders the Share Build & Local JSON modal into the shared dialog context.
 * @param {{ dialog: HTMLDialogElement, store: import("../store.js").ScouterStore, closeModal: () => void, openDialogWithSize: (size: "580" | "620" | "680") => void }} ctx
 * @param {string} shareUrl
 */
export function renderShareImportModal(
  { dialog, store, closeModal, openDialogWithSize },
  shareUrl
) {
  const ownedCount =
    store.box.ownedIds.length > 0
      ? store.box.ownedIds.length
      : Math.max(0, store.cards.length - store.box.excludedIds.length);
  const resolvedUrl =
    shareUrl ||
    store.buildShareUrl({
      eventId: store.route.eventId ?? store.events[0]?.id ?? '',
      ownedCount,
    });

  dialog.innerHTML = `
      <div class="v6-modal-inner">
        <div class="v6-modal-header">
          <div class="v6-modal-title-group">
            <span class="missions-eyebrow">Share &amp; Local Storage</span>
            <h1 id="web-modal-title" class="v6-modal-title">Share Build &amp; Local JSON</h1>
            <p class="v6-modal-subtitle">Copy a shareable link or drop your exported box.json.</p>
          </div>
          <button type="button" class="v6-modal-close" data-modal-close aria-label="Close modal">✕</button>
        </div>

        <div class="share-box">
          <span class="inspector-section-label">Shareable URL</span>
          <div class="share-input-row">
            <input type="text" class="share-url-mono" id="modal-share-url" readonly value="${escapeHtml(resolvedUrl)}" aria-label="Shareable URL" />
            <button type="button" class="btn-primary" id="modal-copy-url">Copy</button>
          </div>
        </div>

        <label class="dropzone" id="json-dropzone" for="modal-box-file">
          <input type="file" id="modal-box-file" accept=".json,application/json" hidden />
          <span class="dropzone-title">Drop box.json here or click to browse</span>
          <span class="dropzone-sub">Parsed 100% locally — nothing leaves your device.</span>
          <span class="dropzone-status" id="dropzone-status" aria-live="polite"></span>
        </label>

        <div class="v6-modal-footer is-spread">
          <button type="button" class="btn-ghost" id="modal-download-template">Download Template JSON</button>
          <button type="button" class="btn-primary" data-modal-close>Done</button>
        </div>
      </div>
    `;

  for (const closeBtn of dialog.querySelectorAll('[data-modal-close]')) {
    closeBtn.addEventListener('click', closeModal);
  }

  const copyBtn = dialog.querySelector('#modal-copy-url');
  const urlInput = dialog.querySelector('#modal-share-url');
  copyBtn?.addEventListener('click', async () => {
    if (!(urlInput instanceof HTMLInputElement)) return;
    try {
      await navigator.clipboard.writeText(urlInput.value);
      copyBtn.textContent = 'Copied!';
      globalThis.setTimeout(() => {
        copyBtn.textContent = 'Copy';
      }, 1800);
    } catch {
      urlInput.select();
    }
  });

  const statusEl = dialog.querySelector('#dropzone-status');
  /** @param {File} file */
  const ingestFile = async (file) => {
    if (!statusEl) return;
    try {
      const text = await file.text();
      const box = store.importBoxJson(text);
      statusEl.classList.remove('is-error');
      statusEl.textContent = `Imported ${box.ownedIds.length} owned · ${box.excludedIds.length} excluded units.`;
    } catch (err) {
      statusEl.classList.add('is-error');
      statusEl.textContent = `Invalid JSON: ${err instanceof Error ? err.message : 'Parse error'}`;
    }
  };

  const fileInput = dialog.querySelector('#modal-box-file');
  fileInput?.addEventListener('change', () => {
    if (fileInput instanceof HTMLInputElement && fileInput.files?.[0]) {
      ingestFile(fileInput.files[0]);
    }
  });

  const dropzone = dialog.querySelector('#json-dropzone');
  if (dropzone) {
    dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropzone.classList.add('is-dragover');
    });
    dropzone.addEventListener('dragleave', () => {
      dropzone.classList.remove('is-dragover');
    });
    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.classList.remove('is-dragover');
      const de = /** @type {DragEvent} */ (e);
      const file = de.dataTransfer?.files?.[0];
      if (file) ingestFile(file);
    });
  }

  dialog.querySelector('#modal-download-template')?.addEventListener('click', () => {
    const template = {
      ownedIds: store.cards.slice(0, 6).map((c) => Number(c.id)),
      excludedIds: [],
      potentialMap: {},
    };
    const blob = new Blob([JSON.stringify(template, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'box_template.json';
    document.body.append(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  openDialogWithSize('580');
}
