/**
 * Cross-language contract parity tests (zero new dependencies).
 *
 * 1. Real DesktopScouterApi payloads (via Python bridge) -> Desktop Studio JS UI (node:vm).
 * 2. Real Python DokkanConstraintSolver <-> JS web/js/solver_engine.js parity.
 */

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import vm from "node:vm";

import { assembleHtmlWithIncludes, createFakeDom } from "./fake_dom.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const BRIDGE_PY = path.join(REPO_ROOT, "tests", "harness", "desktop_contract_bridge.py");
const UI_DIR = path.join(REPO_ROOT, "src", "dokkan_scouter", "assets", "ui");
const PYPROJECT_TOML = path.join(REPO_ROOT, "pyproject.toml");
const SOLVER_JS_URL = pathToFileURL(path.join(REPO_ROOT, "web", "js", "solver_engine.js")).href;

const JS_LOAD_ORDER = ["core.js", "adb.js", "automation_studio.js", "queue_studio.js", "modals.js"];

function resolvePythonBin() {
  if (process.env.PYTHON_BIN) return process.env.PYTHON_BIN;
  const candidates =
    process.platform === "win32"
      ? [path.join(REPO_ROOT, ".venv", "Scripts", "python.exe"), "python", "python3"]
      : [path.join(REPO_ROOT, ".venv", "bin", "python"), "python3", "python"];
  for (const candidate of candidates) {
    if (candidate.includes(path.sep)) {
      if (fs.existsSync(candidate)) return candidate;
      continue;
    }
    const probe = spawnSync(candidate, ["--version"], { encoding: "utf8" });
    if (probe.status === 0) return candidate;
  }
  throw new Error("Could not locate a Python interpreter for desktop_contract_bridge.py");
}

function callBridge(mode, stdinJson = undefined) {
  const pythonBin = resolvePythonBin();
  const proc = spawnSync(pythonBin, [BRIDGE_PY, "--mode", mode], {
    cwd: REPO_ROOT,
    input: stdinJson === undefined ? undefined : JSON.stringify(stdinJson),
    encoding: "utf8",
    maxBuffer: 10 * 1024 * 1024,
  });
  assert.equal(
    proc.status,
    0,
    `desktop_contract_bridge.py --mode ${mode} failed (status=${proc.status}):\n${proc.stderr}`,
  );
  return JSON.parse(proc.stdout);
}

function readPyprojectVersion() {
  const raw = fs.readFileSync(PYPROJECT_TOML, "utf8");
  const match = raw.match(/^version\s*=\s*"([^"]+)"/m);
  assert.ok(match, "Could not find project version in pyproject.toml");
  return match[1];
}

