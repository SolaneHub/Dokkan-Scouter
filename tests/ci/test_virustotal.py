"""Tests for VirusTotal report fetching and hashing utilities."""

from __future__ import annotations

import email.message
import hashlib
import io
import json
import sys
import urllib.error
from typing import TYPE_CHECKING, Any, Self

import pytest
from virustotal_scan import (
    RateLimiter,
    check_file_report,
    compute_sha256,
    main,
    poll_analysis,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.ci


class _FakeHTTPResponse:
    """Minimal HTTP boundary returning real status codes, headers, and JSON bytes."""

    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self.headers = {"Content-Type": "application/json"}
        self._raw = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _http_error(code: int, body: dict[str, Any]) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="https://www.virustotal.com",
        code=code,
        msg="Error",
        hdrs=email.message.Message(),
        fp=io.BytesIO(json.dumps(body).encode("utf-8")),
    )


def _install_vt_http(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[_FakeHTTPResponse | Exception],
) -> None:
    queue = list(responses)

    def _fake_urlopen(_req: object, **_kwargs: object) -> _FakeHTTPResponse:
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)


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

    _install_vt_http(
        monkeypatch,
        [
            _FakeHTTPResponse(
                200,
                {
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
            _http_error(404, {"error": {"code": "NotFoundError"}}),
        ],
    )

    found, stats, ratio = check_file_report(expected_hash, "fake_key", limiter)
    assert found is True
    assert stats is not None
    assert ratio == "67/68 Clean"

    found_miss, stats_miss, ratio_miss = check_file_report(expected_hash, "fake_key", limiter)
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
    stats_body: dict[str, int],
    expected_positives: int,
    expected_total: int,
) -> None:
    test_file, _ = test_artifact
    report_file = tmp_path / "report.json"

    _install_vt_http(
        monkeypatch,
        [
            _FakeHTTPResponse(
                200,
                {"data": {"attributes": {"last_analysis_stats": stats_body}}},
            )
        ],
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

    def _noop_summary(_text: str) -> None:
        return None

    def _noop_output(_k: str, _v: str) -> None:
        return None

    monkeypatch.setattr("virustotal_scan.append_step_summary", _noop_summary)
    monkeypatch.setattr("virustotal_scan.set_github_output", _noop_output)

    assert main() == 0
    data = json.loads(report_file.read_text(encoding="utf-8"))
    file_info = data["files"][test_file.name]
    assert file_info["positives"] == expected_positives
    assert file_info["total"] == expected_total
    assert file_info["status"] == "CACHED"


def test_main_report_generation_no_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_artifact: tuple[Path, str]
) -> None:
    monkeypatch.delenv("VT_API_KEY", raising=False)
    test_file, _ = test_artifact
    report_file = tmp_path / "report_no_key.json"

    def _noop_summary(_text: str) -> None:
        return None

    def _noop_output(_k: str, _v: str) -> None:
        return None

    monkeypatch.setattr(
        sys,
        "argv",
        ["virustotal_scan.py", str(test_file), "--output-report", str(report_file)],
    )
    monkeypatch.setattr("virustotal_scan.append_step_summary", _noop_summary)
    monkeypatch.setattr("virustotal_scan.set_github_output", _noop_output)

    assert main() == 0
    data = json.loads(report_file.read_text(encoding="utf-8"))
    file_info = data["files"][test_file.name]
    assert file_info["positives"] == 0
    assert file_info["total"] == 0
    assert "NO API KEY" in file_info["status"]


def test_rate_limiter_min_interval_property() -> None:
    limiter = RateLimiter(requests_per_minute=4.0)
    assert limiter.min_interval == 15.0

    limiter_disabled = RateLimiter(requests_per_minute=0.0)
    assert limiter_disabled.min_interval == 0.0

    limiter.min_interval = 20.0
    assert limiter.interval == 20.0
    assert limiter.min_interval == 20.0


def test_poll_analysis_completed_and_queued_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    current_time = 100.0
    sleeps: list[float] = []

    def _fake_time() -> float:
        return current_time

    def _fake_sleep(secs: float) -> None:
        nonlocal current_time
        sleeps.append(secs)
        current_time += secs

    monkeypatch.setattr("time.time", _fake_time)
    monkeypatch.setattr("time.sleep", _fake_sleep)

    _install_vt_http(
        monkeypatch,
        [
            _FakeHTTPResponse(
                200,
                {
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
            _FakeHTTPResponse(200, {"data": {"attributes": {"status": "queued"}}}),
            _FakeHTTPResponse(
                200,
                {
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
            _FakeHTTPResponse(200, {"data": {"attributes": {"status": "in-progress"}}}),
            _FakeHTTPResponse(
                200,
                {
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

    found, stats, ratio = poll_analysis(
        "id_123", "fake_key", timeout=30, rate_limiter=RateLimiter(requests_per_minute=4.0)
    )
    assert found is True
    assert stats is not None
    assert ratio == "70/70 Clean"
    assert sleeps == []

    # Disabled limiter enforces minimum 5.0s wait
    found, stats, ratio = poll_analysis(
        "id_123", "fake_key", timeout=30, rate_limiter=RateLimiter(requests_per_minute=0.0)
    )
    assert found is True
    assert ratio == "50/50 Clean"
    assert sleeps == [5.0]

    # 2 req/min => min_interval 30.0s > 5.0s
    sleeps.clear()
    found, stats, ratio = poll_analysis(
        "id_123", "fake_key", timeout=60, rate_limiter=RateLimiter(requests_per_minute=2.0)
    )
    assert found is True
    assert ratio == "10/10 Clean"
    assert sleeps == [30.0]


def test_poll_analysis_timeout_and_non_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    current_time = 100.0
    sleeps: list[float] = []

    def _fake_time() -> float:
        return current_time

    def _fake_sleep(secs: float) -> None:
        nonlocal current_time
        sleeps.append(secs)
        current_time += secs

    monkeypatch.setattr("time.time", _fake_time)
    monkeypatch.setattr("time.sleep", _fake_sleep)
    _install_vt_http(
        monkeypatch,
        [_FakeHTTPResponse(200, {"data": {"attributes": {"status": "queued"}}}) for _ in range(5)],
    )

    found, stats, ratio = poll_analysis(
        "id_123", "fake_key", timeout=12, rate_limiter=RateLimiter(requests_per_minute=0.0)
    )
    assert found is False
    assert stats is None
    assert ratio is None
    assert len(sleeps) >= 2
    assert all(s >= 5.0 for s in sleeps)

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
