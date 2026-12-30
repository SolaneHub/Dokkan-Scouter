"""Subprocess E2E smoke tests for the minimal dokkan_scouter launcher."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from dokkan_scouter import __version__

if TYPE_CHECKING:
    from pathlib import Path


def _isolated_env(tmp_path: Path) -> dict[str, str]:
    """Return subprocess environment isolated from the real user home directory."""
    env = os.environ.copy()
    home_str = str(tmp_path)
    env["HOME"] = home_str
    env["USERPROFILE"] = home_str
    env["APPDATA"] = home_str
    env["LOCALAPPDATA"] = home_str
    env["XDG_CONFIG_HOME"] = home_str
    env["XDG_DATA_HOME"] = home_str
    return env


def _run_cli(args: list[str], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Run ``python -m dokkan_scouter`` in an isolated subprocess."""
    return subprocess.run(
        [sys.executable, "-m", "dokkan_scouter", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_isolated_env(tmp_path),
        timeout=15,
        check=False,
    )


@pytest.mark.fast
class TestCLISmoke:
    """Subprocess smoke tests covering help, version, argparse errors, and corrupt config recovery."""

    def test_help_prints_primary_flags_and_exits_zero(self, tmp_path: Path) -> None:
        proc = _run_cli(["--help"], tmp_path)
        assert proc.returncode == 0
        for flag in ("--config", "--web", "--version"):
            assert flag in proc.stdout

    def test_version_flag_prints_version_and_exits_zero(self, tmp_path: Path) -> None:
        proc = _run_cli(["--version"], tmp_path)
        assert proc.returncode == 0
        assert f"Dokkan-Scouter v{__version__}" in proc.stdout

    def test_invalid_cli_arg_fails_with_clean_argparse_message(self, tmp_path: Path) -> None:
        proc = _run_cli(["--unknown-flag"], tmp_path)
        assert proc.returncode != 0
        assert "Traceback (most recent call last)" not in proc.stderr
        assert "unrecognized arguments" in proc.stderr.lower()

    def test_web_flags_forwarded_to_web_server_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from dokkan_scouter import __main__ as cli_main
        from dokkan_scouter.ui import web_server

        captured: list[list[str] | None] = []

        def _fake_web_main(argv: list[str] | None = None) -> int:
            captured.append(argv)
            return 0

        monkeypatch.setattr(web_server, "main", _fake_web_main)

        with pytest.raises(SystemExit) as exc:
            cli_main.main(["--web", "--port", "8765"])
        assert exc.value.code == 0
        assert captured[-1] == ["--port", "8765"]

        with pytest.raises(SystemExit) as exc:
            cli_main.main(["--web", "--host", "127.0.0.2", "--port", "9001"])
        assert exc.value.code == 0
        assert captured[-1] == ["--host", "127.0.0.2", "--port", "9001"]

        with pytest.raises(SystemExit) as exc:
            cli_main.main(["--web"])
        assert exc.value.code == 0
        assert captured[-1] == []

    def test_corrupt_config_creates_backup_without_traceback(self, tmp_path: Path) -> None:
        corrupt_cfg = tmp_path / "corrupt.yaml"
        corrupt_cfg.write_text(":::\n  [unclosed\n", encoding="utf-8")

        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "from dokkan_scouter.core.bot_engine import BotEngine; "
                    "BotEngine(config_path=sys.argv[1])"
                ),
                str(corrupt_cfg),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_isolated_env(tmp_path),
            timeout=15,
            check=False,
        )

        assert proc.returncode == 0
        assert "Traceback (most recent call last)" not in proc.stderr
        assert "Traceback (most recent call last)" not in proc.stdout
        backup_cfg = tmp_path / "corrupt.yaml.bak"
        assert backup_cfg.exists()
        assert not corrupt_cfg.exists()
