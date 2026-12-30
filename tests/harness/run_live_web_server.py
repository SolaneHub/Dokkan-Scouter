"""CLI runner exposing an ephemeral live web server for Node E2E tests."""

from __future__ import annotations

import json
import signal
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from tests.harness.fake_desktop_engine import FakeDesktopEngine  # noqa: E402
from tests.harness.live_web_server import live_web_server  # noqa: E402

if TYPE_CHECKING:
    from types import FrameType


def main() -> int:
    """Starts `live_web_server(engine=FakeDesktopEngine())` until SIGTERM or stdin EOF."""
    stop_event = threading.Event()

    def _handle_stop(_signum: int, _frame: FrameType | None) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    def _watch_stdin() -> None:
        try:
            sys.stdin.read()
        except OSError:
            pass
        finally:
            stop_event.set()

    watcher = threading.Thread(target=_watch_stdin, name="stdin-eof-watcher", daemon=True)
    watcher.start()

    with live_web_server(engine=FakeDesktopEngine()) as server:
        print(
            json.dumps({"url": server.base_url, "port": server.port}),
            flush=True,
        )
        stop_event.wait()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
