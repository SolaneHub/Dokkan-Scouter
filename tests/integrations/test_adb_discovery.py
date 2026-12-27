from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from tests.harness.fake_adb import FakeADBRunner
from tests.harness.fake_clock import VirtualClock

from dokkan_scouter.core.system_tools import AppPaths
from dokkan_scouter.integrations import adb_discovery
from dokkan_scouter.integrations.adb_client import ADBClient

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def adb_runner() -> FakeADBRunner:
    return FakeADBRunner()


@pytest.fixture(autouse=True)
def isolated_app_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(AppPaths, "get_base_dir", lambda: str(tmp_path))
    return tmp_path


class TestADBDevicesParsing:
    """Tests parsing of `adb devices -l` output and serial classification."""

    def test_parse_devices_output_handles_multiple_states_and_malformed_lines(
        self, adb_runner: FakeADBRunner
    ) -> None:
        raw = (
            "List of devices attached\n"
            "\n"
            "R5CT123456A            device usb:1-1 product:husky model:Pixel_8_Pro device:husky\n"
            "emulator-5554          device product:sdk_gphone64_arm64 model:sdk_gphone64_arm64\n"
            "192.168.1.44:37891     offline transport_id:4\n"
            "ABCD9999               unauthorized\n"
            "single_token_garbage\n"
        )
        adb_runner.set_run_outputs(raw)
        devices = adb_runner.make_client().list_devices()
        assert devices == [
            {"serial": "R5CT123456A", "status": "device", "model": "Pixel_8_Pro"},
            {"serial": "emulator-5554", "status": "device", "model": "sdk_gphone64_arm64"},
            {"serial": "192.168.1.44:37891", "status": "offline", "model": "Unknown"},
            {"serial": "ABCD9999", "status": "unauthorized", "model": "Unknown"},
        ]
        assert adb_runner.run_cmds == [["adb", "devices", "-l"]]

    def test_parse_devices_output_empty_or_header_only(self, adb_runner: FakeADBRunner) -> None:
        adb_runner.set_run_outputs("", "List of devices attached\n\n")
        client = adb_runner.make_client()
        assert client.list_devices() == []
        assert client.list_devices() == []

    def test_is_usb_serial_and_connect_usb_flows(self, adb_runner: FakeADBRunner) -> None:
        assert adb_discovery.is_usb_serial("R5CT123456A") is True
        assert adb_discovery.is_usb_serial("emulator-5554") is False
        assert adb_discovery.is_usb_serial("127.0.0.1:5555") is False
        assert adb_discovery.is_usb_serial("192.168.1.44:37891") is False
        assert adb_discovery.is_usb_serial("adb-RZCT._adb-tls-connect._tcp") is False
        assert adb_discovery.is_usb_serial("") is False

        # Authorized USB device connects directly (ignoring wireless/emulator entries)
        adb_runner.set_run_outputs(
            "List of devices attached\n"
            "192.168.1.44:37891 device model:SM_A536B\n"
            "R5CT123456A device usb:1-1 model:Pixel_8_Pro\n",
            "Physical size: 1080x2400\n",
        )
        client = adb_runner.make_client()
        assert client.connect_usb() == "R5CT123456A"
        assert client.serial == "R5CT123456A"
        assert client.get_screen_size() == (1080, 2400)
        assert adb_runner.run_cmds == [
            ["adb", "devices", "-l"],
            ["adb", "-s", "R5CT123456A", "shell", "wm", "size"],
        ]

        # Unauthorized USB device reports actionable error
        unauth_runner = FakeADBRunner()
        unauth_runner.set_run_outputs(
            "List of devices attached\nR5CT123456A unauthorized usb:1-1\n"
        )
        with pytest.raises(RuntimeError, match="unauthorized"):
            unauth_runner.make_client().connect_usb()

        # No USB device (only wireless) reports clear error
        no_usb_runner = FakeADBRunner()
        no_usb_runner.set_run_outputs(
            "List of devices attached\n192.168.1.44:37891 device model:SM_A536B\n"
        )
        with pytest.raises(RuntimeError, match="No USB Android device"):
            no_usb_runner.make_client().connect_usb()

    def test_auto_connect_prefers_usb_over_wireless_and_emulator(
        self, adb_runner: FakeADBRunner
    ) -> None:
        adb_runner.set_run_outputs(
            "List of devices attached\n"
            "emulator-5554 device model:Emulator\n"
            "192.168.1.44:37891 device model:SM_A536B\n"
            "R5CT123456A device usb:1-1 model:Pixel_8_Pro\n",
            "Physical size: 1080x2400\n",
        )
        client = adb_runner.make_client()
        assert client.auto_connect() == "R5CT123456A"
        assert client.serial == "R5CT123456A"

    def test_serial_classification_helpers(self) -> None:
        assert adb_discovery.is_emulator_serial("emulator-5554") is True
        assert adb_discovery.is_emulator_serial("127.0.0.1:5555") is True
        assert adb_discovery.is_emulator_serial("localhost:7555") is True
        assert adb_discovery.is_emulator_serial("192.168.1.20:5555") is False

        assert adb_discovery.is_wireless_serial("192.168.1.20:38123") is True
        assert adb_discovery.is_wireless_serial("adb-XYZ._adb-tls-connect._tcp") is True
        assert adb_discovery.is_wireless_serial("127.0.0.1:5555") is False
        assert adb_discovery.is_wireless_serial("R5CT123456A") is False


