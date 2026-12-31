from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from typing import TYPE_CHECKING, Any, cast

import numpy as np
import pytest
import yaml
from tests.harness.fake_adb import FakeADBClient
from tests.harness.scenario_runner import FakeVision

from dokkan_scouter.automation.tasks.box_scanner import BoxScannerTask
from dokkan_scouter.core.bot_engine import BotEngine
from dokkan_scouter.core.storage.box_store import get_user_box_card_ids, resolve_box_path
from dokkan_scouter.core.system_tools import (
    AppPaths,
    ToolLocator,
    atomic_write_json,
    atomic_write_yaml,
    get_config_path,
    get_resource_path,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@pytest.fixture
def set_scouter_home(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path | str | None], None]:
    def _set(home: Path | str | None) -> None:
        if home is None:
            monkeypatch.delenv("DOKKAN_SCOUTER_HOME", raising=False)
        else:
            monkeypatch.setenv("DOKKAN_SCOUTER_HOME", str(home))

    return _set


@pytest.fixture
def scouter_home(set_scouter_home: Callable[[Path | str | None], None], tmp_path: Path) -> Path:
    set_scouter_home(tmp_path)
    return tmp_path


@pytest.fixture
def make_bot_engine(tmp_path: Path) -> Callable[..., BotEngine]:
    def _make(
        content: str = "bot:\n  loop_delay: 0.5\n",
        filename: str = "settings.yaml",
        *,
        with_fakes: bool = False,
    ) -> BotEngine:
        cfg_path = tmp_path / filename
        cfg_path.write_text(content, encoding="utf-8")
        engine = BotEngine(config_path=str(cfg_path))
        if with_fakes:
            fake_adb = FakeADBClient(screen_size=(10, 10))
            fake_adb.set_current_frame(np.zeros((10, 10, 3), dtype=np.uint8))
            engine.adb = cast("Any", fake_adb)
            engine.vision = cast("Any", FakeVision())
        return engine

    return _make


class TestSystemTools:
    def test_get_resource_path(self) -> None:
        res_path = get_resource_path("templates")
        assert os.path.isdir(res_path), (
            f"Resource path '{res_path}' should be an existing directory"
        )

    def test_get_config_path(self) -> None:
        cfg_path = get_config_path("config/settings.yaml")
        assert os.path.isfile(cfg_path), (
            f"Config path '{cfg_path}' should resolve to an existing file"
        )
        with open(cfg_path, encoding="utf-8") as f:
            raw_cfg = yaml.safe_load(f)
        assert "ai_teambuilder" not in raw_cfg
        assert "ai" not in raw_cfg
        assert "endgame" not in raw_cfg

    def test_diagnose_system_structure(self) -> None:
        diag = ToolLocator.diagnose_system()
        assert "os" in diag
        assert "platform" in diag
        assert "python_version" in diag
        assert "scrcpy" in diag
        assert "adb" in diag
        assert "found" in diag["adb"]
        assert "found" in diag["scrcpy"]
        assert "install_help" in diag
        assert isinstance(diag["opencv_ok"], bool)
        assert isinstance(diag["opencv_version"], str)
        assert isinstance(diag["ocr_ok"], bool)
        assert isinstance(diag["ocr_version"], str)
        assert isinstance(diag["hw_accel_ok"], bool)
        assert isinstance(diag["hw_accel"], str)
        assert diag["opencv_ok"] is True
        assert diag["opencv_version"] != ""

    @pytest.mark.parametrize(
        ("profile", "expected_args"),
        [
            ("60fps_8m", ["--max-fps=60", "--video-bit-rate=8M"]),
            ("60fps_16m", ["--max-fps=60", "--video-bit-rate=16M"]),
            ("30fps_4m", ["--max-fps=30", "--video-bit-rate=4M"]),
        ],
    )
    def test_bot_engine_start_scrcpy_video_profiles(
        self,
        make_bot_engine: Callable[..., BotEngine],
        profile: str,
        expected_args: list[str],
    ) -> None:
        engine = make_bot_engine(with_fakes=True)
        captured: dict[str, Any] = {}

        def _fake_start_scrcpy(
            scrcpy_path: str = "scrcpy", extra_args: list[str] | None = None
        ) -> bool:
            captured["scrcpy_path"] = scrcpy_path
            captured["extra_args"] = extra_args
            return True

        engine.adb.start_scrcpy = _fake_start_scrcpy
        assert engine.start_scrcpy(video_profile=profile) is True
        assert captured["extra_args"] == expected_args

    def test_bot_engine_safety_kwargs_and_status_summary_telemetry(
        self, make_bot_engine: Callable[..., BotEngine]
    ) -> None:
        import time

        engine = make_bot_engine(with_fakes=True)
        setattr(engine.adb, "last_latency_ms", 24.5)  # noqa: B010

        ok = engine.start_stage_farm(
            runs=10,
            stone_guard=False,
            watchdog_timeout_s=45,
            stop_on_box_full=False,
            auto_pause_on_disconnect=False,
        )
        assert ok is True
        task = engine.current_task
        assert task is not None
        assert task.stone_guard is False
        assert task.watchdog_timeout_s == 45
        assert task.stop_on_box_full is False
        assert task.auto_pause_on_disconnect is False

        # Populate telemetry fields deterministically
        task.runs_completed = 4
        task.win_streak = 4
        task.stamina_spent = 100
        task.started_at = time.monotonic() - 40.0
        engine.pause_task()

        summary = engine.get_status_summary()
        assert summary["paused"] is True
        assert summary["win_streak"] == 4
        assert summary["stamina_spent"] == 100
        assert summary["latency_ms"] == 24.5
        assert summary["avg_run_seconds"] is not None
        assert summary["eta_seconds"] is not None
        assert summary["eta_seconds"] > 0

        engine.stop_task()
        assert engine.wait_for_task(timeout=5.0) is True

    def test_bot_engine_status_summary_propagates_last_error(
        self, make_bot_engine: Callable[..., BotEngine]
    ) -> None:
        def _empty_ocr(_img: Any) -> tuple[list[Any], float]:
            return [], 0.0

        engine = make_bot_engine(with_fakes=True)
        task = BoxScannerTask(
            engine.adb,
            engine.vision,
            engine.config,
            ocr_engine=_empty_ocr,
        )
        engine.current_task = task

        # Healthy idle task reports last_error=None and non-ERROR state
        healthy = engine.get_status_summary()
        assert healthy["last_error"] is None
        assert healthy["current_state"] != "ERROR"

        # Stopped task with last_error forces current_state == "ERROR"
        task.is_running = False
        task.last_error = "Watchdog timeout: stuck in state UNKNOWN for >10s."
        errored = engine.get_status_summary()
        assert errored["task_running"] is False
        assert errored["current_state"] == "ERROR"
        assert errored["last_error"] == task.last_error


