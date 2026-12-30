/**
 * Live E2E integration tests between real `web/js/` assets and the Python
 * HTTP server (`dokkan_scouter.ui.web_server`) started on `127.0.0.1:0`.
 *
 * Uses only Node 24 built-ins (`node:test`, `node:assert/strict`, native `fetch`).
 * Zero new dependencies. 100% offline/deterministic via `FakeDesktopEngine`.
 */

import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import readline from 'node:readline';
import { after, before, describe, it } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const RUNNER_PY = path.join(REPO_ROOT, 'tests', 'harness', 'run_live_web_server.py');
const SOLVER_API_URL = pathToFileURL(
  path.join(REPO_ROOT, 'web', 'js', 'solver', 'solver_api.js')
).href;

const IS_CI = Boolean(process.env.CI);
const STARTUP_TIMEOUT_MS = IS_CI ? 20_000 : 10_000;
const REQUEST_TIMEOUT_MS = IS_CI ? 15_000 : 5_000;
const HTML_CONTENT_TYPE_RE = /text\/html/i;
const DOCTYPE_HTML_RE = /<!doctype html>/i;
const JS_CONTENT_TYPE_RE = /javascript/i;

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
  throw new Error('Could not locate a Python interpreter for run_live_web_server.py');
}

function stopChild(child) {
  return new Promise((resolve) => {
    if (!child || child.exitCode !== null || child.signalCode !== null) {
      resolve();
      return;
    }
    const killTimer = setTimeout(() => {
      if (child.exitCode === null && child.signalCode === null) {
        child.kill('SIGKILL');
      }
    }, 1_500);
    killTimer.unref();

    child.once('exit', () => {
      clearTimeout(killTimer);
      resolve();
    });

    try {
      child.stdin?.end();
    } catch {
      // ignore if pipe already closed
    }
    child.kill('SIGTERM');
  });
}

function startLiveServer(scouterHome) {
  const pythonBin = resolvePythonBin();
  const child = spawn(pythonBin, [RUNNER_PY], {
    cwd: REPO_ROOT,
    env: {
      ...process.env,
      DOKKAN_SCOUTER_HOME: scouterHome,
      PYTHONUNBUFFERED: '1',
    },
    stdio: ['pipe', 'pipe', 'pipe'],
  });

  let stderrBuf = '';
  child.stderr.on('data', (chunk) => {
    stderrBuf += chunk.toString('utf8');
  });

  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(
        new Error(`Live web server failed to start within ${STARTUP_TIMEOUT_MS}ms.\n${stderrBuf}`)
      );
    }, STARTUP_TIMEOUT_MS);

    const rl = readline.createInterface({ input: child.stdout });
    rl.once('line', (line) => {
      clearTimeout(timer);
      rl.close();
      try {
        const info = JSON.parse(line);
        if (!info || typeof info.url !== 'string' || typeof info.port !== 'number') {
          reject(new Error(`Unexpected handshake payload: ${line}`));
          return;
        }
        resolve(info);
      } catch (err) {
        reject(new Error(`Invalid JSON handshake "${line}": ${err.message}\n${stderrBuf}`));
      }
    });

    child.once('error', (err) => {
      clearTimeout(timer);
      rl.close();
      reject(err);
    });

    child.once('exit', (code, signal) => {
      clearTimeout(timer);
      rl.close();
      reject(
        new Error(
          `Live web server exited prematurely (code=${code}, signal=${signal}).\n${stderrBuf}`
        )
      );
    });
  });

  return { child, ready };
}

