# Web Changelog

All notable changes to **Dokkan-Scouter Web (Event Clearing)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the web app follows independent Semantic Versioning (`web-vX.Y.Z`, tracked in `src/dokkan_scouter/_version.py` as `__web_version__`).

## [web-v1.0.0] - 2026-12-27

### Web App & UI
- **Event Clearing Companion (`web/index.html`, `web/styles/*`, `web/js/*`)**: initial stable release featuring **Events**, **Team Solver**, **Local Box**, **Missions**, **Unit Inspector**, **Boss & Playbook**, and **Command Palette (`⌘K` / `Ctrl K`)**.
- **Versioning, Icons & Assets (`web/index.html`, `web/assets/icons/*`, `web/js/modals.js`)**: added `#web-version` badge synced from `/api/health`, official Dokkan Scouter and `[Once]` passive icons, and official Support Item / Support Memory thumbnails.
- **Box, Solver & Navigation (`web/js/box.js`, `web/js/solver.js`, `web/js/missions.js`, `web/js/modals.js`)**: owned-by-default box with `localStorage` exclusion toggles, `55%` default Hidden Potential with dupe pip selector, distinct Leader/Friend highlights, stage-scoped mission filtering with automatic reset on event/stage/difficulty changes, expanded Tactical Telemetry with loadout preview, and OS-aware shortcut hints (`⌘K` / `Ctrl K`).

### Backend & Data
- **Python AI Solver API (`src/dokkan_scouter/ui/web_server.py`, `tools/export_web_data.py`)**: served static `web/` assets alongside `/api/health`, `/api/missions`, and `/api/solve` backed by `DokkanConstraintSolver`, paired with full DokkanDB catalog and mission exports (`1,144` playable units).

### CI & Release
- **Dedicated Web Release Pipeline (`.github/workflows/web-release.yml`, `tests/ci/test_version_parity.py`)**: added JS syntax checks, `__web_version__` parity validation against `web/index.html`, SHA-256 checksums, and curated release notes generation.
