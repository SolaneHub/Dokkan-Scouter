from __future__ import annotations

import argparse
import contextlib
import sys
from typing import Any

if sys.platform == "win32":
    with contextlib.suppress(Exception):
        for _stream in (sys.stdout, sys.stderr):
            _reconfigure: Any = getattr(_stream, "reconfigure", None)
            if callable(_reconfigure):
                _reconfigure(encoding="utf-8", errors="replace")

from dokkan_scouter import __version__
from dokkan_scouter.core.bot_engine import BotEngine
from dokkan_scouter.core.system_tools import SingleInstanceMutex


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dokkan-scouter",
        description="Dokkan-Scouter: Desktop Studio & Local Web Server for DBZ Dokkan Battle",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="config/settings.yaml",
        help="Path to YAML configuration file",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        default=False,
        help="Launch the local HTTP web server backed by the Python AI solver",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Bind host for --web mode",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Bind port for --web mode",
    )
    parser.add_argument(
        "--version",
        "-v",
        action="version",
        version=f"Dokkan-Scouter v{__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.web:
        from dokkan_scouter.ui.web_server import main as web_main

        web_argv: list[str] = []
        if args.host is not None:
            web_argv.extend(["--host", args.host])
        if args.port is not None:
            web_argv.extend(["--port", str(args.port)])
        raise SystemExit(web_main(web_argv))

    engine = BotEngine(config_path=args.config)

    mutex = SingleInstanceMutex()
    if not mutex.acquire():
        print("[Warning] Another instance of Dokkan-Scouter appears to be running.")
        print("Continuing with existing process mutex...")

    try:
        from dokkan_scouter.ui.desktop_app import launch_desktop_app

        launch_desktop_app(engine)
    finally:
        mutex.release()


if __name__ == "__main__":
    main()
