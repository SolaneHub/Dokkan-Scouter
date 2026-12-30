"""Cross-OS 6-tier verification matrix orchestrator for Dokkan-Scouter.

Supports six execution granularities:
- smoke:   Ruff linting (src/tests), Web JS Syntax, `@pytest.mark.fast` tests (SLA < 5.0s)
- fast:    Ruff lint/format, Pyright (`src/dokkan_scouter`), AST/version/persistence gates, Web JS Syntax, JS UI Harness, fast in-memory tests (SLA < 20.0s)
- web:     Web JS Syntax, JS UI Harness, version parity + web server + web export tests (SLA < 15.0s)
- pr:      fast (full workspace Pyright) + bench_solver.py + bench_vision.py + bench_hotpaths.py + tools/build_exe.py --help (SLA < 25.0s)
- release: pr + CI invariant tests + slow E2E tests (SLA < 60.0s)
- soak:    slow E2E & fuzz/soak tests (no strict SLA)
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

type TierName = str


@dataclass(frozen=True)
class MatrixStep:
    """A single command step in a verification tier."""

    name: str
    command: list[str]
    env_overrides: dict[str, str] | None = None
    requires_node: bool = False
    requires_biome: bool = False


@dataclass(frozen=True)
class StepResult:
    """Execution result for a single MatrixStep."""

    name: str
    passed: bool
    duration_s: float
    returncode: int


TIER_SLAS: dict[TierName, float | None] = {
    "smoke": 5.0,
    "fast": 20.0,
    "web": 15.0,
    "pr": 25.0,
    "release": 60.0,
    "soak": None,
}

CI_TIER_SLAS: dict[TierName, float | None] = {
    "smoke": 20.0,
    "fast": 60.0,
    "web": 45.0,
    "pr": 90.0,
    "release": 180.0,
    "soak": None,
}


def get_sla_for_tier(tier: TierName) -> float | None:
    """Return the SLA budget (seconds) for a tier, relaxed on shared CI runners."""
    table = CI_TIER_SLAS if os.environ.get("CI") else TIER_SLAS
    return table[tier]


_THREAD_GUARDS: dict[str, str] = {
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "OPENCV_FOR_THREADS_NUM": "1",
}


def resolve_tool_command(tool: str, *args: str) -> list[str]:
    """Resolve a tool executable from the active venv, PATH, or fallback to `uv run`."""
    if tool == "python" and sys.executable:
        return [sys.executable, *args]

    venv_dir = Path(sys.executable).parent
    candidates = (
        [venv_dir / f"{tool}.exe", venv_dir / tool]
        if sys.platform == "win32"
        else [venv_dir / tool]
    )
    for candidate in candidates:
        if candidate.is_file():
            return [str(candidate), *args]

    which_path = shutil.which(tool)
    if which_path:
        return [which_path, *args]

    return ["uv", "run", tool, *args]


_REPO_ROOT = Path(__file__).resolve().parent.parent


def _web_js_syntax_command() -> list[str]:
    """Build cross-OS command running `node --check` on web and desktop UI `*.js` files."""
    node_exe = shutil.which("node") or "node"
    js_dirs = [
        _REPO_ROOT / "web" / "js",
        _REPO_ROOT / "src" / "dokkan_scouter" / "assets" / "ui" / "js",
    ]
    script = (
        "import pathlib, subprocess, sys\n"
        "node = sys.argv[1]\n"
        "dirs = [pathlib.Path(d) for d in sys.argv[2:]]\n"
        "rc = 0\n"
        "for d in dirs:\n"
        "    files = sorted(d.rglob('*.js'))\n"
        "    if not files:\n"
        "        print(f'No *.js files found in {d}', file=sys.stderr)\n"
        "        rc = 1\n"
        "        continue\n"
        "    for f in files:\n"
        "        r = subprocess.run([node, '--check', str(f)], check=False)\n"
        "        if r.returncode != 0:\n"
        "            rc = r.returncode\n"
        "sys.exit(rc)"
    )
    return resolve_tool_command("python", "-c", script, node_exe, *(str(d) for d in js_dirs))


def _js_ui_harness_command() -> list[str]:
    """Build cross-OS command running `node --test` on fast JS UI harness tests."""
    node_exe = shutil.which("node") or "node"
    harness_dir = _REPO_ROOT / "tests" / "js_harness"
    harness_files = [
        harness_dir / "test_desktop_studio_flows.mjs",
        harness_dir / "test_web_flows.mjs",
    ]
    return [node_exe, "--test", *[str(p) for p in harness_files]]


def _contract_parity_command() -> list[str]:
    """Build cross-OS command running `node --test` on the Python <-> JS contract bridge."""
    node_exe = shutil.which("node") or "node"
    parity_file = _REPO_ROOT / "tests" / "js_harness" / "test_contract_parity.mjs"
    return [node_exe, "--test", str(parity_file)]


def _web_live_e2e_command() -> list[str]:
    """Build cross-OS command running `node --test` on the live Python <-> JS web E2E suite."""
    node_exe = shutil.which("node") or "node"
    e2e_file = _REPO_ROOT / "tests" / "js_harness" / "test_web_live_e2e.mjs"
    return [node_exe, "--test", str(e2e_file)]


def _resolve_biome_executable() -> str | None:
    """Resolve the local `node_modules/.bin/biome` binary or global `biome` executable."""
    bin_dir = _REPO_ROOT / "node_modules" / ".bin"
    candidates = (
        [bin_dir / "biome.cmd", bin_dir / "biome.exe", bin_dir / "biome"]
        if sys.platform == "win32"
        else [bin_dir / "biome"]
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which("biome")


def _frontend_biome_command() -> list[str]:
    """Build cross-OS command running strict `biome check` on frontend files."""
    biome_exe = _resolve_biome_executable() or "biome"
    return [biome_exe, "check", "--error-on-warnings", "--diagnostic-level=info"]


_FRONTEND_BIOME_STEP = MatrixStep(
    "Frontend Biome Check",
    _frontend_biome_command(),
    requires_biome=True,
)

_WEB_JS_SYNTAX_STEP = MatrixStep(
    "Web JS Syntax",
    _web_js_syntax_command(),
    requires_node=True,
)

_WEB_JS_CHECKS: list[MatrixStep] = [
    _FRONTEND_BIOME_STEP,
    _WEB_JS_SYNTAX_STEP,
    MatrixStep(
        "JS UI Harness",
        _js_ui_harness_command(),
        requires_node=True,
    ),
]

_CONTRACT_PARITY_STEP = MatrixStep(
    "Contract Parity Harness",
    _contract_parity_command(),
    env_overrides={**_THREAD_GUARDS, "PYTHON_BIN": sys.executable},
    requires_node=True,
)

_WEB_LIVE_E2E_STEP = MatrixStep(
    "Web Live E2E Harness",
    _web_live_e2e_command(),
    env_overrides={**_THREAD_GUARDS, "PYTHON_BIN": sys.executable},
    requires_node=True,
)

_WEB_STEPS: list[MatrixStep] = [
    *_WEB_JS_CHECKS,
    _CONTRACT_PARITY_STEP,
    _WEB_LIVE_E2E_STEP,
    MatrixStep(
        "Web Verification Tests",
        resolve_tool_command(
            "pytest",
            "tests/ci/test_version_parity.py",
            "tests/ui/test_web_server.py",
            "tests/tools/test_export_web_data.py",
            "-q",
        ),
        env_overrides=_THREAD_GUARDS,
    ),
]

_FAST_PYRIGHT_STEP = MatrixStep(
    "Pyright Type Check",
    resolve_tool_command("pyright", "src/dokkan_scouter"),
)

_FULL_PYRIGHT_STEP = MatrixStep(
    "Pyright Type Check",
    resolve_tool_command("pyright"),
)

_COMMON_PREFIX_CHECKS: list[MatrixStep] = [
    MatrixStep("Ruff Linting", resolve_tool_command("ruff", "check", ".")),
    MatrixStep("Ruff Formatting", resolve_tool_command("ruff", "format", "--check", ".")),
]

_COMMON_SUFFIX_CHECKS: list[MatrixStep] = [
    MatrixStep(
        "Architectural & Version Gates",
        resolve_tool_command(
            "pytest",
            "tests/ci/test_architectural_invariants.py",
            "tests/ci/test_version_parity.py",
            "tests/ci/test_persistence_contracts.py",
            "-q",
        ),
        env_overrides=_THREAD_GUARDS,
    ),
    *_WEB_JS_CHECKS,
]


_PR_EXTRA_STEPS: list[MatrixStep] = [
    _CONTRACT_PARITY_STEP,
    _WEB_LIVE_E2E_STEP,
    MatrixStep(
        "Solver Benchmark",
        resolve_tool_command("python", "tools/benchmarks/bench_solver.py"),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "Vision Benchmark",
        resolve_tool_command("python", "tools/benchmarks/bench_vision.py"),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "Hot-Path Benchmark",
        resolve_tool_command("python", "tools/benchmarks/bench_hotpaths.py"),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "Packaging Smoke Check",
        resolve_tool_command("python", "tools/build_exe.py", "--help"),
    ),
]

_RELEASE_EXTRA_STEPS: list[MatrixStep] = [
    MatrixStep(
        "CI Invariant Tests",
        resolve_tool_command(
            "pytest",
            "-m",
            "ci",
            "--ignore=tests/ci/test_architectural_invariants.py",
            "--ignore=tests/ci/test_version_parity.py",
            "--ignore=tests/ci/test_persistence_contracts.py",
            "-v",
        ),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "Slow E2E Tests",
        resolve_tool_command("pytest", "-m", "slow", "-v"),
        env_overrides=_THREAD_GUARDS,
    ),
]

_SOAK_STEPS: list[MatrixStep] = [
    MatrixStep(
        "Full & Fuzz/Soak Tests",
        resolve_tool_command("pytest", "-o", "addopts=", "-v"),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "Team Solver Fuzzer",
        resolve_tool_command(
            "python", "tools/fuzzing/fuzz_team_solver.py", "--runs", "50", "--seed", "42"
        ),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "DokkanDB Offline Fuzzer",
        resolve_tool_command(
            "python", "tools/fuzzing/fuzz_dokkandb_offline.py", "--runs", "50", "--seed", "42"
        ),
        env_overrides=_THREAD_GUARDS,
    ),
    MatrixStep(
        "DokkanDB Mechanics Audit",
        resolve_tool_command("python", "tools/fuzzing/audit_dokkandb_mechanics.py", "--strict"),
        env_overrides=_THREAD_GUARDS,
    ),
]


def _pytest_step(name: str, marker_expr: str) -> MatrixStep:
    """Build a consolidated pytest MatrixStep for a given marker expression."""
    return MatrixStep(
        name,
        resolve_tool_command("pytest", "-m", marker_expr, "-q"),
        env_overrides=_THREAD_GUARDS,
    )


def get_steps_for_tier(tier: TierName) -> list[MatrixStep]:
    """Return the ordered list of MatrixStep objects for the given tier."""
    if tier == "smoke":
        return [
            MatrixStep("Ruff Linting", resolve_tool_command("ruff", "check", "src", "tests")),
            _WEB_JS_SYNTAX_STEP,
            _pytest_step("Fast Marker Tests", "fast"),
        ]
    if tier == "fast":
        return [
            *_COMMON_PREFIX_CHECKS,
            _FAST_PYRIGHT_STEP,
            *_COMMON_SUFFIX_CHECKS,
            _pytest_step("Fast Logical Tests", "not slow and not ci"),
        ]
    if tier == "web":
        return list(_WEB_STEPS)
    if tier == "pr":
        return [
            *_COMMON_PREFIX_CHECKS,
            _FULL_PYRIGHT_STEP,
            *_COMMON_SUFFIX_CHECKS,
            _pytest_step("Fast Logical Tests", "not slow and not ci"),
            *_PR_EXTRA_STEPS,
        ]
    if tier == "release":
        return [
            *_COMMON_PREFIX_CHECKS,
            _FULL_PYRIGHT_STEP,
            *_COMMON_SUFFIX_CHECKS,
            _pytest_step("Fast Logical Tests", "not slow and not ci"),
            *_PR_EXTRA_STEPS,
            *_RELEASE_EXTRA_STEPS,
        ]
    if tier == "soak":
        return list(_SOAK_STEPS)
    raise ValueError(
        f"Unknown tier: {tier!r}. Expected one of: smoke, fast, web, pr, release, soak."
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the verification matrix runner."""
    parser = argparse.ArgumentParser(
        description="Run Dokkan-Scouter verification matrix at the specified granularity."
    )
    parser.add_argument(
        "--tier",
        required=True,
        choices=["smoke", "fast", "web", "pr", "release", "soak"],
        help="Verification tier to execute.",
    )
    parser.add_argument(
        "--strict-sla",
        action="store_true",
        help="Fail with non-zero exit code if the tier exceeds its SLA.",
    )
    return parser.parse_args(argv)


