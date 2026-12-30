"""Tests for VirusTotal report fetching and hashing utilities."""

from __future__ import annotations

import hashlib
import json
import sys
from typing import TYPE_CHECKING

import pytest
from tests.harness.fake_clock import VirtualClock
from tests.harness.fake_http import FakeHTTPResponse, FakeHTTPTransport
from virustotal_scan import (
    RateLimiter,
    check_file_report,
    compute_sha256,
    main,
    poll_analysis,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.ci


class _RecordingClock(VirtualClock):
    """VirtualClock subclass that records individual sleep durations."""

    def __init__(self, initial_time: float = 100.0) -> None:
        super().__init__(initial_time=initial_time)
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        super().sleep(seconds)


@pytest.fixture
def vt_clock() -> Iterator[_RecordingClock]:
    with _RecordingClock(initial_time=100.0) as clock:
        yield clock


@pytest.fixture
def github_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    output_file = tmp_path / "github_output.txt"
    summary_file = tmp_path / "github_summary.md"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))
    return output_file, summary_file


@pytest.fixture
def test_artifact(tmp_path: Path) -> tuple[Path, str]:
    test_file = tmp_path / "test_artifact.bin"
    payload = b"test binary content for virustotal scan"
    test_file.write_bytes(payload)
    expected_hash = hashlib.sha256(payload).hexdigest()
    return test_file, expected_hash


def test_compute_sha256(test_artifact: tuple[Path, str]) -> None:
    test_file, expected_hash = test_artifact
    assert compute_sha256(test_file) == expected_hash


def test_check_file_report_hit_and_miss(
    monkeypatch: pytest.MonkeyPatch,
    test_artifact: tuple[Path, str],
) -> None:
    _, expected_hash = test_artifact
    limiter = RateLimiter(requests_per_minute=0)

    transport = FakeHTTPTransport().add_sequence(
        "virustotal.com/api/v3/files/",
        [
            FakeHTTPResponse(
                200,
                json_data={
                    "data": {
                        "attributes": {
                            "last_analysis_stats": {
                                "harmless": 0,
                                "malicious": 1,
                                "suspicious": 0,
                                "undetected": 67,
                                "timeout": 0,
                            }
                        }
                    }
                },
            ),
            FakeHTTPResponse(404, json_data={"error": {"code": "NotFoundError"}}),
        ],
    )

    with transport.patch_urlopen(monkeypatch):
        found, stats, ratio = check_file_report(expected_hash, "fake_key", limiter)
        found_miss, stats_miss, ratio_miss = check_file_report(expected_hash, "fake_key", limiter)

    assert found is True
    assert stats is not None
    assert ratio == "67/68 Clean"

    assert found_miss is False
    assert stats_miss is None
    assert ratio_miss is None


@pytest.mark.parametrize(
    ("stats_body", "expected_positives", "expected_total"),
    [
        ({"harmless": 0, "undetected": 71, "malicious": 1, "suspicious": 0}, 1, 72),
        ({"harmless": 0, "undetected": 72, "malicious": 0, "suspicious": 0}, 0, 72),
    ],
)
def test_main_report_generation_cached(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    test_artifact: tuple[Path, str],
    github_env: tuple[Path, Path],
    stats_body: dict[str, int],
    expected_positives: int,
    expected_total: int,
) -> None:
    test_file, _ = test_artifact
    report_file = tmp_path / "report.json"
    output_file, summary_file = github_env

    transport = FakeHTTPTransport().add_route(
        "virustotal.com/api/v3/files/",
        FakeHTTPResponse(
            200,
            json_data={"data": {"attributes": {"last_analysis_stats": stats_body}}},
        ),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "virustotal_scan.py",
            str(test_file),
            "--api-key",
            "dummy_key",
            "--output-report",
            str(report_file),
        ],
    )

    with transport.patch_urlopen(monkeypatch):
        assert main() == 0

    data = json.loads(report_file.read_text(encoding="utf-8"))
    file_info = data["files"][test_file.name]
    assert file_info["positives"] == expected_positives
    assert file_info["total"] == expected_total
    assert file_info["status"] == "CACHED"
    assert output_file.exists()
    assert summary_file.exists()


