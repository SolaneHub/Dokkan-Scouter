/**
 * Desktop Studio behavioral tests running real assets/ui/js/*.js inside node:vm.
 * Assembles scouter.html resolving all <!-- @include ... --> directives and wraps
 * window.pywebview.api in a Proxy validating every call against DesktopScouterApi.
 */

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

import { assembleHtmlWithIncludes, createFakeDom } from "./fake_dom.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const UI_DIR = path.join(REPO_ROOT, "src", "dokkan_scouter", "assets", "ui");
const DESKTOP_API_PY = path.join(REPO_ROOT, "src", "dokkan_scouter", "ui", "desktop_api.py");

const JS_LOAD_ORDER = ["core.js", "adb.js", "automation_studio.js", "queue_studio.js", "modals.js"];

/**
 * Extracts public method names defined on `class DesktopScouterApi` in desktop_api.py.
 * @returns {Set<string>}
 */
function loadPublicDesktopApiMethods() {
  const src = fs.readFileSync(DESKTOP_API_PY, "utf8");
  const classMatch = src.match(/class\s+DesktopScouterApi\b[\s\S]*$/);
  assert.ok(classMatch, "Could not locate DesktopScouterApi class in desktop_api.py");
  const body = classMatch[0];
  /** @type {Set<string>} */
  const methods = new Set();
  const defRe = /^    def\s+([a-zA-Z0-9_]+)\s*\(/gm;
  let m;
  while ((m = defRe.exec(body)) !== null) {
    const name = m[1];
    if (!name.startsWith("_")) {
      methods.add(name);
    }
  }
  assert.ok(methods.size > 10, `Expected >10 public DesktopScouterApi methods, got ${methods.size}`);
  return methods;
}

/**
 * Boots the assembled Desktop Studio UI inside a fresh node:vm context.
 * @param {Set<string>} allowedMethods
 * @param {Record<string, (...args: any[]) => any>} [apiOverrides]
 */
function bootDesktopStudioVm(allowedMethods, apiOverrides = {}) {
  const html = assembleHtmlWithIncludes(path.join(UI_DIR, "scouter.html"));
  assert.ok(!html.includes("<!-- @include"), "Unresolved @include directive found in scouter.html");

  const dom = createFakeDom({ html, url: "http://127.0.0.1:0/scouter.html" });

  /** @type {string[]} */
  const calledMethods = [];
  /** @type {Array<ReturnType<typeof setInterval>>} */
  const intervals = [];
  /** @type {Array<Record<string, unknown>>} */
  const queueJobs = [];

  const apiImpl = {
    get_platform_info: async () => ({ os: "macos", version: "6.0.0" }),
    bootstrap: async () => ({
      version: "6.0.0",
      devices: [{ serial: "192.168.1.42:5555", model: "Pixel 8 Pro" }],
    }),
    get_device_telemetry: async () => ({
      ok: true,
      telemetry: {
        serial: "192.168.1.42:5555",
        shell_alive: true,
        latency_ms: 14.3,
        resolution: "1080x2400",
        android_os: "Android 15",
      },
    }),
    diagnose_environment: async () => ({
      ok: true,
      report: {
        adb_ok: true,
        adb_version: "35.0.2",
        scrcpy_ok: true,
        scrcpy_version: "2.7",
        opencv_ok: true,
        opencv_version: "4.10.0",
        ocr_ok: true,
        ocr_version: "ONNX 1.19",
        hw_accel: "CoreML / CPU",
        hw_accel_ok: true,
        devices: [{ serial: "192.168.1.42:5555", model: "Pixel 8 Pro" }],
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
        refill_policy: "meat_only",
      },
    }),
    add_queue_job: async (mode, label, config) => {
      const job = { id: `job-${queueJobs.length + 1}`, mode, label, config, status: "pending" };
      queueJobs.push(job);
      return { ok: true, jobs: [...queueJobs], job };
    },
    start_queue: async () => ({
      ok: true,
      jobs: queueJobs.map((j, idx) => ({ ...j, status: idx === 0 ? "running" : "pending" })),
      active_job_id: queueJobs[0]?.id ?? null,
      running: true,
    }),
    get_bot_status: async () => ({
      ok: true,
      running: true,
      status: { state: "RUNNING", runs_completed: 1, target_level: 999, latency_ms: 12 },
      logs: ["12:00:00 INFO Starting EZA loop"],
    }),
    update_safety_config: async (payload) => ({ ok: true, config: payload }),
    ...apiOverrides,
  };

  const apiProxy = new Proxy(apiImpl, {
    get(target, prop) {
      if (typeof prop !== "string") return Reflect.get(target, prop);
      if (prop === "then") return undefined;
      assert.ok(
        allowedMethods.has(prop),
        `Desktop UI called unknown DesktopScouterApi method: "${prop}"`,
      );
      return (...args) => {
        calledMethods.push(prop);
        const fn = target[prop];
        if (typeof fn === "function") return fn(...args);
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
    const filePath = path.join(UI_DIR, "js", file);
    const code = fs.readFileSync(filePath, "utf8");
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

describe("Desktop Studio UI flows (node:vm + DesktopScouterApi Proxy)", () => {
  const allowedMethods = loadPublicDesktopApiMethods();

  it("runs initApp, switches all 5 views, creates/starts a queue job, refreshes ADB & telemetry", async () => {
    const env = bootDesktopStudioVm(allowedMethods);
    try {
      const { dom, ctx, calledMethods } = env;

      // 1. initApp()
      await vm.runInContext("initApp()", ctx);
      assert.equal(dom.document.documentElement.dataset.os, "macos");
      assert.ok(dom.document.getElementById("ver-lbl")?.textContent.includes("6.0.0"));
      assert.ok(dom.document.getElementById("adb-chip")?.textContent.includes("Pixel 8 Pro"));
      assert.ok(calledMethods.includes("get_platform_info"));
      assert.ok(calledMethods.includes("bootstrap"));

      // 2. Switch between all 5 views
      const views = ["overview", "queue", "live", "mirror", "telemetry"];
      for (const viewName of views) {
        vm.runInContext(`switchTab('${viewName}')`, ctx);
        await flushAsync();
        for (const candidate of views) {
          const panel = dom.document.getElementById(`view-${candidate}`);
          assert.ok(panel, `Missing panel #view-${candidate}`);
          assert.equal(
            panel.classList.contains("hidden"),
            candidate !== viewName,
            `Expected #view-${candidate} hidden=${candidate !== viewName} when active=${viewName}`,
          );
        }
        const activeNav = dom.document.getElementById(`nav-${viewName}`);
        assert.ok(activeNav?.classList.contains("active"));
        assert.equal(activeNav?.getAttribute("aria-current"), "page");
      }

      // 3. Create & start a job in Queue
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      assert.equal(dom.document.getElementById("modal")?.classList.contains("hidden"), false);
      await vm.runInContext("submitNewJob(false)", ctx);
      assert.ok(calledMethods.includes("add_queue_job"));
      assert.equal(vm.runInContext("studioState.jobs.length", ctx), 1);
      assert.ok(dom.document.getElementById("q-list")?.innerHTML.includes("EZA 999 Climb"));

      await vm.runInContext("runQueuePipeline()", ctx);
      assert.ok(calledMethods.includes("start_queue"));
      assert.equal(dom.document.getElementById("view-live")?.classList.contains("hidden"), false);
      assert.equal(vm.runInContext("studioState.botRunning", ctx), true);

      // 4. Refresh ADB Mirror panel
      await vm.runInContext("refreshAdbPanel()", ctx);
      assert.ok(calledMethods.includes("diagnose_environment"));
      assert.ok(calledMethods.includes("get_device_telemetry"));
      assert.ok(dom.document.getElementById("adb-health-pill")?.textContent.includes("HEALTHY"));
      assert.equal(dom.document.getElementById("spec-resolution")?.textContent, "1080x2400");
      assert.equal(dom.document.getElementById("spec-os")?.textContent, "Android 15");
      assert.equal(dom.document.getElementById("spec-transport")?.textContent, "Wi-Fi");
      assert.equal(dom.document.getElementById("spec-latency")?.textContent, "14 ms");

      // 5. Telemetry self-check
      await vm.runInContext("runTelemetrySelfCheck()", ctx);
      assert.equal(dom.document.getElementById("diag-pill-adb")?.textContent, "READY");
      assert.equal(dom.document.getElementById("diag-pill-scrcpy")?.textContent, "READY");
      assert.equal(dom.document.getElementById("diag-pill-opencv")?.textContent, "READY");
      assert.equal(dom.document.getElementById("diag-pill-ocr")?.textContent, "READY");
      assert.equal(dom.document.getElementById("diag-pill-hw")?.textContent, "READY");
      assert.ok(dom.document.getElementById("tel-checked-at")?.textContent.startsWith("Checked "));

      // All invoked methods are verified public methods of DesktopScouterApi
      for (const method of calledMethods) {
        assert.ok(allowedMethods.has(method), `Unexpected method recorded: ${method}`);
      }
    } finally {
      env.cleanup();
    }
  });

  it("surfaces API error payloads across queue, mirror, device picker, and telemetry flows", async () => {
    const env = bootDesktopStudioVm(allowedMethods, {
      start_queue: async () => ({
        ok: false,
        error: "ADB device offline",
        jobs: [{ id: "job-1", mode: "eza", label: "EZA 999 Climb", config: { target: "999" }, status: "error" }],
      }),
      connect_device: async () => ({
        ok: false,
        error: "device unauthorized",
        devices: [],
      }),
      adb_quick_action: async () => ({
        ok: false,
        error: "ADB server unreachable",
      }),
      update_safety_config: async () => ({
        ok: false,
        error: "Invalid watchdog timeout",
      }),
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext("initApp()", ctx);

      // 1. start_queue error stays on Queue view and shows #q-err
      vm.runInContext("switchTab('queue')", ctx);
      await flushAsync();
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext("submitNewJob(false)", ctx);
      await vm.runInContext("runQueuePipeline()", ctx);

      const qErr = dom.document.getElementById("q-err");
      assert.equal(qErr?.classList.contains("hidden"), false);
      assert.ok(qErr?.textContent.includes("ADB device offline"));
      assert.equal(vm.runInContext("studioState.botRunning", ctx), false);
      assert.equal(dom.document.getElementById("view-live")?.classList.contains("hidden"), true);

      // 2. connect_device error in Device Picker shows error in #diag-msg
      await vm.runInContext("openDeviceModal()", ctx);
      await flushAsync();
      await vm.runInContext("pickerConnectDevice('emulator-5554')", ctx);
      assert.ok(dom.document.getElementById("diag-msg")?.textContent.includes("device unauthorized"));
      vm.runInContext("closeModal()", ctx);

      // 3. adb_quick_action error shows #mirror-err
      await vm.runInContext("adbQuickAction('restart_adb')", ctx);
      const mirrorErr = dom.document.getElementById("mirror-err");
      assert.equal(mirrorErr?.classList.contains("hidden"), false);
      assert.ok(mirrorErr?.textContent.includes("ADB server unreachable"));

      // 4. update_safety_config rejection shows #tel-err
      await vm.runInContext("saveTelemetrySafetyConfig()", ctx);
      const telErr = dom.document.getElementById("tel-err");
      assert.equal(telErr?.classList.contains("hidden"), false);
      assert.ok(telErr?.textContent.includes("Invalid watchdog timeout"));

      for (const method of ["start_queue", "connect_device", "adb_quick_action", "update_safety_config"]) {
        assert.ok(calledMethods.includes(method), `Expected API method ${method} to be called`);
      }
    } finally {
      env.cleanup();
    }
  });

  it("updates safety guard configuration and persists it across telemetry refreshes", async () => {
    let persistedSafety = {
      stone_guard: true,
      max_runs: 10,
      watchdog_timeout_s: 180,
      refill_policy: "meat_only",
    };

    const env = bootDesktopStudioVm(allowedMethods, {
      get_safety_config: async () => ({ ok: true, config: { ...persistedSafety } }),
      update_safety_config: async (payload) => {
        persistedSafety = { ...persistedSafety, ...payload };
        return { ok: true, config: { ...persistedSafety } };
      },
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext("initApp()", ctx);
      vm.runInContext("switchTab('telemetry')", ctx);
      await flushAsync();

      // Verify initial values loaded from get_safety_config
      assert.equal(dom.document.getElementById("tel-stone-guard")?.checked, true);
      assert.equal(dom.document.getElementById("tel-max-runs")?.value, "10");
      assert.equal(dom.document.getElementById("tel-watchdog-s")?.value, "180");

      // Modify safety guard fields and save
      dom.document.getElementById("tel-stone-guard").checked = false;
      dom.document.getElementById("tel-max-runs").value = "25";
      dom.document.getElementById("tel-watchdog-s").value = "300";
      await vm.runInContext("saveTelemetrySafetyConfig()", ctx);

      assert.ok(calledMethods.includes("update_safety_config"));
      assert.equal(dom.document.getElementById("tel-safety-msg")?.textContent, "Safety config saved.");
      assert.equal(vm.runInContext("studioState.safety.stone_guard", ctx), false);
      assert.equal(vm.runInContext("studioState.safety.max_runs", ctx), 25);
      assert.equal(vm.runInContext("studioState.safety.watchdog_timeout_s", ctx), 300);

      // Re-entering telemetry view reloads persisted config into UI state and inputs
      await vm.runInContext("refreshTelemetryView()", ctx);
      assert.equal(dom.document.getElementById("tel-stone-guard")?.checked, false);
      assert.equal(dom.document.getElementById("tel-max-runs")?.value, "25");
      assert.equal(dom.document.getElementById("tel-watchdog-s")?.value, "300");
      assert.equal(vm.runInContext("studioState.safety.max_runs", ctx), 25);

      // Queue refill policy update keeps stone_guard enforced and updates refill_policy
      dom.document.getElementById("pol-refill-mode").value = "no_refill";
      await vm.runInContext("saveQueueSafetyPolicy()", ctx);
      assert.equal(vm.runInContext("studioState.safety.refill_policy", ctx), "no_refill");
      assert.equal(vm.runInContext("studioState.safety.stone_guard", ctx), true);
      assert.equal(persistedSafety.refill_policy, "no_refill");
    } finally {
      env.cleanup();
    }
  });

  it("drives live-run controls (start_bot, pause_bot, resume_bot, stop_bot) and updates view state", async () => {
    let running = false;
    let state = "IDLE";

    const env = bootDesktopStudioVm(allowedMethods, {
      start_bot: async () => {
        running = true;
        state = "RUNNING";
        return {
          ok: true,
          status: { state, runs_completed: 2, target_level: 999, latency_ms: 11 },
        };
      },
      pause_bot: async () => {
        state = "PAUSED";
        return {
          ok: true,
          status: { state, runs_completed: 3, target_level: 999, latency_ms: 12 },
        };
      },
      resume_bot: async () => {
        state = "RUNNING";
        return {
          ok: true,
          status: { state, runs_completed: 3, target_level: 999, latency_ms: 10 },
        };
      },
      stop_bot: async () => {
        running = false;
        state = "IDLE";
        return {
          ok: true,
          status: { state, runs_completed: 4, target_level: 999 },
        };
      },
      get_bot_status: async () => ({
        ok: true,
        running,
        status: { state, runs_completed: 2, target_level: 999, latency_ms: 11 },
        logs: ["12:01:00 INFO Tick active"],
      }),
    });
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext("initApp()", ctx);

      // Start immediately from New Job modal
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext("submitNewJob(true)", ctx);
      assert.ok(calledMethods.includes("start_bot"));
      assert.equal(dom.document.getElementById("view-live")?.classList.contains("hidden"), false);
      assert.equal(vm.runInContext("studioState.botRunning", ctx), true);
      assert.equal(dom.document.getElementById("live-status-pill")?.textContent, "RUNNING");
      assert.equal(dom.document.getElementById("live-pause-btn")?.disabled, false);
      assert.equal(dom.document.getElementById("live-pause-btn")?.textContent, "Pause");
      assert.equal(dom.document.getElementById("live-stop-btn")?.disabled, false);

      // Pause
      await vm.runInContext("toggleLivePause()", ctx);
      assert.ok(calledMethods.includes("pause_bot"));
      assert.equal(vm.runInContext("studioState.botPaused", ctx), true);
      assert.equal(dom.document.getElementById("live-status-pill")?.textContent, "PAUSED");
      assert.equal(dom.document.getElementById("live-pause-btn")?.textContent, "Resume");

      // Resume
      await vm.runInContext("toggleLivePause()", ctx);
      assert.ok(calledMethods.includes("resume_bot"));
      assert.equal(vm.runInContext("studioState.botPaused", ctx), false);
      assert.equal(dom.document.getElementById("live-status-pill")?.textContent, "RUNNING");
      assert.equal(dom.document.getElementById("live-pause-btn")?.textContent, "Pause");

      // Stop
      await vm.runInContext("stopLiveRun()", ctx);
      assert.ok(calledMethods.includes("stop_bot"));
      assert.equal(vm.runInContext("studioState.botRunning", ctx), false);
      assert.equal(dom.document.getElementById("live-status-pill")?.textContent, "IDLE");
      assert.equal(dom.document.getElementById("live-pause-btn")?.disabled, true);
      assert.equal(dom.document.getElementById("live-stop-btn")?.disabled, true);
    } finally {
      env.cleanup();
    }
  });

  it("handles disconnected telemetry refresh and wireless QR pairing + connect_device flow", async () => {
    let devices = [];
    let telemetry = {};
    let pairedSerial = "192.168.1.99:5555";

    const env = bootDesktopStudioVm(allowedMethods, {
      bootstrap: async () => ({
        version: "6.0.0",
        devices,
      }),
      diagnose_environment: async () => ({
        ok: true,
        report: {
          adb_ok: true,
          adb_version: "35.0.2",
          scrcpy_ok: true,
          scrcpy_version: "2.7",
          devices,
        },
      }),
      get_device_telemetry: async () =>
        devices.length
          ? { ok: true, telemetry }
          : { ok: false, error: "device not found", telemetry: {} },
      build_wireless_qr: async () => ({
        ok: true,
        service_name: "adb-qr-svc",
        password: "482910",
        qr_svg: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>",
      }),
      complete_wireless_qr: async (svc, pwd) => {
        assert.equal(svc, "adb-qr-svc");
        assert.equal(pwd, "482910");
        devices = [{ serial: pairedSerial, model: "Pixel 9", status: "device" }];
        telemetry = {
          serial: pairedSerial,
          shell_alive: true,
          latency_ms: 19,
          resolution: "1080x2424",
          android_os: "Android 15",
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

      await vm.runInContext("initApp()", ctx);

      // 1. Disconnected device telemetry refresh
      await vm.runInContext("refreshAdbPanel()", ctx);
      assert.equal(dom.document.getElementById("adb-health-pill")?.textContent, "OFFLINE");
      assert.equal(dom.document.getElementById("spec-transport")?.textContent, "Disconnected");
      assert.equal(dom.document.getElementById("spec-resolution")?.textContent, "—");
      assert.equal(dom.document.getElementById("adb-chip")?.classList.contains("online"), false);

      // 2. Wireless QR pairing modal generates QR and completes pairing
      vm.runInContext("openWirelessPairingModal()", ctx);
      await flushAsync();
      assert.ok(calledMethods.includes("build_wireless_qr"));
      assert.equal(dom.document.getElementById("pair-qr-img")?.classList.contains("hidden"), false);
      assert.equal(dom.document.getElementById("pair-code")?.getAttribute("placeholder"), "482910");

      await vm.runInContext("submitWirelessPair()", ctx);
      assert.ok(calledMethods.includes("complete_wireless_qr"));
      assert.equal(dom.document.getElementById("modal")?.classList.contains("hidden"), true);
      assert.equal(dom.document.getElementById("adb-chip")?.classList.contains("online"), true);
      assert.equal(dom.document.getElementById("spec-transport")?.textContent, "Wi-Fi");
      assert.equal(dom.document.getElementById("spec-resolution")?.textContent, "1080x2424");

      // 3. Connect paired device explicitly via Device Picker
      await vm.runInContext("openDeviceModal()", ctx);
      await flushAsync();
      await vm.runInContext(`pickerConnectDevice('${pairedSerial}')`, ctx);
      assert.ok(calledMethods.includes("connect_device"));
      assert.ok(dom.document.getElementById("diag-msg")?.textContent.includes(pairedSerial));
    } finally {
      env.cleanup();
    }
  });
});