class TestEmulatorAndMDNSDiscovery:
    """Tests mDNS parsing, wireless probing, and emulator port auto-discovery."""

    def test_parse_mdns_services_entries_filters_service_type_and_deduplicates(self) -> None:
        mdns_out = (
            "List of discovered mdns services\n"
            "adb-R5CT-123\t_adb-tls-connect._tcp\t192.168.1.50:41234\n"
            "adb-R5CT-dup\t_adb-tls-connect._tcp\t192.168.1.50:41234\n"
            "studio-pair\t_adb-tls-pairing._tcp\t192.168.1.50:39999\n"
            "other\t_http._tcp\t192.168.1.50:80\n"
        )
        connect_eps = adb_discovery.parse_mdns_services_output(mdns_out)
        assert connect_eps == ["192.168.1.50:41234"]

        pairing_entries = adb_discovery.parse_mdns_services_entries(
            mdns_out, service_type="_adb-tls-pairing._tcp"
        )
        assert pairing_entries == [("studio-pair", "192.168.1.50:39999")]

    def test_probe_and_connect_wireless_via_mdns_and_persists_cache(self) -> None:
        commands: list[list[str]] = []

        def fake_run_cmd(args: list[str], timeout: int = 15) -> str:
            _ = timeout
            commands.append(args)
            if args == ["mdns", "services"]:
                return "phone1\t_adb-tls-connect._tcp\t192.168.1.88:40111\n"
            if args == ["connect", "192.168.1.88:40111"]:
                return "connected to 192.168.1.88:40111"
            return ""

        connected = adb_discovery.probe_and_connect_wireless(
            fake_run_cmd, device_id="HW123", bonjour_fn=list
        )
        assert connected == ["192.168.1.88:40111"]
        assert commands == [
            ["mdns", "services"],
            ["connect", "192.168.1.88:40111"],
        ]
        cached = adb_discovery.load_wireless_cache()
        assert len(cached) == 1
        assert cached[0]["ip"] == "192.168.1.88"
        assert cached[0]["port"] == 40111
        assert cached[0]["device_id"] == "HW123"

    def test_probe_and_connect_wireless_falls_back_to_cached_ip_tcp_probe(self) -> None:
        adb_discovery.save_wireless_endpoint("192.168.1.99:45678", device_id="DEV99")
        open_ports = {("192.168.1.99", 45678)}

        def fake_run_cmd(args: list[str], timeout: int = 15) -> str:
            _ = timeout
            if args == ["mdns", "services"]:
                return "List of discovered mdns services\n"
            if args == ["connect", "192.168.1.99:45678"]:
                return "connected to 192.168.1.99:45678"
            return ""

        connected = adb_discovery.probe_and_connect_wireless(
            fake_run_cmd,
            tcp_probe=lambda ip, port, _timeout: (ip, port) in open_ports,
            bonjour_fn=list,
        )
        assert connected == ["192.168.1.99:45678"]

    def test_probe_and_connect_emulators_scans_ports_without_real_network(self) -> None:
        open_ports = {("127.0.0.1", 5555), ("127.0.0.1", 16384)}
        connect_calls: list[str] = []

        def fake_run_cmd(args: list[str], timeout: int = 15) -> str:
            _ = timeout
            if args[0] == "connect":
                connect_calls.append(args[1])
                return f"connected to {args[1]}"
            return ""

        found = adb_discovery.probe_and_connect_emulators(
            fake_run_cmd,
            ports=[5555, 5554, 16384],
            tcp_probe=lambda ip, port, _timeout: (ip, port) in open_ports,
        )
        assert found == ["127.0.0.1:5555", "127.0.0.1:16384"]
        assert connect_calls == ["127.0.0.1:5555", "127.0.0.1:16384"]


