# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v5.8.2] - 2026-12-31

### Fixed
- **Desktop API Category Hydration (`ui/desktop_api.py`)**: returned already-cached category cards synchronously (`max_uncached_fetches=0`) and moved uncached category pool fetches to a background thread (`_start_category_hydration`) to prevent 30s UI timeouts.

## [v5.8.1] - 2026-12-31

### Fixed
- **Desktop API Catalog Resolution (`ui/desktop_api.py`)**: stopped short-circuiting category pool resolution when 6+ warm cards already matched, cached resolved category pools per query key, and added on-demand cached hydration for missing `ownedIds` outside the warm pool.

## [v5.8.0] - 2026-12-31

### Added
- **Boss Stage Parsing (`integrations/dokkandb/stage_parser.py`, `ai/models/boss_models.py`)**: parsed scripted AI actions, 2nd SA multipliers/damage, enemy crit chance/DEF ignore, Ki sphere burn damage, aura ATK debuffs, category weakness debuffs, and DokkanDB edge cases (`eff=22` name-only fallback, `eff=27` stacking crit, `eff=30` orb damage).
- **Card Mechanics Extraction (`ai/models/`, `ai/parsers/`)**: added orb scaling (`atk_per_orb_pct`, `def_per_orb_pct`, `heal_hp_per_orb_pct`), passive/active cleanse, HP boost, exchange skill detection, and standby/domain flags from structured DokkanDB payloads.
- **Solver Scoring & Damage Simulation (`ai/solver/`)**: integrated 2nd AoE damage and crit DEF ignore into damage simulation, added orb-support candidate bonus, and scored aura counters, boss weakness categories, Ki sphere burn risk, scripted AI scouter synergy, cleanse, HP boost, and orb scaling.

### Fixed
- **Desktop UI Serialization (`ui/desktop_serializers.py`)**: formatted raw `{passiveImg:...}` tokens into readable labels in `serialize_card` output.

## [v5.7.3] - 2026-12-31

### Fixed
- **Web App Assets (`web/styles/views/box_auras.css`)**: fixed the relative path to `lr_lightning.png` after the `web/styles/views/` modularization (paired with `web-v1.5.6`).

### Changed
- **Tests & Benchmarks (`tests/`, `tools/benchmarks/`)**: consolidated AI tests into black-box integration checks, added CSS relative asset URL invariant checking, isolated `ToolLocator` tests from monkeypatches, marked fast EZA scenarios, and expanded hot-path benchmarks (`bench_hotpaths.py`, `bench_vision.py`).

## [v5.7.2] - 2026-12-30

### Added
- **Frontend Tooling (`package.json`, `biome.json`, `tools/run_matrix.py`, `.github/workflows/`)**: added strict Biome (`@biomejs/biome` 2.6.12) frontend lint/format enforcement to `fast`, `web`, `pr`, and `release` matrix tiers and wired `npm ci` caching into CI/release workflows.

### Changed
- **Web App Structure (`web/js/`, `web/styles/`, `web/index.html`)**: modularized web JavaScript and CSS into domain subdirectories (`base/`, `views/`, `solver/`, `modals/`) and updated recursive JS/test discovery (`rglob`) across invariants and web harnesses (paired with `web-v1.5.5`).
- **Desktop UI (`src/dokkan_scouter/assets/ui/`, `tests/js_harness/`)**: replaced inline styles with CSS classes, improved semantic HTML landmarks (`<section>`), and aligned JS/HTML/CSS assets and test harnesses with strict Biome rules.

### Fixed
- **Web Server & CI (`web_server.py`, `test_run_matrix.py`, `test_web_live_e2e.mjs`)**: skipped reverse-DNS lookups on loopback HTTP binds, eliminated Windows parallel log races, and relaxed CI startup/request timeouts for live web E2E tests.

## [v5.7.1] - 2026-12-30

### Added
- **CLI (`__main__.py`)**: added `--host` and `--port` flags forwarded to `web_server.main` in `--web` mode.
- **Verification Matrix (`tools/run_matrix.py`, `AGENTS.md`)**: added `smoke` tier (`ruff`, `Web JS Syntax`, `@pytest.mark.fast`) and wired `Web Live E2E Harness` (`tests/js_harness/test_web_live_e2e.mjs`, `tests/harness/run_live_web_server.py`) into `web` and `pr` tiers.

### Changed
- **AI Solver (`leader_selection.py`, `scoring_profiles.py`)**: rewarded 220% leader boosts, effective roster leader coverage above 170%, and HP leader stat surplus.
- **Desktop UI (`desktop_device.py`, `desktop_api.py`)**: extracted device, ADB, scrcpy, and diagnostics operations into `DesktopDeviceService`.
- **Tests (`tests/`)**: replaced monkeypatches with `FakeDokkanDBClient`, `ConfigurableDokkanDB`, and `FakeDesktopADB` error hooks; marked algorithmic fallback test as `fast`.

### Fixed
- **Web Solver API (`web/js/solver_api.js`)**: extended catalog warmup timeout from 120s to 300s and surfaced an explicit retry message when warmup is still in progress (paired with `web-v1.5.4`).

## [v5.7.0] - 2026-12-30

### Automation, Core & ADB
- **Safety Policies (`automation/tasks/`, `core/bot_engine.py`)**: enforced `stone_guard`, `watchdog_timeout_s`, and `auto_pause_on_disconnect` across farming and box-scanning flows, with Dragon Stone branch handling in `task_recovery.py`.
- **ADB & Studio State (`integrations/adb_client.py`, `core/system_tools.py`)**: tracked `last_latency_ms`, added studio state path resolution, and extended `ToolLocator` helpers and `start_scrcpy` video profile support.

### Desktop UI & Queue
- **Queue Persistence & API (`ui/desktop_queue.py`, `ui/desktop_api.py`)**: persisted studio queue/safety state, added `start_queue_job`, `pair_wireless`, and `toggle_scrcpy` video profile controls.
- **Studio Views (`assets/ui/`)**: wired safety toggles (`stone_guard`, `auto_pause_on_disconnect`, `stop_on_box_full`), scrcpy profile badges, and wireless pairing modal flows.

### Web App & UI
- **Missions Modal (`web/js/modals.js`, `web/styles/modals.css`)**: added inline `role="alert"` error banner and Retry button when `/api/missions` fails (paired with `web-v1.5.3`).

### Tests
- Added unit, harness, and JS flow coverage across `tests/integrations/`, `tests/core/`, `tests/automation/`, `tests/ui/`, `tests/harness/`, and `tests/js_harness/`.

## [v5.6.2] - 2026-12-30

### Web App & UI
- **Missions Bundle Grid (`web/styles/missions.css`)**: switched `.bundles-grid` to `auto-fit` and capped `:only-child` bundle card width at `560px` (paired with `web-v1.5.2`).

### CI, Tooling & Tests
- **Release Smoke Check (`.github/workflows/release.yml`)**: added `--web` `/api/health` startup verification for Windows and macOS release artifacts.
- **Matrix JS Syntax Gate (`tools/run_matrix.py`)**: extended `node --check` validation to cover `src/dokkan_scouter/assets/ui/js`.
- **Test Harness & Hygiene (`tests/`)**: extracted reusable `tests/harness/live_web_server.py` with real `web/` E2E coverage, consolidated `core`/`ci`/`tools` fixtures, and removed redundant box/re-export/duplicate unit tests.

## [v5.6.1] - 2026-12-30

### Desktop UI
- **Tactical Notes Extraction (`ui/desktop_tactical.py`, `ui/desktop_tactical_notes.py`)**: extracted tactical playbook notes builders and `fmt_m` helper into a dedicated module while preserving public exports.

### Web App & UI
- **Mission Handoff & Rotation Helpers (`web/js/missions.js`, `web/js/solver.js`, `web/js/solver_rotations.js`)**: preserved selected mission IDs during `#missions/:eventId` to `#solver/:eventId` navigation via a one-shot handoff flag and extracted rotation markup/tab helpers into `solver_rotations.js` (paired with `web-v1.5.1`).

### CI, Benchmarks & Tests
- **CI & Vision Benchmark (`.github/workflows/ci.yml`, `tools/benchmarks/bench_vision.py`)**: added `macos-latest` to the CI matrix and added a worst-case full-scan `UNKNOWN` frame scenario.
- **Test Suite Hygiene (`tests/`)**: relocated stats/fallback unit tests, consolidated fixtures across solver/core/tools suites, and added JS studio flow, mission handoff, and 100-card solver budget tests.

## [v5.6.0] - 2026-12-29

### Integrations
- **Stage Parser Modifiers (`integrations/dokkandb/stage_parser.py`)**: extracted percentage-based turn damage (`pct_turn_damage`), guaranteed-crit SA flags (`sa_crits`), DR/crit disable flags (`disables_dr`, `disables_crit`), and per-attack-received / per-attack-performed ATK ramping.

### AI Combat & Solver
- **Boss & Defense Models (`ai/models/boss_models.py`, `ai/models/defense_profile.py`, `ai/parsers/mechanics_extractor.py`)**: added phase/mechanic fields including `nullifies_guaranteed_hit_turns`.
- **Combat Formulas & Rotation Logic (`ai/combat/card_heuristics.py`, `ai/combat/stats_formulas.py`, `ai/combat/rotations.py`)**: added revive pair rules and team revive spread, `nullifies_guaranteed_hit_turns` handling, stacking temp DR/dodge, dodge/guard `calc_option` support, survive-KO slot flags, and `causality_type=51` timed entry-turn buffs.
- **Damage Simulation & Scoring (`ai/solver/damage_sim.py`, `ai/solver/mechanics_scoring.py`)**: accounted for `disables_dr`, `sa_crits`, `disables_crit`, and sustain bonuses against `%` HP turn damage.

### Catalog & UI
- **Support Memory Catalog & Tactical Notes (`ai/catalogs/support_catalog.py`, `ui/desktop_api.py`, `ui/desktop_tactical.py`)**: verified curated permanent support memories against DokkanDB, passed the 7-unit roster to `build_loadout`, removed duplicate untimed Revive tactical note, and streamlined note builders.

### Web App
- **Turn Viewer & Link Badges (`web/js/solver.js`, `web/js/solver_turns.js`, `web/styles/solver.css`)**: added rotation turn pills, off-turn/active-turn dimming, multiple mechanic chips per unit, initial Turn 1 state application, and sorted link badge recomputation (paired with `web-v1.5.0`).

## [v5.5.0] - 2026-12-29

### AI Combat & Mechanics
- **Standby Conflict Penalty (`ai/parsers/card_mechanics_parser.py`, `ai/solver/gimmick_rules.py`)**: penalized overlapping Standby units on the same team (`-10.0`).
- **Support Item Priority (`ai/catalogs/support_catalog.py`)**: prioritized Ghost Usher (`id: 1700`) for stages with Slot Lock or Turn-1 Slot 0 Super Attacks.
- **Orb-Changing Flag Fix (`ai/parsers/skill_parser_state.py`)**: ensured `has_rainbow_orb_changing` implies `has_orb_changing`.

### Desktop UI & Tactical Notes
- **Transformation Forms & Timing Notes (`ui/desktop_serializers.py`, `ui/desktop_tactical.py`, `tests/ui/test_desktop_tactical_and_queue.py`)**: serialized card transformation `forms` with recommendation/mechanic metadata, expanded phase telemetry, and added structured mechanic timing notes.

### Web App
- **Solver & Boss Playbook Refresh (`web/js/*`, `web/styles/*`, `tests/js_harness/test_web_flows.mjs`)**: added global turn bar, per-card mechanic action chips with keyword color coding, phase rail, boss playbook modal refactor, and increased displayed tactical notes cap (`6` -> `14`) (paired with `web-v1.4.0`).

## [v5.4.2] - 2026-12-29

### Security & CI
- **Hostname Validation in `_parse_stage_ref` (`core/catalogs/boss_catalog.py`)**: replaced substring check (`"dokkandb.com/" in lowered`) with strict `parsed.hostname` validation (`dokkandb.com` or `*.dokkandb.com`).
- **CodeQL Scope (`.github/workflows/codeql.yml`)**: added `paths-ignore: [tests]` to the CodeQL init config.

## [v5.4.1] - 2026-12-29

### CI & Security
- **Action SHA Pinning & CodeQL (`.github/workflows/*.yml`)**: pinned GitHub Actions across `ci.yml`, `release.yml`, `sync-web-data.yml`, and `web-release.yml` to immutable commit SHAs and added `.github/workflows/codeql.yml` for Python and JavaScript/TypeScript scanning.
- **Native GitHub Digests & Required Attestations (`release.yml`, `release_artifacts.py`, `README.md`, `SECURITY.md`)**: removed `SHA256SUMS.txt` generation and release-note embedding in favor of native GitHub Release SHA-256 digests, removed `continue-on-error: true` from `actions/attest-build-provenance`, and documented `gh attestation verify` and running from source.

## [v5.4.0] - 2026-12-29

### AI Combat & Desktop UI
- **Structured Dynamic Rotation Shifts (`ai.combat.rotations`, `ui.desktop_api`, `ui.desktop_tactical`)**: added `build_dynamic_rotation_shifts()` for temporary-intro Guard/DR units (removing the `< 3` phases guard), reused it in `build_dynamic_rotation_notes()`, exposed `dynamic_rotations` in the solver API payload, and appended `Turn 1 → Float` rotation transition notes in `build_tactical_notes()`.

