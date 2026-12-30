"""Unit tests for tools/run_matrix.py."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING, Any, Self

import pytest
from tools.run_matrix import (
    CI_TIER_SLAS,
    TIER_SLAS,
    MatrixStep,
    get_sla_for_tier,
    get_steps_for_tier,
    parse_args,
    resolve_tool_command,
    run_tier,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


class FakeMatrixEnv:
    """Reusable harness simulating run_matrix subprocesses, steps, clock, and CI env."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self.recorded_cmds: list[str] = []
        self.outcomes: dict[str, tuple[int, str, str]] = {}
        self._monkeypatch.setattr("tools.run_matrix.subprocess.run", self._run)

    def _run(self, cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        token = cmd[-1]
        self.recorded_cmds.append(token)
        rc, out, err = self.outcomes.get(token, (0, "", ""))
        return subprocess.CompletedProcess(cmd, rc, stdout=out, stderr=err)

    def set_steps(self, steps: list[MatrixStep]) -> Self:
        def _get(_tier: str) -> list[MatrixStep]:
            return steps

        self._monkeypatch.setattr("tools.run_matrix.get_steps_for_tier", _get)
        return self

    def set_outcomes(self, outcomes: dict[str, tuple[int, str, str]]) -> Self:
        self.outcomes = dict(outcomes)
        return self

    def set_clock_ticks(self, ticks: Sequence[float]) -> Self:
        tick_iter = iter(ticks)
        self._monkeypatch.setattr("tools.run_matrix.time.monotonic", lambda: next(tick_iter))
        return self

    def set_ci(self, *, enabled: bool) -> Self:
        if enabled:
            self._monkeypatch.setenv("CI", "true")
        else:
            self._monkeypatch.delenv("CI", raising=False)
        return self

    def set_path(self, path: Path) -> Self:
        self._monkeypatch.setenv("PATH", str(path))
        return self

    def run(self, tier: str, *, strict_sla: bool = False) -> int:
        return run_tier(tier, strict_sla=strict_sla)


@pytest.fixture
def matrix_env(monkeypatch: pytest.MonkeyPatch) -> FakeMatrixEnv:
    return FakeMatrixEnv(monkeypatch)


@pytest.mark.fast
def test_parse_args_valid_tiers() -> None:
    for tier in ("fast", "web", "pr", "release", "soak"):
        ns = parse_args(["--tier", tier])
        assert ns.tier == tier
        assert ns.strict_sla is False

    ns_strict = parse_args(["--tier", "fast", "--strict-sla"])
    assert ns_strict.strict_sla is True


@pytest.mark.fast
def test_parse_args_invalid_tier_exits() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--tier", "unknown"])


@pytest.mark.fast
def test_tier_step_hierarchy_invariants() -> None:
    fast_steps = get_steps_for_tier("fast")
    web_steps = get_steps_for_tier("web")
    pr_steps = get_steps_for_tier("pr")
    release_steps = get_steps_for_tier("release")
    soak_steps = get_steps_for_tier("soak")

    for steps in (fast_steps, web_steps, pr_steps, release_steps, soak_steps):
        assert steps
        names = [step.name for step in steps]
        assert len(names) == len(set(names)), f"Duplicate step names: {names}"
        for step in steps:
            assert "npx" not in step.command
            assert "prettier" not in step.command

    fast_names = {step.name for step in fast_steps}
    web_names = {step.name for step in web_steps}
    pr_names = {step.name for step in pr_steps}
    release_names = {step.name for step in release_steps}

    # Monotonic superset hierarchy: fast < pr < release
    assert fast_names < pr_names < release_names

    # Web tier includes JS checks, contract parity harness, and web verification tests
    assert {"Web JS Syntax", "JS UI Harness", "Contract Parity Harness"} <= web_names
    web_commands = [" ".join(step.command) for step in web_steps]
    assert any("test_web_server.py" in cmd for cmd in web_commands)
    assert any("test_contract_parity.mjs" in cmd for cmd in web_commands)
    assert "Contract Parity Harness" in web_names
    assert "Contract Parity Harness" in pr_names
    assert "Contract Parity Harness" in release_names

    # Web JS Syntax validates both web/js and desktop UI assets/ui/js
    js_syntax_step = next(step for step in web_steps if step.name == "Web JS Syntax")
    js_syntax_args = [os.path.normpath(arg) for arg in js_syntax_step.command]
    assert any(arg.endswith(os.path.join("web", "js")) for arg in js_syntax_args)
    assert any(
        arg.endswith(os.path.join("src", "dokkan_scouter", "assets", "ui", "js"))
        for arg in js_syntax_args
    )

    # Soak tier includes fuzzing and mechanics audit commands
    soak_commands = [" ".join(step.command) for step in soak_steps]
    assert any("fuzz_team_solver.py" in cmd for cmd in soak_commands)
    assert any("fuzz_dokkandb_offline.py" in cmd for cmd in soak_commands)
    assert any("audit_dokkandb_mechanics.py" in cmd for cmd in soak_commands)


@pytest.mark.fast
def test_pyright_scope_fast_vs_pr() -> None:
    fast_pyright = next(
        step for step in get_steps_for_tier("fast") if step.name == "Pyright Type Check"
    )
    pr_pyright = next(
        step for step in get_steps_for_tier("pr") if step.name == "Pyright Type Check"
    )
    release_pyright = next(
        step for step in get_steps_for_tier("release") if step.name == "Pyright Type Check"
    )

    assert fast_pyright.command[-1] == "src/dokkan_scouter"
    assert "src/dokkan_scouter" not in pr_pyright.command
    assert "src/dokkan_scouter" not in release_pyright.command


@pytest.mark.fast
def test_tier_sla_invariants(matrix_env: FakeMatrixEnv) -> None:
    for tier in ("fast", "web", "pr", "release"):
        local_sla = TIER_SLAS[tier]
        ci_sla = CI_TIER_SLAS[tier]
        assert local_sla is not None
        assert local_sla > 0
        assert ci_sla is not None
        assert ci_sla >= local_sla

    web_sla = TIER_SLAS["web"]
    fast_sla = TIER_SLAS["fast"]
    pr_sla = TIER_SLAS["pr"]
    release_sla = TIER_SLAS["release"]
    assert web_sla is not None
    assert fast_sla is not None
    assert pr_sla is not None
    assert release_sla is not None
    assert web_sla <= fast_sla <= pr_sla <= release_sla
    assert TIER_SLAS["soak"] is None
    assert CI_TIER_SLAS["soak"] is None

    matrix_env.set_ci(enabled=False)
    assert get_sla_for_tier("release") == TIER_SLAS["release"]

    matrix_env.set_ci(enabled=True)
    assert get_sla_for_tier("release") == CI_TIER_SLAS["release"]
    assert get_sla_for_tier("soak") is None


@pytest.mark.fast
def test_resolve_tool_command_venv_and_fallbacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_python = bin_dir / "python"
    fake_python.write_text("", encoding="utf-8")
    fake_ruff = bin_dir / "ruff"
    fake_ruff.write_text("", encoding="utf-8")

    def _use_tool_env(executable: Path, platform: str) -> None:
        monkeypatch.setattr("tools.run_matrix.sys.executable", str(executable))
        monkeypatch.setattr("tools.run_matrix.sys.platform", platform)

    _use_tool_env(fake_python, "darwin")
    assert resolve_tool_command("python", "-m", "pytest") == [str(fake_python), "-m", "pytest"]
    assert resolve_tool_command("ruff", "check") == [str(fake_ruff), "check"]

    scripts_dir = tmp_path / "Scripts"
    scripts_dir.mkdir()
    fake_win_python = scripts_dir / "python.exe"
    fake_win_python.write_text("", encoding="utf-8")
    fake_pytest = scripts_dir / "pytest.exe"
    fake_pytest.write_text("", encoding="utf-8")

    _use_tool_env(fake_win_python, "win32")
    assert resolve_tool_command("pytest", "-m", "fast") == [str(fake_pytest), "-m", "fast"]

    path_bin = tmp_path / "path_bin"
    path_bin.mkdir()
    fake_pyright = path_bin / ("pyright.exe" if os.name == "nt" else "pyright")
    fake_pyright.write_text("", encoding="utf-8")
    if os.name != "nt":
        fake_pyright.chmod(0o755)

    empty_path = tmp_path / "empty_path"
    empty_path.mkdir()

    # Restore real host platform so shutil.which() honors PATHEXT for pyright.exe on Windows.
    _use_tool_env(fake_python, "win32" if os.name == "nt" else "darwin")
    monkeypatch.setenv("PATH", str(path_bin))
    # Compare with normcase because shutil.which() appends uppercase PATHEXT (".EXE") on Windows.
    resolved_pyright = resolve_tool_command("pyright")
    assert len(resolved_pyright) == 1
    assert os.path.normcase(resolved_pyright[0]) == os.path.normcase(str(fake_pyright))

    monkeypatch.setenv("PATH", str(empty_path))
    assert resolve_tool_command("pyright", "--strict") == ["uv", "run", "pyright", "--strict"]


@pytest.mark.fast
def test_run_tier_strict_sla_enforced(matrix_env: FakeMatrixEnv) -> None:
    matrix_env.set_ci(enabled=False).set_steps(
        [MatrixStep("Dummy Step", ["python", "--version"])]
    ).set_outcomes({"--version": (0, "", "")})

    for ticks, expected_rc in (([0.0, 1.0, 1.5, 25.0], 1), ([0.0, 1.0, 1.5, 2.0], 0)):
        matrix_env.set_clock_ticks(ticks)
        assert matrix_env.run("fast", strict_sla=True) == expected_rc


@pytest.mark.fast
def test_run_tier_parallel_preserves_order_and_propagates_first_failure(
    matrix_env: FakeMatrixEnv,
    capsys: pytest.CaptureFixture[str],
) -> None:
    matrix_env.set_steps(
        [
            MatrixStep("Step A", ["python", "-c", "a"]),
            MatrixStep("Step B", ["python", "-c", "b"]),
            MatrixStep("Step C", ["python", "-c", "c"]),
        ]
    ).set_outcomes(
        {
            "a": (0, "out-a\n", ""),
            "b": (2, "out-b\n", "err-b\n"),
            "c": (3, "out-c\n", ""),
        }
    )

    rc = matrix_env.run("fast", strict_sla=False)
    assert rc == 2
    captured = capsys.readouterr()
    assert (
        captured.out.index("Step A") < captured.out.index("Step B") < captured.out.index("Step C")
    )
    assert "err-b" in captured.err


@pytest.mark.fast
def test_run_tier_isolates_benchmarks_sequentially(matrix_env: FakeMatrixEnv) -> None:
    matrix_env.set_steps(
        [
            MatrixStep("Step A", ["python", "-c", "a"]),
            MatrixStep("Solver Benchmark", ["python", "-c", "solver"]),
            MatrixStep("Step B", ["python", "-c", "b"]),
            MatrixStep("Vision Benchmark", ["python", "-c", "vision"]),
            MatrixStep("Hot-Path Benchmark", ["python", "-c", "hotpaths"]),
            MatrixStep("Slow E2E Tests", ["python", "-c", "slow_e2e"]),
        ]
    )

    rc = matrix_env.run("release", strict_sla=False)
    assert rc == 0
    # CPU-sensitive benchmarks always run after parallel steps and in order;
    # Slow E2E Tests runs in parallel with other non-benchmark checks.
    assert set(matrix_env.recorded_cmds[:3]) == {"a", "b", "slow_e2e"}
    assert matrix_env.recorded_cmds[3:] == ["solver", "vision", "hotpaths"]


@pytest.mark.fast
def test_run_tier_requires_node_skips_locally_and_fails_in_ci(
    tmp_path: Path,
    matrix_env: FakeMatrixEnv,
) -> None:
    empty_path = tmp_path / "no_node"
    empty_path.mkdir()
    matrix_env.set_steps(
        [MatrixStep("Node Check", ["node", "--version"], requires_node=True)]
    ).set_path(empty_path)

    matrix_env.set_ci(enabled=False)
    assert matrix_env.run("pr", strict_sla=False) == 0

    matrix_env.set_ci(enabled=True)
    assert matrix_env.run("pr", strict_sla=False) == 1