class TestWirelessQRPayload:
    """Tests wireless pairing QR payload construction and segno terminal rendering."""

    def test_build_wireless_qr_payload_explicit_and_generated(self) -> None:
        svc, pwd, payload = adb_discovery.build_wireless_qr_payload("MySvc", "Secret123")
        assert (svc, pwd) == ("MySvc", "Secret123")
        assert payload == "WIFI:T:ADB;S:MySvc;P:Secret123;;"

        gen_svc, gen_pwd, gen_payload = adb_discovery.build_wireless_qr_payload()
        assert gen_svc.startswith("ADB_WIFI_")
        assert len(gen_pwd) == 12
        assert gen_payload == f"WIFI:T:ADB;S:{gen_svc};P:{gen_pwd};;"

    def test_render_qr_terminal_uses_segno_unicode_blocks(self) -> None:
        _, _, payload = adb_discovery.build_wireless_qr_payload("ADB_TEST", "pass1234")
        rendered = adb_discovery.render_qr_terminal(payload)
        assert isinstance(rendered, str)
        assert len(rendered.splitlines()) > 5
        assert any(ch in rendered for ch in ("█", "▀", "▄"))


class TestScrcpyLauncher:
    """Tests scrcpy command building, process reuse, missing binary, and stop."""

    def test_start_scrcpy_builds_command_with_serial_and_extra_args(
        self, adb_runner: FakeADBRunner
    ) -> None:
        proc, started = adb_discovery.start_scrcpy(
            None,
            resolve_executable=lambda p: f"/opt/bin/{p}",
            serial="emulator-5554",
            scrcpy_path="scrcpy",
            extra_args=["--max-size", "1024", "--no-audio"],
            popen_fn=adb_runner.popen,
        )
        assert started is True
        assert proc is adb_runner.popen_procs[0]
        assert adb_runner.popen_procs[0].cmd == [
            "/opt/bin/scrcpy",
            "-s",
            "emulator-5554",
            "--window-title",
            "Dokkan Battle - emulator-5554",
            "--max-size",
            "1024",
            "--no-audio",
        ]

        # Reusing running process does not spawn a second Popen
        proc2, started2 = adb_discovery.start_scrcpy(
            proc,
            resolve_executable=lambda p: p,
            serial="emulator-5554",
            popen_fn=adb_runner.popen,
        )
        assert started2 is True
        assert proc2 is proc
        assert len(adb_runner.popen_procs) == 1

        adb_discovery.stop_scrcpy(proc)
        assert adb_runner.popen_procs[0].terminated is True

    def test_start_scrcpy_without_serial_and_missing_binary_error(
        self, adb_runner: FakeADBRunner
    ) -> None:
        adb_runner.set_popen_error(FileNotFoundError("scrcpy not found"))
        proc, started = adb_discovery.start_scrcpy(
            None,
            resolve_executable=lambda p: p,
            serial=None,
            popen_fn=adb_runner.popen,
        )
        assert proc is None
        assert started is False

        # Verify default window title when serial is None
        fresh_runner = FakeADBRunner()
        proc_ok, started_ok = adb_discovery.start_scrcpy(
            None,
            resolve_executable=lambda p: p,
            serial=None,
            popen_fn=fresh_runner.popen,
        )
        assert started_ok is True
        assert proc_ok is not None
        assert [p.cmd for p in fresh_runner.popen_procs] == [
            ["scrcpy", "--window-title", "Dokkan Battle - Default"]
        ]


