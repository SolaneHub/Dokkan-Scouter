# Web Changelog

All notable changes to **Dokkan-Scouter Web (Event Clearing)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the web app follows independent Semantic Versioning (`web-vX.Y.Z`, tracked in `src/dokkan_scouter/_version.py` as `__web_version__`).

## [web-v1.5.7] - 2026-12-31

### Changed
- **Web Data (`web/data/cards.json`, `web/data/events.json`)**: synced DokkanDB catalog and event bundles (459 cards enriched with leader skills, passive summaries, kit tags, scores, and DEF values; 17 events updated with refreshed stage/phase data).

## [web-v1.5.6] - 2026-12-31

### Fixed
- **Box Auras (`web/styles/views/box_auras.css`)**: fixed broken relative asset URL (`../assets/lr_lightning.png` → `../../assets/lr_lightning.png`) after moving view stylesheets into `web/styles/views/`.

## [web-v1.5.5] - 2026-12-30

### Changed
- **Frontend Architecture (`web/js/`, `web/styles/`, `web/index.html`)**: split monolithic scripts and stylesheets into domain subdirectories (`base/`, `views/`, `solver/`, `modals/`) and replaced inline header styles with CSS classes.
- **Code Quality (`biome.json`, `package.json`, `tools/run_matrix.py`)**: enforced strict Biome linting and formatting across all web HTML/JS/CSS and JS harness modules.

### Fixed
- **Live E2E & CI (`tests/js_harness/test_web_live_e2e.mjs`, `ui/web_server.py`)**: updated module asset paths for the new layout, relaxed CI startup/request timeouts, and avoided reverse-DNS delays on loopback binds.

## [web-v1.5.4] - 2026-12-30

### Fixed
- **Solver API (`web/js/solver_api.js`)**: extended catalog warmup timeout from 120s to 300s and surfaced an explicit `"warming"` retry message when `/api/health` is still warming at deadline.

### Tests
- **Live E2E (`tests/js_harness/test_web_live_e2e.mjs`)**: added real Python ↔ JS web E2E harness and warmup timeout coverage in `test_web_flows.mjs`.

## [web-v1.5.3] - 2026-12-30

### Web App & UI
- **Missions Modal (`web/js/modals.js`, `web/styles/modals.css`)**: added inline `role="alert"` error banner and Retry button when live `/api/missions` loading fails.

### Tests
- **JS Harness (`tests/js_harness/test_web_flows.mjs`)**: added flow coverage for `/api/missions` failure, error alert rendering, and retry recovery.

## [web-v1.5.2] - 2026-12-30

### Web App & UI
- **Missions Bundle Grid (`web/styles/missions.css`)**: switched `.bundles-grid` from `auto-fill` to `auto-fit` and constrained single-card layouts with `max-inline-size: 560px`.

### Tests
- **JS Harness (`tests/js_harness/test_web_flows.mjs`)**: asserted `.bundles-grid` container rendering and single `.bundle-card` count in missions flow coverage.

## [web-v1.5.1] - 2026-12-30

### Web App & UI
- **Mission Handoff & Rotation Extraction (`web/js/missions.js`, `web/js/solver.js`, `web/js/solver_rotations.js`)**: preserved selected bundle/mission IDs when navigating from `#missions/:eventId` to `#solver/:eventId` and extracted rotation rendering and phase-tab binding helpers into `solver_rotations.js`.

### Tests
- **JS Harness (`tests/js_harness/test_web_flows.mjs`, `tests/js_harness/test_contract_parity.mjs`)**: added mission handoff preservation coverage and a 100-card `solver_engine.js` performance budget check.

## [web-v1.5.0] - 2026-12-29

### Web App & UI
- **Turn Viewer & Rotation Clarity (`web/js/solver.js`, `web/js/solver_turns.js`, `web/styles/solver.css`)**: added rotation turn pills (`data-rot-turn-pill`), off-turn/active-turn opacity dimming, multi-chip mechanic role labels, automatic `applyGlobalTurn(1)` initialization, and sorted shared link badge recomputation with base-link fallback.

## [web-v1.4.0] - 2026-12-29

### Web App & UI
- **Solver Turn Bar, Action Chips & Phase Rail (`web/js/solver.js`, `web/js/solver_api.js`, `web/js/solver_engine.js`, `web/js/solver_render.js`, `web/styles/solver.css`, `web/styles/box.css`)**: added global turn selector bar, per-card mechanic action chips with colored keywords, boss phase rail, `forms` normalization, repositioned tile external link button, and raised tactical notes limit (`6` -> `14`).
- **Boss Playbook Modal Refactor (`web/js/modal_boss.js`, `web/styles/modals.css`, `tests/js_harness/test_web_flows.mjs`)**: filtered card-level tactical notes from global notes, added boss phase icon helper, refreshed modal styles, and updated JS flow assertions.

## [web-v1.3.0] - 2026-12-29

