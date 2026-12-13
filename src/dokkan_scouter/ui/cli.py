from __future__ import annotations

import contextlib
import logging
import os
import sys
import time
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.prompt import Prompt

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol

from dokkan_scouter.ui import panels, team_presentation, wizards

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    with contextlib.suppress(Exception):
        for _stream in (sys.stdout, sys.stderr):
            _reconfigure = getattr(_stream, "reconfigure", None)
            if callable(_reconfigure):
                _reconfigure(encoding="utf-8", errors="replace")


def _get_flag_val(flags: list[str], *flag_names: str) -> str | None:
    """Helper to extract option argument or value from --flag=val or --flag val."""
    for idx, f in enumerate(flags):
        low = f.lower()
        for name in flag_names:
            if low == name and idx + 1 < len(flags) and not flags[idx + 1].startswith("-"):
                return flags[idx + 1]
            if low.startswith(f"{name}="):
                return f.split("=", 1)[1]
    return None


class TerminalCLI:
    """Rich interactive Terminal Command Interface for Dokkan-Scouter."""

    def __init__(self, engine: BotEngineProtocol, args: list[str] | None = None) -> None:
        self.engine = engine
        cols_raw = os.environ.get("COLUMNS", "").strip()
        if cols_raw.isdigit() and int(cols_raw) >= 40:
            self.console = Console(width=int(cols_raw))
        elif not sys.stdout.isatty():
            self.console = Console(width=128)
        else:
            self.console = Console()
        self.cli_args = list(args) if args else []

        # Route bot logs into Rich console
        self.engine.register_log_callback(self._on_log)
        self.engine.register_run_callback(self._on_run_update)

    def _on_log(self, msg: str) -> None:
        """Displays formatted log message in terminal."""
        self.console.print(f"[dim]{time.strftime('%H:%M:%S')}[/dim] [cyan][BOT][/cyan] {msg}")

    def _on_run_update(self, curr: int, tot: Any) -> None:
        """Displays run completion counter."""
        tot_str = str(tot) if tot and tot > 0 else "∞"
        self.console.print(f"[bold green]{f'✓ Progress: {curr}/{tot_str} completed'}[/]")

    def print_banner(self) -> None:
        """Renders stylized welcome banner."""
        panels.render_banner(self.console)

    def print_help(self) -> None:
        """Renders interactive command table."""
        panels.render_help(self.console)

    def print_doctor(self) -> None:
        """Renders comprehensive environment diagnostics."""
        report = self.engine.diagnose_environment()
        panels.render_doctor(report, self.console)

    def print_status(self) -> None:
        """Renders status summary card."""
        info = self.engine.get_status_summary()
        panels.render_status(info, self.console)

    def monitor_task(self, poll_interval: float = 0.5) -> None:
        """Monitors a running background task until completion without interactive prompts."""
        try:
            while self.engine.is_task_running():
                time.sleep(poll_interval)
        except (KeyboardInterrupt, EOFError):
            with contextlib.suppress(Exception):
                self.engine.stop_task()
            self.console.print(f"\n[bold yellow]{'Exiting bot... Goodbye!'}[/]")

    def execute_flags(self, flags: list[str]) -> bool:
        """Parses declarative CLI flags and executes the matching action without interactive prompts."""
        if not flags:
            return False

        f_list = [str(f) for f in flags]
        lows = [f.lower() for f in f_list]

        # 1. Diagnostics / Help
        if any(f in ("--doctor", "--check", "doctor", "check") for f in lows):
            self.print_doctor()
            return True

        if any(f in ("--devices", "devices") for f in lows):
            panels.render_devices_table(self.engine.list_devices(), self.console)
            return True

        # 2. EZA Continuous Grinder
        if any(f in ("--eza", "-e", "eza") or f.startswith(("--eza=", "--level=")) for f in lows):
            sub = [
                f.split("=", 1)[1] if f.lower().startswith(("--eza=", "--level=")) else f
                for f in f_list
                if f.lower() not in ("--eza", "-e", "eza")
            ]
            self.handle_eza_interactive(sub or ["999"])
            return True

        # 4. Link Leveling
        if any(f in ("--link", "link") or f.startswith("--link=") for f in lows):
            sub = [
                f.split("=", 1)[1] if f.lower().startswith("--link=") else f
                for f in f_list
                if f.lower() not in ("--link", "link")
            ]
            val = _get_flag_val(f_list, "--link")
            if val and val not in sub:
                sub.insert(0, val)
            self.handle_link_interactive(sub or ["39-3"])
            return True

        # 5. Autonomous Challenge Solver (Checked before --stage to avoid flag collision)
        if any(
            f in ("--challenge", "-c", "challenge", "redzone", "smb")
            or f.startswith(("--challenge=", "-c="))
            for f in lows
        ):
            sub = [
                f.split("=", 1)[1] if f.lower().startswith(("--challenge=", "-c=")) else f
                for f in f_list
                if f.lower() not in ("--challenge", "-c", "challenge", "redzone", "smb")
            ]
            val = _get_flag_val(f_list, "--challenge", "-c")
            if val and val not in sub:
                sub.insert(0, val)
            if any(not a.startswith("-") for a in sub) and "-y" not in [a.lower() for a in sub]:
                sub.append("-y")
            self.handle_challenge_interactive(sub)
            return True

        # 6. Character Box Scanner (OCR)
        if any(
            f in ("--scan-box", "--scan", "--box-scan", "scan-box", "box-scan", "scan")
            for f in lows
        ):
            self.handle_box_scan_interactive(
                f_list, log_file=_get_flag_val(f_list, "--log-file", "-lf", "--log")
            )
            return True

        # 7. Enrich Box
        if any(
            f in ("--enrich-box", "--enrich_box", "--enrich", "enrich-box", "enrich_box", "enrich")
            for f in lows
        ):
            self.handle_enrich_box(f_list)
            return True

        # 8. AI Advisor / Teambuilder (Checked before --stage to avoid flag collision)
        if any(
            f in ("--ai", "--team", "ai", "team") or f.startswith(("--ai=", "--team="))
            for f in lows
        ):
            sub = [
                f.split("=", 1)[1] if f.lower().startswith(("--ai=", "--team=")) else f
                for f in f_list
                if f.lower() not in ("--ai", "--team", "ai", "team")
            ]
            self.handle_ai_interactive(sub)
            return True

        # 9. Stage Farm (Only when not part of other commands)
        if any(
            f in ("--stage", "-s", "stage", "farm", "repeat", "clear", "farm-stage")
            or f.startswith("--stage=")
            for f in lows
        ):
            sub = [
                f.split("=", 1)[1] if f.lower().startswith("--stage=") else f
                for f in f_list
                if f.lower()
                not in ("--stage", "-s", "stage", "farm", "repeat", "clear", "farm-stage")
            ]
            self.handle_stage_farm_interactive(sub)
            return True

        return False

    def handle_eza_interactive(self, args: list[str] | None = None) -> None:
        """Handles EZA command: declarative flag execution or interactive DokkanDB selection."""
        wizards.handle_eza_interactive(self.engine, self.console, args or [])

    def handle_link_interactive(self, args: list[str] | None = None) -> None:
        """Handles Link Leveling command: declarative flag execution or interactive wizard."""
        wizards.handle_link_interactive(self.engine, self.console, args or [])

    def handle_stage_farm_interactive(self, args: list[str] | None = None) -> None:
        """Handles stage auto-clearing command: repeats stage until stamina runs out."""
        wizards.handle_stage_farm_interactive(self.engine, self.console, args or [])

    def handle_challenge_interactive(self, args: list[str] | None = None) -> None:
        """Interactive Challenge Event selector, Stage selector & Multi-mission Solver."""
        wizards.handle_challenge_interactive(self.engine, self.console, args)

    def handle_box_scan_interactive(
        self, args: list[str] | None = None, log_file: str | None = None
    ) -> None:
        """Interactive OCR Character Box Scanner to autonomously build user_box.json."""
        wizards.handle_box_scan_interactive(self.engine, self.console, args, log_file=log_file)

    def handle_enrich_box(self, args: list[str] | None = None) -> None:
        """Enriches user box (from AppPaths user_box.json) with DokkanDB deep data."""
        from dokkan_scouter.core.catalogs.syncer import DokkanSyncer

        args = args or []
        force = "--force" in args or "-f" in args
        target_file = next((a for a in args if not a.startswith("-")), None)
        mode_desc = (
            "Refreshing details from DokkanDB (adaptive rate limiting & exponential backoff)"
            if force
            else "Syncing character box details using disk cache (instant)"
        )
        self.console.print(
            f"[cyan]{'Enriching character box with deep card details (leader skills, categories, passives)...'}[/cyan]\n[dim]{mode_desc}...[/dim]"
        )
        try:
            enriched = DokkanSyncer().sync_box_details(
                box_file=target_file, force=force, save_to_file=True
            )
            self.console.print(
                f"[bold green]{f'✓ Successfully enriched {len(enriched)} cards in box!'}[/bold green]"
            )
        except Exception as e:
            self.console.print(f"[bold red]{f'Box enrichment failed: {e}'}[/bold red]")

    def select_challenge_boss_stage(self, active_only: bool = True) -> Any:
        return wizards.select_challenge_boss_stage(
            self.engine, self.console, active_only=active_only
        )

    def _select_challenge_boss_stage(self, active_only: bool = True) -> Any:
        return self.select_challenge_boss_stage(active_only=active_only)

    def _prompt_stage_missions(self, stage: Any) -> Any | None:
        return wizards.prompt_stage_missions(stage, self.engine.dokkandb, self.console)

    def _ai_build_team_for_stage(
        self,
        stage: Any,
        prompt_missions: bool = True,
    ) -> None:
        wizards.ai_build_team_for_stage(
            self.engine,
            self.console,
            stage,
            on_render=self._render_team_presentation,
            prompt_missions=prompt_missions,
        )

    def render_team_presentation(
        self,
        rec: Any,
        title: str = "",
        shortlist: list[Any] | None = None,
        dokkandb: Any | None = None,
    ) -> None:
        team_presentation.render_team_presentation(
            rec,
            console=self.console,
            title=title,
            shortlist=shortlist,
            dokkandb=dokkandb or self.engine.dokkandb,
        )

    def _render_team_presentation(
        self,
        rec: Any,
        title: str = "",
        shortlist: list[Any] | None = None,
        dokkandb: Any | None = None,
    ) -> None:
        self.render_team_presentation(rec, title=title, shortlist=shortlist, dokkandb=dokkandb)

    def handle_ai_interactive(self, args: list[str] | None = None) -> None:
        """Interactive deterministic Team Builder & Tactical Advisor."""
        wizards.handle_ai_interactive(
            self.engine,
            self.console,
            args or [],
            on_partner=self._ai_find_partners,
            on_build=self._ai_build_team,
            on_select_stage=self._select_challenge_boss_stage,
        )

    def _ai_find_partners(self, query: str = "") -> None:
        wizards.ai_find_partners(self.engine, self.console, query=query)

    def _ai_build_team(self, query: str = "") -> None:
        wizards.ai_build_team(
            self.engine,
            self.console,
            query=query,
            on_build_for_stage=self._ai_build_team_for_stage,
            on_render=self._render_team_presentation,
            on_select_stage=self._select_challenge_boss_stage,
        )

    def _dispatch_connect(self, cmd_args: list[str]) -> None:
        sub = cmd_args[0].lower() if cmd_args else ""
        try:
            if sub == "pair":
                if len(cmd_args) >= 3:
                    self.engine.adb.pair_wireless(cmd_args[1], cmd_args[2])
                elif len(cmd_args) == 2:
                    self.engine.adb.pair_wireless_auto(cmd_args[1])
                else:
                    code = self.console.input("[cyan]Pairing code (6 digits): [/cyan]").strip()
                    self.engine.adb.pair_wireless_auto(code)
                self.engine.connect()
            elif sub == "qr":
                svc, pwd, payload = self.engine.adb.build_wireless_qr_payload()
                qr_art = self.engine.adb.render_qr_terminal(payload)
                self.console.print(
                    "[bold cyan]Scan this QR code from Android Wireless Debugging "
                    "(Pair device with QR code):[/bold cyan]"
                )
                self.console.print(qr_art, highlight=False)
                self.engine.adb.pair_wireless_qr(svc, pwd)
                self.engine.connect()
            elif sub in ("wifi", "usb-wifi"):
                serial = self.engine.adb.enable_wifi_from_usb()
                self.console.print(f"[green]Switched USB device to Wi-Fi: {serial}[/green]")
            else:
                serial = cmd_args[0] if cmd_args else None
                self.engine.connect(serial)
        except Exception as e:
            self.console.print(f"[bold red]{f'Connection error: {e!s}'}[/]")

    def run(self, args: list[str] | None = None, interactive: bool | None = None) -> None:
        """Runs the CLI: executes declarative flags, monitors running tasks, or runs interactive shell."""
        effective_args = args if args is not None else getattr(self, "cli_args", [])

        # Declarative CLI flags priority: zero interaction
        if effective_args and self.execute_flags(effective_args):
            if self.engine.is_task_running():
                self.monitor_task()
            return

        # If a task is already executing, monitor without prompting
        if interactive is False or (interactive is None and self.engine.is_task_running()):
            self.monitor_task()
            return

        self.print_banner()

        # Attempt auto-connect initially
        try:
            self.engine.connect()
        except Exception as e:
            self.console.print(f"[yellow]{f'No Android device connected at startup ({e!s}).'}[/]")
            self.console.print(
                f"[dim]{"Enable Wireless Debugging on the same Wi-Fi (or connect USB) and type 'connect', 'connect qr', 'connect pair <code>', or 'connect wifi'."}[/dim]\n"
            )

        while True:
            try:
                prompt_text = f"[bold cyan]{'dokkan-scouter>'}[/bold cyan]"
                line = Prompt.ask(prompt_text).strip()
                if not line:
                    continue

                parts = line.split()
                cmd = parts[0].lower()
                cmd_args = parts[1:]

                if cmd in ("exit", "quit", "q"):
                    if self.engine.is_task_running():
                        self.engine.stop_task()
                    self.engine.stop_scrcpy()
                    self.console.print(f"[bold yellow]{'Exiting bot... Goodbye!'}[/]")
                    break

                if cmd in ("help", "?"):
                    self.print_help()
                elif cmd == "connect":
                    self._dispatch_connect(cmd_args)
                elif cmd == "scrcpy":
                    self.engine.start_scrcpy()
                elif cmd == "scrcpy-stop":
                    self.engine.stop_scrcpy()
                elif cmd in ("inspect", "state"):
                    self._dispatch_inspect()
                elif cmd in ("shot", "screenshot"):
                    self._dispatch_shot(cmd_args)
                elif cmd in ("stop", "pause", "resume"):
                    getattr(self.engine, f"{cmd}_task")()
                elif self._dispatch_interactive_task(cmd, cmd_args):
                    pass
                else:
                    self.console.print(
                        f"[red]{f"Unknown command: '{cmd}'. Type 'help' for the command list."}[/]"
                    )

            except (KeyboardInterrupt, EOFError):
                if self.engine.is_task_running():
                    self.engine.stop_task()
                self.engine.stop_scrcpy()
                self.console.print(f"\n[bold yellow]{'Exiting bot... Goodbye!'}[/]")
                break
            except Exception as e:
                self.console.print(f"[bold red]{f'Unexpected error: {e!s}'}[/]")

    def _dispatch_inspect(self) -> None:
        try:
            st = self.engine.inspect_current_state()
            self.console.print(
                f"[bold green]{f'Current screen state: {f"[bold yellow]{st.value}[/bold yellow]"}'}[/]"
            )
        except Exception as e:
            self.console.print(f"[red]{f'Inspect error: {e!s}'}[/]")

    def _dispatch_shot(self, args: list[str]) -> None:
        fn = args[0] if args else f"screenshot_{int(time.time())}.png"
        try:
            self.console.print(
                f"[green]{f'Screenshot saved to: {self.engine.save_screenshot_to_file(fn)}'}[/]"
            )
        except Exception as e:
            self.console.print(f"[red]{f'Screenshot error: {e!s}'}[/]")

    def _dispatch_interactive_task(self, cmd: str, cmd_args: list[str]) -> bool:
        if cmd == "devices":
            panels.render_devices_table(self.engine.list_devices(), self.console)
        elif cmd in ("doctor", "check"):
            self.print_doctor()
        elif cmd == "status":
            self.print_status()
        elif cmd == "eza":
            self.handle_eza_interactive(cmd_args)
        elif cmd == "link":
            self.handle_link_interactive(cmd_args)
        elif cmd in ("enrich-box", "enrich_box", "enrich"):
            self.handle_enrich_box(cmd_args)
        elif cmd in ("ai", "team"):
            self.handle_ai_interactive(cmd_args)
        elif cmd in ("stage", "farm", "repeat", "clear", "farm-stage"):
            self.handle_stage_farm_interactive(cmd_args)
        elif cmd in ("challenge", "redzone", "smb"):
            self.handle_challenge_interactive(cmd_args)
        elif cmd in ("scan-box", "box-scan", "scan"):
            self.handle_box_scan_interactive(cmd_args)
        else:
            return False
        return True