### Web App & CI
- **Dynamic Rotation Toggle & ⌘K Refresh (`web/js/solver.js`, `web/js/modals.js`, `web/styles/*`, `tests/js_harness/test_web_flows.mjs`)**: added inline `TURN 1 / AFTER INTRO` toggles with floater swapping on dynamic rotation cards, upgraded the `⌘K` palette with event thumbnails and framed 6-column/4-column unit tiles (SEZA/EZA/LR effects, default 24 units and all matches on search), and adjusted `box.css` frame sizing (`162%` -> `160%`).
- **Web Data Anti-Regression (`sync-web-data.yml`)**: failed the sync workflow if exported `cards.json` or `events.json` counts shrink below their pre-sync values (paired with `web-v1.3.0`).

## [v5.3.0] - 2026-12-29

### AI Combat, Parser & Solver
- **Dynamic Rotations & Scoring (`ai.combat.rotations`, `ai.parsers.mechanics_extractor`, `ai.solver.*`)**: added `is_first_appearance_slot1_only()` and `build_dynamic_rotation_notes()` for temporary intro Guard/DR units in long events, tightened `_ALLY_LINE_RE`, added fallback defense checks in `score_enemy_conditional_gimmick()`, lowered mirror lead bonus (`24.0` -> `8.0`) with broader non-mirror search (`2` -> `4`), and built solo `eval_team` context for standalone conditional defense evaluation.

### Automation, Vision & ADB
- **Wireless ADB Stability (`integrations.adb_client`)**: switched wireless screencap to PNG (`screencap -p`) with 12s timeout and reconnect/retry on timeout or corrupt frames, expanded lost-device error keywords, and added Wi-Fi -> USB handoff.
- **Vision & Stage Farm (`automation.vision.*`, `automation.tasks.stage_farm`, `assets/templates/glb/popups/`)**: added `GameState.LOADING` detection, `banner_ko.png` and `banner_link_level_up.png` popup templates/ROIs, `post_results` guard on KO, and exponential backoff on screencap errors.

### Web Data
- **Card Dataset (`web/data/cards.json`)**: refreshed exported stats, passive summaries, leader skills, scores, and kit tags across 421 cards.

## [v5.2.0] - 2026-12-28

### Release & Packaging
- **Native Desktop Distributions (`tools/build_exe.py`, `.github/workflows/release.yml`, `.github/scripts/release_artifacts.py`)**: moved `build_exe.py` under `tools/` and switched release artifacts from `.zip` archives to native Windows `--onefile` `Dokkan-Scouter.exe` and macOS `Dokkan-Scouter.dmg` bundles with updated smoke tests and `SHA256SUMS.txt` targets.

### Repository Organization & Cleanup
- **Tools & Docs Layout (`tools/benchmarks/`, `tools/fuzzing/`, `tools/generators/`, `docs/`)**: grouped benchmarks, fuzzers, and generators under `tools/` subdirectories, relocated `ARCHITECTURE.md`, `PRIVACY.md`, and `TERMS.md` under `docs/` (`docs/legal/`), updated CI/test/doc references, cleaned up unused configs and assets (`.prettierrc.json`, `.prettierignore`, `tag_cleared.png`, `passive_once.png`), and updated `.gitattributes`/`.gitignore`.

## [v5.1.2] - 2026-12-28

### Automation, Core & UI
- **Explicit OCR Injection (`automation.vision.engine`, `automation.stamina_meat`, `automation.tasks.base_task`, `automation.tasks.box_scanner`)**: threaded optional `ocr_engine` instances through `Vision`, `get_shared_ocr()`, and stamina refill helpers to remove implicit global OCR coupling in tasks and tests.
- **Category Pool Cache & Web Server Backlog (`core.catalogs`, `ui.desktop_api`, `ui.web_server`)**: added `max_uncached_fetches` to `load_catalog_pool()`, resolved mission category pools from warm/disk caches before network fallback, and increased `ThreadingHTTPServer` listen backlog (`request_queue_size = 64`) for concurrent ES module loads.

### Web App, Exporter & Testing
- **Web Cleanup & Integration Test Coverage (`web/js/*`, `tools/export_web_data.py`, `.github/workflows/sync-web-data.yml`, `tests/*`)**: removed the legacy `demo_box.json` export and `modal_unit.js`, consolidated AI parser/solver test suites, and added catalog, updater, and desktop tactical/queue integration tests (paired with `web-v1.2.2`).

## [v5.1.1] - 2026-12-28

### Vision & Automation
- **Multi-Band ROI Matching & Lazy State Checks (`automation.vision.engine`, `automation.vision.game_state`, `automation.stamina_meat`)**: added `TEMPLATE_MULTI_VERTICAL_ROIS` with cached-half pyramid fallback for HUD auto-battle buttons, short-circuited redundant template lookups in `POST_RESULTS` and `BATTLE_SCREEN`, and removed the redundant `_get_ocr_engine()` wrapper.

### Web Server, Testing & CI
- **Web Server Empty-Box Fallback (`ui.web_server`, `tests/ui/test_web_server.py`)**: treated empty `ownedIds` lists as local box lookups with automatic `bis` fallback when no local box is present (paired with `web-v1.2.1`).
- **Shared Test Harness, Matrix & 2-OS CI (`tests/harness/fake_ocr.py`, `tests/harness/fake_dokkandb.py`, `tests/harness/desktop_contract_bridge.py`, `tools/run_matrix.py`, `.github/workflows/*`, `AGENTS.md`, `ARCHITECTURE.md`)**: extracted shared `FastSyntheticOCR`, `DeterministicStubOCR`, and `FakeCatalogSyncer` stubs, upgraded Python ↔ JS contract parity to real multi-case fixtures, included `Contract Parity Harness` in `--tier web`, added Node.js 24 setup and expanded binary smoke checks in CI/Release workflows, and expanded soak runs to macOS and Windows.

## [v5.1.0] - 2026-12-28

### AI Solver & DokkanDB
- **Multi-Character Mission Enforcement & TUR/LR Filtering (`ai.solver.engine`, `integrations.dokkandb.cache`)**: aggregated multi-character mission deficits jointly in `DokkanConstraintSolver` and introduced `DokkanDBCache.is_tur_or_lr()` to filter playable Lv. 120+ TUR/LR entries consistently.

### Desktop Studio, Testing & CI
- **Queue Studio Extraction & Contract Parity (`assets/ui/js/queue_studio.js`, `assets/ui/scouter.html`, `tests/harness/desktop_contract_bridge.py`, `tests/js_harness/test_contract_parity.mjs`)**: extracted Queue Pipeline Studio into `queue_studio.js` and added a zero-dependency Python ↔ JS contract parity test bridge.
- **5-Tier Matrix & Web Sync Tuning (`tools/run_matrix.py`, `tools/export_web_data.py`, `.github/workflows/web-release.yml`, `.github/workflows/sync-web-data.yml`, `tests/ci/test_architectural_invariants.py`, `AGENTS.md`)**: added `--tier web`, scoped `--tier fast` Pyright to `src/dokkan_scouter`, cached AST reads in CI invariant tests, exported `is_eza`/`is_seza` flags, stage labels, and `link_skills.json`, and updated `sync-web-data.yml` to `actions/cache@v5` and `uv run --no-sync` (paired with `web-v1.2.0`).

## [v5.0.4] - 2026-12-27

### Performance & Data Sync
- **In-Memory DokkanDB JSON Cache (`integrations.dokkandb.cache`, `tests/integrations/test_dokkandb_cache_and_fallback.py`)**: added a thread-safe bounded LRU in-memory JSON cache (1,024 entries) keyed by `(st_mtime_ns, st_size)` with write/`OSError` invalidation and defensive copying in `read_link_skills()`.
- **Web Data Export & Scheduled Sync (`tools/export_web_data.py`, `.github/workflows/sync-web-data.yml`, `tests/tools/test_export_web_data.py`)**: added `--check-updates` live detection, safe `merge_events_preserving_existing()` merging, `cards.json` shrink protection, higher live fetch caps (80 events / 60 stages), and scheduled DokkanDB sync automation (paired with `web-v1.1.3`).

## [v5.0.3] - 2026-12-27

### Web Server & Companion Sync
- **Solver Catalog Warmup & Health Flags (`ui.desktop_api`, `ui.web_server`, `tests/ui/test_web_server.py`)**: added `catalog_status()` / `warm_catalog_cache()` to `DesktopScouterApi`, exposed `catalog_ready` and `catalog_warming` in `/api/health`, added non-blocking background warmup (`prewarm=True`) on server start, and introduced the `--warm-cache` CLI flag for build-time cache pre-warming (paired with `web-v1.1.2`).

## [v5.0.2] - 2026-12-27

### Automation & Vision
- **Farming Stability & Vision Guards (`automation.tasks.*`, `automation.vision.*`, `button_remove_all.png`)**: detected empty 0/3 boost charge bars without a popup, prevented double Confirm taps during `TEAM_EDIT` fade-outs with a cooldown + dimmed-patch guard, debounced transient auto-control disappearance in battle/map, propagated `stop_event` into the Aged Meat stamina refill loop, updated `button_remove_all` template/ROIs, and delegated `FILTER_MODAL` detection to `is_filter_dialog_open`.

### Desktop Studio UI
- **Version Sync & Controls Polish (`assets/ui/scouter.html`, `js/core.js`, `js/modals.js`, `partials/overview.html`, `styles/adb.css`, `styles/desktop_views.css`)**: deduplicated `#ver-lbl` via `[data-version-label]`, auto-scrolled active command palette items into view with responsive max-height, clarified the `USES STA` tag, and normalized cross-browser `<select>` styling.

### Testing, CI & Companion Sync
- **Shared Test Harness & Fast Matrix (`tests/harness/*`, `tests/ci/test_architectural_invariants.py`, `tools/run_matrix.py`, `tools/bench_solver.py`)**: consolidated shared `FakeHTTPTransport`, `FakeADBRunner`, and `FakeDokkanDBClient` stubs across test suites, enforced a 1,000-LOC cap on JS modules, moved JS syntax/harness checks into `--tier fast`, and paired with `web-v1.1.1`.

## [v5.0.1] - 2026-12-27

### Desktop Studio & Packaging
- **macOS Native Window & `.app` Bundle (`build_exe.py`, `ui.desktop_app`, `assets/ui/styles/base.css`)**: switched macOS standalone builds to `--windowed` `.app` bundles by default (with `--console` opt-in), disabled frameless mode on macOS to use native window chrome, and hid the custom titlebar on `darwin`.

### Automation & AI Solver
- **Farming Recovery & Art-Variant Tie-Breaking (`automation.tasks.stage_farm`, `automation.tasks.task_recovery`, `ai.solver.pool`, `tests/automation/test_farming_flows.py`, `tests/ai/models/test_art_variants_and_potential.py`)**: prevented blind recovery taps outside `post_results` screens, guarded team-prep state behind `box_filter_initialized`, and preferred base cards over art variants when deduplication ranks tie.

### Web Server & Companion Sync
- **Cached Asset Proxy & Live-Only Filtering (`ui.web_server`, `tools/export_web_data.py`)**: added disk-cached `/api/asset` PNG proxying with `no-cache` headers on static web files, excluded unreleased cards from `/api/solve`, and added live-timestamp filtering, art-variant links, and transformation forms to web exports (paired with `web-v1.1.0`).

## [v5.0.0] - 2026-12-27

### Breaking & Architecture
- **Legacy CLI & Wizards Removal (`__main__.py`, `ui.cli`, `ui.wizards/*`, `ui.panels`, `ui.briefing`, `ui.formatters`, `ui.report_formatters`, `ui.team_presentation`, `pyproject.toml`, `build_exe.py`)**: removed the legacy terminal CLI and interactive wizards, dropped `questionary`, moved `rich` to dev dependencies, and streamlined the entrypoint to launch Desktop Automation Studio and the Web App directly.

### Desktop Studio & Web App
- **Desktop Bridge, Web Solver & Responsive UI (`ui.desktop_api`, `ui.desktop_queue`, `ui.desktop_serializers`, `ui.web_server`, `web/js/solver.js`, `web/js/modals.js`, `web/styles/events.css`)**: streamlined desktop API/queue serialization, added `ownedIds` override support and lock-free `/api/solve` handling, added bench shortlist swap/exclude actions and in-flight solve cancellation, and improved responsive table layout in the Web App.

### Testing, Benchmarks & Docs
- **JS UI Harness, Consolidated Solver Suites & Matrix (`tests/js_harness/*`, `tests/ai/solver/*`, `tools/bench_hotpaths.py`, `tools/run_matrix.py`, `.github/workflows/web-release.yml`, `AGENTS.md`, `README.md`, `docs/COMMANDS.md`, `docs/architecture_pipeline.svg`)**: added Node-based JS UI flow tests for Desktop Studio and Web App, consolidated solver regression suites, added `bench_hotpaths.py`, integrated JS checks into `run_matrix.py` and `web-release.yml`, and updated documentation and architecture diagrams.

## [v4.9.0] - 2026-12-27