function bootDesktopStudioWithRealPayloads(contract) {
  const html = assembleHtmlWithIncludes(path.join(UI_DIR, "scouter.html"));
  const dom = createFakeDom({ html, url: "http://127.0.0.1:0/scouter.html" });

  /** @type {Array<ReturnType<typeof setInterval>>} */
  const intervals = [];
  const calledMethods = [];

  const apiImpl = {
    get_platform_info: async () => contract.platform,
    bootstrap: async () => contract.bootstrap,
    get_device_telemetry: async () => contract.telemetry,
    diagnose_environment: async () => contract.diagnose,
    get_queue_state: async () => contract.queue_initial,
    get_safety_config: async () => contract.safety_initial,
    add_queue_job: async () => contract.queue_after_add,
    start_queue: async () => contract.queue_after_start,
    get_bot_status: async () => contract.bot_status,
    update_safety_config: async () => contract.safety_updated,
    export_diagnostics_bundle: async () => contract.diagnostics_bundle,
  };

  const apiProxy = new Proxy(apiImpl, {
    get(target, prop) {
      if (typeof prop !== "string" || prop === "then") return Reflect.get(target, prop);
      return (...args) => {
        calledMethods.push(prop);
        const fn = target[prop];
        if (typeof fn === "function") return fn(...args);
        throw new Error(`No bridge payload registered for DesktopScouterApi.${prop}`);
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
    vm.runInContext(fs.readFileSync(filePath, "utf8"), ctx, { filename: filePath });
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

describe("Contract parity harness (Python <-> JS)", () => {
  it("DesktopScouterApi real contract parity matches pyproject version and renders cleanly", async () => {
    const expectedVersion = readPyprojectVersion();
    const contract = callBridge("desktop-contract");

    assert.equal(contract.version, expectedVersion);
    assert.equal(contract.bootstrap.version, expectedVersion);
    assert.equal(contract.diagnostics_bundle.version, expectedVersion);

    const env = bootDesktopStudioWithRealPayloads(contract);
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext("initApp()", ctx);
      assert.equal(dom.document.documentElement.dataset.os, contract.platform.os);
      assert.ok(
        dom.document.getElementById("ver-lbl")?.textContent.includes(expectedVersion),
        `Expected #ver-lbl to include ${expectedVersion}`,
      );
      assert.ok(dom.document.getElementById("adb-chip")?.textContent.includes("Pixel"));

      vm.runInContext("switchTab('queue')", ctx);
      await flushAsync();
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext("submitNewJob(false)", ctx);
      assert.equal(vm.runInContext("studioState.jobs.length", ctx), 1);
      assert.ok(dom.document.getElementById("q-list")?.innerHTML.includes("EZA 999 Climb"));

      await vm.runInContext("runQueuePipeline()", ctx);
      assert.equal(vm.runInContext("studioState.botRunning", ctx), true);
      assert.equal(dom.document.getElementById("view-live")?.classList.contains("hidden"), false);

      await vm.runInContext("refreshAdbPanel()", ctx);
      assert.ok(dom.document.getElementById("adb-health-pill")?.textContent.includes("HEALTHY"));
      assert.equal(
        dom.document.getElementById("spec-resolution")?.textContent,
        contract.telemetry.telemetry.resolution,
      );
      assert.equal(
        dom.document.getElementById("spec-os")?.textContent,
        contract.telemetry.telemetry.android_os,
      );

      await vm.runInContext("runTelemetrySelfCheck()", ctx);
      assert.equal(dom.document.getElementById("diag-pill-adb")?.textContent, "READY");
      assert.equal(dom.document.getElementById("diag-pill-scrcpy")?.textContent, "READY");
      assert.ok(calledMethods.includes("bootstrap"));
      assert.ok(calledMethods.includes("get_device_telemetry"));
      assert.ok(calledMethods.includes("diagnose_environment"));
    } finally {
      env.cleanup();
    }
  });

  it("Python DokkanConstraintSolver and JS solver_engine.js maintain structural parity", async () => {
    const { fixture, python_result: pyRes } = callBridge("solver-parity");
    const { solveTeam, computeSquadMetrics } = await import(SOLVER_JS_URL);

    const poolIds = new Set(fixture.cards.map((c) => Number(c.id)));

    // Python result invariants
    assert.equal(pyRes.team_card_ids.length, 6);
    assert.equal(new Set(pyRes.team_card_ids).size, 6);
    for (const id of pyRes.team_card_ids) {
      assert.ok(poolIds.has(Number(id)), `Python selected unknown card id ${id}`);
    }
    assert.ok(poolIds.has(Number(pyRes.leader_id)));
    assert.ok(poolIds.has(Number(pyRes.friend_leader_id)));
    assert.ok(
      pyRes.leader_boost_pct >= 170,
      `Expected Python leader boost >= 170%, got ${pyRes.leader_boost_pct}`,
    );
    assert.equal(pyRes.rotations.rotation_1.length, 2);
    assert.equal(pyRes.rotations.rotation_2.length, 2);
    assert.equal(pyRes.rotations.floaters.length, 2);

    // Minimal store adapter for web/js/solver_engine.js
    const fakeStore = {
      countSharedLinks(a, b) {
        const setA = new Set(Array.isArray(a?.links) ? a.links : []);
        const listB = Array.isArray(b?.links) ? b.links : [];
        let shared = 0;
        for (const lnk of listB) {
          if (setA.has(lnk)) shared += 1;
        }
        return shared;
      },
    };

    const jsRes = solveTeam(fixture.cards, fakeStore);
    assert.ok(jsRes && Array.isArray(jsRes.squad));
    assert.equal(jsRes.squad.length, 7);

    const jsOwnTeamIds = jsRes.squad.slice(0, 6).map((c) => Number(c.id));
    assert.equal(new Set(jsOwnTeamIds).size, 6);
    for (const id of jsOwnTeamIds) {
      assert.ok(poolIds.has(id), `JS selected unknown card id ${id}`);
    }

    const metrics = computeSquadMetrics(jsRes.squad, fixture.stage, fakeStore);
    for (const [key, val] of Object.entries(metrics)) {
      assert.equal(typeof val, "number", `Expected numeric metric ${key}`);
      assert.ok(Number.isFinite(val), `Expected finite metric ${key}, got ${val}`);
    }
    assert.ok(metrics.clearPct >= 45 && metrics.clearPct <= 99);
  });
});