### Web App & UI
- **Dynamic Rotation Toggle (`web/js/solver.js`, `web/styles/solver.css`)**: added inline `TURN 1 / AFTER INTRO` tabs inside dynamic rotation cards to preview Slot 1 -> Slot 3 floater swaps and transition notes.
- **⌘K Command Palette Visual Refresh (`web/js/modals.js`, `web/styles/modals.css`, `web/styles/box.css`, `tests/js_harness/test_web_flows.mjs`)**: added event thumbnails, switched unit results to framed `.cmdk-unit-tile` grids (6 columns desktop / 4 columns mobile) with SEZA/EZA/LR badges and effects, increased default unit results to 24 (all matches when searching), and updated `test_web_flows.mjs`.

### CI & Data Sync
- **Anti-Regression Guard (`.github/workflows/sync-web-data.yml`)**: added `BEFORE_CARDS`/`BEFORE_EVENTS` shrink checks during web bundle verification.

## [web-v1.2.2] - 2026-12-28

### Web App & UI
- **Modals & Navigation Streamlining (`web/js/modals.js`, `web/js/modal_boss.js`, `web/js/box.js`, removed `web/js/modal_unit.js`)**: removed the redundant Unit Inspector modal (opening DokkanDB card pages from `⌘K`), added backdrop click-to-close on dialogs, buffered mission checkbox changes until Solve, and fixed Share modal owned-count fallback.

### Backend & Data
- **HTTP Backlog & Demo Box Removal (`src/dokkan_scouter/ui/web_server.py`, `tools/export_web_data.py`, `.github/workflows/sync-web-data.yml`, removed `web/data/demo_box.json`)**: increased the local web server listen backlog for parallel ES module bursts and removed unused `demo_box.json` generation and sync steps.

## [web-v1.2.1] - 2026-12-28

### Web App & UI
- **Touch & Keyboard Accessibility (`web/styles/box.css`, `web/js/events.js`)**: revealed external card links on `:focus-within` and touch devices (`@media (hover: none)`), and removed redundant `role="link"` from table rows in the events view.
- **Empty Box Solver Fallback & Flow Coverage (`src/dokkan_scouter/ui/web_server.py`, `tests/js_harness/test_web_flows.mjs`, `tests/js_harness/test_contract_parity.mjs`)**: aligned `/api/solve` empty `ownedIds` handling with client-side BiS fallback and expanded web/contract parity test coverage.

## [web-v1.2.0] - 2026-12-28

### Web App & UI
- **Box Visuals & Bulk Controls (`web/js/box.js`, `web/styles/box.css`, `web/assets/lr_lightning.png`)**: added official EZA/SEZA badges, LR lightning card overlay, rainbow star Hidden Potential fill, bulk HiPo selector, and filter reset button.
- **Solver API Module & Link Tooltips (`web/js/solver_api.js`, `web/js/solver.js`, `web/js/solver_render.js`, `web/styles/solver.css`, `web/data/link_skills.json`)**: extracted `/api/health` warmup polling and `/api/solve` orchestration into `solver_api.js`, added Lv.10 link skill badges with effect tooltips, and enabled direct click-to-exclude on owned cards alongside a discreet DokkanDB link button.
- **Mobile Navigation & Modals Polish (`web/index.html`, `web/js/modals.js`, `web/styles/base.css`, `web/styles/events.css`, `web/styles/modals.css`)**: added SVG icons to the mobile bottom tab bar, refined responsive breakpoints, and eliminated stale-row flashes in the Stage Missions modal with per-stage caching.

### Data & CI
- **Exporter & Web Matrix (`tools/export_web_data.py`, `web/data/*.json`, `.github/workflows/web-release.yml`, `tests/js_harness/test_web_flows.mjs`)**: refreshed `cards.json` (TUR/LR filtered with EZA/SEZA flags), `events.json` (normalized stage labels), and `link_skills.json`, and migrated `web-release.yml` to `tools/run_matrix.py --tier web --strict-sla`.

## [web-v1.1.3] - 2026-12-27

### Web App & UI
- **Precision Glass Solver Loader & Error Recovery (`web/js/solver.js`, `web/js/solver_engine.js`, `web/js/solver_render.js`, `web/styles/solver.css`, `web/assets/loader/`)**: added the animated Precision Glass v6 solver loader card, increased `SOLVE_TIMEOUT_MS` from `15s` to `30s`, kept the subheader visible during solver errors, and cleared stale errors on event/stage/difficulty/pool changes.
- **Enriched Event Data (`web/data/events.json`)**: refreshed 50 challenge events with expanded stages, missions, bundles, phases, and gimmick metadata.

## [web-v1.1.2] - 2026-12-27

