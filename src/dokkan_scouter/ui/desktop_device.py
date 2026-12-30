"""Device connection, ADB, scrcpy, and diagnostics operations for DesktopScouterApi."""

from __future__ import annotations

import base64
import contextlib
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from dokkan_scouter import __version__
from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.ui.desktop_queue import (
    QueueManager,
    normalize_doctor_report,
    run_adb_quick_action,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from dokkan_scouter.core.bot_engine import BotEngineProtocol


@dataclass(slots=True)
class DesktopDeviceService:
    """Cohesive device, ADB, scrcpy, and diagnostics handler for the desktop bridge."""

    engine: BotEngineProtocol
    queue: QueueManager
    base_dir_provider: Callable[[], str] = AppPaths.get_base_dir
    version: str = __version__

    def connect_device(self, serial: str | None = None) -> dict[str, Any]:
        """Connects to an ADB device and returns updated device list."""
        try:
            connected = self.engine.connect(serial=serial or None)
            return {"ok": True, "serial": connected, "devices": self.engine.list_devices()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": []}

    def connect_usb(self) -> dict[str, Any]:
        """Connects directly to an authorized USB-attached Android device via cable."""
        try:
            connected = self.engine.adb.connect_usb()
            return {"ok": True, "serial": connected, "devices": self.engine.list_devices()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": []}

    def toggle_scrcpy(
        self, enable: bool = True, video_profile: str | None = None
    ) -> dict[str, Any]:
        """Starts or stops scrcpy screen mirroring."""
        try:
            if enable:
                safety_cfg = cast("dict[str, Any]", self.queue.get_safety_config()["config"])
                profile = (
                    str(video_profile).strip()
                    if video_profile is not None and str(video_profile).strip()
                    else str(safety_cfg.get("video_profile", "60fps_8m"))
                )
                ok = self.engine.start_scrcpy(video_profile=profile)
            else:
                self.engine.stop_scrcpy()
                ok = True
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": ok}

    def diagnose_environment(self) -> dict[str, Any]:
        """Runs Doctor environment diagnostics and normalizes flat UI keys."""
        try:
            raw_report = normalize_doctor_report(dict(self.engine.diagnose_environment() or {}))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "report": raw_report}

    def inspect_screen_state(self) -> dict[str, Any]:
        """Captures one ADB frame and detects current GameState."""
        try:
            st = self.engine.inspect_current_state()
            return {"ok": True, "state": getattr(st, "value", str(st))}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def build_wireless_qr(self) -> dict[str, Any]:
        """Generates a Wireless Debugging QR payload, vector SVG data URI, and terminal art."""
        try:
            svc, pwd, payload = self.engine.adb.build_wireless_qr_payload()
            qr_text = self.engine.adb.render_qr_terminal(payload)
            qr_svg_fn = getattr(self.engine.adb, "render_qr_svg_data_uri", None)
            qr_svg = str(qr_svg_fn(payload)) if callable(qr_svg_fn) else ""
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {
                "ok": True,
                "service_name": svc,
                "password": pwd,
                "qr_text": qr_text,
                "qr_svg": qr_svg,
            }

    def get_device_telemetry(self) -> dict[str, Any]:
        """Queries live Android resolution, OS version, latency, and persistent shell health."""
        try:
            fn = getattr(self.engine.adb, "get_device_telemetry", None)
            data = cast("dict[str, Any]", fn()) if callable(fn) else {}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "telemetry": {}}
        else:
            return {"ok": True, "telemetry": data}

    def adb_quick_action(self, action: str) -> dict[str, Any]:
        """Executes a quick ADB diagnostic command: restart_adb, wake_screen, tap_center, save_snapshot."""
        return run_adb_quick_action(
            action,
            self.engine.adb,
            self.base_dir_provider(),
            self.engine.save_screenshot_to_file,
        )

    def pair_wireless(self, host_port: str, pairing_code: str) -> dict[str, Any]:
        """Pairs an Android device via Wireless Debugging host:port and 6-digit code."""
        hp = str(host_port or "").strip()
        code = str(pairing_code or "").strip()
        host, sep, port = hp.rpartition(":")
        if (
            not hp
            or not sep
            or not host.strip()
            or not port.isdigit()
            or not (1 <= int(port) <= 65535)
        ):
            return {"ok": False, "error": "host_port must be in host:port format."}
        if not code or not code.isdigit() or len(code) != 6:
            return {"ok": False, "error": "pairing_code must be a 6-digit numeric code."}
        try:
            msg = self.engine.adb.pair_wireless(hp, code)
            serial = self.engine.connect()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {
                "ok": True,
                "message": str(msg),
                "serial": serial,
                "devices": self.engine.list_devices(),
            }

    def complete_wireless_qr(self, service_name: str, password: str) -> dict[str, Any]:
        """Waits for QR pairing confirmation and connects to the device."""
        try:
            msg = self.engine.adb.pair_wireless_qr(service_name, password)
            serial = self.engine.connect()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {
                "ok": True,
                "message": str(msg),
                "serial": serial,
                "devices": self.engine.list_devices(),
            }

    def enable_wifi_adb(self) -> dict[str, Any]:
        """Switches a USB-connected ADB device to TCP/IP Wi-Fi mode."""
        try:
            serial = self.engine.adb.enable_wifi_from_usb()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "serial": serial, "devices": self.engine.list_devices()}

    def capture_screenshot(self) -> dict[str, Any]:
        """Captures an ADB frame via BotEngine and returns a PNG data URL."""
        shot_path = os.path.join(self.base_dir_provider(), "_desktop_shot.png")
        try:
            self.engine.save_screenshot_to_file(shot_path)
            with open(shot_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        else:
            return {"ok": True, "data_url": f"data:image/png;base64,{encoded}"}
        finally:
            if os.path.exists(shot_path):
                with contextlib.suppress(OSError):
                    os.unlink(shot_path)

    def export_diagnostics_bundle(self) -> dict[str, Any]:
        """Return JSON-serializable bundle of environment, telemetry, and safety config."""
        return self.queue.build_diagnostics_bundle(
            version=self.version,
            environment=self.diagnose_environment(),
            telemetry=self.get_device_telemetry(),
        )
