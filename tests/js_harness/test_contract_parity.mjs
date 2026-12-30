/**
 * Cross-language contract parity tests (zero new dependencies).
 *
 * 1. Real DesktopScouterApi payloads (via Python bridge) -> Desktop Studio JS UI (node:vm).
 * 2. Real Python DokkanConstraintSolver <-> JS web/js/solver_engine.js parity.
 */

import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import vm from 'node:vm';

import { assembleHtmlWithIncludes, createFakeDom } from './fake_dom.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const BRIDGE_PY = path.join(REPO_ROOT, 'tests', 'harness', 'desktop_contract_bridge.py');
const UI_DIR = path.join(REPO_ROOT, 'src', 'dokkan_scouter', 'assets', 'ui');
const PYPROJECT_TOML = path.join(REPO_ROOT, 'pyproject.toml');
const SOLVER_JS_URL = pathToFileURL(
  path.join(REPO_ROOT, 'web', 'js', 'solver', 'solver_engine.js')
).href;

const JS_LOAD_ORDER = ['core.js', 'adb.js', 'automation_studio.js', 'queue_studio.js', 'modals.js'];

function resolvePythonBin() {
  if (process.env.PYTHON_BIN) return process.env.PYTHON_BIN;
  const candidates =
    process.platform === 'win32'
      ? [path.join(REPO_ROOT, '.venv', 'Scripts', 'python.exe'), 'python', 'python3']
      : [path.join(REPO_ROOT, '.venv', 'bin', 'python'), 'python3', 'python'];
  for (const candidate of candidates) {
    if (candidate.includes(path.sep)) {
      if (fs.existsSync(candidate)) return candidate;
      continue;
    }
    const probe = spawnSync(candidate, ['--version'], { encoding: 'utf8' });
    if (probe.status === 0) return candidate;
  }
  throw new Error('Could not locate a Python interpreter for desktop_contract_bridge.py');
}

function callBridge(mode, stdinJson) {
  const pythonBin = resolvePythonBin();
  const proc = spawnSync(pythonBin, [BRIDGE_PY, '--mode', mode], {
    cwd: REPO_ROOT,
    input: stdinJson === undefined ? undefined : JSON.stringify(stdinJson),
    encoding: 'utf8',
    maxBuffer: 10 * 1024 * 1024,
  });
  assert.equal(
    proc.status,
    0,
    `desktop_contract_bridge.py --mode ${mode} failed (status=${proc.status}):\n${proc.stderr}`
  );
  return JSON.parse(proc.stdout);
}

const PYPROJECT_VERSION_RE = /^version\s*=\s*"([^"]+)"/m;

function readPyprojectVersion() {
  const raw = fs.readFileSync(PYPROJECT_TOML, 'utf8');
  const match = raw.match(PYPROJECT_VERSION_RE);
  assert.ok(match, 'Could not find project version in pyproject.toml');
  return match[1];
}