describe('Live web server E2E (web/js <-> ui/web_server.py)', () => {
  /** @type {import("node:child_process").ChildProcess | null} */
  let child = null;
  let baseUrl = '';
  let tempHome = '';
  /** @type {typeof import("../../web/js/solver/solver_api.js").buildSolveRequestBody} */
  let buildSolveRequestBody;

  before(async () => {
    ({ buildSolveRequestBody } = await import(SOLVER_API_URL));
    tempHome = fs.mkdtempSync(path.join(os.tmpdir(), 'dokkan-web-live-e2e-'));
    const started = startLiveServer(tempHome);
    ({ child } = started);
    const info = await started.ready;
    baseUrl = info.url;
    assert.ok(info.port > 0, `Expected ephemeral port > 0, got ${info.port}`);
    assert.equal(baseUrl, `http://127.0.0.1:${info.port}`);
  });

  after(async () => {
    try {
      await stopChild(child);
    } finally {
      child = null;
      if (tempHome) {
        fs.rmSync(tempHome, { recursive: true, force: true });
      }
    }
  });

  it('GET / returns valid HTML and serves web/js modules with HTTP 200', async () => {
    const res = await fetch(`${baseUrl}/`, { signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS) });
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-type') ?? '', HTML_CONTENT_TYPE_RE);

    const html = await res.text();
    assert.match(html, DOCTYPE_HTML_RE);
    assert.ok(html.includes('./js/store.js'), 'Expected index.html to import ./js/store.js');
    assert.ok(
      html.includes('./js/solver/solver.js'),
      'Expected index.html to import ./js/solver/solver.js'
    );

    for (const assetPath of ['/js/solver/solver_api.js', '/js/store.js', '/js/solver/solver.js']) {
      const assetRes = await fetch(`${baseUrl}${assetPath}`, {
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      });
      assert.equal(assetRes.status, 200, `Expected 200 for ${assetPath}`);
      assert.match(
        assetRes.headers.get('content-type') ?? '',
        JS_CONTENT_TYPE_RE,
        `Expected JS content-type for ${assetPath}`
      );
      const body = await assetRes.text();
      assert.ok(body.length > 0, `Expected non-empty JS asset ${assetPath}`);
    }
  });

  it('GET /api/health reports ok=true and python-solver engine', async () => {
    const res = await fetch(`${baseUrl}/api/health`, {
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.ok, true);
    assert.equal(body.engine, 'python-solver');
    assert.equal(typeof body.version, 'string');
    assert.equal(typeof body.core_version, 'string');
  });

  for (const mode of ['bis', 'box']) {
    it(`POST /api/solve succeeds in '${mode}' mode with solver_api.js payload schema`, async () => {
      const fakeStore = {
        box: {
          ownedIds: [100, 101, 102, 103, 104, 105],
          excludedIds: [],
          potentialMap: { 100: 100, 101: 79, 102: 55 },
        },
      };
      const requestBody = buildSolveRequestBody({
        event: {
          id: 'ev_7001',
          name: 'Supreme Magnificent Battle: Beast',
          stage: 'Stage 1',
        },
        stageId: 700101,
        difficulty: 3,
        mode,
        store: fakeStore,
        missionIds: [],
        stageNum: 1,
      });

      const res = await fetch(`${baseUrl}/api/solve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: requestBody,
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      });
      assert.equal(res.status, 200);

      const data = await res.json();
      assert.equal(data.ok, true);
      assert.equal(data.solver_engine, 'python');
      assert.ok(Array.isArray(data.rot1) && data.rot1.length === 2);
      assert.ok(Array.isArray(data.rot2) && data.rot2.length === 2);
      assert.ok(Array.isArray(data.floaters) && data.floaters.length >= 2);
      assert.ok(data.loadout && typeof data.loadout === 'object');
      assert.ok(Array.isArray(data.tactical_notes));
    });
  }

  it('POST /api/solve returns HTTP 400 on malformed JSON', async () => {
    const res = await fetch(`${baseUrl}/api/solve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{malformed json',
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    assert.equal(res.status, 400);
    const data = await res.json();
    assert.equal(data.ok, false);
    assert.equal(typeof data.error, 'string');
    assert.ok(data.error.length > 0);
  });

  it('returns HTTP 404 on unknown routes', async () => {
    const postRes = await fetch(`${baseUrl}/api/does-not-exist`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    assert.equal(postRes.status, 404);
    const postData = await postRes.json();
    assert.equal(postData.ok, false);
    assert.equal(typeof postData.error, 'string');

    const getRes = await fetch(`${baseUrl}/api/does-not-exist`, {
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    assert.equal(getRes.status, 404);
  });
});
