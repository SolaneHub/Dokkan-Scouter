"""Micro-benchmark standalone CLI tool for ADBClient & BoxScanner hot paths.

Measures two deterministic, zero-I/O micro-benchmarks:
1. ``ADBClient`` persistent shell hot path (``tap_fast``, ``tap_burst``, ``swipe``)
   using an in-memory synthetic shell process injected via ``popen_fn``.
2. ``BoxScannerTask`` frame-processing and deduplication tick using
   ``Vision.frame_context``, ``FakeADBClient``, and synthetic 1080x2400 frames.

Zero network or device I/O. Total runtime is kept strictly under 3 seconds.
Exits with code 0 if all throughput & latency targets are met, 1 otherwise.
"""

from __future__ import annotations

import io
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
for _path in (_REPO_ROOT, _SRC_DIR):
    _path_str = str(_path)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)

_IS_CI = bool(os.environ.get("CI"))

# Throughput targets (operations / second) for ADBClient persistent shell
TARGET_ADB_TAP_FAST_OPS = 2_000.0 if _IS_CI else 5_000.0
TARGET_ADB_TAP_BURST_OPS = 1_500.0 if _IS_CI else 4_000.0
TARGET_ADB_SWIPE_OPS = 2_000.0 if _IS_CI else 5_000.0

# Median per-frame latency target (ms) for BoxScanner frame-processing & dedup tick
TARGET_BOX_SCAN_TICK_MS = 120.0 if _IS_CI else 45.0


class _SyntheticShellProcess:
    """In-memory synthetic process standing in for ``adb shell`` stdin/stdout."""

    def __init__(self) -> None:
        self.stdin = io.StringIO()
        self.stdout = io.StringIO()
        self._returncode: int | None = None

    def poll(self) -> int | None:
        return self._returncode

    def terminate(self) -> None:
        self._returncode = 0

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        if self._returncode is None:
            self._returncode = 0
        return self._returncode


class _DeterministicStubOCR:
    """Zero-I/O deterministic OCR stub returning synthetic card detail text."""

    def __call__(self, img: Any, **_kwargs: Any) -> tuple[list[list[Any]], None]:
        h, w = img.shape[:2]
        # Banner crop is rotated horizontally (~1207x264); badge/level crops are smaller.
        if w > h * 2:
            return (
                [
                    [[[10, 80], [200, 80], [200, 120], [10, 120]], "Miraculous Awakening", 0.99],
                    [[[10, 180], [240, 180], [240, 220], [10, 220]], "Super Saiyan Goku", 0.99],
                ],
                None,
            )
        return (
            [
                [[[10, 10], [80, 10], [80, 40], [10, 40]], "SUPER AGL 150/150 20/20", 0.99],
            ],
            None,
        )


