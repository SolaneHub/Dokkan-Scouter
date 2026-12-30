"""Local HTTP server serving `web/` and exposing the real Python AI solver API."""

from __future__ import annotations

import argparse
import functools
import json
import re
import socketserver
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qs, urlsplit

from dokkan_scouter._version import __version__, __web_version__
from dokkan_scouter.core.bot_engine import BotEngine
from dokkan_scouter.core.system_tools import AppPaths, atomic_write_bytes
from dokkan_scouter.ui.desktop_api import DesktopScouterApi

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol

_DEFAULT_WEB_DIR = Path(__file__).resolve().parents[3] / "web"
_EVENT_ID_RE = re.compile(r"(\d+)")
_SAFE_ASSET_PATH_RE = re.compile(r"^[a-zA-Z0-9_./-]+\.png$")
_ASSET_UPSTREAMS = (
    "https://api.dokkandb.com/assets/",
    "https://enaskhebnjtktdfszdcb.supabase.co/storage/v1/object/public/assets/",
)
_EMPTY_BOX_ERROR_PREFIX = "No scanned or owned cards found."


def _fetch_cached_asset(rel_path: str) -> bytes | None:
    """Returns PNG bytes for an allowlisted DokkanDB asset, cached atomically on disk."""
    cleaned = rel_path.strip().lstrip("/")
    if not cleaned or ".." in cleaned or not _SAFE_ASSET_PATH_RE.match(cleaned):
        return None
    cache_root = Path(AppPaths.get_cache_dir()) / "web_assets"
    cache_file = (cache_root / cleaned).resolve()
    try:
        cache_file.relative_to(cache_root.resolve())
    except ValueError:
        return None
    if cache_file.is_file():
        return cache_file.read_bytes()
    for base_url in _ASSET_UPSTREAMS:
        url = f"{base_url}{cleaned}"
        req = urllib.request.Request(url, headers={"User-Agent": "DokkanScouter/1.0"})  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
                if resp.status == HTTPStatus.OK:
                    data: bytes = resp.read()
                    if data:
                        atomic_write_bytes(cache_file, data)
                        return data
        except (OSError, urllib.error.URLError, TimeoutError):
            continue
    return None