class TestAppPaths:
    """Verifies AppPaths single source of truth, fallbacks, and env overrides."""

    def test_default_paths(self, set_scouter_home: Callable[[Path | str | None], None]) -> None:
        set_scouter_home(None)
        expected_base = os.path.join(os.path.expanduser("~"), ".dokkan-scouter")

        assert AppPaths.get_base_dir() == expected_base
        assert AppPaths.get_user_box_path() == os.path.join(expected_base, "user_box.json")
        assert AppPaths.get_box_scan_log_path() == os.path.join(expected_base, "box_scan.log")
        assert AppPaths.get_cache_dir() == os.path.join(expected_base, "cache")
        assert AppPaths.get_thumbnails_cache_dir() == os.path.join(expected_base, "cache", "thumbs")

    def test_custom_dokkan_scouter_home_override(
        self, set_scouter_home: Callable[[Path | str | None], None], tmp_path: Path
    ) -> None:
        custom_home = tmp_path / "custom_farmer"
        set_scouter_home(custom_home)

        expected_base = os.path.abspath(str(custom_home))
        assert AppPaths.get_base_dir() == expected_base
        assert AppPaths.get_user_box_path() == os.path.join(expected_base, "user_box.json")
        assert AppPaths.get_box_scan_log_path() == os.path.join(expected_base, "box_scan.log")

        expected_cache = os.path.join(expected_base, "cache")
        assert AppPaths.get_cache_dir() == expected_cache
        assert os.path.isdir(expected_cache)

        expected_thumbs = os.path.join(expected_cache, "thumbs")
        assert AppPaths.get_thumbnails_cache_dir() == expected_thumbs
        assert os.path.isdir(expected_thumbs)

    def test_dokkan_scouter_home_normalization_variants(
        self,
        set_scouter_home: Callable[[Path | str | None], None],
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        default_base = os.path.join(os.path.expanduser("~"), ".dokkan-scouter")
        target_dir = str(tmp_path / "quoted_dir")
        home_with_slash = str(tmp_path / "trailing_slash") + os.sep
        non_ascii_dir = tmp_path / "farmer_test_é_日本語"
        monkeypatch.setenv("MOCK_BASE_DIR", str(tmp_path))
        nested_var = (
            "%MOCK_BASE_DIR%/sub_farmer" if sys.platform == "win32" else "$MOCK_BASE_DIR/sub_farmer"
        )

        cases = [
            ("   ", default_base),
            (home_with_slash, os.path.abspath(home_with_slash)),
            (f'"{target_dir}"', os.path.abspath(target_dir)),
            (f"'{target_dir}'", os.path.abspath(target_dir)),
            (f'  "{target_dir}"  ', os.path.abspath(target_dir)),
            (
                "~/custom_dokkan_farm",
                os.path.abspath(os.path.join(os.path.expanduser("~"), "custom_dokkan_farm")),
            ),
            (str(non_ascii_dir), str(non_ascii_dir)),
            (nested_var, os.path.abspath(str(tmp_path / "sub_farmer"))),
        ]
        for env_val, expected in cases:
            set_scouter_home(env_val)
            assert AppPaths.get_base_dir() == expected

        set_scouter_home(non_ascii_dir)
        assert os.path.isdir(AppPaths.get_cache_dir())
        assert os.path.isdir(AppPaths.get_thumbnails_cache_dir())
        assert AppPaths.get_user_box_path() == str(non_ascii_dir / "user_box.json")

    def test_automatic_directory_creation(
        self, set_scouter_home: Callable[[Path | str | None], None], tmp_path: Path
    ) -> None:
        nested_home = tmp_path / "deep" / "nested" / "farmer_home"
        set_scouter_home(nested_home)

        assert not nested_home.exists()
        cache_dir = AppPaths.get_cache_dir()
        assert os.path.isdir(cache_dir)
        thumbs_dir = AppPaths.get_thumbnails_cache_dir()
        assert os.path.isdir(thumbs_dir)

    def test_oserror_directory_creation_resilience(
        self, set_scouter_home: Callable[[Path | str | None], None], tmp_path: Path
    ) -> None:
        readonly_dir = tmp_path / "readonly_home"
        readonly_dir.mkdir()
        set_scouter_home(readonly_dir)
        os.chmod(readonly_dir, stat.S_IRUSR | stat.S_IXUSR)
        try:
            cache_dir = AppPaths.get_cache_dir()
            assert cache_dir == os.path.join(str(readonly_dir), "cache")
            thumbs_dir = AppPaths.get_thumbnails_cache_dir()
            assert thumbs_dir == os.path.join(str(readonly_dir), "cache", "thumbs")
        finally:
            os.chmod(readonly_dir, stat.S_IRWXU)

    def test_canonical_user_box_resolution_with_runtime_home_override(
        self, scouter_home: Path
    ) -> None:
        canonical_user_box = scouter_home / "user_box.json"
        canonical_user_box.write_text('{"cards": []}', encoding="utf-8")

        resolved = resolve_box_path()
        assert resolved == str(canonical_user_box)

    def test_box_scanner_task_runtime_override(self, scouter_home: Path) -> None:
        def _empty_ocr(_img: Any) -> tuple[None, float]:
            return None, 0.0

        task = BoxScannerTask(
            FakeADBClient(),
            FakeVision(),
            {},
            ocr_engine=_empty_ocr,
        )
        assert task.output_file == str(scouter_home / "user_box.json")
        assert task.log_file == str(scouter_home / "box_scan.log")

    def test_dokkandb_client_candidate_paths_honors_apppaths(self, scouter_home: Path) -> None:
        box_file = scouter_home / "user_box.json"
        box_file.write_text('{"cards": [{"id": 9999999}]}', encoding="utf-8")

        ids = get_user_box_card_ids()
        assert 9999999 in ids

    def test_bot_engine_save_screenshot_delegates_to_vision(
        self, make_bot_engine: Callable[..., BotEngine], tmp_path: Path
    ) -> None:
        engine = make_bot_engine(with_fakes=True)

        out_path = tmp_path / "shot.png"
        result = engine.save_screenshot_to_file(str(out_path))
        assert result == str(out_path)
        assert out_path.exists()
        assert out_path.stat().st_size > 0

    def test_atomic_write_json_and_yaml_leave_no_tmp_and_preserve_on_error(
        self, tmp_path: Path
    ) -> None:
        json_target = tmp_path / "data.json"
        atomic_write_json(json_target, {"ok": True, "count": 2})
        assert json.loads(json_target.read_text(encoding="utf-8")) == {"ok": True, "count": 2}
        assert list(tmp_path.glob("*.tmp")) == []

        with pytest.raises(TypeError):
            atomic_write_json(json_target, {"bad": object()})
        assert json.loads(json_target.read_text(encoding="utf-8")) == {"ok": True, "count": 2}
        assert list(tmp_path.glob("*.tmp")) == []

        yaml_target = tmp_path / "settings.yaml"
        atomic_write_yaml(yaml_target, {"bot": {"loop_delay": 0.5}})
        assert yaml.safe_load(yaml_target.read_text(encoding="utf-8")) == {
            "bot": {"loop_delay": 0.5},
        }
        assert list(tmp_path.glob("*.tmp")) == []

    def test_bot_engine_load_config_deep_merges_defaults(
        self, make_bot_engine: Callable[..., BotEngine], tmp_path: Path
    ) -> None:
        # Deep-merges user overrides with defaults
        engine = make_bot_engine("bot:\n  loop_delay: 1.25\n")
        loaded = engine.config

        assert loaded["bot"]["loop_delay"] == 1.25
        assert "loop_delay" in loaded["bot"]
        assert "device" in loaded
        assert "farming" in loaded

        # Non-mapping root backs up to .bak and resets cleanly to defaults
        invalid_engine = make_bot_engine("- not_a_mapping\n", filename="invalid_settings.yaml")
        assert invalid_engine.config["bot"]["loop_delay"] == 0.4
        assert (tmp_path / "invalid_settings.yaml.bak").exists()

    def test_bot_engine_load_config_corrupted_yaml_falls_back_to_defaults(
        self, make_bot_engine: Callable[..., BotEngine], caplog: Any
    ) -> None:
        with caplog.at_level("WARNING"):
            engine = make_bot_engine("bot: [unclosed\n")
        loaded = engine.config

        assert "bot" in loaded
        assert any("Failed to parse config" in rec.message for rec in caplog.records)

    def test_bot_engine_load_config_unreadable_path_falls_back_to_defaults(
        self, tmp_path: Path, caplog: Any
    ) -> None:
        cfg_path = tmp_path / "settings.yaml"
        cfg_path.mkdir()

        with caplog.at_level("WARNING"):
            engine = BotEngine(config_path=str(cfg_path))
        loaded = engine.config

        assert "bot" in loaded
        assert any(rec.levelname == "WARNING" for rec in caplog.records)

    def test_tool_locator_dynamic_globs_and_env_isolation(self, tmp_path: Path) -> None:
        exe_name = "adb.exe" if sys.platform == "win32" else "adb"
        downloads = tmp_path / "Downloads"
        older_dir = downloads / "platform-tools-old"
        newer_dir = downloads / "platform-tools-new"
        inaccessible_dir = downloads / "platform-tools-locked"
        older_dir.mkdir(parents=True)
        newer_dir.mkdir(parents=True)
        inaccessible_dir.mkdir(parents=True)

        base_env = os.environ.copy()
        base_env["HOME"] = str(tmp_path)
        base_env["USERPROFILE"] = str(tmp_path)
        base_env["PATH"] = str(tmp_path)
        for env_var in ("ADB_PATH", "ANDROID_HOME", "ANDROID_SDK_ROOT"):
            base_env.pop(env_var, None)

        def _find_adb_in_isolated_env(
            env: dict[str, str], configured_path: str | None = None
        ) -> str | None:
            code = (
                "import sys; "
                "from dokkan_scouter.core.system_tools import ToolLocator; "
                "cfg = sys.argv[1] if len(sys.argv) > 1 else None; "
                "print(ToolLocator.find_adb(cfg) or '')"
            )
            cmd = [sys.executable, "-c", code]
            if configured_path is not None:
                cmd.append(configured_path)
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
            return proc.stdout.strip() or None

        # Empty / inaccessible directories do not raise in a clean process
        os.chmod(inaccessible_dir, 0)
        try:
            _ = _find_adb_in_isolated_env(base_env)
        finally:
            os.chmod(inaccessible_dir, stat.S_IRWXU)

        # Tier 2 ADB_PATH override resolves directly to the configured temp binary
        older_bin = older_dir / exe_name
        newer_bin = newer_dir / exe_name
        lnk_file = newer_dir / f"{exe_name}.lnk"
        older_bin.write_bytes(b"old")
        os.utime(older_bin, (1_000_000, 1_000_000))
        newer_bin.write_bytes(b"new")
        os.utime(newer_bin, (2_000_000, 2_000_000))
        lnk_file.write_bytes(b"shortcut")
        os.utime(lnk_file, (3_000_000, 3_000_000))

        adb_env = dict(base_env, ADB_PATH=str(older_bin))
        assert _find_adb_in_isolated_env(adb_env) == os.path.abspath(str(older_bin))

        # Tier 1 explicit configured path takes precedence over ADB_PATH
        assert _find_adb_in_isolated_env(adb_env, str(newer_bin)) == os.path.abspath(str(newer_bin))

        # Missing explicit configured path falls through instead of returning a bogus path
        missing = str(tmp_path / "missing_adb")
        assert _find_adb_in_isolated_env(base_env, missing) != missing