function bootDesktopStudioWithRealPayloads(contract) {
  const html = assembleHtmlWithIncludes(path.join(UI_DIR, 'scouter.html'));
  const dom = createFakeDom({ html, url: 'http://127.0.0.1:0/scouter.html' });

  /** @type {Array<ReturnType<typeof setInterval>>} */
  const intervals = [];
  const calledMethods = [];

  const apiImpl = {
    get_platform_info: async () => contract.platform,
    bootstrap: async () => contract.bootstrap,
    get_device_telemetry: async () => contract.telemetry,
    diagnose_environment: async () => contract.diagnose,
    pair_wireless: async () => contract.pair_wireless,
    get_queue_state: async () => contract.queue_initial,
    get_safety_config: async () => contract.safety_initial,
    add_queue_job: async () => contract.queue_after_add,
    start_queue: async () => contract.queue_after_start,
    start_queue_job: async () => contract.queue_after_start_job,
    get_bot_status: async () => contract.bot_status,
    update_safety_config: async () => contract.safety_updated,
    export_diagnostics_bundle: async () => contract.diagnostics_bundle,
  };

  const apiProxy = new Proxy(apiImpl, {
    get(target, prop) {
      if (typeof prop !== 'string' || prop === 'then') return Reflect.get(target, prop);
      return (...args) => {
        calledMethods.push(prop);
        const fn = target[prop];
        if (typeof fn === 'function') return fn(...args);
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
    const filePath = path.join(UI_DIR, 'js', file);
    vm.runInContext(fs.readFileSync(filePath, 'utf8'), ctx, { filename: filePath });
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

describe('Contract parity harness (Python <-> JS)', () => {
  it('DesktopScouterApi real contract parity matches pyproject version and renders cleanly', async () => {
    const expectedVersion = readPyprojectVersion();
    const contract = callBridge('desktop-contract');

    assert.equal(contract.version, expectedVersion);
    assert.equal(contract.bootstrap.version, expectedVersion);
    assert.equal(contract.diagnostics_bundle.version, expectedVersion);

    const env = bootDesktopStudioWithRealPayloads(contract);
    try {
      const { dom, ctx, calledMethods } = env;

      await vm.runInContext('initApp()', ctx);
      assert.equal(dom.document.documentElement.dataset.os, contract.platform.os);
      assert.ok(
        dom.document.getElementById('ver-lbl')?.textContent.includes(expectedVersion),
        `Expected #ver-lbl to include ${expectedVersion}`
      );
      assert.ok(dom.document.getElementById('adb-chip')?.textContent.includes('Pixel'));

      vm.runInContext("switchTab('queue')", ctx);
      await flushAsync();
      vm.runInContext("openNewJobModal('eza_999')", ctx);
      await vm.runInContext('submitNewJob(false)', ctx);
      assert.equal(vm.runInContext('studioState.jobs.length', ctx), 1);
      assert.ok(dom.document.getElementById('q-list')?.innerHTML.includes('EZA 999 Climb'));

      await vm.runInContext('runQueuePipeline()', ctx);
      assert.equal(vm.runInContext('studioState.botRunning', ctx), true);
      assert.equal(dom.document.getElementById('view-live')?.classList.contains('hidden'), false);

      await vm.runInContext('refreshAdbPanel()', ctx);
      assert.ok(dom.document.getElementById('adb-health-pill')?.textContent.includes('HEALTHY'));
      assert.equal(
        dom.document.getElementById('spec-resolution')?.textContent,
        contract.telemetry.telemetry.resolution
      );
      assert.equal(
        dom.document.getElementById('spec-os')?.textContent,
        contract.telemetry.telemetry.android_os
      );

      await vm.runInContext('runTelemetrySelfCheck()', ctx);
      assert.equal(dom.document.getElementById('diag-pill-adb')?.textContent, 'READY');
      assert.equal(dom.document.getElementById('diag-pill-scrcpy')?.textContent, 'READY');
      assert.ok(calledMethods.includes('bootstrap'));
      assert.ok(calledMethods.includes('get_device_telemetry'));
      assert.ok(calledMethods.includes('diagnose_environment'));

      // Contract parity for real get_bot_status keys
      const statusKeys = contract.bot_status?.status || {};
      for (const key of [
        'current_state',
        'task_type',
        'runs_target',
        'elapsed_seconds',
        'avg_run_seconds',
        'zeni_per_hour_m',
        'eta_seconds',
        'win_streak',
        'stamina_spent',
        'paused',
      ]) {
        assert.ok(key in statusKeys, `Expected get_bot_status.status to include key "${key}"`);
      }

      // Contract parity for SafetyConfig full schema
      const safetyUpdated = contract.safety_updated?.config || {};
      for (const key of [
        'stone_guard',
        'stop_on_box_full',
        'auto_pause_on_disconnect',
        'video_profile',
      ]) {
        assert.ok(key in safetyUpdated, `Expected safety_updated.config to include key "${key}"`);
      }

      // Contract parity for pair_wireless and start_queue_job payloads
      assert.equal(contract.pair_wireless?.ok, true);
      assert.equal(contract.queue_after_start_job?.ok, true);
      assert.equal(typeof contract.queue_after_start_job?.active_job_id, 'string');

      // Real error/edge-case payloads from DesktopScouterApi
      const emptyBoxErr = contract.solve_error_empty_box;
      assert.equal(emptyBoxErr.ok, false);
      assert.equal(typeof emptyBoxErr.error, 'string');
      assert.ok(emptyBoxErr.error.length > 0, 'Expected non-empty error message for empty box');
      assert.ok(Array.isArray(emptyBoxErr.threats));
      assert.ok(Array.isArray(emptyBoxErr.phases));
      assert.ok(Array.isArray(emptyBoxErr.excluded_cards));
      assert.equal(typeof emptyBoxErr.stage_meta, 'object');
      assert.ok(emptyBoxErr.stage_meta !== null);

      const unknownTaskErr = contract.start_bot_unknown_task;
      assert.equal(unknownTaskErr.ok, false);
      assert.equal(typeof unknownTaskErr.error, 'string');
      assert.ok(
        unknownTaskErr.error.includes('Unknown task type'),
        `Expected unknown task error, got: ${unknownTaskErr.error}`
      );
    } finally {
      env.cleanup();
    }
  });

  it('Python DokkanConstraintSolver and JS solver_engine.js maintain multi-case parity', async () => {
    const bridgePayload = callBridge('solver-parity');
    const cases = Array.isArray(bridgePayload.cases) ? bridgePayload.cases : [];
    assert.ok(cases.length >= 3, `Expected >= 3 parity cases, got ${cases.length}`);

    const caseIds = new Set(cases.map((c) => c.case_id));
    assert.ok(caseIds.has('base_multi_phase_gimmicks'));
    assert.ok(caseIds.has('excluded_ids_pivot'));
    assert.ok(caseIds.has('restricted_category_pool'));

    const { getEligibleCards, solveTeam, computeSquadMetrics } = await import(SOLVER_JS_URL);

    for (const scenario of cases) {
      const {
        case_id: caseId,
        excluded_ids: excludedIds,
        required_category: requiredCategory,
        gimmicks,
        fixture,
        python_result: pyRes,
      } = scenario;

      const fullPoolIds = new Set(fixture.cards.map((c) => Number(c.id)));
      const excludedSet = new Set((excludedIds ?? []).map(Number));
      const cardCategoriesMap = new Map(
        fixture.cards.map((c) => [
          Number(c.id),
          new Set(Array.isArray(c.categories) ? c.categories : []),
        ])
      );

      const fakeStore = {
        cards: fixture.cards,
        box: {
          ownedIds: [],
          excludedIds: [...excludedSet],
        },
        cardCategoriesMap,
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

      const stageForJs = requiredCategory
        ? {
            ...fixture.stage,
            missions: [
              {
                id: 'parity-cat-mission',
                requirement: `Clear with 6 ${requiredCategory} allies`,
              },
            ],
          }
        : fixture.stage;
      const activeMissionIds = requiredCategory ? new Set(['parity-cat-mission']) : new Set();

      const eligible = getEligibleCards(stageForJs, 'lazy', activeMissionIds, false, fakeStore);
      assert.ok(
        eligible.length >= 6,
        `[${caseId}] Expected >= 6 eligible cards, got ${eligible.length}`
      );

      const eligibleIds = new Set(eligible.map((c) => Number(c.id)));
      for (const exId of excludedSet) {
        assert.ok(!eligibleIds.has(exId), `[${caseId}] Excluded card ${exId} leaked into JS pool`);
      }

      // Python result invariants
      assert.equal(pyRes.team_card_ids.length, 6, `[${caseId}] Python must return 6 team cards`);
      assert.equal(
        new Set(pyRes.team_card_ids).size,
        6,
        `[${caseId}] Python team must contain 6 unique unit IDs`
      );
      for (const id of [...pyRes.team_card_ids, pyRes.leader_id, pyRes.friend_leader_id]) {
        const numId = Number(id);
        assert.ok(fullPoolIds.has(numId), `[${caseId}] Python selected unknown card id ${numId}`);
        assert.ok(!excludedSet.has(numId), `[${caseId}] Python selected excluded card id ${numId}`);
        if (requiredCategory) {
          assert.ok(
            cardCategoriesMap.get(numId)?.has(requiredCategory),
            `[${caseId}] Python card ${numId} missing required category '${requiredCategory}'`
          );
        }
      }
      assert.ok(Number.isFinite(pyRes.leader_boost_pct), `[${caseId}] Non-finite leader_boost_pct`);
      assert.ok(
        pyRes.leader_boost_pct >= 150,
        `[${caseId}] Expected Python min leader boost >= 150%, got ${pyRes.leader_boost_pct}`
      );
      assert.ok(
        Number.isFinite(pyRes.avg_leader_boost_pct) && pyRes.avg_leader_boost_pct >= 170,
        `[${caseId}] Expected Python avg leader boost >= 170%, got ${pyRes.avg_leader_boost_pct}`
      );
      assert.equal(pyRes.rotations.rotation_1.length, 2);
      assert.equal(pyRes.rotations.rotation_2.length, 2);
      assert.equal(pyRes.rotations.floaters.length, 2);

      // JS solver result invariants
      const jsRes = solveTeam(eligible, fakeStore);
      assert.ok(jsRes && Array.isArray(jsRes.squad), `[${caseId}] JS solver returned empty result`);
      assert.equal(jsRes.squad.length, 7, `[${caseId}] JS solver must return 7-unit squad`);

      const jsOwnTeamIds = jsRes.squad.slice(0, 6).map((c) => Number(c.id));
      const jsFriendId = Number(jsRes.squad[6].id);
      assert.equal(
        new Set(jsOwnTeamIds).size,
        6,
        `[${caseId}] JS team must contain 6 unique unit IDs`
      );
      for (const id of [...jsOwnTeamIds, jsFriendId]) {
        assert.ok(fullPoolIds.has(id), `[${caseId}] JS selected unknown card id ${id}`);
        assert.ok(!excludedSet.has(id), `[${caseId}] JS selected excluded card id ${id}`);
        if (requiredCategory) {
          assert.ok(
            cardCategoriesMap.get(id)?.has(requiredCategory),
            `[${caseId}] JS card ${id} missing required category '${requiredCategory}'`
          );
        }
      }

      const metrics = computeSquadMetrics(jsRes.squad, fixture.stage, fakeStore);
      for (const [key, val] of Object.entries(metrics)) {
        assert.equal(typeof val, 'number', `[${caseId}] Expected numeric metric ${key}`);
        assert.ok(Number.isFinite(val), `[${caseId}] Expected finite metric ${key}, got ${val}`);
      }
      assert.ok(
        metrics.clearPct >= 45 && metrics.clearPct <= 99,
        `[${caseId}] clearPct out of range [45, 99]: ${metrics.clearPct}`
      );

      if (caseId === 'base_multi_phase_gimmicks') {
        assert.equal(gimmicks.cancels_dodge, true);
        assert.equal(gimmicks.locks_slots, true);
        assert.ok(
          pyRes.base_slot1_count >= 2,
          `[${caseId}] Expected >= 2 Slot 1 units against locking/dodge-cancel boss, got ${pyRes.base_slot1_count}`
        );
      } else if (caseId === 'excluded_ids_pivot') {
        assert.ok(excludedSet.size > 0);
      } else if (caseId === 'restricted_category_pool') {
        assert.equal(requiredCategory, 'Pure Saiyans');
        assert.ok(
          eligible.length <= 10,
          `[${caseId}] Expected reduced pool, got ${eligible.length}`
        );
      }
    }
  });

  it('JS solver_engine.js stays within performance budget on a 100-card box', async () => {
    const { solveTeam } = await import(SOLVER_JS_URL);
    const isCi = Boolean(process.env.CI);
    const maxMedianMs = isCi ? 150.0 : 50.0;

    const categoryPool = [
      'Pure Saiyans',
      'Hybrid Saiyans',
      'Super Heroes',
      'Kamehameha',
      'Realm of Gods',
      "Goku's Family",
      "Vegeta's Family",
      'Bond of Parent and Child',
    ];
    const linkPool = [
      'Fierce Battle',
      'Prepared for Battle',
      'Shocking Speed',
      'Super Saiyan',
      'Golden Warrior',
      'Legendary Power',
      'Kamehameha',
      'Big Bad Bosses',
    ];
    const elements = ['AGL', 'TEQ', 'INT', 'STR', 'PHY'];
    const classes = ['Super', 'Extreme'];

    const cards = Array.from({ length: 100 }, (_, i) => {
      const catA = categoryPool[i % categoryPool.length];
      const catB = categoryPool[(i * 3 + 1) % categoryPool.length];
      const catC = categoryPool[(i * 5 + 2) % categoryPool.length];
      const categories = [...new Set([catA, catB, catC])];
      const links = [
        linkPool[i % linkPool.length],
        linkPool[(i + 1) % linkPool.length],
        linkPool[(i + 2) % linkPool.length],
        linkPool[(i + 4) % linkPool.length],
      ];
      return {
        id: 1000000 + i,
        name: `Bench Unit ${i}`,
        title: `Synthetic Card ${i}`,
        rarity: i % 4 === 0 ? 'LR' : 'UR',
        class: classes[i % 2],
        element: elements[i % elements.length],
        leaderSkill: `"${catA}" or "${catB}" Category Ki +3 and HP, ATK & DEF +${i % 3 === 0 ? 200 : 170}%`,
        categories,
        links,
        tierScore: 60 + (i % 40),
        slot1: i % 3 === 0,
        damageReduction: (i % 5) * 10,
        guard: i % 4 === 0,
        dodge: (i % 3) * 15,
      };
    });

    const cardCategoriesMap = new Map(cards.map((c) => [Number(c.id), new Set(c.categories)]));
    const fakeStore = {
      cards,
      box: { ownedIds: [], excludedIds: [] },
      cardCategoriesMap,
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

    // Warmup
    let lastResult = solveTeam(cards, fakeStore);

    const iterations = 7;
    const samples = [];
    for (let i = 0; i < iterations; i += 1) {
      const t0 = performance.now();
      lastResult = solveTeam(cards, fakeStore);
      samples.push(performance.now() - t0);
    }

    samples.sort((a, b) => a - b);
    const medianMs = samples[Math.floor(samples.length / 2)];

    assert.ok(lastResult && Array.isArray(lastResult.squad), 'Expected non-empty squad result');
    assert.ok(
      lastResult.squad.length >= 6,
      `Expected >= 6 units in squad, got ${lastResult.squad.length}`
    );
    const ownTeamIds = lastResult.squad.slice(0, 6).map((c) => Number(c.id));
    assert.equal(new Set(ownTeamIds).size, 6, 'Expected 6 unique unit IDs in solved team');
    assert.ok(
      medianMs < maxMedianMs,
      `JS solver median latency ${medianMs.toFixed(2)} ms exceeded budget < ${maxMedianMs.toFixed(1)} ms (CI=${isCi})`
    );
  });
});