def _print_summary(
    tier: TierName,
    results: list[StepResult],
    total_s: float,
    sla_s: float | None,
) -> None:
    """Print a tabular summary of step outcomes, durations, and SLA status."""
    print("\n" + "=" * 72)
    print(f"  VERIFICATION MATRIX SUMMARY — TIER: {tier.upper()}")
    print("=" * 72)
    print(f"  {'Step':<34} {'Status':<10} {'Duration':>10}")
    print("-" * 72)
    for r in results:
        status = "PASS" if r.passed else f"FAIL({r.returncode})"
        print(f"  {r.name:<34} {status:<10} {r.duration_s:>9.2f}s")
    print("-" * 72)
    sla_note = ""
    if sla_s is not None:
        if total_s > sla_s:
            sla_note = f"  [SLA BREACH: {total_s:.2f}s > {sla_s:.1f}s]"
        else:
            sla_note = f"  [SLA OK: <= {sla_s:.1f}s]"
    print(f"  {'TOTAL':<34} {'':<10} {total_s:>9.2f}s{sla_note}")
    print("=" * 72)


def _run_step(step: MatrixStep) -> tuple[StepResult, str, str]:
    """Execute a single MatrixStep and capture its output and duration."""
    if step.requires_biome and _resolve_biome_executable() is None:
        if os.environ.get("CI"):
            return (
                StepResult(name=step.name, passed=False, duration_s=0.0, returncode=1),
                "",
                "biome executable not found (run 'npm ci'; required when CI is set).\n",
            )
        return (
            StepResult(name=step.name, passed=True, duration_s=0.0, returncode=0),
            "SKIP: biome executable not found (run 'npm ci' for local frontend checks).\n",
            "",
        )

    if step.requires_node and shutil.which("node") is None:
        if os.environ.get("CI"):
            return (
                StepResult(name=step.name, passed=False, duration_s=0.0, returncode=1),
                "",
                "node executable not found in PATH (required when CI is set).\n",
            )
        return (
            StepResult(name=step.name, passed=True, duration_s=0.0, returncode=0),
            "SKIP: node executable not found in PATH (local run).\n",
            "",
        )

    env = os.environ.copy()
    if step.env_overrides:
        env.update(step.env_overrides)

    step_start = time.monotonic()
    executable = shutil.which(step.command[0]) or step.command[0]
    proc = subprocess.run(
        [executable, *step.command[1:]],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    step_elapsed = time.monotonic() - step_start

    result = StepResult(
        name=step.name,
        passed=proc.returncode == 0,
        duration_s=step_elapsed,
        returncode=proc.returncode,
    )
    return result, proc.stdout or "", proc.stderr or ""


_SEQUENTIAL_STEP_NAMES: frozenset[str] = frozenset(
    {"Solver Benchmark", "Vision Benchmark", "Hot-Path Benchmark"}
)


def run_tier(
    tier: TierName,
    *,
    strict_sla: bool = False,
    steps: Sequence[MatrixStep] | None = None,
) -> int:
    """Execute tier steps: independent checks in parallel, CPU-sensitive steps sequentially."""
    resolved_steps = list(steps) if steps is not None else get_steps_for_tier(tier)
    sla_s = get_sla_for_tier(tier)
    results: list[StepResult] = []
    total_start = time.monotonic()

    print("=" * 72)
    print(f"  DOKKAN-SCOUTER — MATRIX RUNNER (TIER: {tier.upper()})")
    print("=" * 72)

    parallel_steps = [step for step in resolved_steps if step.name not in _SEQUENTIAL_STEP_NAMES]
    sequential_steps = [step for step in resolved_steps if step.name in _SEQUENTIAL_STEP_NAMES]

    executed_pairs: list[tuple[MatrixStep, tuple[StepResult, str, str]]] = []
    if parallel_steps:
        max_workers = min(len(parallel_steps), max(2, min(os.cpu_count() or 4, 4)))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_run_step, step) for step in parallel_steps]
            parallel_executed = [future.result() for future in futures]
        executed_pairs.extend(zip(parallel_steps, parallel_executed, strict=True))

    executed_pairs.extend((step, _run_step(step)) for step in sequential_steps)

    for step, (result, stdout, stderr) in executed_pairs:
        cmd_str = " ".join(step.command)
        tag = "PASS" if result.passed else f"FAIL({result.returncode})"
        print(f"\n[{tag}] {step.name} ({cmd_str}) [{result.duration_s:.2f}s]")
        if stdout:
            print(stdout, end="" if stdout.endswith("\n") else "\n")
        if stderr:
            print(stderr, file=sys.stderr, end="" if stderr.endswith("\n") else "\n")
        results.append(result)

    total_elapsed = time.monotonic() - total_start
    _print_summary(tier, results, total_elapsed, sla_s)

    for result in results:
        if not result.passed:
            return result.returncode

    if strict_sla and sla_s is not None and total_elapsed > sla_s:
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    return run_tier(args.tier, strict_sla=args.strict_sla)


if __name__ == "__main__":
    sys.exit(main())