def parse_numeric_id(value: Any, default: int = 0) -> int:
    """Extracts a positive integer ID from raw int or slug (e.g. 'ev_1751_s17510015' -> 17510015)."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value if value > 0 else default
    text = str(value or "").strip()
    if text.isdigit():
        return int(text)
    matches = _EVENT_ID_RE.findall(text)
    return int(matches[-1]) if matches else default


def _get_unreleased_card_ids() -> set[int]:
    """Returns IDs from `catalog_index.json` whose initial release date is still in the future."""
    catalog_path = Path(AppPaths.get_cache_dir()) / "catalog_index.json"
    if not catalog_path.is_file():
        return set()
    try:
        raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return set()
    items: Any = (
        cast("list[Any]", raw)
        if isinstance(raw, list)
        else (cast("dict[str, Any]", raw).get("cards") if isinstance(raw, dict) else None)
    )
    if not isinstance(items, list):
        return set()
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")
    unreleased: set[int] = set()
    for item in cast("list[Any]", items):
        if not isinstance(item, dict):
            continue
        card = cast("dict[str, Any]", item)
        cid = int(card.get("id") or 0)
        release_ts = str(card.get("open_at_card") or card.get("open_at") or "").strip()
        if cid > 0 and release_ts and release_ts[:19] > now_iso:
            unreleased.add(cid)
    return unreleased


def handle_solve_request(api: DesktopScouterApi, payload: dict[str, Any]) -> dict[str, Any]:
    """Executes the real Python `DokkanConstraintSolver` via `DesktopScouterApi.solve_stage`."""
    event_id = parse_numeric_id(payload.get("eventId") or payload.get("event_id"), 0)
    stage_id = parse_numeric_id(payload.get("stageId") or payload.get("stage_id"), 0)
    difficulty = int(payload.get("difficulty") or 5)
    stage_name = str(payload.get("stageName") or payload.get("stage_name") or "Stage 1")
    event_name = str(payload.get("eventName") or payload.get("event_name") or f"Event {event_id}")
    raw_mode = str(payload.get("mode") or "lazy").strip().lower()
    mode = "scanned" if raw_mode in ("box", "scanned") else ("bis" if raw_mode == "bis" else "lazy")
    raw_missions = payload.get("missionIds") or payload.get("mission_ids")
    mission_ids: list[int] | None = None
    if isinstance(raw_missions, list):
        parsed_mids = [
            mid for item in cast("list[Any]", raw_missions) if (mid := parse_numeric_id(item)) > 0
        ]
        mission_ids = parsed_mids or None
    forced_leader_raw = payload.get("forcedLeaderId") or payload.get("forced_leader_id")
    forced_leader_id = parse_numeric_id(forced_leader_raw) or None
    stage_num = int(payload.get("stageNum") or payload.get("stage_num") or 0)
    raw_owned = payload.get("ownedIds")
    if raw_owned is None:
        raw_owned = payload.get("owned_ids")
    owned_ids_override: set[int] | None = None
    if isinstance(raw_owned, list):
        parsed_owned = {
            oid for item in cast("list[Any]", raw_owned) if (oid := parse_numeric_id(item)) > 0
        }
        owned_ids_override = parsed_owned or None
    raw_excluded = payload.get("excludedIds")
    if raw_excluded is None:
        raw_excluded = payload.get("excluded_ids")
    excluded_ids_override: set[int] | None = None
    if isinstance(raw_excluded, list):
        excluded_ids_override = {
            eid for item in cast("list[Any]", raw_excluded) if (eid := parse_numeric_id(item)) > 0
        }
    raw_pot = payload.get("potentialMap") or payload.get("potential_map")
    potential_map_override: dict[int, int] | None = None
    if isinstance(raw_pot, dict):
        potential_map_override = {}
        for k, v in cast("dict[Any, Any]", raw_pot).items():
            cid = parse_numeric_id(k)
            if cid > 0 and isinstance(v, (int, float)):
                potential_map_override[cid] = max(0, min(100, round(float(v))))

    unreleased_ids = _get_unreleased_card_ids()
    if unreleased_ids:
        excluded_ids_override = (excluded_ids_override or set()) | unreleased_ids

    result = api.solve_stage(
        event_id=event_id,
        stage_id=stage_id,
        difficulty=difficulty,
        stage_name=stage_name,
        event_name=event_name,
        mode=mode,
        mission_ids=mission_ids,
        forced_leader_id=forced_leader_id,
        stage_num=stage_num,
        owned_ids_override=owned_ids_override,
        excluded_ids_override=excluded_ids_override,
        potential_map_override=potential_map_override,
    )
    if (
        mode == "scanned"
        and owned_ids_override is None
        and result.get("ok") is False
        and str(result.get("error") or "").startswith(_EMPTY_BOX_ERROR_PREFIX)
    ):
        # Web-only fallback matching web/js/solver_engine.js when no local box exists.
        result = api.solve_stage(
            event_id=event_id,
            stage_id=stage_id,
            difficulty=difficulty,
            stage_name=stage_name,
            event_name=event_name,
            mode="bis",
            mission_ids=mission_ids,
            forced_leader_id=forced_leader_id,
            stage_num=stage_num,
            excluded_ids_override=excluded_ids_override,
            potential_map_override=potential_map_override,
        )
    result["solver_engine"] = "python"
    return result


class ScouterWebHandler(SimpleHTTPRequestHandler):
    """Serves static `web/` assets alongside `/api/health` and `/api/solve`."""

    api: DesktopScouterApi

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def end_headers(self) -> None:
        req_path = urlsplit(self.path).path
        if req_path != "/api/asset" and not req_path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self) -> None:
        parsed_url = urlsplit(self.path)
        if parsed_url.path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "engine": "python-solver",
                    "version": __web_version__,
                    "core_version": __version__,
                    **self.api.catalog_status(),
                },
            )
            return
        if parsed_url.path == "/api/asset":
            qs = parse_qs(parsed_url.query)
            rel_path = str((qs.get("path") or [""])[0])
            data = _fetch_cached_asset(rel_path)
            if data is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Asset not found"})
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed_url.path == "/api/missions":
            qs = parse_qs(parsed_url.query)
            event_id = parse_numeric_id((qs.get("eventId") or qs.get("event_id") or [""])[0], 0)
            event_name = str((qs.get("eventName") or qs.get("event_name") or [""])[0])
            stage_num = parse_numeric_id((qs.get("stageNum") or qs.get("stage_num") or ["0"])[0], 0)
            try:
                data = self.api.get_stage_missions(
                    event_id=event_id, event_name=event_name, stage_num=stage_num
                )
                self._send_json(HTTPStatus.OK, {"ok": True, **data})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
            return
        super().do_GET()

    def do_POST(self) -> None:
        route = self.path.split("?", 1)[0]
        if route != "/api/solve":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Unknown route: {route}"})
            return

        try:
            length = int(self.headers.get("Content-Length") or "0")
            raw_body = self.rfile.read(max(0, length))
            parsed: Any = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            if not isinstance(parsed, dict):
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON object expected."}
                )
                return
            result = handle_solve_request(self.api, cast("dict[str, Any]", parsed))
            self._send_json(HTTPStatus.OK, result)
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})


def _start_background_warmup(api: DesktopScouterApi) -> threading.Thread:
    """Starts a daemon thread to warm the solver catalog cache without blocking HTTP bind."""

    def _run() -> None:
        t0 = time.monotonic()
        try:
            count = api.warm_catalog_cache()
        except Exception as exc:
            print(f"[warmup] Catalog cache warmup failed: {exc}", flush=True)
        else:
            print(
                f"[warmup] Ready: {count} cards cached in {time.monotonic() - t0:.2f}s",
                flush=True,
            )

    thread = threading.Thread(target=_run, name="solver-cache-warmup", daemon=True)
    thread.start()
    return thread


class _ScouterHTTPServer(ThreadingHTTPServer):
    """HTTP server with a larger listen backlog to handle ES module cold-load bursts."""

    request_queue_size = 64
    allow_reuse_address = True

    def server_bind(self) -> None:
        """Bind socket without slow reverse-DNS (`socket.getfqdn`) lookup on loopback/macOS."""
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


def create_web_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    web_dir: Path | None = None,
    engine: BotEngineProtocol | None = None,
    prewarm: bool = False,
) -> ThreadingHTTPServer:
    """Creates a configured `ThreadingHTTPServer` bound to `DesktopScouterApi`."""
    resolved_dir = (web_dir or _DEFAULT_WEB_DIR).resolve()
    active_engine = engine if engine is not None else BotEngine()
    api = DesktopScouterApi(active_engine)

    class _BoundHandler(ScouterWebHandler):
        pass

    _BoundHandler.api = api
    handler_factory = functools.partial(_BoundHandler, directory=str(resolved_dir))
    server = _ScouterHTTPServer((host, port), handler_factory)
    if prewarm:
        _start_background_warmup(api)
    return server


def warm_cache_cli(engine: BotEngineProtocol | None = None) -> int:
    """Pre-warms the disk catalog cache for build-time deployments (e.g. Render Build Command)."""
    cache_dir = AppPaths.get_cache_dir()
    print(f"[warm-cache] Target cache dir: {cache_dir}", flush=True)
    t0 = time.monotonic()
    active_engine = engine if engine is not None else BotEngine()
    api = DesktopScouterApi(active_engine)
    try:
        count = api.warm_catalog_cache()
    except Exception as exc:
        print(f"[warm-cache] Warning: failed to warm cache ({exc}); continuing build.", flush=True)
        return 0
    print(
        f"[warm-cache] Done: {count} cards cached in {time.monotonic() - t0:.2f}s",
        flush=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve the Dokkan Scouter web app backed by the real Python AI solver."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--web-dir", type=Path, default=_DEFAULT_WEB_DIR)
    parser.add_argument(
        "--warm-cache",
        action="store_true",
        help="Populate the solver disk cache and exit (for build-time pre-warming).",
    )
    args = parser.parse_args(argv)

    if args.warm_cache:
        return warm_cache_cli()

    server = create_web_server(host=args.host, port=args.port, web_dir=args.web_dir, prewarm=True)
    print(f"Dokkan Scouter Web + Python AI Solver on http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