class TestADBWirelessDiscovery:
    """Verifies Wi-Fi Wireless Debugging discovery, pairing, and hot reconnect via FakeADBRunner."""

    def test_build_cmd_skips_serial_for_global_commands(self) -> None:
        client = ADBClient(serial="192.168.1.169:5555", adb_path="adb")
        adb = client.adb_path
        assert client.build_cmd(["devices", "-l"]) == [adb, "devices", "-l"]
        assert client.build_cmd(["connect", "192.168.1.169:46879"]) == [
            adb,
            "connect",
            "192.168.1.169:46879",
        ]
        assert client.build_cmd(["mdns", "services"]) == [adb, "mdns", "services"]
        assert client.build_cmd(["shell", "wm", "size"]) == [
            adb,
            "-s",
            "192.168.1.169:5555",
            "shell",
            "wm",
            "size",
        ]

    def test_auto_connect_discovers_wifi_phone_and_prefers_over_emulator(
        self, adb_runner: FakeADBRunner
    ) -> None:
        mdns_out = "adb-RZCTB0ETG9L-M36txo\t_adb-tls-connect._tcp.\t192.168.1.169:46879\n"
        connected_wifi = False

        def handle(args: list[str], _serial: str | None) -> str:
            nonlocal connected_wifi
            if args == ["devices", "-l"]:
                if not connected_wifi:
                    return (
                        "List of devices attached\n"
                        "127.0.0.1:5555 device product:sdk model:Emulator\n"
                    )
                return (
                    "List of devices attached\n"
                    "127.0.0.1:5555 device product:sdk model:Emulator\n"
                    "192.168.1.169:46879 device product:a53x model:SM_A536B\n"
                )
            if args == ["mdns", "services"]:
                return mdns_out
            if args == ["connect", "192.168.1.169:46879"]:
                connected_wifi = True
                return "connected to 192.168.1.169:46879"
            if args == ["shell", "wm", "size"]:
                return "Physical size: 1080x2400"
            return ""

        adb_runner.set_run_handler(handle)
        client = adb_runner.make_client()
        assert client.auto_connect() == "192.168.1.169:46879"
        assert client.get_screen_size() == (1080, 2400)

    def test_pair_wireless_pairs_and_connects(self, adb_runner: FakeADBRunner) -> None:
        seen_cmds: list[list[str]] = []

        def handle(args: list[str], _serial: str | None) -> str:
            seen_cmds.append(args)
            if args == ["pair", "192.168.1.169:33055", "599596"]:
                return "Successfully paired to 192.168.1.169:33055"
            if args == ["mdns", "services"]:
                return "adb-RZCTB0ETG9L-M36txo\t_adb-tls-connect._tcp.\t192.168.1.169:46879\n"
            if args == ["connect", "192.168.1.169:46879"]:
                return "connected to 192.168.1.169:46879"
            return ""

        adb_runner.set_run_handler(handle)
        out = adb_runner.make_client().pair_wireless("192.168.1.169:33055", "599596")
        assert "Successfully paired" in out
        assert ["pair", "192.168.1.169:33055", "599596"] in seen_cmds
        assert ["connect", "192.168.1.169:46879"] in seen_cmds

    def test_auto_connect_matches_rebooted_phone_by_device_id_when_ip_port_changes(
        self, isolated_app_dir: Path, adb_runner: FakeADBRunner
    ) -> None:
        cache_path = isolated_app_dir / "wireless_devices.json"
        cache_path.write_text(
            json.dumps(
                [
                    {
                        "ip": "192.168.1.169",
                        "port": 46879,
                        "serial": "192.168.1.169:46879",
                        "device_id": "RZCTB0ETG9L",
                        "ts": 1000,
                    }
                ]
            ),
            encoding="utf-8",
        )

        def handle(args: list[str], serial: str | None) -> str:
            if args == ["devices", "-l"]:
                return (
                    "List of devices attached\n"
                    "192.168.1.201:39001 device product:other model:Pixel\n"
                    "192.168.1.205:41234 device product:a53x model:SM_A536B\n"
                )
            if args == ["shell", "getprop", "ro.serialno"]:
                return "OTHER123" if serial == "192.168.1.201:39001" else "RZCTB0ETG9L"
            if args == ["shell", "wm", "size"]:
                return "Physical size: 1080x2400"
            return ""

        adb_runner.set_run_handler(handle)
        client = adb_runner.make_client(serial="192.168.1.169:46879")
        assert client.auto_connect() == "192.168.1.205:41234"
        assert client.device_id == "RZCTB0ETG9L"
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        assert len(cache) == 1
        assert cache[0]["ip"] == "192.168.1.205"
        assert cache[0]["port"] == 41234
        assert cache[0]["device_id"] == "RZCTB0ETG9L"

    def test_list_devices_disconnects_stale_offline_wireless(
        self, adb_runner: FakeADBRunner
    ) -> None:
        disconnected: list[str] = []
        reconnected = False

        def handle(args: list[str], _serial: str | None) -> str:
            nonlocal reconnected
            if args == ["devices", "-l"]:
                if not reconnected:
                    return "List of devices attached\n192.168.1.169:46879 offline transport_id:1\n"
                return (
                    "List of devices attached\n"
                    "192.168.1.169:49999 device product:a53x model:SM_A536B\n"
                )
            if args[0] == "disconnect":
                disconnected.append(args[1])
                return f"disconnected {args[1]}"
            if args == ["mdns", "services"]:
                return "adb-RZCTB0ETG9L-M36txo\t_adb-tls-connect._tcp.\t192.168.1.169:49999\n"
            if args == ["connect", "192.168.1.169:49999"]:
                reconnected = True
                return "connected to 192.168.1.169:49999"
            return ""

        adb_runner.set_run_handler(handle)
        devices = adb_runner.make_client().list_devices(discover_wireless=True)
        assert disconnected == ["192.168.1.169:46879"]
        assert [d["serial"] for d in devices] == ["192.168.1.169:49999"]

    def test_run_cmd_hot_reconnects_when_wireless_device_reboots(
        self, adb_runner: FakeADBRunner
    ) -> None:
        client = adb_runner.make_client(serial="192.168.1.169:46879")
        client.device_id = "RZCTB0ETG9L"
        reconnected = False

        def handle(args: list[str], serial: str | None) -> str:
            nonlocal reconnected
            if serial == "192.168.1.169:46879":
                raise subprocess.CalledProcessError(
                    1, ["adb", "-s", serial, *args], stderr=f"error: device '{serial}' not found"
                )
            if args == ["disconnect", "192.168.1.169:46879"]:
                return "disconnected\n"
            if args == ["mdns", "services"]:
                return "adb-RZCTB0ETG9L-M36txo\t_adb-tls-connect._tcp.\t192.168.1.169:49999\n"
            if args == ["connect", "192.168.1.169:49999"]:
                reconnected = True
                return "connected to 192.168.1.169:49999\n"
            if args == ["devices", "-l"]:
                return (
                    "List of devices attached\n"
                    "192.168.1.169:49999 device product:a53x model:SM_A536B\n"
                    if reconnected
                    else "List of devices attached\n"
                )
            if serial == "192.168.1.169:49999":
                if args[-2:] == ["getprop", "ro.serialno"]:
                    return "RZCTB0ETG9L\n"
                if args[-2:] == ["wm", "size"]:
                    return "Physical size: 1080x2400\n"
            return ""

        adb_runner.set_run_handler(handle)
        out = client.run_cmd(["shell", "wm", "size"])
        assert out == "Physical size: 1080x2400"
        assert client.serial == "192.168.1.169:49999"

    def test_pair_wireless_qr_discovery(self, adb_runner: FakeADBRunner) -> None:
        svc, pwd, payload = ADBClient.build_wireless_qr_payload("ADB_WIFI_test123", "secretpw")
        assert payload == "WIFI:T:ADB;S:ADB_WIFI_test123;P:secretpw;;"
        assert len(ADBClient.render_qr_terminal(payload).splitlines()) > 5

        seen_pairs: list[tuple[str, str]] = []

        def handle(args: list[str], _serial: str | None) -> str:
            if args == ["mdns", "services"]:
                return (
                    "adb-RZCTB0ETG9L-123\t_adb-tls-pairing._tcp.\t192.168.1.169:33055\n"
                    "ADB_WIFI_test123\t_adb-tls-pairing._tcp.\t192.168.1.169:37777\n"
                )
            if args[0] == "pair":
                seen_pairs.append((args[1], args[2]))
                return f"Successfully paired to {args[1]}"
            return ""

        adb_runner.set_run_handler(handle)
        out_qr = adb_runner.make_client().pair_wireless_qr(
            svc, pwd, timeout_s=2.0, poll_interval_s=0.05
        )
        assert "Successfully paired" in out_qr
        assert seen_pairs == [("192.168.1.169:37777", "secretpw")]

    def test_enable_wifi_from_usb(self, adb_runner: FakeADBRunner) -> None:
        client = adb_runner.make_client()
        wifi_connected = False

        def handle(args: list[str], _serial: str | None) -> str:
            nonlocal wifi_connected
            if args == ["devices", "-l"]:
                base = "List of devices attached\nRZCTB0ETG9L device product:a53x model:SM_A536B\n"
                if wifi_connected:
                    base += "192.168.1.169:5555 device product:a53x model:SM_A536B\n"
                return base
            if args == ["shell", "ip", "-f", "inet", "addr", "show", "wlan0"]:
                return (
                    "26: wlan0: <BROADCAST,MULTICAST,UP>\n"
                    "    inet 192.168.1.169/24 brd 192.168.1.255 scope global wlan0\n"
                )
            if args == ["tcpip", "5555"]:
                return "restarting in TCP mode port: 5555"
            if args == ["connect", "192.168.1.169:5555"]:
                wifi_connected = True
                return "connected to 192.168.1.169:5555"
            if args == ["shell", "getprop", "ro.serialno"]:
                return "RZCTB0ETG9L"
            if args == ["shell", "wm", "size"]:
                return "Physical size: 1080x2400"
            return ""

        adb_runner.set_run_handler(handle)
        with VirtualClock():
            serial = client.enable_wifi_from_usb()
        assert serial == "192.168.1.169:5555"
        assert client.serial == "192.168.1.169:5555"
