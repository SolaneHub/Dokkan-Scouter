"""Unit tests for tools/run_matrix.py."""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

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


@pytest.mark.fast
def test_parse_args_valid_tiers() -> None:
    for tier in ("smoke", "fast", "web", "pr", "release", "soak"):
        ns = parse_args(["--tier", tier])
        assert ns.tier == tier
        assert ns.strict_sla is False

    ns_strict = parse_args(["--tier", "smoke", "--strict-sla"])
    assert ns_strict.strict_sla is True


@pytest.mark.fast
def test_parse_args_invalid_tier_exits() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--tier", "unknown"])


@pytest.mark.fast
def test_tier_step_hierarchy_invariants() -> None:
    smoke_steps = get_steps_for_tier("smoke")
    fast_steps = get_steps_for_tier("fast")
    web_steps = get_steps_for_tier("web")
    pr_steps = get_steps_for_tier("pr")
    release_steps = get_steps_for_tier("release")
    soak_steps = get_steps_for_tier("soak")

    for steps in (smoke_steps, fast_steps, web_steps, pr_steps, release_steps, soak_steps):
        assert steps
        names = [step.name for step in steps]
        assert len(names) == len(set(names)), f"Duplicate step names: {names}"
        for step in steps:
            assert "npx" not in step.command
            assert "prettier" not in step.command

    smoke_names = [step.name for step in smoke_steps]
    assert smoke_names == ["Ruff Linting", "Web JS Syntax", "Fast Marker Tests"]
    assert smoke_steps[0].command[-2:] == ["src", "tests"]
    assert smoke_steps[2].command[-3:] == ["-m", "fast", "-q"]

    fast_names = {step.name for step in fast_steps}
    web_names = {step.name for step in web_steps}
    pr_names = {step.name for step in pr_steps}
    release_names = {step.name for step in release_steps}

    # Monotonic superset hierarchy: fast < pr < release
    assert fast_names < pr_names < release_names

    # Web tier includes Biome, JS checks, contract parity harness, live E2E harness, and web tests
    assert {
        "Frontend Biome Check",
        "Web JS Syntax",
        "JS UI Harness",
        "Contract Parity Harness",
        "Web Live E2E Harness",
    } <= web_names
    assert "Frontend Biome Check" in fast_names
    biome_step = next(step for step in web_steps if step.name == "Frontend Biome Check")
    assert biome_step.requires_biome is True
    web_commands = [" ".join(step.command) for step in web_steps]
    assert any("test_web_server.py" in cmd for cmd in web_commands)
    assert any("test_contract_parity.mjs" in cmd for cmd in web_commands)
    assert any("test_web_live_e2e.mjs" in cmd for cmd in web_commands)
    assert "Contract Parity Harness" in web_names
    assert "Contract Parity Harness" in pr_names
    assert "Contract Parity Harness" in release_names
    assert "Web Live E2E Harness" in web_names
    assert "Web Live E2E Harness" in pr_names
    assert "Web Live E2E Harness" in release_names
    live_e2e_step = next(step for step in web_steps if step.name == "Web Live E2E Harness")
    assert live_e2e_step.requires_node is True
    assert live_e2e_step.env_overrides is not None
    assert live_e2e_step.env_overrides["PYTHON_BIN"] == sys.executable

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
def test_tier_sla_invariants(monkeypatch: pytest.MonkeyPatch) -> None:
    for tier in ("smoke", "fast", "web", "pr", "release"):
        local_sla = TIER_SLAS[tier]
        ci_sla = CI_TIER_SLAS[tier]
        assert local_sla is not None
        assert local_sla > 0
        assert ci_sla is not None
        assert ci_sla >= local_sla

    smoke_sla = TIER_SLAS["smoke"]
    web_sla = TIER_SLAS["web"]
    fast_sla = TIER_SLAS["fast"]
    pr_sla = TIER_SLAS["pr"]
    release_sla = TIER_SLAS["release"]
    assert smoke_sla is not None
    assert smoke_sla == 5.0
    assert CI_TIER_SLAS["smoke"] == 20.0
    assert web_sla is not None
    assert fast_sla is not None
    assert pr_sla is not None
    assert release_sla is not None
    assert smoke_sla <= web_sla <= fast_sla <= pr_sla <= release_sla
    assert TIER_SLAS["soak"] is None
    assert CI_TIER_SLAS["soak"] is None

    monkeypatch.delenv("CI", raising=False)
    assert get_sla_for_tier("smoke") == 5.0
    assert get_sla_for_tier("release") == TIER_SLAS["release"]

    monkeypatch.setenv("CI", "true")
    assert get_sla_for_tier("smoke") == 20.0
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

    path_bin = tmp_path / "path_bin"
    path_bin.mkdir()
    fake_pyright = path_bin / ("pyright.exe" if os.name == "nt" else "pyright")
    fake_pyright.write_text("", encoding="utf-8")
    if os.name != "nt":
        fake_pyright.chmod(0o755)

    empty_path = tmp_path / "empty_path"
    empty_path.mkdir()

    # Restore real host platform so shutil.which() honors PATHEXT for pyright.exe on Windows.
    monkeypatch.setattr("tools.run_matrix.sys.executable", str(fake_python))
    monkeypatch.setattr("tools.run_matrix.sys.platform", "win32" if os.name == "nt" else "darwin")
    monkeypatch.setenv("PATH", str(path_bin))
    resolved_pyright = resolve_tool_command("pyright")
    assert len(resolved_pyright) == 1
    assert os.path.normcase(resolved_pyright[0]) == os.path.normcase(str(fake_pyright))

    monkeypatch.setenv("PATH", str(empty_path))
    assert resolve_tool_command("pyright", "--strict") == ["uv", "run", "pyright", "--strict"]