### Web App & Native Automation Studio
- **Independent Web Version (`v1.0.0`) & Native Parity (`v4.9.0`) (`_version.py`, `web/index.html`, `src/dokkan_scouter/assets/ui/scouter.html`, `ui.web_server`, `tests/ci/test_version_parity.py`)**: introduced `__web_version__ = "1.0.0"` for the new standalone Web Event Clearing app (exposed via `/api/health` alongside `core_version`), kept native Desktop Automation Studio aligned with `__version__ = "4.9.0"`, and enforced both in the CI version parity gate.
- **Native Automation Studio Refinements (`src/dokkan_scouter/assets/ui/*`, `ui.desktop_app`, `ui.desktop_queue`)**: added real queue auto-advance, interactive loadable/deletable saved queue presets, queue `Clear` button, clean 3-mode job picker (`EZA 999`, `Stage / Link`, `Box Scan`) with `Auto` stage preset, 3-card Quick Profiles overview, OS-aware shortcut hints (`⌘K` / `Ctrl K`), highlighted active sidebar navigation, macOS HIG-aligned app icon (80.5% grid) and runtime process name, and button metric parity with the web UI.

### AI Solver, Catalog & Audits
- **Mission Solver, Boss Stats & Full Catalog Sync (`ai.solver.mission_solver`, `ai.solver.leader_selection`, `ai.solver.engine`, `integrations.dokkandb.stage_parser`, `ui.web_server`, `tools/audit_dokkandb_mechanics.py`)**: fixed apostrophe category mission parsing, joint Category + Rainbow + Super/Extreme leader feasibility, `parse_numeric_id` trailing-ID extraction, exact HP/multi-enemy formatting, official support item/memory icons, and legacy `causality_type=0` classification in the strict DokkanDB mechanics audit.

## [v4.8.0] - 2026-12-26

### AI Combat, Solver & Storage
- **HiPo-Aware Defense Scaling & Ownership Potential Overrides (`ai.combat.stats_formulas`, `ai.combat.stats_engine`, `ai.combat.card_heuristics`, `ai.solver.scoring_profiles`, `core.storage.ownership_store`, `core.storage.box_store`)**: added `compute_base_def_for_potential` and `potential_percent` support across defense profiles (included in LRU cache keys), added `set_potential` / `get_potential` / `clear_potential` / `potential_map` to `OwnershipStore`, added `update_card_potential` and `sync_owned_cards_into_box` to `box_store`, and merged sibling `ownership.json` entries in `load_existing_box`.

### Integrations & CLI
- **USB Direct Connect, QR SVG & ADB Telemetry (`integrations.adb_discovery`, `integrations.adb_client`, `ui.cli`, `ui.panels`)**: added `is_usb_serial`, `connect_usb`, and `render_qr_svg_data_uri`, prioritized USB in `auto_connect`, added `measure_shell_latency_ms`, `get_device_telemetry`, `restart_server`, `wake_screen`, and `tap_center`, and exposed `connect usb` in CLI and help panel.

### Automation & Core
- **Transition Guards & EZA Status Telemetry (`automation.tasks.base_task`, `automation.tasks.stage_farm`, `core.bot_engine`)**: added cooldown/confirmation guards for `Attempt Again` and fading stage difficulty transitions, added `auto_recover` and `friend_fallback` options to `start_eza_farm`, and enriched `get_status_summary` with run/failure counts, elapsed/average duration, platinum statues, zeni/hour, and win rate.

### Testing
- **Coverage & Harness Updates (`tests/ai/combat/test_stats_engine.py`, `tests/automation/test_stage_farm_and_vision.py`, `tests/core/test_ownership_and_box.py`, `tests/harness/fake_desktop_engine.py`, `tests/integrations/test_adb_discovery.py`)**: added tests for HiPo scaling and cache isolation, transition/modal cooldown guards, ownership potential overrides and box sync, and USB discovery/auto-connect priority.

## [v4.7.1] - 2026-12-16

### Refactoring & Build
- **Module Extractions & `build_exe.py` Cleanup (`ai.combat.stats_formulas`, `automation.tasks.task_recovery`, `ui.desktop_serializers`, `core.system_tools`, `build_exe.py`)**: extracted `stats_formulas` from `stats_engine.py`, `task_recovery` from `base_task.py`, and `desktop_serializers` from `desktop_api.py`, added `read_cached_thumbnail_base64` to `core.system_tools`, and cleaned up `build_exe.py`.

### Testing & CI
- **Desktop UI, Harness & Architectural Invariants (`tests/harness/fake_desktop_engine.py`, `tests/ci/test_architectural_invariants.py`, `tests/ui/*`, `tests/automation/*`, `tests/ai/parsers/*`)**: added `fake_desktop_engine`, aligned unit, automation, UI, and desktop HTML flow tests, and updated architectural invariant gates.

### Documentation
- **Docs & Pipeline Diagram Alignment (`AGENTS.md`, `ARCHITECTURE.md`, `docs/COMMANDS.md`, `tools/generate_diagrams.py`, `docs/architecture_pipeline.svg`)**: updated documentation and regenerated `docs/architecture_pipeline.svg` to reflect the desktop UI and module split.

## [v4.7.0] - 2026-12-15

### Desktop GUI
- **Native PyWebView Desktop Interface (`--gui` / `gui` / `app` / `ui`, `ui.desktop_app`, `ui.desktop_api`, `ui.desktop_tactical`, `assets/ui/`, `pyproject.toml`, `build_exe.py`)**: added a native PyWebView desktop application (`pywebview>=5.0.0`) with interactive sections (`home`, `adb`, `auto_bot`, `box`, `team_ai`), tactical bridge helpers, and PyInstaller `webview` hidden-import support.

### Testing
- **Desktop GUI & HTML Flow Tests (`tests/ui/test_desktop_api.py`, `tests/ui/test_desktop_html_flows.py`)**: added unit and flow tests covering the PyWebView desktop API and HTML/JS UI interactions.

## [v4.6.1] - 2026-12-15

### Automation, Core & Integrations
- **Farming Task Overhaul & `LinkLevelFarmTask` Removal (`automation.tasks.*`, `automation.vision.*`, `core.bot_engine`, `integrations.adb_client`, `integrations.adb_discovery`, `assets/config/settings.yaml`, `ui.cli`, `ui.panels`, `ui.wizards.farming`)**: overhauled `eza_farm`, `stage_farm`, `link_level_deck`, and `base_task`, removed `LinkLevelFarmTask` (`link_level_farm.py`), simplified ADB client/discovery and `bot_engine`, and updated `settings.yaml`, `ui.cli`, `ui.panels`, and `ui.wizards.farming`.

### Testing
- **Farming, CLI & E2E Test Alignment (`tests/automation/*`, `tests/e2e/test_farming.py`, `tests/ui/test_cli_and_wizards.py`)**: aligned farming, CLI/wizard, and E2E test suites with the farming task overhaul and `LinkLevelFarmTask` removal.

## [v4.6.0] - 2026-12-13

### Breaking & Architecture
- **Endgame Runner, Team Formation & `ai_memory.json` Removal (`ai.endgame`, `automation.endgame`, `automation.team_formation`, `core.storage.memory`, `core.bot_engine`, `ui.*`)**: removed the automated endgame runner, automatic team formation, and `ai_memory.json` persistence, streamlining the codebase to a 5-layer `ai/` hierarchy (`models -> parsers -> catalogs -> combat -> solver`).

### AI Solver & Parsers
- **Event Restrictions & Generalized Combat/Solver Mechanics (`ai.models.stage_rules`, `ai.parsers.event_restrictions_parser`, `ai.combat.*`, `ai.solver.*`, `integrations.dokkandb.*`)**: added structured stage rules and event restrictions parsing from DokkanDB stage data, alongside generalized passive/skill parsing, rotation/stats engine updates, damage simulation, gimmick rules, scoring profiles, and mission solver improvements.

### CI/CD, Testing & Docs
- **Test Suite, AST Invariants & Architecture Diagram (`tests/`, `AGENTS.md`, `tools/generate_diagrams.py`, `docs/architecture_pipeline.svg`)**: removed obsolete endgame tests, added unit tests for event restrictions and generalized mechanics, aligned architectural invariants to the 5-layer `ai/` DAG, and regenerated `docs/architecture_pipeline.svg`.

## [v4.5.0] - 2026-12-12

### Architecture & Consolidation
- **Full i18n Layer Removal (`core.i18n`, `assets/locales/en.yaml`, `automation.*`, `ui.*`, `build_exe.py`, `.github/workflows/release.yml`)**: removed `core/i18n.py` and `assets/locales/en.yaml`, inlined English strings across `core/`, `automation/`, and `ui/`, and dropped `locales` bundling/smoke-checks from PyInstaller and release workflows.
- **Tier-0 `card_queries` Extraction & 6-Layer `ai/` DAG (`integrations.dokkandb.card_queries`, `ai.models._coerce`, `ai.*`)**: extracted card query helpers out of `dokkandb/client.py` into `integrations/dokkandb/card_queries.py`, moved `_coerce.py` from `ai/parsers/` to `ai/models/`, and enforced full 6-level `ai/` acyclicity (`models -> parsers -> catalogs -> combat -> solver -> endgame`).
- **Global Strict Pyright (`pyproject.toml`, `src/dokkan_scouter/`)**: expanded strict Pyright `reportUnknown*` checks across the entire `src/dokkan_scouter/` tree.

### CI/CD, Testing & Documentation
- **Expanded AST Invariants & Docs Alignment (`tests/ci/test_architectural_invariants.py`, `tests/`, `AGENTS.md`, `ARCHITECTURE.md`, `README.md`, `docs/COMMANDS.md`, `docs/architecture_pipeline.svg`)**: replaced locale tests with a permanent ban on `core/i18n.py` and `assets/locales/`, enforced the full 6-layer `ai/` DAG in AST gates, and aligned test suites, docs, and the architecture pipeline SVG.

## [v4.4.0] - 2026-12-12

### Architecture & Consolidation
- **Leader Coverage & Box Store Extraction (`ai.combat.leader_coverage`, `core.storage.box_store`, `core.bot_engine`, `automation.tasks.box_scanner`, `automation.endgame.runner`)**: extracted leader-skill coverage evaluation out of `card_heuristics.py` into `ai/combat/leader_coverage.py`, moved `user_box.json` persistence from `automation/scanner/box_storage.py` to `core/storage/box_store.py` with explicit DI, and removed remaining lazy imports from `ai/solver/`.
- **English-Only Interface & Dead Locale Removal (`core.i18n`, `__main__`, `assets/config/settings.yaml`, `ui.*`)**: removed Italian locale (`assets/locales/it.yaml`), `docs/COMMANDS.it.md`, `--lang`/`-l` CLI flag, and `language` config key to keep a single English UI path.
- **Strict Typing, Atomic Writes & Tier-0 DI (`pyproject.toml`, `core.system_tools`, `integrations.*`)**: enabled strict Pyright `reportUnknown*` checks on `core/` and `integrations/`, centralized atomic tempfile writes in `core/system_tools.py`, added `from __future__ import annotations` across `src/`, and injected subprocess/HTTP boundaries in `adb_client`, `adb_discovery`, and `dokkandb/*`.

### CI/CD, Testing & Documentation
- **2-OS CI/Release Parity & AST Invariants (`.github/workflows/`, `build_exe.py`, `tests/ci/test_architectural_invariants.py`)**: narrowed CI/release/build targets to Windows and macOS, added AST gates for English-only locales, centralized tempfile writes, global `from __future__ import annotations`, and zero lazy imports in `ai/solver/`, and aligned tests and docs (`AGENTS.md`, `ARCHITECTURE.md`, `README.md`, `docs/COMMANDS.md`).

## [v4.3.0] - 2026-12-11

### Architecture & Consolidation
- **Acyclic `ai/` Sublayers & Zero Global Singletons (`ai.models.defense_profile`, `ai.combat.*`, `ai.solver.*`, `ui.team_presentation`, `tools.audit_dokkandb_mechanics`)**: moved `defense_profile.py` from `ai/combat/` to `ai/models/` to enforce `models/ -> combat/ -> solver/` acyclicity, eliminated `register_shared_stats_client`/`get_shared_stats_client` in favor of explicit `DokkanDBStatsProtocol` injection with `WeakKeyDictionary`-backed bounded LRU caches, and removed lazy imports from `ai/combat/`.
- **Leaf-Only `core/` Imports from `automation/` (`automation.endgame.*`, `automation.scanner.box_storage`, `automation.tasks.box_scanner`, `core.bot_engine`)**: decoupled `EndgameRunner`, `BoxScannerTask`, and `box_storage` from `core.catalogs`/`core.storage` via explicit dependency injection (`memory`, `stage_loader`, `box_syncer`, `syncer`, `enrich_fn`) wired in `BotEngine`.

