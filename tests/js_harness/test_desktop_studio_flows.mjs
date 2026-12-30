/**
 * Desktop Studio behavioral tests running real assets/ui/js/*.js inside node:vm.
 * Assembles scouter.html resolving all <!-- @include ... --> directives and wraps
 * window.pywebview.api in a Proxy validating every call against DesktopScouterApi.
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

import { assembleHtmlWithIncludes, createFakeDom } from './fake_dom.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const UI_DIR = path.join(REPO_ROOT, 'src', 'dokkan_scouter', 'assets', 'ui');
const DESKTOP_API_PY = path.join(REPO_ROOT, 'src', 'dokkan_scouter', 'ui', 'desktop_api.py');

const JS_LOAD_ORDER = ['core.js', 'adb.js', 'automation_studio.js', 'queue_studio.js', 'modals.js'];

/**
 * Extracts public method names defined on `class DesktopScouterApi` in desktop_api.py.
 * @returns {Set<string>}
 */
const DESKTOP_API_CLASS_RE = /class\s+DesktopScouterApi\b[\s\S]*$/;

function loadPublicDesktopApiMethods() {
  const src = fs.readFileSync(DESKTOP_API_PY, 'utf8');
  const classMatch = src.match(DESKTOP_API_CLASS_RE);
  assert.ok(classMatch, 'Could not locate DesktopScouterApi class in desktop_api.py');
  const [body] = classMatch;
  /** @type {Set<string>} */
  const methods = new Set();
  const defRe = /^ {4}def\s+([a-zA-Z0-9_]+)\s*\(/gm;
  for (const m of body.matchAll(defRe)) {
    const [, name] = m;
    if (!name.startsWith('_')) {
      methods.add(name);
    }
  }
  assert.ok(
    methods.size > 10,
    `Expected >10 public DesktopScouterApi methods, got ${methods.size}`
  );
  return methods;
}

/**
 * Boots the assembled Desktop Studio UI inside a fresh node:vm context.
 * @param {Set<string>} allowedMethods
 * @param {Record<string, (...args: any[]) => any>} [apiOverrides]
 */
function bootDesktopStudioVm(allowedMethods, apiOverrides = {}) {
  const html = assembleHtmlWithIncludes(path.join(UI_DIR, 'scouter.html'));
  assert.ok(!html.includes('<!-- @include'), 'Unresolved @include directive found in scouter.html');

  const dom = createFakeDom({ html, url: 'http://127.0.0.1:0/scouter.html' });

  /** @type {string[]} */
  const calledMethods = [];
  /** @type {Array<ReturnType<typeof setInterval>>} */
  const intervals = [];
  /** @type {Array<Record<string, unknown>>} */
  const queueJobs = [];

  const apiImpl = {
    get_platform_info: async () => ({ os: 'macos', version: '6.0.0' }),
    bootstrap: async () => ({
      version: '6.0.0',
      devices: [{ serial: '192.168.1.42:5555', model: 'Pixel 8 Pro' }],
    }),
    get_device_telemetry: async () => ({
      ok: true,
      telemetry: {
        serial: '192.168.1.42:5555',
        shell_alive: true,
        latency_ms: 14.3,
        resolution: '1080x2400',
        android_os: 'Android 15',
      },
    }),
    diagnose_environment: async () => ({
      ok: true,
      report: {
        adb_ok: true,
        adb_version: '35.0.2',
        scrcpy_ok: true,
        scrcpy_version: '2.7',
        opencv_ok: true,
        opencv_version: '4.10.0',
        ocr_ok: true,
        ocr_version: 'ONNX 1.19',
        hw_accel: 'CoreML / CPU',
        hw_accel_ok: true,
        devices: [{ serial: '192.168.1.42:5555', model: 'Pixel 8 Pro' }],
      },
    }),
    get_queue_state: async () => ({
      ok: true,
      jobs: queueJobs,
      presets: [],
      active_job_id: queueJobs[0]?.id ?? null,
      running: false,
    }),
    get_safety_config: async () => ({
      ok: true,
      config: {
        stone_guard: true,
        max_runs: 10,
        watchdog_timeout_s: 180,
        refill_policy: 'meat_only',
        stop_on_box_full: true,
        auto_pause_on_disconnect: true,
        video_profile: '60fps_8m',
      },
    }),
    add_queue_job: async (mode, label, config) => {
      const job = { id: `job-${queueJobs.length + 1}`, mode, label, config, status: 'pending' };
      queueJobs.push(job);
      return { ok: true, jobs: [...queueJobs], job };
    },
    start_queue: async () => ({
      ok: true,
      jobs: queueJobs.map((j, idx) => ({ ...j, status: idx === 0 ? 'running' : 'pending' })),
      active_job_id: queueJobs[0]?.id ?? null,
      running: true,
    }),
    start_queue_job: async (jobId) => ({
      ok: true,
      jobs: queueJobs.map((j) => ({ ...j, status: j.id === jobId ? 'running' : j.status })),
      active_job_id: jobId,
      running: true,
      bot_result: {
        ok: true,
        status: {
          current_state: 'RUNNING',
          task_type: 'eza',
          runs_completed: 1,
          runs_target: 999,
          elapsed_seconds: 120,
          avg_run_seconds: 24,
          zeni_per_hour_m: 15.5,
          eta_seconds: 300,
          win_streak: 4,
          stamina_spent: 20,
          paused: false,
          latency_ms: 12,
        },
      },
    }),
    get_bot_status: async () => ({
      ok: true,
      running: true,
      status: {
        current_state: 'RUNNING',
        task_type: 'eza',
        runs_completed: 1,
        runs_target: 999,
        elapsed_seconds: 120,
        avg_run_seconds: 24,
        zeni_per_hour_m: 15.5,
        eta_seconds: 300,
        win_streak: 4,
        stamina_spent: 20,
        paused: false,
        latency_ms: 12,
      },
      logs: ['12:00:00 INFO Starting EZA loop'],
    }),
    pair_wireless: async (ipPort, code) => ({
      ok: true,
      serial: ipPort,
      paired_code: code,
      devices: [{ serial: ipPort, model: 'Pixel 9', status: 'device' }],
    }),
    update_safety_config: async (payload) => ({ ok: true, config: payload }),
    ...apiOverrides,
  };

  const apiProxy = new Proxy(apiImpl, {
    get(target, prop) {
      if (typeof prop !== 'string') return Reflect.get(target, prop);
      if (prop === 'then') return;
      assert.ok(
        allowedMethods.has(prop),
        `Desktop UI called unknown DesktopScouterApi method: "${prop}"`
      );
      return (...args) => {
        calledMethods.push(prop);
        const fn = target[prop];
        if (typeof fn === 'function') return fn(...args);
        throw new Error(`No stub handler implemented for API method: ${prop}`);
      };
    },
  });

  dom.window.pywebview = { api: apiProxy };

  const sandbox = {
    ...dom.window,
    window: dom.window,
    globalThis: undefined,
    document: dom.document,
    localStorage: dom.localStorage,
    location: dom.location,
    setTimeout,
    clearTimeout,
    setInterval(fn, ms) {
      const id = setInterval(fn, ms);
      intervals.push(id);
      return id;
    },
    clearInterval(id) {
      clearInterval(id);
    },
    console,
  };
  sandbox.globalThis = sandbox;
  const ctx = vm.createContext(sandbox);

  for (const file of JS_LOAD_ORDER) {
    const filePath = path.join(UI_DIR, 'js', file);
    const code = fs.readFileSync(filePath, 'utf8');
    vm.runInContext(code, ctx, { filename: filePath });
  }

  return {
    dom,
    ctx,
    calledMethods,
    cleanup() {
      for (const id of intervals) clearInterval(id);
    },
  };
}

async function flushAsync() {
  for (let i = 0; i < 6; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

describe('Desktop Studio UI flows (node:vm + DesktopScouterApi Proxy)', () => {
  const allowedMethods = loadPublicDesktopApiMethods();

  it('runs initApp, switches all 5 views, creates/starts a queue job, refreshes ADB & telemetry', async () => {
    const env = bootDesktopStudioVm(allowedMethods);
    try {
      const { dom, ctx, calledMethods } = env;

      // 1. initApp()
      await vm.runInContext('initApp()', ctx);
      assert.equal(dom.document.documentElement.dataset.os, 'macos');
      assert.ok(dom.document.getElementById('ver-lbl')?.textContent.includes('6.0.0'));
      assert.ok(dom.document.getElementById('adb-chip')?.textContent.includes('Pixel 8 Pro'));
      assert.ok(calledMethods.includes('get_platform_info'));
      assert.ok(calledMethods.includes('bootstrap'));

      // 2. Switch between all 5 views
      const views = ['overview', 'queue', 'live', 'mirror', 'telemetry'];
      for (const viewName of views) {
        vm.runInContext(`switchTab('${viewName}')`, ctx);
        await flushAsync();
        for (const candidate of views) {
          const panel = dom.document.getElementById(`view-${candidate}`);
          assert.ok(panel, `Missing panel #view-${candidate}`);
          assert.equal(
            panel.classList.contains('hidden'),
            candidate !== viewName,
            `Expected #view-${candidate} hidden=${candidate !== viewName} when active=${viewName}`
          );
        }
        const activeNav = dom.document.getElementById(`nav-${viewName}`);
        assert.ok(activeNav?.classList.contains('active'));
        assert.equal(activeNav?.getAttribute('aria-current'), 'page');
      }

      // 3. Create & start a job in Queue
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      assert.equal(dom.document.getElementById('modal')?.classList.contains('hidden'), false);
      await vm.runInContext('submitNewJob(false)', ctx);
      assert.ok(calledMethods.includes('add_queue_job'));
      assert.equal(vm.runInContext('studioState.jobs.length', ctx), 1);
      assert.ok(dom.document.getElementById('q-list')?.innerHTML.includes('EZA 999 Climb'));

      await vm.runInContext('runQueuePipeline()', ctx);
      assert.ok(calledMethods.includes('start_queue'));
      assert.equal(dom.document.getElementById('view-live')?.classList.contains('hidden'), false);
      assert.equal(vm.runInContext('studioState.botRunning', ctx), true);

      // 4. Refresh ADB Mirror panel
      await vm.runInContext('refreshAdbPanel()', ctx);
      assert.ok(calledMethods.includes('diagnose_environment'));
      assert.ok(calledMethods.includes('get_device_telemetry'));
      assert.ok(dom.document.getElementById('adb-health-pill')?.textContent.includes('HEALTHY'));
      assert.equal(dom.document.getElementById('spec-resolution')?.textContent, '1080x2400');
      assert.equal(dom.document.getElementById('spec-os')?.textContent, 'Android 15');
      assert.equal(dom.document.getElementById('spec-transport')?.textContent, 'Wi-Fi');
      assert.equal(dom.document.getElementById('spec-latency')?.textContent, '14 ms');

      // 5. Telemetry self-check
      await vm.runInContext('runTelemetrySelfCheck()', ctx);
      assert.equal(dom.document.getElementById('diag-pill-adb')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-pill-scrcpy')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-pill-opencv')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-pill-ocr')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-pill-hw')?.textContent, 'READY');
      assert.ok(dom.document.getElementById('tel-checked-at')?.textContent.startsWith('Checked '));

      // All invoked methods are verified public methods of DesktopScouterApi
      for (const method of calledMethods) {
        assert.ok(allowedMethods.has(method), `Unexpected method recorded: ${method}`);
      }
    } finally {
      env.cleanup();
    }
  });

  it('surfaces API error payloads across queue, mirror, device picker, and telemetry flows', async () => {
    const env = bootDesktopStudioVm(allowedMethods, {
      start_queue: async () => ({
        ok: false,
        error: 'ADB device offline',
        jobs: [
          {
            id: 'job-1',
            mode: 'eza',
            label: 'EZA 999 Climb',
            config: { target: '999' },
            status: 'error',
          },
        ],
      }),
      connect_device: async () => ({
        ok: false,
        error: 'device unauthorized',
        devices: [],
      }),
      adb_quick_action: async () => ({
        ok: false,
        error: 'ADB server unreachable',
      }),
      update_safety_config: async () => ({
        ok: false,
        error: 'Invalid watchdog timeout',
      }),
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext('initApp()', ctx);

      // 1. start_queue error stays on Queue view and shows #q-err
      vm.runInContext("switchTab('queue')", ctx);
      await flushAsync();
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext('submitNewJob(false)', ctx);
      await vm.runInContext('runQueuePipeline()', ctx);

      const qErr = dom.document.getElementById('q-err');
      assert.equal(qErr?.classList.contains('hidden'), false);
      assert.ok(qErr?.textContent.includes('ADB device offline'));
      assert.equal(vm.runInContext('studioState.botRunning', ctx), false);
      assert.equal(dom.document.getElementById('view-live')?.classList.contains('hidden'), true);

      // 2. connect_device error in Device Picker shows error in #diag-msg
      await vm.runInContext('openDeviceModal()', ctx);
      await flushAsync();
      await vm.runInContext("pickerConnectDevice('emulator-5554')", ctx);
      assert.ok(
        dom.document.getElementById('diag-msg')?.textContent.includes('device unauthorized')
      );
      vm.runInContext('closeModal()', ctx);

      // 3. adb_quick_action error shows #mirror-err
      await vm.runInContext("adbQuickAction('restart_adb')", ctx);
      const mirrorErr = dom.document.getElementById('mirror-err');
      assert.equal(mirrorErr?.classList.contains('hidden'), false);
      assert.ok(mirrorErr?.textContent.includes('ADB server unreachable'));

      // 4. update_safety_config rejection shows #tel-err
      await vm.runInContext('saveTelemetrySafetyConfig()', ctx);
      const telErr = dom.document.getElementById('tel-err');
      assert.equal(telErr?.classList.contains('hidden'), false);
      assert.ok(telErr?.textContent.includes('Invalid watchdog timeout'));

      for (const method of [
        'start_queue',
        'connect_device',
        'adb_quick_action',
        'update_safety_config',
      ]) {
        assert.ok(calledMethods.includes(method), `Expected API method ${method} to be called`);
      }
    } finally {
      env.cleanup();
    }
  });

  it('updates safety guard configuration and persists it across Queue, Telemetry, and Wireless Pairing', async () => {
    let persistedSafety = {
      stone_guard: true,
      max_runs: 10,
      watchdog_timeout_s: 180,
      refill_policy: 'meat_only',
      stop_on_box_full: true,
      auto_pause_on_disconnect: true,
      video_profile: '60fps_8m',
    };

    const env = bootDesktopStudioVm(allowedMethods, {
      get_safety_config: async () => ({ ok: true, config: { ...persistedSafety } }),
      update_safety_config: async (payload) => {
        persistedSafety = { ...persistedSafety, ...payload };
        return { ok: true, config: { ...persistedSafety } };
      },
      build_wireless_qr: async () => ({ ok: false }),
      pair_wireless: async (ipPort, code) => ({
        ok: true,
        serial: ipPort,
        paired_code: code,
        devices: [{ serial: ipPort, model: 'Pixel 9', status: 'device' }],
      }),
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext('initApp()', ctx);
      vm.runInContext("switchTab('telemetry')", ctx);
      await flushAsync();

      // Verify initial values loaded from get_safety_config
      assert.equal(dom.document.getElementById('tel-stone-guard')?.checked, true);
      assert.equal(dom.document.getElementById('tel-stone-guard-badge')?.textContent, '0 DS');
      assert.equal(dom.document.getElementById('tel-max-runs')?.value, '10');
      assert.equal(dom.document.getElementById('tel-watchdog-s')?.value, '180');
      assert.equal(dom.document.getElementById('tel-autopause')?.checked, true);

      // Modify safety guard fields and save
      dom.document.getElementById('tel-stone-guard').checked = false;
      dom.document.getElementById('tel-max-runs').value = '25';
      dom.document.getElementById('tel-watchdog-s').value = '300';
      dom.document.getElementById('tel-autopause').checked = false;
      await vm.runInContext('saveTelemetrySafetyConfig()', ctx);

      assert.ok(calledMethods.includes('update_safety_config'));
      assert.equal(
        dom.document.getElementById('tel-safety-msg')?.textContent,
        'Safety config saved.'
      );
      assert.equal(dom.document.getElementById('tel-stone-guard-badge')?.textContent, 'OFF');
      assert.equal(vm.runInContext('studioState.safety.stone_guard', ctx), false);
      assert.equal(vm.runInContext('studioState.safety.max_runs', ctx), 25);
      assert.equal(vm.runInContext('studioState.safety.watchdog_timeout_s', ctx), 300);
      assert.equal(vm.runInContext('studioState.safety.auto_pause_on_disconnect', ctx), false);

      // Re-entering telemetry view reloads persisted config into UI state and inputs
      await vm.runInContext('refreshTelemetryView()', ctx);
      assert.equal(dom.document.getElementById('tel-stone-guard')?.checked, false);
      assert.equal(dom.document.getElementById('tel-stone-guard-badge')?.textContent, 'OFF');
      assert.equal(dom.document.getElementById('tel-max-runs')?.value, '25');
      assert.equal(dom.document.getElementById('tel-watchdog-s')?.value, '300');
      assert.equal(dom.document.getElementById('tel-autopause')?.checked, false);
      assert.equal(vm.runInContext('studioState.safety.max_runs', ctx), 25);

      // Queue policy update syncs stone_guard, refill_policy, and stop_on_box_full
      dom.document.getElementById('pol-stone-guard').checked = true;
      dom.document.getElementById('pol-refill-mode').value = 'no_refill';
      dom.document.getElementById('pol-stop-box-full').checked = false;
      await vm.runInContext('saveQueueSafetyPolicy()', ctx);
      assert.equal(vm.runInContext('studioState.safety.refill_policy', ctx), 'no_refill');
      assert.equal(vm.runInContext('studioState.safety.stone_guard', ctx), true);
      assert.equal(vm.runInContext('studioState.safety.stop_on_box_full', ctx), false);
      assert.equal(persistedSafety.refill_policy, 'no_refill');
      assert.equal(persistedSafety.stop_on_box_full, false);

      // Wireless Pairing modal syncs video_profile
      vm.runInContext('openWirelessPairingModal()', ctx);
      await flushAsync();
      dom.document.getElementById('pair-video-profile').value = '60fps_16m';
      dom.document.getElementById('pair-ip-port').value = '192.168.1.50:37421';
      dom.document.getElementById('pair-code').value = '654321';
      await vm.runInContext('submitWirelessPair()', ctx);
      assert.equal(vm.runInContext('studioState.safety.video_profile', ctx), '60fps_16m');
      assert.equal(persistedSafety.video_profile, '60fps_16m');
      assert.ok(dom.document.getElementById('mirror-fps-badge')?.textContent.includes('16M'));
    } finally {
      env.cleanup();
    }
  });

  it('drives live-run controls (start_queue_job, pause_bot, resume_bot, stop_bot) and renders real get_bot_status keys', async () => {
    let running = false;
    let currentState = 'IDLE';
    let paused = false;
    let runsCompleted = 2;

    const env = bootDesktopStudioVm(allowedMethods, {
      start_queue_job: async (jobId) => {
        running = true;
        currentState = 'RUNNING';
        paused = false;
        return {
          ok: true,
          jobs: [
            {
              id: jobId,
              mode: 'eza',
              label: 'EZA 999 Climb',
              config: { target: '999' },
              status: 'running',
            },
          ],
          active_job_id: jobId,
          running: true,
          bot_result: {
            ok: true,
            status: {
              current_state: currentState,
              task_type: 'eza',
              runs_completed: runsCompleted,
              runs_target: 999,
              elapsed_seconds: 125,
              avg_run_seconds: 42,
              zeni_per_hour_m: 18.4,
              eta_seconds: 600,
              win_streak: 7,
              stamina_spent: 50,
              paused,
              latency_ms: 11,
            },
          },
        };
      },
      pause_bot: async () => {
        currentState = 'PAUSED';
        paused = true;
        return {
          ok: true,
          status: {
            current_state: currentState,
            task_type: 'eza',
            runs_completed: 3,
            runs_target: 999,
            elapsed_seconds: 165,
            avg_run_seconds: 42,
            zeni_per_hour_m: 18.4,
            eta_seconds: 560,
            win_streak: 8,
            stamina_spent: 60,
            paused,
            latency_ms: 12,
          },
        };
      },
      resume_bot: async () => {
        currentState = 'RUNNING';
        paused = false;
        return {
          ok: true,
          status: {
            current_state: currentState,
            task_type: 'eza',
            runs_completed: 3,
            runs_target: 999,
            elapsed_seconds: 170,
            avg_run_seconds: 41,
            zeni_per_hour_m: 19.2,
            eta_seconds: 550,
            win_streak: 8,
            stamina_spent: 60,
            paused,
            latency_ms: 10,
          },
        };
      },
      stop_bot: async () => {
        running = false;
        currentState = 'IDLE';
        paused = false;
        runsCompleted = 4;
        return {
          ok: true,
          status: {
            current_state: currentState,
            task_type: 'eza',
            runs_completed: runsCompleted,
            runs_target: 999,
            elapsed_seconds: 190,
            avg_run_seconds: 41,
            zeni_per_hour_m: 19.2,
            eta_seconds: 0,
            win_streak: 9,
            stamina_spent: 75,
            paused,
          },
        };
      },
      get_bot_status: async () => ({
        ok: true,
        running,
        status: {
          current_state: currentState,
          task_type: 'eza',
          runs_completed: runsCompleted,
          runs_target: 999,
          elapsed_seconds: 125,
          avg_run_seconds: 42,
          zeni_per_hour_m: 18.4,
          eta_seconds: 600,
          win_streak: 7,
          stamina_spent: 50,
          paused,
          latency_ms: 11,
        },
        logs: ['12:01:00 INFO Tick active'],
      }),
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext('initApp()', ctx);

      // Start immediately from New Job modal
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext('submitNewJob(true)', ctx);
      assert.ok(calledMethods.includes('start_queue_job'));
      assert.equal(dom.document.getElementById('view-live')?.classList.contains('hidden'), false);
      assert.equal(vm.runInContext('studioState.botRunning', ctx), true);
      assert.equal(dom.document.getElementById('live-status-pill')?.textContent, 'RUNNING');
      assert.equal(dom.document.getElementById('live-pause-btn')?.disabled, false);
      assert.equal(dom.document.getElementById('live-pause-btn')?.textContent, 'Pause');
      assert.equal(dom.document.getElementById('live-stop-btn')?.disabled, false);
      assert.equal(
        dom.document.getElementById('live-progress-label')?.textContent,
        'Level / Run 2 / 999'
      );
      assert.equal(dom.document.getElementById('live-meta-eta')?.textContent, 'ETA: 10m 00s');
      assert.equal(dom.document.getElementById('live-meta-zeni')?.textContent, 'Zeni/hr: 18.4M');
      assert.equal(dom.document.getElementById('live-meta-streak')?.textContent, 'Win Streak: 7');
      assert.equal(dom.document.getElementById('live-kpi-avg')?.textContent, '42s');

      // Pause
      await vm.runInContext('toggleLivePause()', ctx);
      assert.ok(calledMethods.includes('pause_bot'));
      assert.equal(vm.runInContext('studioState.botPaused', ctx), true);
      assert.equal(dom.document.getElementById('live-status-pill')?.textContent, 'PAUSED');
      assert.equal(dom.document.getElementById('live-pause-btn')?.textContent, 'Resume');

      // Resume
      await vm.runInContext('toggleLivePause()', ctx);
      assert.ok(calledMethods.includes('resume_bot'));
      assert.equal(vm.runInContext('studioState.botPaused', ctx), false);
      assert.equal(dom.document.getElementById('live-status-pill')?.textContent, 'RUNNING');
      assert.equal(dom.document.getElementById('live-pause-btn')?.textContent, 'Pause');

      // Stop records stamina_spent and elapsed_seconds in Overview
      await vm.runInContext('stopLiveRun()', ctx);
      assert.ok(calledMethods.includes('stop_bot'));
      assert.equal(vm.runInContext('studioState.botRunning', ctx), false);
      assert.equal(dom.document.getElementById('live-status-pill')?.textContent, 'IDLE');
      assert.equal(dom.document.getElementById('live-pause-btn')?.disabled, true);
      assert.equal(dom.document.getElementById('live-stop-btn')?.disabled, true);
      assert.equal(dom.document.getElementById('ov-kpi-sta')?.textContent, '75 STA');
      assert.ok(dom.document.getElementById('ov-runs-tbody')?.innerHTML.includes('3m 10s'));
    } finally {
      env.cleanup();
    }
  });

  it('renders MISSING/WARN when diagnose_environment reports opencv_ok=false and ocr_ok=false', async () => {
    const env = bootDesktopStudioVm(allowedMethods, {
      diagnose_environment: async () => ({
        ok: true,
        report: {
          adb_ok: true,
          adb_version: '35.0.2',
          scrcpy_ok: false,
          scrcpy_version: 'Not installed',
          opencv_ok: false,
          opencv_error: 'cv2 missing',
          ocr_ok: false,
          ocr_error: 'onnxruntime missing',
          hw_accel_ok: false,
          hw_accel_error: 'CPU only',
          devices: [],
        },
      }),
    });
    try {
      const { dom, ctx } = env;
      await vm.runInContext('initApp()', ctx);
      await vm.runInContext('runTelemetrySelfCheck()', ctx);

      assert.equal(dom.document.getElementById('diag-pill-adb')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-pill-scrcpy')?.textContent, 'WARN');
      assert.equal(dom.document.getElementById('diag-pill-opencv')?.textContent, 'MISSING');
      assert.equal(dom.document.getElementById('diag-pill-ocr')?.textContent, 'WARN');
      assert.equal(dom.document.getElementById('diag-pill-hw')?.textContent, 'WARN');
      assert.notEqual(dom.document.getElementById('diag-pill-opencv')?.textContent, 'READY');
      assert.notEqual(dom.document.getElementById('diag-pill-ocr')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-det-opencv')?.textContent, 'cv2 missing');
      assert.equal(dom.document.getElementById('diag-det-ocr')?.textContent, 'onnxruntime missing');
    } finally {
      env.cleanup();
    }
  });

  it('validates New Job modal #nj-stop (defeat -> auto_recover=false, max_cards=0 -> inline error)', async () => {
    const addedJobs = [];
    const env = bootDesktopStudioVm(allowedMethods, {
      add_queue_job: async (mode, label, config) => {
        const job = { id: `job-${addedJobs.length + 1}`, mode, label, config, status: 'pending' };
        addedJobs.push(job);
        return { ok: true, jobs: [...addedJobs], job };
      },
    });
    try {
      const { dom, ctx } = env;
      await vm.runInContext('initApp()', ctx);

      // EZA defeat stop condition -> auto_recover=false
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      dom.document.getElementById('nj-stop').value = 'defeat';
      await vm.runInContext('submitNewJob(false)', ctx);
      assert.equal(addedJobs.length, 1);
      assert.equal(addedJobs[0].config.auto_recover, false);
      assert.equal(addedJobs[0].config.stop_condition, 'defeat');

      // Box Scan max_cards with 0 -> inline error, no job added
      vm.runInContext("openNewJobModal('box_scan')", ctx);
      dom.document.getElementById('nj-target').value = '0';
      dom.document.getElementById('nj-stop').value = 'max_cards';
      await vm.runInContext('submitNewJob(false)', ctx);
      assert.equal(addedJobs.length, 1);
      const njErr = dom.document.getElementById('nj-err');
      assert.equal(njErr?.classList.contains('hidden'), false);
      assert.ok(njErr?.textContent.includes('positive card limit'));
    } finally {
      env.cleanup();
    }
  });

  it('handles disconnected telemetry refresh, wireless IP:port pairing, and QR pairing + connect_device flow', async () => {
    let devices = [];
    let telemetry = {};
    const pairedSerial = '192.168.1.99:5555';
    const pairCalls = [];

    const env = bootDesktopStudioVm(allowedMethods, {
      bootstrap: async () => ({
        version: '6.0.0',
        devices,
      }),
      diagnose_environment: async () => ({
        ok: true,
        report: {
          adb_ok: true,
          adb_version: '35.0.2',
          scrcpy_ok: true,
          scrcpy_version: '2.7',
          devices,
        },
      }),
      get_device_telemetry: async () =>
        devices.length
          ? { ok: true, telemetry }
          : { ok: false, error: 'device not found', telemetry: {} },
      build_wireless_qr: async () => ({
        ok: true,
        service_name: 'adb-qr-svc',
        password: '482910',
        qr_svg: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>",
      }),
      pair_wireless: async (ipPort, code) => {
        pairCalls.push({ ipPort, code });
        return { ok: true, serial: ipPort, devices };
      },
      complete_wireless_qr: async (svc, pwd) => {
        assert.equal(svc, 'adb-qr-svc');
        assert.equal(pwd, '482910');
        devices = [{ serial: pairedSerial, model: 'Pixel 9', status: 'device' }];
        telemetry = {
          serial: pairedSerial,
          shell_alive: true,
          latency_ms: 19,
          resolution: '1080x2424',
          android_os: 'Android 15',
        };
        return { ok: true, serial: pairedSerial, devices };
      },
      connect_device: async (serial) => ({
        ok: true,
        serial,
        devices,
      }),
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext('initApp()', ctx);

      // 1. Disconnected device telemetry refresh
      await vm.runInContext('refreshAdbPanel()', ctx);
      assert.equal(dom.document.getElementById('adb-health-pill')?.textContent, 'OFFLINE');
      assert.equal(dom.document.getElementById('spec-transport')?.textContent, 'Disconnected');
      assert.equal(dom.document.getElementById('spec-resolution')?.textContent, '—');
      assert.equal(dom.document.getElementById('adb-chip')?.classList.contains('online'), false);

      // 2. Wireless QR pairing modal generates QR and completes pairing
      vm.runInContext('openWirelessPairingModal()', ctx);
      await flushAsync();
      assert.ok(calledMethods.includes('build_wireless_qr'));
      assert.equal(dom.document.getElementById('pair-qr-img')?.classList.contains('hidden'), false);
      assert.equal(dom.document.getElementById('pair-code')?.getAttribute('placeholder'), '482910');

      await vm.runInContext('submitWirelessPair()', ctx);
      assert.ok(calledMethods.includes('complete_wireless_qr'));
      assert.equal(dom.document.getElementById('modal')?.classList.contains('hidden'), true);
      assert.equal(dom.document.getElementById('adb-chip')?.classList.contains('online'), true);
      assert.equal(dom.document.getElementById('spec-transport')?.textContent, 'Wi-Fi');
      assert.equal(dom.document.getElementById('spec-resolution')?.textContent, '1080x2424');

      // 3. Direct IP:port pairing invokes pair_wireless(ipPort, code)
      vm.runInContext('openWirelessPairingModal()', ctx);
      await flushAsync();
      dom.document.getElementById('pair-ip-port').value = '192.168.1.50:37000';
      dom.document.getElementById('pair-code').value = '123456';
      await vm.runInContext('submitWirelessPair()', ctx);
      assert.ok(calledMethods.includes('pair_wireless'));
      assert.deepEqual(pairCalls[0], { ipPort: '192.168.1.50:37000', code: '123456' });

      // 4. Connect paired device explicitly via Device Picker
      await vm.runInContext('openDeviceModal()', ctx);
      await flushAsync();
      await vm.runInContext(`pickerConnectDevice('${pairedSerial}')`, ctx);
      assert.ok(calledMethods.includes('connect_device'));
      assert.ok(dom.document.getElementById('diag-msg')?.textContent.includes(pairedSerial));
    } finally {
      env.cleanup();
    }
  });

  it('handles last_error in pollLiveStatus without auto-advance and rejects invalid #pair-ip-port', async () => {
    /** @type {Array<[boolean, boolean]>} */
    const advanceCalls = [];
    const env = bootDesktopStudioVm(allowedMethods, {
      get_bot_status: async () => ({
        ok: true,
        running: false,
        status: {
          current_state: 'IDLE',
          task_type: 'BoxScannerTask',
          runs_completed: 2,
          elapsed_seconds: 40,
          stamina_spent: 0,
          last_error: 'Watchdog timeout: stuck in state UNKNOWN for >180s.',
        },
        logs: ['12:05:00 ERR Watchdog timeout'],
      }),
      advance_queue: async (succeeded, autoAdvance) => {
        advanceCalls.push([succeeded, autoAdvance]);
        return {
          ok: true,
          jobs: [{ id: 'job-1', mode: 'scan', label: 'Box Scan', status: 'error' }],
          active_job_id: null,
          running: false,
          advanced: false,
        };
      },
      build_wireless_qr: async () => ({
        ok: true,
        service_name: 'adb-qr-svc',
        password: '482910',
        qr_svg: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>",
      }),
      complete_wireless_qr: async () => {
        throw new Error('complete_wireless_qr must not be called for invalid ip:port');
      },
    });
    try {
      const { dom, ctx, calledMethods } = env;
      await vm.runInContext('initApp()', ctx);

      // 1. pollLiveStatus with last_error passes false to advance_queue and shows #live-err
      vm.runInContext(
        `
        studioState.jobs = [{ id: 'job-1', mode: 'scan', label: 'Box Scan', status: 'running' }];
        studioState.activeJobId = 'job-1';
        studioState.queueRunning = true;
        studioState.botRunning = true;
        studioState.localPolicy.auto_advance = true;
        `,
        ctx
      );
      await vm.runInContext('pollLiveStatus()', ctx);
      assert.deepEqual(advanceCalls, [[false, true]]);
      assert.equal(dom.document.getElementById('live-status-pill')?.textContent, 'ERROR');
      const liveErr = dom.document.getElementById('live-err');
      assert.equal(liveErr?.classList.contains('hidden'), false);
      assert.ok(liveErr?.textContent.includes('Watchdog timeout'));

      // 2. submitWirelessPair with ipPortVal missing ':' shows #pair-modal-err without QR fallback or update_safety_config
      vm.runInContext('openWirelessPairingModal()', ctx);
      await flushAsync();
      dom.document.getElementById('pair-ip-port').value = '192.168.1.50';
      dom.document.getElementById('pair-code').value = '123456';
      await vm.runInContext('submitWirelessPair()', ctx);
      assert.equal(calledMethods.includes('update_safety_config'), false);
      assert.equal(calledMethods.includes('complete_wireless_qr'), false);
      const pairErr = dom.document.getElementById('pair-modal-err');
      assert.equal(pairErr?.classList.contains('hidden'), false);
      assert.equal(pairErr?.textContent, 'Enter IP & Port in host:port format.');
      assert.equal(
        dom.document.getElementById('pair-ip-port')?.getAttribute('aria-invalid'),
        'true'
      );

      // 3. submitWirelessPair with out-of-range port also rejects without QR fallback or update_safety_config
      dom.document.getElementById('pair-ip-port').value = '192.168.1.50:99999';
      await vm.runInContext('submitWirelessPair()', ctx);
      assert.equal(calledMethods.includes('update_safety_config'), false);
      assert.equal(calledMethods.includes('complete_wireless_qr'), false);
      assert.equal(pairErr?.textContent, 'Enter IP & Port in host:port format.');

      // 4. submitWirelessPair with invalid pairing_code rejects without calling update_safety_config
      dom.document.getElementById('pair-ip-port').value = '192.168.1.50:37421';
      dom.document.getElementById('pair-code').value = '12ab';
      await vm.runInContext('submitWirelessPair()', ctx);
      assert.equal(calledMethods.includes('update_safety_config'), false);
      assert.equal(calledMethods.includes('complete_wireless_qr'), false);
      assert.equal(
        pairErr?.textContent,
        'Pairing code must be 6 digits when pairing by IP & Port.'
      );
    } finally {
      env.cleanup();
    }
  });

  it('preserves #live-err after submitNewJob(true) when start_queue_job fails', async () => {
    const env = bootDesktopStudioVm(allowedMethods, {
      start_queue_job: async () => ({
        ok: false,
        error: 'Device busy starting job',
        jobs: [],
        active_job_id: null,
        running: false,
      }),
      get_bot_status: async () => ({
        ok: true,
        running: false,
        status: { current_state: 'IDLE' },
        logs: [],
      }),
    });
    try {
      const { dom, ctx } = env;
      await vm.runInContext('initApp()', ctx);
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext('submitNewJob(true)', ctx);
      await flushAsync();

      const liveErr = dom.document.getElementById('live-err');
      assert.equal(dom.document.getElementById('view-live')?.classList.contains('hidden'), false);
      assert.equal(liveErr?.classList.contains('hidden'), false);
      assert.ok(liveErr?.textContent.includes('Device busy starting job'));
    } finally {
      env.cleanup();
    }
  });
});
