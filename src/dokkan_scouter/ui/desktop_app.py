"""PyWebView desktop window launcher for Dokkan-Scouter."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

import webview

from dokkan_scouter.ui.desktop_api import DesktopScouterApi

if TYPE_CHECKING:
    from dokkan_scouter.core.bot_engine import BotEngineProtocol


_INCLUDE_RE_PATTERN = "<!-- @include "


def _resolve_scouter_html_path() -> str:
    pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(pkg_dir, "assets", "ui", "scouter.html")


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
    wv.create_window(
        "Dokkan-Scouter",
        html=html_content,
        js_api=api,
        width=1220,
        height=800,
        min_size=(960, 640),
    )
    wv.start()