### Testing, CI Gates & Documentation
- **Expanded AST Invariants (`tests/ci/test_architectural_invariants.py`)**: added AST gates enforcing leaf-only `core/` imports from `automation/`, zero upward/sibling imports in `core` leaf primitives (`system_tools`, `i18n`), internal `ai/` sublayer acyclicity, and zero global client singletons or hot-path lazy imports in `ai/combat/`.
- **Test Suite Refactoring & CLI E2E Coverage (`tests/automation/test_stamina_meat.py`, `tests/e2e/test_cli_smoke.py`, `tests/integrations/test_adb_client.py`, `tests/`)**: extracted stamina meat tests out of `test_link_level_farm.py` into `test_stamina_meat.py`, moved `TestADBPerformance` into `test_adb_client.py`, added isolated subprocess CLI smoke tests (`test_cli_smoke.py`), and aligned solver/endgame/bot_engine suites and `AGENTS.md`/`ARCHITECTURE.md` to the new DI contracts.

## [v4.2.0] - 2026-12-11

### Architecture & Consolidation
- **Module Decomposition & Coercion Deduplication (`ai.solver.gimmick_rules`, `ai.solver.scoring_profiles`, `ai.parsers.skill_parser_state`, `automation.endgame.retry_policy`, `ai.combat.stats_engine`)**: decomposed >900-LOC modules into focused helpers and deduplicated numeric coercion helpers in `ai.combat.stats_engine`.
- **Legacy Alias & Dead Config Removal (`core.catalogs`, `assets/config/settings.yaml`)**: permanently removed `LEGACY_STAGE_ALIASES` and the unread `device.package_name` key from `assets/config/settings.yaml`.

### Testing, CI Gates & Documentation
- **Tier-0 Integration Suites & Test Splitting (`tests/integrations/`, `tests/ai/solver/`, `tests/automation/`)**: added Tier-0 integration suites (`test_adb_client.py`, `test_adb_discovery.py`, `test_dokkandb_stage_queries.py`) and split monolithic `test_solver_regressions.py` and `test_endgame_runner.py` into focused test modules.
- **3-OS CI/Release Parity, AST Gates & Documentation (`.github/workflows/`, `tests/ci/`, `ARCHITECTURE.md`, `AGENTS.md`, `docs/COMMANDS*.md`)**: enforced 3-OS (`ubuntu`, `windows`, `macos`) parity across CI and release workflows, tightened AST gates (`ai/` zero-I/O, `settings.yaml` AST key usage, zero `LEGACY_STAGE_ALIASES`), and aligned architectural and CLI command documentation.

## [v4.1.0] - 2026-12-11

### Architecture & Consolidation
- **100% Pure, I/O-Free `ai/` Layer (`core.catalogs`, `core.storage`, `ai.*`)**: moved `syncer.py`, `boss_catalog.py`, `category_catalog.py` to `core/catalogs/` and `ownership_store.py`, `memory.py` to `core/storage/`, decoupled `ai/` combat/parser/solver modules via `Protocol`, and removed direct `ui/ -> automation/` imports.
- **Module Decomposition & Lazy Package Root (`ai.solver.leader_selection`, `ai.models.skill_models`, `__init__.py`)**: extracted leader selection from `engine.py` and skill models from `card_models.py` below 700 LOC, and converted `dokkan_scouter.__init__` exports to lazy `__getattr__` loading.
- **Dead Config Pruning (`assets/config/settings.yaml`)**: removed 5 unread configuration keys (`bot.auto_restart_app`, `bot.max_unknown_screens`, `bot.tap_delay`, `farming.friend_refresh_coords`, `vision.debug_save_screens`).

### Testing, CI Gates & Documentation
- **Expanded AST Invariants (`tests/ci/test_architectural_invariants.py`)**: enforced pure `ai/` I/O isolation, mandatory `slots=True` on all `src/` dataclasses, zero `# type: ignore` in `src/`, zero `ui/ -> automation/` imports, and zero unused keys in `settings.yaml`.
- **Test Suite Reorganization & Harness Alignment (`tests/`)**: restructured tests to mirror `src/dokkan_scouter/` (`ai/{models,parsers,combat,solver}`, `automation/`, `core/`, `integrations/`, `ui/`, `tools/`, `e2e/`), fixed stale `conftest.py` rate-limit reset path, and replaced brittle mock/private-internal tests with harness behavioral tests.
- **Documentation & Pipeline SVG (`ARCHITECTURE.md`, `AGENTS.md`, `README.md`, `docs/architecture_pipeline.svg`)**: realigned architectural documentation and generated diagram to the purified 5-layer layout.

## [v4.0.0] - 2026-12-11

### Breaking Changes & Rebranding
- **Full Rebrand to `Dokkan-Scouter`**: renamed the Python package to `dokkan_scouter`, the CLI entrypoint to `dokkan-scouter`, the state/config directory environment variable and default path to `DOKKAN_SCOUTER_HOME` / `~/.dokkan-scouter`, the compiled binary to `Dokkan-Scouter`, and release archives to `dokkan-scouter-*.zip`.
- **Persistence Simplification**: removed `schema_version` fields and legacy migration shims from persistent JSON/YAML state files.

### Architecture & Consolidation
- **100% Pure `ai/` Layer (`automation.endgame`, `ai.*`)**: moved `EndgameRunner` (`runner.py`) and `navigation.py` from `ai/endgame/` into `automation/endgame/`, eliminating all AST layer-boundary exceptions and `BLE001` suppressions in `ai/`.
- **ADB Discovery Extraction (`integrations.adb_discovery`, `integrations.adb_client`)**: split mDNS/wireless pairing, QR code generation, and device discovery helpers out of `adb_client.py` into `integrations/adb_discovery.py`.
- **Function Size & Maintainability**: decomposed oversized functions approaching the 350-LOC cap into smaller single-purpose helpers.