@pytest.mark.fast
def test_run_tier_strict_sla_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    step = [MatrixStep("Dummy Step", [sys.executable, "-c", "pass"])]

    for ticks, expected_rc in (([0.0, 1.0, 1.5, 25.0], 1), ([0.0, 1.0, 1.5, 2.0], 0)):
        tick_iter = iter(ticks)
        monkeypatch.setattr("tools.run_matrix.time.monotonic", lambda it=tick_iter: next(it))
        assert run_tier("smoke", strict_sla=True, steps=step) == expected_rc


@pytest.mark.fast
def test_run_tier_parallel_preserves_order_and_propagates_first_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    steps = [
        MatrixStep("Step A", [sys.executable, "-c", "print('out-a')"]),
        MatrixStep(
            "Step B",
            [
                sys.executable,
                "-c",
                "import sys; print('out-b'); print('err-b', file=sys.stderr); sys.exit(2)",
            ],
        ),
        MatrixStep("Step C", [sys.executable, "-c", "import sys; print('out-c'); sys.exit(3)"]),
    ]

    rc = run_tier("smoke", strict_sla=False, steps=steps)
    assert rc == 2
    captured = capsys.readouterr()
    assert (
        captured.out.index("Step A") < captured.out.index("Step B") < captured.out.index("Step C")
    )
    assert "err-b" in captured.err


@pytest.mark.fast
def test_run_tier_isolates_benchmarks_sequentially(tmp_path: Path) -> None:
    parallel_labels = ("a", "b", "slow_e2e")
    seq_log = tmp_path / "seq.log"

    def _parallel_step(name: str, label: str) -> MatrixStep:
        marker = tmp_path / f"{label}.done"
        code = f"from pathlib import Path; Path({str(marker)!r}).write_text('ok', encoding='utf-8')"
        return MatrixStep(name, [sys.executable, "-c", code])

    def _benchmark_step(name: str, label: str) -> MatrixStep:
        code = (
            "from pathlib import Path; "
            f"root = Path({str(tmp_path)!r}); "
            f"missing = [lbl for lbl in {parallel_labels!r} if not (root / f'{{lbl}}.done').is_file()]; "
            "assert not missing, f'Parallel steps not finished: {missing}'; "
            f"Path({str(seq_log)!r}).open('a', encoding='utf-8').write('{label}\\n')"
        )
        return MatrixStep(name, [sys.executable, "-c", code])

    steps = [
        _parallel_step("Step A", "a"),
        _benchmark_step("Solver Benchmark", "solver"),
        _parallel_step("Step B", "b"),
        _benchmark_step("Vision Benchmark", "vision"),
        _benchmark_step("Hot-Path Benchmark", "hotpaths"),
        _parallel_step("Slow E2E Tests", "slow_e2e"),
    ]

    rc = run_tier("release", strict_sla=False, steps=steps)
    assert rc == 0
    # All parallel steps completed before any sequential benchmark started,
    # and CPU-sensitive benchmarks ran in strict sequential order.
    assert all((tmp_path / f"{lbl}.done").is_file() for lbl in parallel_labels)
    assert seq_log.read_text(encoding="utf-8").splitlines() == [
        "solver",
        "vision",
        "hotpaths",
    ]


@pytest.mark.fast
def test_run_tier_requires_node_skips_locally_and_fails_in_ci(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_path = tmp_path / "no_node"
    empty_path.mkdir()
    steps = [MatrixStep("Node Check", ["node", "--version"], requires_node=True)]
    monkeypatch.setenv("PATH", str(empty_path))

    monkeypatch.delenv("CI", raising=False)
    assert run_tier("pr", strict_sla=False, steps=steps) == 0

    monkeypatch.setenv("CI", "true")
    assert run_tier("pr", strict_sla=False, steps=steps) == 1