### Web App & UI
- **Catalog Warmup Coordination & Timeout Retry (`web/js/store.js`, `web/index.html`, `web/js/solver.js`, `tests/js_harness/test_web_flows.mjs`)**: tracked `store.catalogReady` from `/api/health`, waited for catalog warmup before dispatching `/api/solve`, retried automatically on warmup-induced timeouts, and displayed a dedicated cache warm-up loading state.

## [web-v1.1.1] - 2026-12-27

### Web App & UI
- **Modular JS Split (`web/js/modals.js`, `modal_unit.js`, `modal_boss.js`, `solver.js`, `solver_engine.js`, `solver_render.js`)**: extracted Unit Inspector, Boss Playbook, pure client-side solver engine, and template renderer into dedicated ES modules under the 1,000-LOC cap.
- **Box & Solver Layout Polish (`web/js/box.js`, `web/styles/box.css`, `web/styles/solver.css`)**: removed redundant caption metadata, prevented box tile captions from colliding with the HiPo button, refined floater card spacing/badges, and normalized cross-browser `<select>` picker icons.

## [web-v1.1.0] - 2026-12-27

### Web App & UI
- **Official Composite Card Frames & Variant Badges (`web/js/store.js`, `web/js/box.js`, `web/js/solver.js`, `web/js/modals.js`, `web/styles/*`)**: routed card thumbnails and layers through the cached `/api/asset` proxy with official DokkanDB rarity/type frames and `ALT` / `BASE` art-variant badges.
- **Box Multi-Select & Quick HiPo Cycling (`web/js/box.js`, `web/styles/box.css`)**: added multi-select bulk ownership actions, direct DokkanDB links, and inline Hidden Potential cycling.
- **Unit Inspector Transformations & Solver Cleanup (`web/js/modals.js`, `web/js/solver.js`, `web/styles/modals.css`, `web/styles/solver.css`, `tests/js_harness/test_web_flows.mjs`)**: added transformation form switching, Leader Skill display, and HiPo slider in the unit inspector; deduplicated art variants canonically and removed the Bench section from the solver view.

### Backend & Data
- **Asset Proxy, Live Filtering & Exported Forms (`src/dokkan_scouter/ui/web_server.py`, `tools/export_web_data.py`, `web/data/*.json`)**: added `/api/asset` disk caching, unreleased card filtering in `/api/solve`, and live-filtered `cards.json` / `events.json` / `demo_box.json` exports including transformation metadata.

## [web-v1.0.1] - 2026-12-27

### Web App & UI
- **Bench Shortlist Actions & Solve Cancellation (`web/js/solver.js`, `web/js/modals.js`)**: added interactive bench shortlist slot-swap and `Don't Own` exclusion actions, aborted stale in-flight solve requests on event/stage/difficulty/pool changes, and simplified mission modal loading.
- **Responsive Events Table (`web/styles/events.css`)**: switched `.events-table` to `table-layout: fixed` with `@container (max-width: 1040px)` column sizing rules.

### Backend & CI
- **Solver API & Web Flow Tests (`src/dokkan_scouter/ui/web_server.py`, `tests/js_harness/test_web_flows.mjs`, `.github/workflows/web-release.yml`)**: added `ownedIds` override support and removed global solve serialization lock in `web_server.py`, and wired automated `node --test` web flow checks into `web-release.yml`.

## [web-v1.0.0] - 2026-12-27

### Web App & UI
- **Event Clearing Companion (`web/index.html`, `web/styles/*`, `web/js/*`)**: initial stable release featuring **Events**, **Team Solver**, **Local Box**, **Missions**, **Unit Inspector**, **Boss & Playbook**, and **Command Palette (`⌘K` / `Ctrl K`)**.
- **Versioning, Icons & Assets (`web/index.html`, `web/assets/icons/*`, `web/js/modals.js`)**: added `#web-version` badge synced from `/api/health`, official Dokkan Scouter and `[Once]` passive icons, and official Support Item / Support Memory thumbnails.
- **Box, Solver & Navigation (`web/js/box.js`, `web/js/solver.js`, `web/js/missions.js`, `web/js/modals.js`)**: owned-by-default box with `localStorage` exclusion toggles, `55%` default Hidden Potential with dupe pip selector, distinct Leader/Friend highlights, stage-scoped mission filtering with automatic reset on event/stage/difficulty changes, expanded Tactical Telemetry with loadout preview, and OS-aware shortcut hints (`⌘K` / `Ctrl K`).

### Backend & Data
- **Python AI Solver API (`src/dokkan_scouter/ui/web_server.py`, `tools/export_web_data.py`)**: served static `web/` assets alongside `/api/health`, `/api/missions`, and `/api/solve` backed by `DokkanConstraintSolver`, paired with full DokkanDB catalog and mission exports (`1,144` playable units).

### CI & Release
- **Dedicated Web Release Pipeline (`.github/workflows/web-release.yml`, `tests/ci/test_version_parity.py`)**: added JS syntax checks, `__web_version__` parity validation against `web/index.html`, and curated notes-only release publishing.