### CI/CD, Testing & Docs
- **Unified Cross-OS Matrix & Release Gating (`.github/workflows/ci.yml`, `.github/workflows/release.yml`, `tools/run_matrix.py`)**: unified Windows and macOS CI execution on `tools/run_matrix.py`, promoted `test_persistence_contracts.py` into `fast` and `pr` tiers, and gated release builds on `needs: [verify]` with `--strict-sla`.
- **Test Harness Refactors (`tests/ui/test_challenge_difficulty.py`, `tests/automation/test_link_farm_speed_revamp.py`)**: aligned test suites, harnesses, and tools with `dokkan_scouter` and refactored challenge difficulty and link-farm speed tests onto fake harnesses.
- **Documentation & Visuals (`README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `docs/architecture_pipeline.svg`, `docs/github/official_banner.png`)**: realigned documentation and architectural diagrams to `Dokkan-Scouter` and added the new `1920x620` official banner.

## [v3.8.0] - 2026-12-11

### ADB Wireless Pairing & CLI Connectivity
- **QR Code, Pairing Code & USB-to-Wi-Fi (`integrations.adb_client`, `ui.cli`, `assets/locales/`, `pyproject.toml`, `uv.lock`)**: added `connect qr` (via `segno`), `connect pair [code]`, `connect wifi` (USB-to-Wi-Fi switch), and persistent `device_id` wireless reconnection across IP/port changes with EN/IT CLI hints and regression tests.

### Generalized Card Mechanics, Combat & Solver
- **Generalized Mechanics Extraction & Parsers (`ai.parsers.mechanics_extractor`, `ai.parsers.*`, `ai.models.*`, `tools/audit_dokkandb_mechanics.py`)**: added unified passive/Super Attack mechanics extraction (scouter, ally cover, counter, SA nullification, Ki absorb, survive KO, action break, reversible exchange) and expanded DokkanDB/skill/passive parser coverage.
- **Boss-Aware Scoring, Rotations & Tactical Presentation (`ai.solver.mechanics_scoring`, `ai.solver.*`, `ai.combat.*`, `ui.team_presentation`)**: integrated boss-aware mechanics scoring, Slot 1 defensive guarantees, Ki-sphere and multiform rotation heuristics, and Slot 1 lethal SA / no-item tactical warnings in team presentation.

### Testing & CI
- **Regression Coverage & CI SLA (`tests/ai/`, `tests/fixtures/mechanics_golden_corpus.json`, `tools/run_matrix.py`)**: added generalized mechanics, multiform, Ki-sphere, and Slot 1 regression test suites, expanded the golden mechanics corpus, and added CI-aware SLA budgets to `run_matrix.py`.

## [v3.7.0] - 2026-12-09

### Architecture, Hygiene & Persistence Hardening
- **Layer Decoupling (`ui.report_formatters`, `ui.formatters`, `ai.solver.team_builder`, `ai.endgame.runner`)**: moved presentation formatting out of `ai/solver/formatters.py` into `ui/report_formatters.py` (re-exported via `ui.formatters`) and removed formatting dependencies from `TeamBuilder` and `EndgameRunner`.
- **350-LOC Function Cap (`__main__`, `ai.solver.damage_sim`, `ai.solver.scoring`, `ui.team_presentation`)**: decomposed oversized CLI, solver simulation/scoring, and team presentation functions into focused helpers below the 350-LOC ceiling.
- **Global `S110` Enforcement & Persistence Backups (`pyproject.toml`, `core.bot_engine`, `ai.catalogs.ownership_store`, `ai.endgame.memory`, `automation/`, `ui.wizards.common`)**: enabled Ruff `S110` across all of `src/` (replacing silent `except: pass` blocks with debug logging) and added automatic `.bak` backup-and-reset on schema-version mismatch or corrupted config/ownership/memory files.

### CI/CD, Invariants & Testing
- **Tightened AST Gates & Harness Suites (`tests/ci/test_architectural_invariants.py`, `tests/ci/test_persistence_contracts.py`, `tests/`)**: enforced the 350-LOC function cap and `ai/**/formatters.py` ban, refactored automation and UI tests onto fake harnesses, and marked heavy fuzz batches as `slow`.
- **CI SLA & Release Binary Smoke Tests (`.github/workflows/ci.yml`, `.github/workflows/release.yml`, `AGENTS.md`, `ARCHITECTURE.md`)**: enabled `--strict-sla` and CI invariant checks on Windows/macOS in CI, added cross-platform PyInstaller binary/asset smoke tests to the release pipeline, and updated architecture documentation.

## [v3.6.1] - 2026-12-09

### CI/CD & Release Pipeline
- **Faster GitHub Actions CI (`.github/workflows/ci.yml`)**: added branch concurrency cancellation, scoped PR runs to `ubuntu-latest` + `windows-latest` with `--tier pr` on Ubuntu and runtime-only checks on Windows/macOS (keeping all 3 OSes and `--tier release` on `main`), limited `soak` to `ubuntu-latest` on schedule/dispatch, and enabled `UV_LINK_MODE=hardlink` on Linux/macOS with `setup-uv` Python/lockfile caching.
- **Parallel & Lightweight Release Workflow (`.github/workflows/release.yml`)**: decoupled `--tier release` verification into a single parallel `verify` job on `ubuntu-latest`, switched Windows packaging from `Compress-Archive` to `7z`, disabled double artifact compression (`compression-level: 0`), and removed redundant `uv`/Python setup in the stdlib-only `release` job.

## [v3.6.0] - 2026-12-09

### Architecture & Subpackage Restructuring
- **Domain Subpackages (`ai/`, `automation/vision/`, `integrations/dokkandb/`, `ui/wizards/`)**: organized flat modules into focused subpackages (`ai/models/`, `ai/parsers/`, `ai/catalogs/`, `ai/combat/`, `ai/solver/`, `automation/vision/`, `integrations/dokkandb/`, `ui/wizards/`) with clean package re-exports and updated cross-layer imports.
- **Zero >1,000-LOC Modules (`ai.combat.rotations`, `ai.models.boss_heuristics`, `ai.endgame.navigation`, `automation.tasks.link_level_deck`, `integrations.dokkandb.stage_queries`, `ui.team_presentation`, `ui.wizards.ai`)**: decomposed remaining oversized modules (`synergy.py`, `boss_models.py`, `runner.py`, `link_level_farm.py`, `client.py`, `briefing.py`, `wizards/challenge.py`) below the 1,000-LOC gate while preserving `v3.5.0` background-task and rate-limit isolation fixes.

### Invariants, Tests & Documentation
- **Strict LOC Cap & Suite Alignment (`tests/ci/test_architectural_invariants.py`, `tests/`, `tools/`, `ARCHITECTURE.md`, `AGENTS.md`)**: enforced the 1,000-LOC cap across all `src/` modules and aligned test suites, benchmarks, fuzzers, and architecture documentation with the new subpackage paths.

## [v3.5.0] - 2026-12-08

### Architecture, Zero God-Modules & Strict AI Typing
- **Final God-Module Decomposition (`ai.rotation_optimizer`, `ai.endgame.retry_policy`, `automation.tasks.link_team_swap`, `integrations.dokkandb_catalog_fetch`, `ui.team_tables`, `ARCHITECTURE.md`)**: extracted rotation optimization from `ai.synergy`, retry policy from `ai.endgame.runner`, team swapping from `automation.tasks.link_level_farm`, catalog fetching from `integrations.dokkandb_client`, and table rendering from `ui.briefing`, removing `_LEGACY_LOC_CEILINGS` to enforce a hard 1,000-LOC cap across `src/`.
- **Strict Layer Boundaries & Pyright `ai/` Hardening (`ui.formatters`, `ai/`, `pyproject.toml`)**: removed legacy `ai.formatters` in favor of `ui.formatters`, banned internal `ai/` parser imports from `ui/`, and enabled strict Pyright `reportUnknown*` error checks for `src/dokkan_eza_link_farmer/ai`.

### Vision Performance, Matrix & Contract Coverage
- **Vision & StateDetector Latency Optimization (`automation.vision`, `automation.screen_finders`, `automation.game_state`, `tools/bench_vision.py`)**: added `get_cached_half_frame`, prioritized `BATTLE_SCREEN` detection with lazy popup caching, and tightened the standard Vision benchmark target (`250ms` local / `600ms` CI over 5 iterations).
- **Soak Audit & Expanded Test Suites (`tools/run_matrix.py`, `tests/ci/test_persistence_contracts.py`, `tests/integration/test_dokkandb_cache_and_fallback.py`, `tests/`)**: wired `tools/audit_dokkandb_mechanics.py --strict` into the `soak` tier, added persistence and DokkanDB cache/fallback contract suites, and aligned all unit/CI suites.

## [v3.4.0] - 2026-12-07

### Architecture, Module Decomposition & Exception Hygiene
- **God-Module Decomposition (`ai.team_models`, `ai.endgame.memory`, `ai.passive_parser`, `automation.screen_finders`, `ARCHITECTURE.md`)**: extracted `RotationPair`/`TeamRecommendation` into `ai.team_models`, `EpisodicMemory` into `ai.endgame.memory`, parser helpers into `ai.passive_parser`, and screen UI finders from `automation.vision` into `automation.screen_finders`, bringing `card_models.py`, `telemetry.py`, and `vision.py` below the 1,000-LOC gate.
- **Layer Isolation, Ruff `BLE001`/`S110` & Dependency Cleanup (`automation.tasks.eza_farm`, `ai/`, `core/`, `pyproject.toml`, `uv.lock`)**: removed direct `cv2` usage from `EZAFarmTask`, enforced Ruff `BLE001`/`S110` with narrowed exception handlers across pure `ai/` and `core/` modules, and dropped the unused `pillow` dependency.

### Performance, Benchmarks & Invariants
- **Solver Caching & Sequential Benchmark Isolation (`ai.solver`, `tools/run_matrix.py`, `tools/bench_solver.py`, `tools/bench_vision.py`)**: cached leader/base evaluations and hoisted rotation invariants in the solver, increased CI headroom for solver/vision benchmarks, and isolated CPU-sensitive benchmarks sequentially in `run_matrix.py`.
- **Tightened CI Invariants & Test Alignment (`tests/ci/test_architectural_invariants.py`, `tests/`)**: removed legacy `cv2` and 1,000-LOC exemptions for refactored modules and aligned AI, automation, core, endgame, harness, UI, and matrix unit suites.

## [v3.3.0] - 2026-12-07

### Damage Engine, Multi-Form Mechanics & Asymmetric Friend Solver
- **Exact Incoming Damage & Multi-Form 55% Evaluation (`ai.damage_engine`, `ai.stats_engine`, `ai.card_mechanics_parser`, `ai.boss_models`, `ai.defense_profile`, `ai.skill_parser`, `ai.dokkandb_parser`, `ai.card_heuristics`, `ai.passive_text_rules`, `ai.support_catalog`)**: added exact damage range and max tankable ATK math (`calculate_damage_range`, `calculate_max_tankable_atk`), structured Active Skill/Domain/Standby/Exchange mechanics parsing, multi-form 55% defense profile evaluation, and detailed boss action/super-attack telemetry models.
- **Phase-by-Phase Simulation & Asymmetric Friend Leader (`ai.solver_damage_sim`, `ai.solver`, `ai.solver_gimmicks`, `ai.solver_pool`, `ai.solver_scoring`, `ai.synergy`, `ai.team_builder`, `ui.briefing`, `ui.wizards_challenge`)**: introduced phase-by-phase defensive damage simulation, asymmetric friend leader ranking/selection, domain clash and weakest-link penalties, and updated briefing/challenge wizard displays.

### DokkanDB Telemetry, Fallback & Offline Audit
- **Stage Parser, Cache Helpers & Dokkan Info Fallback (`integrations.dokkandb_stage_parser`, `integrations.dokkaninfo_fallback`, `integrations.dokkandb_cache`, `integrations.dokkandb_client`)**: extracted pure stage-boss payload assembly, added enemy AI condition fetching and active-event/mission filtering, and added automatic Dokkan Info `:datajson` fallback hydration when the DokkanDB card endpoint is unavailable.
- **Offline Mechanics Audit & Golden Corpus (`tools/audit_dokkandb_mechanics.py`, `tests/fixtures/mechanics_golden_corpus.json`, `tests/`)**: added offline DokkanDB mechanics audit CLI and expanded regression coverage for exact damage math, stage telemetry, multi-form mechanics, asymmetric friend leaders, UI briefings, and golden-corpus invariants.

## [v3.2.0] - 2026-12-06

### Architecture, Module Decomposition & Unified Schema v3
- **God-Module Decomposition (`ai.defense_profile`, `integrations.dokkandb_cache`, `ui.wizards_farming`, `ui.wizards_challenge`)**: extracted `DefenseProfile`/`TeamConditionalBuff` from `ai.card_models`, `DokkanDBCache` from `integrations.dokkandb_client`, and farming/challenge wizards from `ui.wizards` with backward-compatible re-exports.
- **Unified Schema v3 & Layer Isolation (`core.system_tools`, `ai.ownership_store`, `ai.support_catalog`, `automation.vision`, `automation.tasks.link_level_farm`)**: added centralized `CURRENT_SCHEMA_VERSION = 3` and `validate_schema_version`, migrated `OwnershipStore` to `schema_version: 3` with `atomic_write_json`, removed unused HTTP fetching from `ai.support_catalog`, and delegated `cv2.imread` in `LinkLevelFarmTask` to `Vision.load_image`.

### Packaging, Invariants & Testing
- **CI Invariants & Packaging (`tests/ci/test_architectural_invariants.py`, `build_exe.py`, `tools/bench_vision.py`, `ARCHITECTURE.md`)**: enforced strict HTTP-free `ai/`, `cv2`-free `automation/tasks/`, and a 1,000-LOC god-module gate with legacy ceilings; switched PyInstaller packaging to `--collect-submodules dokkan_eza_link_farmer` and added `BATTLE_SCREEN` to the Vision latency benchmark.
- **Test Alignment (`tests/`)**: updated AI, core, endgame, harness, and UI suites for the split modules, unified `schema_version: 3`, `FakeVision.load_image`, and non-mocked CLI/wizard flows.

## [v3.1.0] - 2026-12-06

### Architecture, Resilience & Atomic Persistence
- **Atomic Writes & Config Deep-Merge (`core.system_tools`, `core.bot_engine`, `automation.vision`, `ai/`, `integrations/`)**: added `atomic_write_json` and `atomic_write_yaml` across config and cache persistence, deep-merged user `settings.yaml` onto packaged defaults with schema convergence and corrupted-YAML fallback, and delegated screenshot saving from `BotEngine` to `Vision.save_frame` to remove `cv2` from `core/`.
- **HTTP Boundary Isolation & Diagnostics (`integrations.dokkandb_client`, `integrations.adb_client`, `ai.syncer`, `core.system_tools`)**: moved catalog chunk, thumbnail, retry/429 backoff, and rate-limit cooldown HTTP operations from `DokkanSyncer` into `DokkanDBClient` with client injection, and replaced silent `except Exception: pass` blocks with narrowed exceptions and debug/warning logs.

### Verification Matrix, Tooling & Testing
- **Fast-Tier Invariant Gates & Cleanup (`tools/run_matrix.py`, `tests/ci/test_architectural_invariants.py`, `ARCHITECTURE.md`)**: promoted `test_architectural_invariants.py` and `test_version_parity.py` into `_COMMON_CHECKS` (`fast`/`pr`/`release`), added AST gates banning `cv2` in `core/` and HTTP clients in `ai/`, removed obsolete `tools/self_improve_scanner.py`, and updated `ARCHITECTURE.md`.
- **Expanded & Faster Test Suites (`tests/`)**: added unit coverage for atomic writes, config deep-merge/fallback, `DokkanSyncer` client delegation, and corrupted JSON cache warnings; reused module-scoped `shared_vision` and injected `fake_dokkandb` across automation and endgame suites.

## [v3.0.0] - 2026-12-06

### Breaking Changes
- **Removed Local LLM Advisor (`ai.client`, `ai.llm_advisor`, `ai.team_builder`, `core.bot_engine`, `ui/`, `__main__`, `settings.yaml`)**: removed `DokkanAIClient`, `AIConfig`, `--with-llm`/`--ai-tactics`/`--llm` flags, `status`/`config` AI subcommands, and the `ai:` config section in favor of the deterministic TeamBuilder and `endgame.max_attempts: 5`. Moved `FailureReport` to `ai.endgame.telemetry`.
- **Removed Discord Bot Integration (`integrations.discord_bot`, `pyproject.toml`, `docs/DISCORD_SETUP*.md`, `settings.yaml`)**: dropped `discord_bot.py`, `run_discord_bot`, the `discord` optional dependency extra, `discord:` settings section, and Discord setup guides.
- **CLI Entrypoints Cleanup (`pyproject.toml`)**: removed legacy `Launch-Dokkan-EZALink` and `dokkan-eza-link` script aliases, standardizing on `dokkan-farmer`.

### Architecture, Isolation & Testing
- **5-Layer Isolation & Dataclass Slots (`ai.dokkandb_parser`, `automation.scanner.box_storage`, `integrations.dokkandb_client`, `ai.endgame.runner`, `automation.scanner.session_context`, `automation.stamina_meat`)**: moved `parse_category_leader`/`build_category_leaders_map` to `ai.dokkandb_parser` and `get_user_box_card_ids` to `automation.scanner.box_storage`; enabled `@dataclass(slots=True)` on `EndgameResult` and `ScanSessionContext`.
- **Expanded Invariants & Slow E2E Endgame Suite (`tests/ci/test_architectural_invariants.py`, `tests/e2e/test_e2e_endgame_slow.py`, `tests/`)**: added AST isolation gates for `ui/`, `ai/`, and `automation/`, locale key parity and `settings.yaml` contract tests, new slow E2E `EndgameRunner` behavioral tests, and aligned all suites with the deterministic pipeline.
- **Packaging, CI & Docs (`build_exe.py`, `.github/workflows/ci.yml`, `AGENTS.md`, `ARCHITECTURE.md`, `README.md`, `docs/COMMANDS*.md`)**: pruned removed hidden imports/docs from PyInstaller packaging, simplified CI smoke checks, and updated architecture and CLI references.

## [v2.8.0] - 2026-12-06

### Architecture & Storage Refactoring
- **5-Layer Isolation & AST Invariants (`ARCHITECTURE.md`, `core.system_tools`, `integrations/`, `ai/`, `tests/ci/test_architectural_invariants.py`)**: moved `sanitize_process_env` to `core.system_tools`, decoupled `DokkanDBClient` from `ai.syncer`/`Vision` and `ai/__init__.py` from `BoxScannerTask`, and expanded AST boundary checks across `ai/`, `integrations/`, `core/`, and `ui/`.
- **Single Schema v3 Box Storage (`automation.scanner.box_storage`, `ai.syncer`, `ai.team_builder`, `ai.endgame.runner`, `ui/`, `assets/locales/`)**: removed legacy `config/box.json` fallbacks and pre-v3 migration helpers in favor of strict schema v3 `load_user_box_data` and atomic `save_box` writes.

### Performance, AI Streamlining & Verification Matrix
- **Dataclass Slots & LLM Advisor Cleanup (`ai.boss_models`, `ai.card_models`, `ai.solver*`, `ai.client`, `ai.llm_advisor`, `settings.yaml`)**: enabled `@dataclass(slots=True)` on core AI/solver models and streamlined `DokkanAIClient` and `llm_advisor` payload/parsing helpers.
- **Vision Benchmark & Soak Fuzzers (`tools/bench_vision.py`, `tools/run_matrix.py`, `tests/`)**: added standalone `Vision`/`StateDetector` latency benchmark to the `pr` tier, wired solver/DokkanDB fuzzers into the `soak` tier, and aligned AI, automation, and UI test suites.

## [v2.7.0] - 2026-12-06

### Added & Improved
- **Structured 55%/LL10 Stats Engine & Solver Refinements (`ai.stats_engine`, `ai.skill_parser`, `ai.solver*`, `ai.synergy`, `ai.syncer`)**: deterministic 55% Hidden Potential / Link Lv.10 defense profile evaluation, post-attack DR and multi-turn entrance animation DR parsing, top-K leader rotation reranking, unconditional guard/floater survivability, and transformation ID parsing.
- **Lazy Catalog Pool, OwnershipStore & Redesigned Briefing UI (`ai.ownership_store`, `ai.team_builder`, `ui.briefing`, `ui.wizards`)**: persistent `~/.dokkan-farmer/ownership.json` store, lazy catalog pool hydration without mandatory box scan, interactive ownership management menu, and redesigned Rich team briefing tables with clickable IDs and kit badges.
- **DokkanDB Endpoints & Automatic Legacy Box v3 Migration (`integrations.dokkandb_client`, `automation.scanner.box_storage`)**: cached playable catalog, category ID resolution, HiPo stats, calculator passive, and Lv.10 link skill endpoints; automatic backup-and-migrate (`load_and_migrate_box`) for legacy box schemas (< v3).
- **Expanded Regression Coverage (`tests/`)**: unit and regression suites for `stats_engine`, `OwnershipStore`/lazy box flow, legacy box migration, solver/parser edge cases, and Rich UI briefings.

## [v2.6.0] - 2026-12-06

### Python 3.12+ Runtime & Code Modernization
- **Python 3.12+ Floor (`.python-version`, `pyproject.toml`, `uv.lock`)**: Raised minimum supported Python version to `>=3.12` and aligned Ruff/Pyright targets.
- **Modern Stdlib & Version Module (`_version.py`, `ai/`, `automation/`, `core/`, `integrations/`)**: Extracted `__version__` into `src/dokkan_eza_link_farmer/_version.py` and adopted `enum.StrEnum`, `datetime.UTC`, and `typing.Self`.

### Verification Matrix, Packaging & Release Pipeline
- **4-Tier Verification Matrix (`tools/run_matrix.py`)**: Replaced legacy `scripts/quality_gate.py` and `scripts/test_runner.py` with a unified `fast`/`pr`/`release`/`soak` verification runner and unit coverage (`tests/unit/test_run_matrix.py`).
- **Root Packaging & Release Automation (`build_exe.py`, `.github/scripts/`, `.github/workflows/`)**: Restored root `build_exe.py`, moved `self_improve_scanner.py` under `tools/`, removed legacy `scripts/`, `main.py`, and `data/dokkan_tactical_dictionary.json`, and updated CI/Release workflows (`actions/checkout@v7`, `setup-uv@v10.3.0`, `softprops/action-gh-release@v3`, custom SHA-256 and VirusTotal helpers).
- **CI Invariant & Parity Tests (`tests/ci/`)**: Added automated checks for architectural layer boundaries, version parity, release notes/checksums, and VirusTotal scanning.

### Repository Hygiene & Documentation
- **Line Endings & DevEx (`.gitattributes`, `.prettierrc.json`, `.vscode/settings.json`, `AGENTS.md`)**: Enforced LF line endings across the repository, added `AGENTS.md`, and standardized editor/formatting configs.
- **Updated Guides (`ARCHITECTURE.md`, `README.md`, `docs/`)**: Aligned all CLI, Discord, and build instructions to `python -m dokkan_eza_link_farmer`, `build_exe.py`, and Python 3.12+.

## [v2.5.0] - 2026-12-06

### Modular AI Subsystems & Typed Protocols
- **Modular AI Subsystems (`ai.skill_parser`, `ai.skill_tag_parser`, `ai.passive_text_rules`, `ai.category_catalog`, `ai._coerce`, `ai.solver_gimmicks`, `ai.solver_pool`, `ai.solver_scoring`)**: Decomposed skill parsing, passive text rules, category catalog, type coercion, and solver gimmicks/pool/scoring into focused modules.
- **Typed Protocols (`core`, `automation`, `integrations`)**: Added `VisionProtocol`, `ADBProtocol`, and `BotEngineProtocol` for decoupled, strictly typed interfaces across UI, automation, and engine layers.
- **Architecture Documentation & CI Matrix (`ARCHITECTURE.md`, `.github/workflows/ci.yml`)**: Added `ARCHITECTURE.md` and expanded the CI matrix for cross-platform Windows and macOS verification.

### Settings Schema v3, Packaging & UI Alignment
- **Unified Settings Schema v3 (`assets/config/settings.yaml`)**: Unified configuration under `schema_version: 3`.
- **Packaging & Quality Runners (`scripts/build_dist.py`, `scripts/quality_gate.py`, `scripts/test_runner.py`)**: Updated PyInstaller hidden imports for the modular AI layout and deduplicated test/quality runner logic.
- **UI, CLI, Documentation & Tests (`ui/`, `docs/`, `README.md`, `tests/`)**: Aligned briefings, wizards, formatters, CLI command references, and all test suites with the modular architecture and typed protocols.

### Legacy Module & Dataset Pruning
- **Legacy Modules & Build Script (`ai/models.py`, `automation/tasks/challenge_task.py`, `build_exe.py`)**: Removed monolithic/legacy modules and the deprecated root build script.
- **Obsolete Offline Datasets & Generators (`data/*.json`, `tools/`)**: Removed obsolete offline card datasets (`cards_tactical_matrix.json`, `damage_simulation_benchmarks.json`, `dokkan_cards_post_10th_anniversary.json`), legacy generator scripts, and corresponding obsolete tests.

## [v2.4.0] - 2026-12-05

### Dynamic Stage Resolution & Deterministic CLI
- **Dynamic DokkanDB Stage Resolver & Cache (`ai.boss_catalog`, `integrations.dokkandb_client`)**: Added URL, `event/stage`, and alias stage resolution with persistent disk cache, AoE Super Attack detection, and difficulty-scaled SA estimates.
- **Deterministic CLI & Briefing (`__main__`, `ui.cli`, `ui.wizards`, `ai.formatters`)**: Added `--team`, `--with-llm`/`--ai-tactics`, and `--yes`/`-y` flags, compact 6+1 Rich team summary table, and deterministic tactical guide generation.
- **SoT Defense & Coercion Safety (`ai.passive_parser`, `ai.solver`, `ai.synergy`)**: Added `extract_sot_def_percent`, `estimate_sot_defense`, multi-phase worst-case survival analysis, and boss coercion lock protection.

### Deterministic-First Team Builder & Solver Fixes
- **Deterministic-First Team Builder (`ai.team_builder`, `ai.endgame.runner`, `core.bot_engine`)**: Switched `use_ai_advisor` and `generate_tactics` to opt-in (`False` by default) and removed the static `assets/config/boss_stages.json` catalog in favor of dynamic stage resolution and test fixtures.
- **Solver Generalization & Conditional DR (`ai.solver`, `ai.synergy`)**: Restored enemy-conditional DR matching, enforced orb-conditional Slot 1 guardrails, prevented leader selection inversions on self-EV, and preserved rotation stability under coercion.

## [v2.3.0] - 2026-12-05

### Stamina Meat Refill, Wireless ADB & Local AI
- **Aged Meat Stamina Refill (`automation.stamina_meat`, `ui.cli`)**: Balanced Aged Meat (`S`/`M`/`L`) stamina refill flow with `--meat`/`--no-meat` CLI flags, new templates, and bilingual localization strings.
- **Wireless ADB & Fast-Tap (`integrations.adb_client`)**: Wireless ADB discovery via mDNS/Bonjour, device pairing, and persistent shell fast-tap support.
- **Granite 4 & Local AI Support (`ai.client`, `settings.yaml`)**: Added Granite 4 (`granite4:micro-h`) and `qwen3.5:9b` local AI support with configurable `num_ctx`, `think`, and `keep_alive` options.
- **Regression Test Suites (`tests/`)**: Added new AI and automation regression suites for meat refill, ADB fast-tap, solver/parser regressions, and strict typing alignment.

### Farming Loop, Strict Quality & Datasets
- **Fast Link-Level Farming Loop (`automation.tasks`, `settings.yaml`)**: Updated default configuration, `reset_on_confirm` friend flow, boost `0/3` depletion handling, and team slot badge templates.
- **Strict Linting & Type Checking (`pyproject.toml`, `src/`, `scripts/`, `tools/`, `tests/`)**: Enabled strict Ruff (`select = ["ALL"]`) and Pyright (`strict`) enforcement across source, scripts, tools, and tests.
- **Tactical Datasets (`data/`)**: Regenerated `data/cards_tactical_matrix.json` and `data/damage_simulation_benchmarks.json`.

### Parser, Solver & Vision Fixes
- **EZA/SEZA & Super Attack Metadata (`ai.dokkandb_parser`, `integrations.dokkandb_client`, `automation.scanner`)**: Preserved `super_attack` metadata, EZA/SEZA step-based inference, and public scanner APIs.
- **Passive/Leader Parsing & Slot 1 Survival (`ai.passive_parser`, `ai.solver`, `ai.synergy`)**: Fixed anchored dodge, orb-conditional and ally-guard passive parsing, multi-branch `LeaderSkillSpec` coverage, rainbow mission leader satisfaction, and Slot 1 endgame defensive guarantees.
- **Toggle Detection (`automation.vision`)**: Added green HSV guard for Auto Map/Battle toggles.

## [v2.2.0] - 2026-10-29

### Art Variants, Hidden Potential & AI Wizard
- **DokkanDB Art Variants & Hidden Potential (`ai.art_variants`, `automation.scanner.detail_evaluator`)**: Art variants resolution and canonical Hidden Potential milestones (`0/55/69/79/90/100%`) in solver and Screen 3 scanner.
- **Fresh Scan & Multi-Model AI Wizard (`ui.wizards`, `__main__`)**: Added `--fresh` box scan mode and multi-model local AI wizard.

### Scanner Scaling & Tactical Benchmarks
- **Dynamic Aspect-Ratio Scanner Scaling (`automation.scanner.swipe_controller`, `catalog_matcher`)**: Dynamic 16:9 / 20:9 aspect-ratio scanner scaling.
- **Tactical Scores & Benchmarks (`data/cards_tactical_matrix.json`, `data/damage_simulation_benchmarks.json`)**: Fixed Supreme Kai tactical scores and challenge benchmarks.

## [v2.1.1] - 2026-10-28

### Bilingual Tactical Briefings & Challenge Browser
- **Bilingual Tactical Briefings & Stage Intel (`ai.formatters`, `ai.team_builder`, `ui.briefing`)**: Full localization (Italian and English) for Rich rotation tables, slot roles, defensive badges, and multi-phase enemy telemetry tables.
- **Interactive Challenge Event Browser (`ui.wizards`, `assets/locales`)**: Dynamic querying of DokkanDB challenge quests with standardized cancellation handling across all interactive CLI menus.

### Scanner Filter Detection & Type Safety
- **Character Box Filter Automation (`automation.scanner.filter_manager`, `automation.vision`)**: Robust detection of sort/filter buttons adapting dynamically to screen aspect ratios (16:9 vs modern tall displays) and green back button anchors. Added explicit modal presence verification avoiding blind misclicks.
- **Support Catalog Type Safety (`ai.support_catalog`)**: Fixed Pyright static analysis errors by validating item identifier types before querying dictionary descriptors.

## [v2.1.0] - 2026-10-28

### Core Architecture, Damage Engine & Benchmarks
- **Centralized System Architecture & AppPaths (`core.system_tools`, `core.bot_engine`)**: Centralized single source of truth for runtime directories (`~/.dokkan-farmer/`) and state files with dynamic `DOKKAN_FARMER_HOME` configuration override and seamless fallback for portable PyInstaller distribution.
- **Decoupled Pure Damage Engine (`ai.damage_engine`, `ai.solver`)**: Extracted mathematical formula and Dokkan cyclic type effectiveness into high-performance zero-overhead calculation engine capable of over 1.9M calculations/sec.
- **Mathematical Solver Micro-Benchmark (`tools/bench_solver.py`)**: Introduced standalone micro-benchmark CLI asserting sub-15ms solver latency (measured ~7.7ms) and damage simulation throughput targets.
- **Expanded Invariant Verification & Black-Box Test Harness (`tests/`)**: Over 500 tests including lethal boss phase survival (4.5M+ Super Attacks), multi-category mission satisfaction quotas, and stamina depletion recovery stops.
- **Modular Optional Dependencies (`pyproject.toml`)**: Decoupled `discord.py` into optional extra (`[project.optional-dependencies]`) for lightweight installation, with automated runtime prompts and full CI/CD test coverage.

### CLI, Localization & Packaging Alignment
- **CLI & Localization Alignment**: Updated Italian and English command references and localization bundles (`COMMANDS.md`, `COMMANDS.it.md`, `locales/en.yaml`, `locales/it.yaml`) with canonical `user_box.json` and optional installation commands.
- **PyInstaller Bundling**: Integrated `rapidocr_onnxruntime` and modular damage engine hidden imports into distribution build specs.

## [v2.0.0] - 2026-10-28

### AI Tactical Engine Overhaul & Post-10th Mechanics
- **AI Tactical Engine Overhaul (`ai.solver`, `ai.synergy`)**: Realistic multi-slot combat damage simulation taking pre-attack vs post-attack defense into account. Cards suffering lethal unmitigated damage (>700k against 2.5M-3.5M boss Super Attacks) are strictly disqualified from Slot 1.
- **Post-10th Anniversary Mechanics & Tactical Dictionary (`ai.passive_parser`, `ai.dokkandb_parser`, `ai.card_heuristics`)**:
  - Full passive skill deconstruction extracting unconditional vs timed guard, pre-attack-only damage reduction, on-hit damage reduction, and Ki-dependent defensive thresholds.
  - Evaluation of active skills, standbys, domain fields, and transformation timelines.
  - Offline dataset and extraction tools (`data/dokkan_cards_post_10th_anniversary.json`, `data/dokkan_tactical_dictionary.json`, `data/cards_tactical_matrix.json`, `data/damage_simulation_benchmarks.json`).
- **Tactical Rich Briefing & Terminal UI (`ui.formatters`, `ui.briefing`, `ui.cli`)**:
  - Enhanced Rich tables detailing rotation assignments (Slot 1 Tank vs Slot 2 DPS vs Floater).
  - Clear visual warnings for lethal floater vulnerabilities and pre-attack-only damage reduction dependencies.
  - Fully updated English and Italian localization bundles (`locales/en.yaml`, `locales/it.yaml`).
- **Unified Quality Gate CLI (`scripts/quality_gate.py`)**:
  - Standardized developer toolchain executing `ruff` (lint & format), `pyright` (strict static typing), and `pytest` across dual-granularity tiers (--fast sub-20s, --full comprehensive pre-release matrix).
  - PyInstaller configuration (`build_exe.py`) updated with hidden imports for all new AI tactical modules.

## [v1.9.0] - 2026-10-25

### Pre-Attack Mitigation & Domain Model Decoupling
- **On-Hit Defense & Pre-Attack Mitigation Engine (`ai.synergy`, `ai.syncer`)**: Native detection of passive mechanics activating upon hit. Disqualifies glass cannons from Slot 1, routing them to Slot 2/3 where Super Attacks safely raise DEF before impact.
- **AI Domain Model Decoupling (`ai.boss_models`, `ai.card_models`)**: Decomposed monolithic 1850-line `models.py` into dedicated high-cohesion modules while maintaining full backwards compatibility via facade re-exports.
- **Isolated Stage Farm Integration Harness (`tests/test_stage_farm_integration.py`)**: Extracted slow synthetic ADB loop verification into dual-granularity slow tier, keeping unit test suite strictly under 3 seconds.
- **Declarative Headless CLI Task Orchestration (`__main__`, `ui.cli`)**: Seamless execution of automated tasks (`--eza`, `--link`, `--stage`, `--scan-box`, `--challenge`) with non-blocking lifecycle monitoring.

### Test Runner, Boss Enrichment & Bundling
- **Unified Canonical Test Runner (`scripts/test_runner.py`)**: Consolidated test execution into a single entry-point supporting both rapid developer feedback (`fast`) and full pre-release test matrix verification (`full`), eliminating redundant runner scripts (`fast_test.py`, `run_fast.py`).
- **DokkanDB Boss Category & Class Enrichment**: Enemy data parser now populates boss category names and Super/Extreme typing for exact conditional passive evaluations.
- **PyInstaller Modular Subsystem Bundling**: Configured standalone distribution script with complete AI subpackage hidden imports.

## [v1.8.0] - 2026-10-25

### Modular Architecture, Fuzzer & Performance Benchmarks
- **Bespoke DokkanDB Offline Fuzzer (`tools/fuzz_dokkandb_offline.py`)**: Lightweight, self-contained fault-injection testing engine validating network drop resilience, malformed JSON structures, and defensive parsing without heavy external frameworks.
- **ScanSessionContext Decoupling (`automation.scanner.session_context`)**: Encapsulated scan state, catalog cache, and screen positions into an immutable session context, completely isolating card registration from task instances.
- **Modular UI Component Architecture (`ui.panels`, `ui.briefing`, `ui.wizards`)**: Decomposed monolithic terminal CLI into dedicated presentation panels and interactive wizards, shrinking `TerminalCLI` to under 500 lines.
- **Modular AI Subsystems (`ai.synergy`, `ai.llm_advisor`, `ai.formatters`)**: Isolated rotation synergy heuristics, tactical LLM advisor prompting, and team presentation logic into dedicated single-responsibility packages.
- **Continuous Memory & Latency Vision Benchmarks (`tests/test_vision_performance.py`)**: Added a 200-cycle ADB screencap and template matching regression benchmark verifying sub-10ms ROI execution and zero unbounded heap growth.
- **Unified Canonical Test Runner (`scripts/test_runner.py`)**: Consolidated test execution into a single entry-point supporting both rapid developer feedback (`fast`) and full pre-release test matrix verification (`full`), eliminating redundant runner scripts (`fast_test.py`, `run_fast.py`).

### Thread Safety, Parsing Defensiveness & Test Tiers
- **Thread-Safe Screencap Buffer Allocation**: Synchronized frame buffer reuse in `ADBClient` with thread lock protection.
- **Leader Parsing Defensiveness**: Hardened `parse_leader_spec` in `ai.syncer` against non-string headers and malformed category schemas.
- **Dual-Granularity Test Suite Marking**: Explicitly designated all heavy integration tests with `@pytest.mark.slow`, preserving strict sub-3s targets for fast feedback runs.

## [v1.7.0] - 2026-10-25

### Virtual Clock Harness & Generative Solver Fuzzing
- **In-Memory Virtual Clock Test Harness (`tests/harness/fake_clock.py`)**: Intercepts `time.sleep`, `time.time`, and `time.monotonic` in integration tests, executing long asynchronous farm loops instantly without real-time CPU idle delays.
- **Generative Solver Fuzzing Tooling (`tools/fuzz_team_solver.py` & `tests/test_solver_fuzz.py`)**: Procedural fuzzing engine stressing `DokkanConstraintSolver` across randomized candidate pools and mission criteria to guarantee mathematical invariants (zero crashes, 6 distinct cards, full constraint satisfaction).
- **Canonical Telemetry Data Models & Serialization (`ai.models`)**: Centralized `FailureReport` dataclass and added full dictionary serialization (`to_dict` / `from_dict`) on `TeamRecommendation`.
- **End-to-End Black-Box TeamBuilder Verification (`tests/test_team_builder_blackbox.py`)**: Validates complete box-to-recommendation pipeline in isolation from internal scoring heuristics.

### Solver Contracts & Legacy Pruning
- **Strict Rainbow (5-Typing) Solver Filtering**: Constraint solver now preemptively verifies that leader candidates cover all 5 elemental types when evaluating rainbow missions, immediately rejecting incomplete candidate pools.
- **Solver Degradation Contract**: Enforced explicit `ValueError` raising when candidate pools cannot satisfy hard mission constraints under a chosen leader.
- **Legacy Grid Scanner & Obsolete Matching (`legacy_grid.py`)**: Dropped legacy grid mode, preloaded thumbnail matching, and coordinate shifting in favor of streamlined detail swipe scanning (`scan_detail_screen`).
- **Deprecated AI Backward-Compatibility Shims**: Purged top-level alias shims (`ai/telemetry.py`, `ai/endgame_runner.py`, `ai/endgame/endgame_runner.py`) in favor of canonical `dokkan_eza_link_farmer.ai.endgame`.

## [v1.6.0] - 2026-10-25

### Multi-Phase Survivability & Tactical AI Horizon
- **Full-Stage Multi-Phase Survivability Heuristics**: Constraint solver now evaluates elemental matchups across all constituent phases and battles, preventing teams that fold in Phase 1 before building defensive stacks.
- **Chronological Phase-by-Phase AI Tactical Guidance**: Restructured local LLM system prompt into clear battle horizons (Turn 1 Opening Barrage, Mid-Phase Stacking & Transformations, Final Phase Boss Finisher).
- **Stage-Wide Survival Mandate**: TeamBuilder payload explicitly instructs the tactical advisor to reject glass cannons lacking early survivability.
- **Cross-Phase Transformation Horizons**: Fine-tuned turn thresholds aligning transforming forms (min_turn <= 3 vs min_turn >= 4) with appropriate battle phases.

## [v1.5.0] - 2026-10-24

### Multi-Enemy Architecture & Category Leader Enrichment
- **Multi-Enemy & Rainbow Boss Phase Architecture**: Native recognition of multi-target battles, rainbow phases (all 5 typings), and cumulative actions-per-turn calculation.
- **Tactical AoE & Debuff Heuristics**: Constraint solver weighting prioritizing AoE units (+25.0) and ATK debuffers (+15.0) in stages lacking status immunities.
- **Official DokkanDB Category Leader Integration**: Live parsing of category leader boost percentages (up to 220%) to enrich candidate viability.
- **Complementary Friend Leader & Rotation Consistency**: Intelligent friend selection algorithm guaranteeing core 200% titular units remain in primary rotations.
- **Rich Terminal Stage Briefing**: Auto-expanding tables for multi-enemy stage mechanics and distinct Friend Leader badge labeling.
- **Boss Phase Typing Semantics**: Replaced placeholder typing with descriptive labels ('Rainbow (5 Enemies: All 5 Types)' or 'Multi-Type (N Enemies)').

## [v1.4.0] - 2026-10-24

### Endgame Isolation, Test Harness & CI/CD Optimization
- **AI Endgame Subsystem Isolation (`ai.endgame`)**: Decomposed monolithic endgame runner and combat telemetry into a self-contained subpackage with thread-safe lazy exports (`__getattr__`) and zero-import decoupling for core bot engines.
- **In-Memory DokkanDB Test Harness (`tests/harness/fake_dokkandb.py`)**: Authoritative, in-memory client and HTTP requests interceptor simulating DokkanDB catalogs, events, and stages with zero network latency.
- **Dual-Granularity Test Runner (`scripts/test_runner.py`)**: Cross-platform CLI runner enforcing sub-3s feedback loops for fast tests (`pytest -m fast`) and comprehensive matrices for pre-release verification (`pytest`).
- **Black-Box Synthetic Integration Tests**: Multi-stage regression suites for EZA climb loops (`EZAFarmTask`) and Link Leveling deck rebuilds (`LinkLevelFarmTask`) powered by synthetic screen generators.
- **Diagnostic Crop Dumps (`save_diagnostic_crops`)**: Automatic persistence of raw screen, banner, and level crops during scanner low-confidence OCR conditions (< 0.85).
- **Scanner Schema Contract Hardening**: Enforced normalized `title`, `rainbow`, `leader_skill`, and `categories` defaults across all serialized card dictionaries.
- **CI/CD Optimization**: Streamlined PR/push CI on fast tests (< 3s) while gating release builds behind the complete multi-OS test matrix.

## [v1.3.0] - 2026-10-24

### Multi-Battle Stages, Support Catalog & Local AI Unification
- **Multi-Battle Stage Architecture**: Native ingestion of sugoroku type 301 events and complete boss phase combat telemetry (HP, ATK, DEF, actions per turn).
- **Curated Tier-1 Support Catalog**: Priority ranking for Whis (40% DR), Ghost Usher, Icarus, and permanent support memories matching team categories.
- **Nuanced Tactical Solver**: Stacking reset awareness across separate battles (-20.0 penalty / +15.0 Turn-1 shield bonus), defensive expiration rules for long fights, and -60.0 glass cannon penalty against Cancels Dodge bosses.
- **Local AI Unification**: Consolidated on local Qwen 3.5 4B with 8K context and zero-latency inference (thinking tokens disabled).
- **7-Unit Dynamic Rotations & Stage Intel CLI**: Rich terminal tables showing stage structure, stacking warnings, and role-badged rotations.

## [v1.2.0] - 2026-10-24

### Modular Box Scanner, Telemetry Freezing & Vision ROI
- **Synthetic Box Scanner Test Harness (`tests/harness/`)**: Fully simulated in-memory ADB and synthetic card rendering frames for reproducible offline testing without physical devices.
- **Selective Memory Telemetry Freezing**: Disabled observation frame accumulation in long-running farming tasks (EZA 999, link leveling) by default, with `--debug-telemetry` CLI flag for on-demand debugging.
- **Live Box Scanner Diagnostic Tool (`scripts/self_improve_scanner.py`)**: Real-time diagnostic script for ADB box scans with automated debug crop dumps.
- **Decomposed Box Scanner Architecture**: Monolithic `box_scanner.py` modularized into domain subpackages (`banner_extractor`, `detail_evaluator`, `catalog_matcher`, `box_storage`, `card_registry`, `filter_manager`, `swipe_controller`), maintaining complete backwards compatibility via `__all__`.
- **Vision Prior Vertical ROI Optimization**: Accelerated template matching on tall aspect ratios (>=1600px) with deterministic vertical search windows and C-contiguous zero-overhead OpenCV processing.
- **ADB Screencap Preallocated Frame Buffer**: Reused contiguous byte buffers across screenshot captures, eliminating GC overhead in fast polling loops.
- **Discord Bot Decoupling**: Lazy-loaded Discord dependencies and wrapped notification callbacks to prevent event loop teardown exceptions from interrupting automation.

## [v1.1.1] - 2026-10-19

### Manual Stage Auto-Clear
- **Manual Stage Auto-Clear until Stamina Depleted (`StageFarmTask`)**:
  - Automatically loops through a manually selected stage in Dokkan Battle until stamina is completely exhausted.
  - Seamless state detection across `STAGE_SELECT`, `FRIEND_SELECT`, `TEAM_CONFIRM`, `MAP_SCREEN`, `BATTLE_SCREEN`, and `RESULTS_SCREEN`.
  - Integrates fast-replay via 'Attempt Again' (Ripeti) and automatically confirms the stamina consumption modal dialog.
  - Terminates cleanly upon encountering `GameState.STAMINA_EMPTY` (Restore STA popup), dismissing the modal without consuming Dragon Stones or Meat.
  - Supports optional maximum runs target (e.g. `stage 10`) and Boost energy toggle (`--boost` / `--no-boost`).
  - Added interactive CLI command `stage` / `farm` (`stage`, `farm`, `repeat`, `clear`).
  - Added standalone CLI flags `--stage [N]` and `--farm [N]`.
  - Added Discord slash command `/stage [runs] [boost]`.
  - Full bilingual localization (English & Italian) and unit test coverage (`tests/test_stage_farm.py`).

## [v1.1.0] - 2026-10-02

### Autonomous Character Box Scanner
- **Autonomous Character Box Scanner (`BoxScannerTask`)**:
  - **On-Device RapidOCR Title Recognition**: Automatically reads card epithets/subnames (e.g. *[Warrior Beyond the Limits]*) directly from character icon thumbnails with zero cloud latency.
  - **Calibrated Physical Row Pitch & Dynamic Micro-Alignment**: Exact `253.0px` row spacing combined with visual anchor matching eliminates pixel drift, guaranteeing zero missed or duplicate cards across hundreds of swipe cycles.
  - **Multi-Anchor Shift Tracking**: Top-row and mid-row anchor persistence to flawlessly stitch rows across swipe boundaries.
  - **Rainbow Star & Copy Tracking**: Chromatic HSV/RGB color analysis reliably detects 100% Hidden Potential rainbow stars and tracks multiple character copies.
  - **Skin & Special Effect Tolerance**: Custom crop isolation and title masking to cleanly recognize cards with animated backgrounds, corner effects (blue, red, pink, rainbow), and Survival Passive frames.
  - **DokkanDB Metadata & Partner Enrichment**: Fetches card IDs, typing, leader skills, passives, categories, link skills, and top linking partner synergies with HTTP 429 exponential backoff retry into `config/box.json`.
  - **CLI Command `--scan-box`**: New command (`--scan-box [N]` or `scan-box` in interactive console) to scan and enrich character boxes autonomously.

### AI Strategy, Rotation Optimizer & Testing
- **AI Strategy, Rotation Optimizer & Team Builder Engine (`dokkan_eza_link_farmer.ai`)**:
  - **Multi-Provider LLM Integration**: Support for DeepSeek (R1/V3) and Qwen (2.5) with `<think>` tag extraction and robust fallback to heuristic algorithmic solvers.
  - **Slot 1 Tank Detection & Rotation Optimizer**: Evaluates guard, damage reduction, DEF stacking, dodge, and Ki links to generate optimal main rotations (Slots 1 & 2) and floaters (Slot 3).
  - **Mission Solver & Bundler**: Automatically parses event mission constraints (e.g. Category restrictions, Rainbow typing, itemless clears) and compiles teams from the player's scanned `config/box.json`.
  - **Challenge Task (`ChallengeTask`)**: Automates mission team synthesis and deployment for endgame challenge events.
- **Unified Testing & Quality Assurance**:
  - Unified test suite in `tests/test_box_scanner.py` (7 comprehensive tests) and `tests/test_ai.py` (11 tests).
  - Formal `rapidocr-onnxruntime>=1.3.0` dependency added to `pyproject.toml`.

## [v1.0.5] - 2026-09-30

### Multi-Stage Link Leveling & Fast-Looping
- **Multi-Stage Link Leveling with Interactive Dropdown**: Added interactive dropdown selection (via `questionary.select` in CLI and choice options in Discord) for Link Level farming locations:
  - *Area 39 Stage 3*: Great stamina-friendly option (also drops green gems) | 5 fights (`area_39_3`).
  - *Area 35 Stage 1*: Good stamina-friendly option (also drops blue gems) | 4 fights (`area_35_1`).
  - *Chamber of Spirit and Time*: Daily event (`spirit_and_time`).
- **Cumulative Card Rarity Flags (`--ur` & `--lr`)**: Added support for combinable CLI and Discord rarity flags (`--ur`, `--lr`, `--ur --lr`, defaulting to both UR+LR when omitted) to target unmaxed cards.
- **Native "Attempt Again" Fast-Looping**: Extracted and integrated high-fidelity `button_attempt_again.png` template (red button at left coordinates `~304, 2045`). Updated `find_attempt_again_button` and `dismiss_results_and_popups` to click "Attempt Again" and confirm the stamina consumption modal (`Please Confirm`), restarting stages directly on `TEAM_CONFIRM` without returning to menus.
- **Area 39 & Area 35 Unique Badge/Title Templates**: Generated high-contrast templates for Area 39 (`badge_area_39.png`, `stage_area39_3.png`) and Area 35 (`badge_area_35.png`, `stage_area35_1.png`), eliminating visual octagon collisions between Quest areas.

### Filter Optimization & Navigation Fixes
- **Single-Setup Filter Optimization**: In `rebuild_team_from_box`, box filters (*Released*, *UR/LR*, and *Level Up Possible*) are now configured and verified **only on the very first run (Run 1)**. From Run 2 onwards, the bot skips the filter menu entirely and immediately clears and populates cards from the already-filtered box.
- **Quest Story Navigation Engine**: Added dynamic multi-scroll handling for Area 35 (2-swipe stage list scroll to reveal Stage 1) and carousel-vs-list discrimination for Chapter 6.
- **Infinite "Advancing stage selection..." Loop**: Adjusted `find_chapter_6` matching threshold from `0.95` to `0.82` (matching rendered font at `0.88`), preventing the bot from falling into `UNKNOWN` fallback tap loops.
- **Clear Screen Button Geometry**: Corrected `find_attempt_again_button` geometry assumption (Dokkan places "Attempt Again" on the left `~0.28 * W` and "OK" on the right `~0.72 * W`).

## [v1.0.4] - 2026-09-28

### Visual Identity, Security & Packaging
- **Dragon Ball Z Dokkan Battle AAA Panoramic Hero Banner**: High-resolution 16:9 visual header featuring Ultra Instinct Goku, Shenron, and holographic HUD telemetry for Link Skill Farming and EZA Lv. 999 (`docs/github/official_banner.png`).
- **Comprehensive Contextual Documentation**: Overhauled `README.md` with complete Dokkan Battle context: Rich terminal dashboard, zero-latency Scrcpy screen mirroring, Discord slash command bot control, detailed automation matrix, and antivirus transparency analysis.
- **Single-Instance Mutex & Process Environment Isolation**: Integrated `SingleInstanceMutex` and runtime environment sanitization in `core/system_tools.py` and `core/updater.py` to prevent multi-instance ADB socket collisions and eliminate PyInstaller `_MEIPASS` variable leakage in child subprocesses.
- **Community Health & Security Infrastructure**: Added GitHub Issue forms (`.github/ISSUE_TEMPLATE/bug_report.yml`, `feature_request.yml`, `config.yml`), `PRIVACY.md` (guaranteeing 100% local execution and zero telemetry), `TERMS.md` (disclaimer of non-affiliation with Bandai Namco/Akatsuki), and `SECURITY.md`.
- **Standalone Distribution Builder**: Introduced clean standalone build pipeline `build_exe.py` targeting `Launch-Dokkan-EZALink.exe` with bundled internal assets.

### Modular Packaging Refactor & Fixes
- **Modular Packaging Refactor (`src/dokkan_eza_link_farmer/`)**: Migrated flat legacy project structure to standard PEP 517/518/621/660 `src/` layout under the package name `dokkan_eza_link_farmer` with Hatchling backend.
- **Root Asset Consolidation**: Relocated all template images, localization catalogs (`en.yaml`, `it.yaml`), and configuration files into `src/dokkan_eza_link_farmer/assets/`, eliminating legacy root duplicates.
- **Streamlined Entrypoint**: Refactored `main.py` into a lightweight, robust 10-line runner delegating execution directly to `dokkan_eza_link_farmer.__main__:main`.
- **Strict Quality Toolchain**: Enforced strict Ruff linting rules (`E`, `W`, `F`, `I`, `B`, `UP`, `SIM`, `ARG`) with `line-length = 100` and Pyright standard mode with 0 errors and 0 warnings.
- **License Clarification**: Updated `LICENSE` to MIT License with explicit author attribution requirement (SolaneHub).
- **Circular Import Elimination**: Implemented PEP 562 dynamic lazy-loading in `core/__init__.py` and reordered `GameState` enum definitions to resolve circular imports between vision and bot engine modules.
- **Asset Filtering in `.gitignore`**: Corrected asset whitelist patterns to track template PNG images inside `src/dokkan_eza_link_farmer/assets/`.
- **DokkanDB Live Event Rotation Test**: Updated test assertion in `tests/test_link_leveling.py` to gracefully handle server-side event rotation and expiration dates.

## [v1.0.3] - 2026-09-25

### Package Management, CI/CD & Quality Gates
- **Modern Package Management with `uv`**: Full project modernization introducing universal lockfile `uv.lock` and Python version pinning via `.python-version` (`3.11`).
- **PEP 735 Dependency Groups**: Standardized developer tooling (`pytest`, `ruff`, `pyright`, `pyinstaller`) under `[dependency-groups]`.
- **Automated CI Workflow**: Introduced `.github/workflows/ci.yml` running format checks, linter, type checks, and pytest on push and pull requests.
- **CI/CD Supply Chain Security & Attestation**: Release workflow now generates cryptographic `SHA256SUMS.txt`, signs build artifacts with Sigstore provenance (`actions/attest-build-provenance`), performs automated VirusTotal antivirus scans (`crazy-max/ghaction-virustotal`), and embeds verification commands directly into GitHub release notes.
- **VS Code Terminal Auto-Activation**: Configured `.vscode/settings.json` to automatically activate the project virtual environment with custom prompt prefix `(dokkan-eza-link-farmer)`.
- **Build Backend Migration to `hatchling`**: Replaced legacy `setuptools` with `hatchling` (PEP 517/518/621/660) in `pyproject.toml`, eliminating obsolete `*.egg-info` generation.
- **Pre-Build Quality Gate**: Enforced strict pre-build validation in release pipeline ensuring builds fail if formatting, linting, or type checking is not clean.
- **Cleaned `.gitignore`**: Removed legacy virtualenv patterns, unused tool caches, and obsolete packaging artifacts while keeping essential configuration files tracked.
- **CLI Commands Documentation**: Updated `README.md` to feature direct execution via `uv run dokkan-farmer`.
- **Linter & Formatting Conformance**: Configured `ruff` with rules `E`, `W`, `F`, `I`, `UP`, `B`, `SIM`, and `ARG`, addressing unused arguments and simplifying conditional blocks across tasks and engine modules.

## [v1.0.2] - 2026-09-23

### Cross-Platform Launchers & Type Safety
- **1-Click Launchers**: Standardized desktop launchers across all platforms named `Launch-Dokkan-EZALink` (`Launch-Dokkan-EZALink.bat` on Windows, `Launch-Dokkan-EZALink.command` on macOS, and `Launch-Dokkan-EZALink.sh` on Linux).
- **macOS Gatekeeper Auto-Unquarantine**: `Launch-Dokkan-EZALink.command` now automatically strips the `com.apple.quarantine` attribute when downloaded via browser, preventing `dlopen` library load security errors.
- **Discord Setup Wizard Strings**: Added complete bilingual localization catalogs (English and Italian) for the interactive Discord setup wizard and link leveling status messages.
- **Windows Standalone Distribution**: Standardized distribution packaging with complete zero-dependency PyInstaller standalone runtime and desktop launcher.
- **Release Naming**: GitHub release titles now display the clean version tag directly (e.g., `v1.0.2`), preventing version number truncation in repository release lists and sidebar.
- **Type Annotations & Diagnostics**: Full codebase type safety pass with zero errors on `pyright` and `ruff`, improving reliability across ADB client, DokkanDB client, game state, and CLI interfaces.

## [v1.0.1] - 2026-09-22

### Localization & Logging Fixes
- **Localization**: Added missing Italian and English translation strings for post-stage advancement (`tasks.stage.post_stage_advance`) and screencap errors (`tasks.stage.screencap_error`).
- **Log output**: Cleaned up repetitive raw fallback log messages during end-of-stage reward/rank-up sequences in Link Level Farm.

## [v1.0.0] - 2026-09-21

### Initial Release: EZA Auto-Climber, Link Leveling & Discord Bot
- **Extreme Z-Battle (EZA) Auto-Climber**:
  - Continuous automated climbing of EZA events up to Level 999.
  - Infinite Zeni grinding via Platinum Hercule Statues past Level 30.
  - Intelligent handling of defeat, victory, friend supporters, and network popups.
- **Link Level Grinder (Chamber of Spirit and Time)**:
  - Automated continuous farming of the *"1. Saiyan Training"* event.
  - Smart Team Cycling (**Auto-Swap**): Automatically replaces units that have maxed all links (Lv. 10) by applying in-game box filters (*Released* & *Level Up Possible*).
  - Boost charge activation support and stamina refill modes.
- **Integrated Discord Bot**:
  - Remote monitoring and slash command control (`/status`, `/screenshot`, `/eza`, `/link`, `/stop`, `/pause`, `/resume`, `/scrcpy`).
  - Real-time high-resolution phone display screen captures sent directly to Discord chat.
- **CLI & Diagnostic Suite**:
  - Interactive colored terminal dashboard.
  - Built-in `--doctor` environment diagnostics (ADB, Scrcpy, connected devices).
  - Zero-latency desktop screen mirroring with Scrcpy.
- **Bilingual Localization**:
  - Full English and Italian support switchable via `--lang` or live `lang` command.
- **Cross-Platform Standalone Builds**:
  - Automated standalone distributions for Windows (x64), macOS (Apple Silicon/Intel), and Linux (x64) via GitHub Actions.
