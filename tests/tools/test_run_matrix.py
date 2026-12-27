"""Unit tests for tools/run_matrix.py."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Any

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
    from pathlib import Path


def _install_step_runner(
    monkeypatch: pytest.MonkeyPatch,
    outcomes: dict[str, tuple[int, str, str]],
    recorded_cmds: list[str] | None = None,
) -> None:
    """Install a single subprocess.run stub driven by a command-token -> (rc, out, err) map."""

    def _fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        token = cmd[-1]
        if recorded_cmds is not None:
            recorded_cmds.append(token)
        rc, out, err = outcomes.get(token, (0, "", ""))
        return subprocess.CompletedProcess(cmd, rc, stdout=out, stderr=err)

    monkeypatch.setattr("tools.run_matrix.subprocess.run", _fake_run)


@pytest.mark.fast
def test_parse_args_valid_tiers() -> None:
    for tier in ("fast", "pr", "release", "soak"):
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
def test_tier_step_hierarchy_and_commands() -> None:
    fast_steps = get_steps_for_tier("fast")
    pr_steps = get_steps_for_tier("pr")
    release_steps = get_steps_for_tier("release")
    soak_steps = get_steps_for_tier("soak")

    assert len(fast_steps) == 5
    assert len(pr_steps) == 11
    assert len(release_steps) == 13
    assert len(soak_steps) == 4

    fast_names = [step.name for step in fast_steps]
    pr_names = [step.name for step in pr_steps]
    assert "Architectural & Version Gates" in fast_names
    assert "Architectural & Version Gates" in pr_names
    assert "Architectural & Version Gates" in [step.name for step in release_steps]
    assert "Web JS Syntax" in pr_names
    assert "JS UI Harness" in pr_names
    assert "Hot-Path Benchmark" in pr_names

    gates_step = next(step for step in fast_steps if step.name == "Architectural & Version Gates")
    gates_cmd = " ".join(gates_step.command)
    assert "tests/ci/test_persistence_contracts.py" in gates_cmd

    ci_step = next(step for step in release_steps if step.name == "CI Invariant Tests")
    ci_cmd = " ".join(ci_step.command)
    assert "--ignore=tests/ci/test_architectural_invariants.py" in ci_cmd
    assert "--ignore=tests/ci/test_version_parity.py" in ci_cmd
    assert "--ignore=tests/ci/test_persistence_contracts.py" in ci_cmd

    soak_commands = [" ".join(step.command) for step in soak_steps]
    assert any("tools/fuzz_team_solver.py" in cmd for cmd in soak_commands)
    assert any("tools/fuzz_dokkandb_offline.py" in cmd for cmd in soak_commands)
    assert any("tools/audit_dokkandb_mechanics.py" in cmd for cmd in soak_commands)

    for step in release_steps:
        assert "npx" not in step.command
        assert "prettier" not in step.command


@pytest.mark.fast
def test_tier_slas_defined(monkeypatch: pytest.MonkeyPatch) -> None:
    assert TIER_SLAS["fast"] == 20.0
    assert TIER_SLAS["pr"] == 25.0
    assert TIER_SLAS["release"] == 60.0
    assert TIER_SLAS["soak"] is None

    monkeypatch.delenv("CI", raising=False)
    assert get_sla_for_tier("release") == 60.0

    monkeypatch.setenv("CI", "true")
    assert get_sla_for_tier("release") == CI_TIER_SLAS["release"]
    assert CI_TIER_SLAS["release"] == 180.0
    assert CI_TIER_SLAS["soak"] is None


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

    monkeypatch.setattr("tools.run_matrix.sys.executable", str(fake_python))
    monkeypatch.setattr("tools.run_matrix.sys.platform", "darwin")
    assert resolve_tool_command("python", "-m", "pytest") == [str(fake_python), "-m", "pytest"]
    assert resolve_tool_command("ruff", "check") == [str(fake_ruff), "check"]

    scripts_dir = tmp_path / "Scripts"
    scripts_dir.mkdir()
    fake_win_python = scripts_dir / "python.exe"
    fake_win_python.write_text("", encoding="utf-8")
    fake_pytest = scripts_dir / "pytest.exe"
    fake_pytest.write_text("", encoding="utf-8")

    monkeypatch.setattr("tools.run_matrix.sys.executable", str(fake_win_python))
    monkeypatch.setattr("tools.run_matrix.sys.platform", "win32")
    assert resolve_tool_command("pytest", "-m", "fast") == [str(fake_pytest), "-m", "fast"]

    def _which_pyright(_name: str) -> str:
        return "/usr/local/bin/pyright"

    def _which_none(_name: str) -> None:
        return None

    monkeypatch.setattr("tools.run_matrix.sys.executable", str(fake_python))
    monkeypatch.setattr("tools.run_matrix.shutil.which", _which_pyright)
    assert resolve_tool_command("pyright") == ["/usr/local/bin/pyright"]

    monkeypatch.setattr("tools.run_matrix.shutil.which", _which_none)
    assert resolve_tool_command("pyright", "--strict") == ["uv", "run", "pyright", "--strict"]


@pytest.mark.fast
def test_run_tier_strict_sla_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    step = MatrixStep("Dummy Step", ["python", "--version"])

    def _single_step(_tier: str) -> list[MatrixStep]:
        return [step]

    monkeypatch.setattr("tools.run_matrix.get_steps_for_tier", _single_step)
    _install_step_runner(monkeypatch, {"--version": (0, "", "")})

    slow_ticks = iter([0.0, 1.0, 1.5, 25.0])

    def _next_slow() -> float:
        return next(slow_ticks)

    monkeypatch.setattr("tools.run_matrix.time.monotonic", _next_slow)
    assert run_tier("fast", strict_sla=True) == 1

    fast_ticks = iter([0.0, 1.0, 1.5, 2.0])

    def _next_fast() -> float:
        return next(fast_ticks)

    monkeypatch.setattr("tools.run_matrix.time.monotonic", _next_fast)
    assert run_tier("fast", strict_sla=True) == 0


@pytest.mark.fast
def test_run_tier_parallel_preserves_order_and_propagates_first_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    steps = [
        MatrixStep("Step A", ["python", "-c", "a"]),
        MatrixStep("Step B", ["python", "-c", "b"]),
        MatrixStep("Step C", ["python", "-c", "c"]),
    ]

    def _get_steps(_tier: str) -> list[MatrixStep]:
        return steps

    monkeypatch.setattr("tools.run_matrix.get_steps_for_tier", _get_steps)
    _install_step_runner(
        monkeypatch,
        {
            "a": (0, "out-a\n", ""),
            "b": (2, "out-b\n", "err-b\n"),
            "c": (3, "out-c\n", ""),
        },
    )

    rc = run_tier("fast", strict_sla=False)
    assert rc == 2
    captured = capsys.readouterr()
    assert (
        captured.out.index("Step A") < captured.out.index("Step B") < captured.out.index("Step C")
    )
    assert "err-b" in captured.err


@pytest.mark.fast
def test_run_tier_isolates_benchmarks_sequentially(monkeypatch: pytest.MonkeyPatch) -> None:
    steps = [
        MatrixStep("Step A", ["python", "-c", "a"]),
        MatrixStep("Solver Benchmark", ["python", "-c", "solver"]),
        MatrixStep("Step B", ["python", "-c", "b"]),
        MatrixStep("Vision Benchmark", ["python", "-c", "vision"]),
        MatrixStep("Hot-Path Benchmark", ["python", "-c", "hotpaths"]),
    ]
    execution_order: list[str] = []

    def _get_steps(_tier: str) -> list[MatrixStep]:
        return steps

    monkeypatch.setattr("tools.run_matrix.get_steps_for_tier", _get_steps)
    _install_step_runner(monkeypatch, {}, recorded_cmds=execution_order)

    rc = run_tier("pr", strict_sla=False)
    assert rc == 0
    # Benchmarks always run after parallel non-benchmark steps and in order
    assert set(execution_order[:2]) == {"a", "b"}
    assert execution_order[2:] == ["solver", "vision", "hotpaths"]


@pytest.mark.fast
def test_run_tier_requires_node_skips_locally_and_fails_in_ci(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    node_step = MatrixStep("Node Check", ["node", "--version"], requires_node=True)

    def _get_steps(_tier: str) -> list[MatrixStep]:
        return [node_step]

    def _which_none(_name: str) -> None:
        return None

    monkeypatch.setattr("tools.run_matrix.get_steps_for_tier", _get_steps)
    monkeypatch.setattr("tools.run_matrix.shutil.which", _which_none)

    monkeypatch.delenv("CI", raising=False)
    assert run_tier("pr", strict_sla=False) == 0

    monkeypatch.setenv("CI", "true")
    assert run_tier("pr", strict_sla=False) == 1
