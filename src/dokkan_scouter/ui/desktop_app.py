"""PyWebView desktop window launcher for Dokkan-Scouter."""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
from typing import TYPE_CHECKING, Any

import webview

from dokkan_scouter.ui.desktop_api import DesktopScouterApi

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol


_INCLUDE_RE_PATTERN = "<!-- @include "


def _resolve_ui_dir() -> str:
    pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(pkg_dir, "assets", "ui")


def _resolve_scouter_html_path() -> str:
    return os.path.join(_resolve_ui_dir(), "scouter.html")


def _resolve_app_icon_path() -> str | None:
    ui_dir = _resolve_ui_dir()
    name = "dokkan-scouter-icon.ico" if sys.platform == "win32" else "dokkan-scouter-icon.png"
    candidate = os.path.join(ui_dir, name)
    return candidate if os.path.isfile(candidate) else None


def _apply_macos_app_identity(icon_path: str) -> None:
    """Sets the macOS Dock icon and process/menu-bar name when running via PyWebView/AppKit."""
    if sys.platform != "darwin":
        return
    with contextlib.suppress(Exception):
        foundation: Any = importlib.import_module("Foundation")
        bundle = foundation.NSBundle.mainBundle()
        if bundle is not None:
            info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
            if info is not None:
                info["CFBundleName"] = "Dokkan Scouter"
                info["CFBundleDisplayName"] = "Dokkan Scouter"
        foundation.NSProcessInfo.processInfo().setProcessName_("Dokkan Scouter")
    with contextlib.suppress(Exception):
        appkit: Any = importlib.import_module("AppKit")
        ns_image = appkit.NSImage.alloc().initWithContentsOfFile_(icon_path)
        if ns_image is not None:
            appkit.NSApplication.sharedApplication().setApplicationIconImage_(ns_image)


def load_scouter_html() -> str:
    """Loads `scouter.html` and inlines `<!-- @include relpath -->` fragments."""
    html_path = _resolve_scouter_html_path()
    ui_dir = os.path.dirname(html_path)
    with open(html_path, encoding="utf-8") as f:
        lines = f.readlines()

    chunks: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(_INCLUDE_RE_PATTERN) and stripped.endswith("-->"):
            rel_path = stripped[len(_INCLUDE_RE_PATTERN) : -3].strip()
            target = os.path.normpath(os.path.join(ui_dir, rel_path))
            if not target.startswith(ui_dir + os.sep):
                msg = f"Invalid UI include path: {rel_path}"
                raise ValueError(msg)
            with open(target, encoding="utf-8") as inc:
                chunks.append(inc.read())
        else:
            chunks.append(line)
    return "".join(chunks)


def launch_desktop_app(engine: BotEngineProtocol) -> None:
    """Opens the native PyWebView desktop window bound to BotEngine."""
    html_content = load_scouter_html()

    api = DesktopScouterApi(engine)
    wv: Any = webview
    window = wv.create_window(
        "Dokkan-Scouter",
        html=html_content,
        js_api=api,
        width=1440,
        height=900,
        min_size=(1024, 680),
        frameless=(sys.platform != "darwin"),
        easy_drag=False,
        background_color="#08090a",
    )
    api.attach_window(window)
    icon_path = _resolve_app_icon_path()
    if icon_path is not None:
        _apply_macos_app_identity(icon_path)
        wv.start(icon=icon_path)
    else:
        wv.start()