def _bench_adb_hotpath() -> list[tuple[str, float, float, bool, str]]:
    """Benchmarks ADBClient persistent shell tap_fast, tap_burst, and swipe throughput."""
    from dokkan_scouter.integrations.adb_client import ADBClient

    shell_proc = _SyntheticShellProcess()

    def _fake_popen(*_args: Any, **_kwargs: Any) -> _SyntheticShellProcess:
        return shell_proc

    client = ADBClient(
        serial="synthetic_hotpath_5554",
        adb_path="adb",
        popen_fn=_fake_popen,
        resolve_executable_fn=lambda name: name,
    )

    try:
        # Warm up persistent shell
        client.tap_fast(540, 1200, delay_after=0.0)
        shell_proc.stdin.seek(0)
        shell_proc.stdin.truncate(0)

        # 1. tap_fast
        tap_iters = 500
        t0 = time.perf_counter()
        for i in range(tap_iters):
            client.tap_fast(540 + (i % 5), 1200, delay_after=0.0)
        tap_elapsed = max(time.perf_counter() - t0, 1e-9)
        tap_ops = tap_iters / tap_elapsed
        tap_lines = shell_proc.stdin.getvalue().count("\n")

        shell_proc.stdin.seek(0)
        shell_proc.stdin.truncate(0)

        # 2. tap_burst (3 taps per burst)
        burst_iters = 200
        coords = [(540, 1100), (540, 1200), (540, 1300)]
        t0 = time.perf_counter()
        for _ in range(burst_iters):
            client.tap_burst(coords, interval_ms=0)
        burst_elapsed = max(time.perf_counter() - t0, 1e-9)
        burst_ops = burst_iters / burst_elapsed
        burst_lines = shell_proc.stdin.getvalue().count("\n")

        shell_proc.stdin.seek(0)
        shell_proc.stdin.truncate(0)

        # 3. swipe
        swipe_iters = 500
        t0 = time.perf_counter()
        for _ in range(swipe_iters):
            client.swipe(540, 1600, 540, 600, duration_ms=0, delay_after=0.0)
        swipe_elapsed = max(time.perf_counter() - t0, 1e-9)
        swipe_ops = swipe_iters / swipe_elapsed
        swipe_lines = shell_proc.stdin.getvalue().count("\n")
    finally:
        client.close()

    return [
        (
            "ADBClient.tap_fast (persistent shell)",
            TARGET_ADB_TAP_FAST_OPS,
            tap_ops,
            tap_ops >= TARGET_ADB_TAP_FAST_OPS and tap_lines == tap_iters,
            f"{tap_ops:,.0f} ops/s ({tap_lines} cmds)",
        ),
        (
            "ADBClient.tap_burst (3-tap batch)",
            TARGET_ADB_TAP_BURST_OPS,
            burst_ops,
            burst_ops >= TARGET_ADB_TAP_BURST_OPS and burst_lines == burst_iters * len(coords),
            f"{burst_ops:,.0f} bursts/s ({burst_lines} cmds)",
        ),
        (
            "ADBClient.swipe (persistent shell)",
            TARGET_ADB_SWIPE_OPS,
            swipe_ops,
            swipe_ops >= TARGET_ADB_SWIPE_OPS and swipe_lines == swipe_iters,
            f"{swipe_ops:,.0f} ops/s ({swipe_lines} cmds)",
        ),
    ]


class _SyntheticCatalogSyncer:
    """In-memory catalog syncer providing deterministic cards for BoxScannerTask."""

    def __init__(self, catalog: list[dict[str, Any]]) -> None:
        self._catalog = catalog

    def sync_catalog(
        self,
        force: bool = False,
        include_ssr: bool = False,
        rarities: tuple[int, ...] | None = None,
    ) -> list[dict[str, Any]]:
        _ = (force, include_ssr, rarities)
        return list(self._catalog)


