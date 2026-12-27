# Web Changelog

All notable changes to **Dokkan-Scouter Web (Event Clearing)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the web app follows independent Semantic Versioning (`web-vX.Y.Z`, tracked in `src/dokkan_scouter/_version.py` as `__web_version__`).

## [web-v1.0.0] - 2026-12-27

### Web App & UI (Precision Glass v6)
- **Standalone Event Clearing App (`web/index.html`, `web/styles/*`, `web/js/*`)**: first stable release of the standalone web companion covering **Events**, **Team Solver**, **Local Box**, **Missions**, **Unit Inspector**, **Boss & Playbook**, and **Command Palette (`⌘K` / `Ctrl K`)**.
- **Independent Web Versioning & Branding (`web/index.html`, `ui.web_server`, `web/assets/icons/*`)**: added `#web-version` badge synced dynamically from `/api/health` (`version` + `core_version`), official Dokkan Scouter app icon, official `[Once]` passive icon (`passive_once.png`), and official Support Item / Support Memory thumbnails from `cdn.dokkan.fyi`.
- **Box, Solver & UX Polish (`web/js/box.js`, `web/js/solver.js`, `web/js/missions.js`, `web/js/modals.js`)**: owned-by-default box with exclusion toggles (`localStorage` persisted), `55%` default Hidden Potential with dupe pip selector, clear Leader/Friend borders and labels, stage-specific mission filtering with automatic reset on event/stage/difficulty changes, expanded Tactical Telemetry with live loadout preview, Figma `5:282` / `33:2` thumbnail framing, centered navigation bar, and OS-aware shortcut hints (`⌘K` on macOS, `Ctrl K` on Windows/Linux).

### Backend Integration & Data
- **Python AI Solver Web Server (`src/dokkan_scouter/ui/web_server.py`, `tools/export_web_data.py`)**: served static `web/` assets alongside real `/api/health`, `/api/missions`, and `/api/solve` endpoints backed by `DokkanConstraintSolver`, with full DokkanDB catalog sync (`1,144` playable units and expanded event/mission exports).
- **CI & Dedicated Release Pipeline (`.github/workflows/web-release.yml`, `tests/ci/test_version_parity.py`)**: added JS syntax verification, version parity gate across `web/index.html` and `__web_version__`, SHA-256 checksums, and curated release notes generation.
