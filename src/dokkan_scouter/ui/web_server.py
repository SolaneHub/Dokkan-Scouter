"""Local HTTP server serving `web/` and exposing the real Python AI solver API."""

from __future__ import annotations

import argparse
import functools
import json
import re
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qs, urlsplit

from dokkan_scouter._version import __version__, __web_version__
from dokkan_scouter.core.bot_engine import BotEngine
from dokkan_scouter.ui.desktop_api import DesktopScouterApi

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol

_DEFAULT_WEB_DIR = Path(__file__).resolve().parents[3] / "web"
_EVENT_ID_RE = re.compile(r"(\d+)")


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
        owned_ids_override = {
            oid for item in cast("list[Any]", raw_owned) if (oid := parse_numeric_id(item)) > 0
        }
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
                },
            )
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


def create_web_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    web_dir: Path | None = None,
    engine: BotEngineProtocol | None = None,
) -> ThreadingHTTPServer:
    """Creates a configured `ThreadingHTTPServer` bound to `DesktopScouterApi`."""
    resolved_dir = (web_dir or _DEFAULT_WEB_DIR).resolve()
    active_engine = engine if engine is not None else BotEngine()
    api = DesktopScouterApi(active_engine)

    class _BoundHandler(ScouterWebHandler):
        pass

    _BoundHandler.api = api
    handler_factory = functools.partial(_BoundHandler, directory=str(resolved_dir))
    return ThreadingHTTPServer((host, port), handler_factory)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve the Dokkan Scouter web app backed by the real Python AI solver."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--web-dir", type=Path, default=_DEFAULT_WEB_DIR)
    args = parser.parse_args(argv)

    server = create_web_server(host=args.host, port=args.port, web_dir=args.web_dir)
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