def test_main_report_generation_no_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    test_artifact: tuple[Path, str],
    github_env: tuple[Path, Path],
) -> None:
    monkeypatch.delenv("VT_API_KEY", raising=False)
    test_file, _ = test_artifact
    report_file = tmp_path / "report_no_key.json"
    output_file, summary_file = github_env

    monkeypatch.setattr(
        sys,
        "argv",
        ["virustotal_scan.py", str(test_file), "--output-report", str(report_file)],
    )

    assert main() == 0
    data = json.loads(report_file.read_text(encoding="utf-8"))
    file_info = data["files"][test_file.name]
    assert file_info["positives"] == 0
    assert file_info["total"] == 0
    assert "NO API KEY" in file_info["status"]
    assert output_file.exists()
    assert summary_file.exists()


def test_rate_limiter_min_interval_property() -> None:
    limiter = RateLimiter(requests_per_minute=4.0)
    assert limiter.min_interval == 15.0

    limiter_disabled = RateLimiter(requests_per_minute=0.0)
    assert limiter_disabled.min_interval == 0.0

    limiter.min_interval = 20.0
    assert limiter.interval == 20.0
    assert limiter.min_interval == 20.0


def test_poll_analysis_completed_and_queued_waits(
    monkeypatch: pytest.MonkeyPatch,
    vt_clock: _RecordingClock,
) -> None:
    transport = FakeHTTPTransport().add_sequence(
        "virustotal.com/api/v3/analyses/",
        [
            FakeHTTPResponse(
                200,
                json_data={
                    "data": {
                        "attributes": {
                            "status": "completed",
                            "stats": {
                                "harmless": 65,
                                "undetected": 5,
                                "malicious": 0,
                                "suspicious": 0,
                            },
                        }
                    }
                },
            ),
            FakeHTTPResponse(200, json_data={"data": {"attributes": {"status": "queued"}}}),
            FakeHTTPResponse(
                200,
                json_data={
                    "data": {
                        "attributes": {
                            "status": "completed",
                            "stats": {
                                "harmless": 50,
                                "undetected": 0,
                                "malicious": 0,
                                "suspicious": 0,
                            },
                        }
                    }
                },
            ),
            FakeHTTPResponse(200, json_data={"data": {"attributes": {"status": "in-progress"}}}),
            FakeHTTPResponse(
                200,
                json_data={
                    "data": {
                        "attributes": {
                            "status": "completed",
                            "stats": {
                                "harmless": 10,
                                "undetected": 0,
                                "malicious": 0,
                                "suspicious": 0,
                            },
                        }
                    }
                },
            ),
        ],
    )

    with transport.patch_urlopen(monkeypatch):
        found, stats, ratio = poll_analysis(
            "id_123", "fake_key", timeout=30, rate_limiter=RateLimiter(requests_per_minute=4.0)
        )
        assert found is True
        assert stats is not None
        assert ratio == "70/70 Clean"
        assert vt_clock.sleeps == []

        # Disabled limiter enforces minimum 5.0s wait
        found, stats, ratio = poll_analysis(
            "id_123", "fake_key", timeout=30, rate_limiter=RateLimiter(requests_per_minute=0.0)
        )
        assert found is True
        assert ratio == "50/50 Clean"
        assert vt_clock.sleeps == [5.0]

        # 2 req/min => min_interval 30.0s > 5.0s
        vt_clock.sleeps.clear()
        found, stats, ratio = poll_analysis(
            "id_123", "fake_key", timeout=60, rate_limiter=RateLimiter(requests_per_minute=2.0)
        )
        assert found is True
        assert ratio == "10/10 Clean"
        assert vt_clock.sleeps == [30.0]


def test_poll_analysis_timeout_and_non_positive(
    monkeypatch: pytest.MonkeyPatch,
    vt_clock: _RecordingClock,
) -> None:
    transport = FakeHTTPTransport().add_sequence(
        "virustotal.com/api/v3/analyses/",
        [
            FakeHTTPResponse(200, json_data={"data": {"attributes": {"status": "queued"}}})
            for _ in range(5)
        ],
    )

    with transport.patch_urlopen(monkeypatch):
        found, stats, ratio = poll_analysis(
            "id_123", "fake_key", timeout=12, rate_limiter=RateLimiter(requests_per_minute=0.0)
        )
        assert found is False
        assert stats is None
        assert ratio is None
        assert len(vt_clock.sleeps) >= 2
        assert all(s >= 5.0 for s in vt_clock.sleeps)

        for bad_timeout in (0, -10):
            f_bad, s_bad, r_bad = poll_analysis(
                "id_123",
                "fake_key",
                timeout=bad_timeout,
                rate_limiter=RateLimiter(requests_per_minute=4.0),
            )
            assert f_bad is False
            assert s_bad is None
            assert r_bad is None