def _bench_box_scanner_tick() -> tuple[str, float, float, float, float, bool]:
    """Benchmarks BoxScanner frame-processing & dedup tick median latency."""
    from tests.harness.fake_adb import FakeADBClient
    from tests.harness.fake_vision_frames import create_synthetic_card_detail_frame

    from dokkan_scouter.automation.scanner import (
        register_card,
        scan_detail_screen,
    )
    from dokkan_scouter.automation.tasks.box_scanner import BoxScannerTask
    from dokkan_scouter.automation.vision import Vision

    vision = Vision(template_loader=lambda _name: None)
    fake_adb = FakeADBClient(screen_size=(1080, 2400))

    synthetic_catalog: list[dict[str, Any]] = [
        {
            "id": 1022631,
            "name": "Super Saiyan Goku",
            "subname": "Miraculous Awakening",
            "title": "Miraculous Awakening",
            "class": "Super",
            "type": "AGL",
            "rarity": 5,
        },
        {
            "id": 1022651,
            "name": "Frieza (Full Power)",
            "subname": "Roar of Resentment",
            "title": "Roar of Resentment",
            "class": "Extreme",
            "type": "AGL",
            "rarity": 5,
        },
    ]

    scanner = BoxScannerTask(
        adb=fake_adb,
        vision=vision,
        config={},
        syncer=_SyntheticCatalogSyncer(synthetic_catalog),
        output_file="",
        log_file="",
        fresh_scan=True,
        ocr_engine=_DeterministicStubOCR(),
    )
    scanner.init_catalog()

    frame_a = create_synthetic_card_detail_frame(
        subname="Miraculous Awakening",
        name="Super Saiyan Goku",
        card_class="SUPER",
        card_element="AGL",
        is_rainbow=True,
        detail_page=3,
        art_seed=1,
    )
    frame_b = create_synthetic_card_detail_frame(
        subname="Miraculous Awakening",
        name="Super Saiyan Goku",
        card_class="SUPER",
        card_element="AGL",
        is_rainbow=True,
        detail_page=3,
        art_seed=2,
    )
    fake_adb.queue_frames([frame_a, frame_b])

    # Warmup
    warm_frame = fake_adb.screencap()
    with vision.frame_context(warm_frame):
        _ = scanner.is_card_details_screen(warm_frame)
        cand, score, is_rainbow, is_eza, pot_pct = scan_detail_screen(scanner, warm_frame)
        register_card(
            scanner.session_ctx,
            cand,
            score=score,
            crop=None,
            swipe_page=0,
            grid_slot=0,
            is_rainbow=is_rainbow,
            is_eza=is_eza,
            potential_percent=pot_pct,
        )

    iterations = 10
    samples_ms: list[float] = []
    dedup_verified = False

    for i in range(iterations):
        frame = frame_a if i % 2 == 0 else frame_b
        fake_adb.set_current_frame(frame)
        t0 = time.perf_counter()
        screen = fake_adb.screencap()
        with vision.frame_context(screen):
            is_details = scanner.is_card_details_screen(screen)
            cand, score, is_rainbow, is_eza, pot_pct = scan_detail_screen(scanner, screen)
            register_card(
                scanner.session_ctx,
                cand,
                score=score,
                crop=None,
                swipe_page=0,
                grid_slot=i % 25,
                is_rainbow=is_rainbow,
                is_eza=is_eza,
                potential_percent=pot_pct,
            )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        samples_ms.append(elapsed_ms)
        if is_details and cand is not None and scanner.session_ctx.is_card_seen(1022631):
            dedup_verified = True

    median_ms = statistics.median(samples_ms)
    passed = median_ms < TARGET_BOX_SCAN_TICK_MS and dedup_verified
    return (
        "BoxScanner frame-processing & dedup tick",
        TARGET_BOX_SCAN_TICK_MS,
        median_ms,
        min(samples_ms),
        max(samples_ms),
        passed,
    )


def run_benchmark() -> int:
    """Executes deterministic ADBClient & BoxScanner hot-path micro-benchmarks."""
    console = Console()
    console.print(
        Panel.fit(
            "[bold cyan]Dokkan-Scouter Hot-Path Micro-Benchmark[/bold cyan]\n"
            "[dim]Measures ADBClient persistent shell throughput & BoxScanner frame/dedup latency[/dim]",
            border_style="cyan",
        )
    )

    adb_results = _bench_adb_hotpath()
    box_label, box_target_ms, box_med_ms, box_min_ms, box_max_ms, box_passed = (
        _bench_box_scanner_tick()
    )

    table = Table(title="Hot-Path Performance Metrics", border_style="blue")
    table.add_column("Benchmark", style="bold white")
    table.add_column("Target Spec", justify="right")
    table.add_column("Measured", justify="right")
    table.add_column("Status", justify="center")

    all_passed = True
    for label, target_ops, _measured_ops, passed, display in adb_results:
        if not passed:
            all_passed = False
        table.add_row(
            label,
            f">= {target_ops:,.0f} ops/s",
            display,
            "[bold green]PASS[/bold green]" if passed else "[bold red]FAIL[/bold red]",
        )

    if not box_passed:
        all_passed = False
    table.add_row(
        box_label,
        f"< {box_target_ms:.1f} ms",
        f"{box_med_ms:.2f} ms [dim](min: {box_min_ms:.2f}ms, max: {box_max_ms:.2f}ms)[/dim]",
        "[bold green]PASS[/bold green]" if box_passed else "[bold red]FAIL[/bold red]",
    )

    console.print(table)

    if all_passed:
        console.print(
            "\n[bold green][PASS] All hot-path performance targets satisfied.[/bold green]\n"
        )
        return 0
    console.print(
        "\n[bold red][FAIL] One or more hot-path performance targets breached.[/bold red]\n"
    )
    return 1


def main() -> None:
    sys.exit(run_benchmark())


if __name__ == "__main__":
    main()
