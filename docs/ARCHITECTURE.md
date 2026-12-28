# Architecture & System Design: Dokkan-Scouter

This document defines the architectural mental model, module hierarchy, state machine invariants, and frozen contracts of `dokkan-scouter`.

---

## 1. 5-Minute Mental Model

<p align="center">
  <img src="architecture_pipeline.svg" alt="Dokkan-Scouter 5-Layer Architecture Pipeline" width="100%">
</p>

The application operates as a deterministic, 5-layer automation and team-building pipeline:

1. **Interactive UI (`ui/`)**: Headless CLI (`ui/cli.py`), Rich status panels, and the native PyWebView Desktop GUI (`--gui`, `ui/desktop_app.py`, `ui/desktop_api.py` + `assets/ui/`) capture user intent and dispatch commands to `core/BotEngine` without touching ADB, OpenCV, OCR, or internal AI parsers. TUI wizards (`ui/wizards/`) are frozen.
2. **Core Lifecycle (`core/`)**: `BotEngine` (`core/bot_engine.py`) orchestrates task execution, `core/catalogs/` (`boss_catalog.py`, `category_catalog.py`, `syncer.py`) and `core/storage/` (`box_store.py`, `ownership_store.py`) own catalog sync and JSON persistence, `core/system_tools.py` provides shared atomic I/O and path primitives, and `core/updater.py` checks GitHub releases.
3. **Automation & Perception (`automation/`)**: Stateless-per-tick farming tasks (`automation/tasks/`) and the character box scanner (`automation/scanner/`) capture frames via `ADBClient` and detect `GameState` via `StateDetector` + `Vision` (`automation/vision/`).
4. **Deterministic AI Solver (`ai/`)**: 100% pure, I/O-free domain engine (`ai/models/`, `ai/parsers/`, `ai/catalogs/`, `ai/combat/`, `ai/solver/`) that parses card/boss mechanics, simulates turn-level combat damage/defense, and solves optimal teams against `BossStage` gimmicks and `ChallengeMission` constraints.
5. **External Integrations (`integrations/`)**: `ADBClient` (`integrations/adb_client.py`) handles low-latency persistent shell I/O and screencaps, `adb_discovery.py` handles emulator/wireless QR pairing and `scrcpy` launching, and `integrations/dokkandb/` provides DokkanDB/DokkanInfo stage queries with local caching and offline fallback.

---

## 2. Unified Modular Architecture (SSOT)

All source code lives under `src/dokkan_scouter/`. This structure is the project's single source of truth:

```text
src/dokkan_scouter/
├── __init__.py                        # Package exports and metadata
├── __main__.py                        # CLI entrypoint (`python -m dokkan_scouter` / `dokkan-scouter`)
├── _version.py                        # Canonical application version metadata (`__version__`)
│
├── ui/                                # Headless CLI, PyWebView Desktop GUI, Rich panels & frozen TUI wizards
│   ├── briefing.py                    # Pre-run configuration and stage briefing panels
│   ├── cli.py                         # Main interactive terminal CLI loop and command dispatch
│   ├── desktop_app.py                 # PyWebView desktop window launcher (`--gui`) and `@include` HTML loader
│   ├── desktop_api.py                 # JS-callable `DesktopScouterApi` bridge (`pywebview.api`)
│   ├── desktop_serializers.py         # Pure JSON payload serializers for desktop UI
│   ├── desktop_tactical.py            # Tactical notes, loadout, and phase telemetry builders
│   ├── formatters.py                  # Rich table formatters for teams and solver summaries
│   ├── panels.py                      # Live status, telemetry, and summary panels
│   ├── report_formatters.py           # Deterministic tactical guide & combat report rendering
│   ├── team_presentation.py           # Solver team explanation, rotation & synergy presentation
│   └── wizards/                       # Frozen TUI workflows: common.py, farming.py, challenge.py, ai.py
│
├── core/                              # Application lifecycle, catalogs, storage, primitives & updater
│   ├── bot_engine.py                  # Central BotEngine and task dispatch
│   ├── catalogs/                      # Catalog sync & loaders: boss_catalog.py, category_catalog.py, syncer.py
│   ├── storage/                       # Atomic JSON persistence: box_store.py, ownership_store.py
│   ├── system_tools.py                # Shared primitive: atomic_write_{json,yaml,bytes}, AppPaths resolution & OS helpers
│   └── updater.py                     # GitHub Releases version check & update notification client
│
├── ai/                                # 100% pure, I/O-free deterministic team solving & combat simulation
│   ├── models/                        # `slots=True` domain models: card_models.py, skill_models.py, defense_profile.py, art_variants.py, boss_models.py, boss_heuristics.py, team_models.py
│   ├── parsers/                       # Skill & mechanics parsers: dokkandb_parser.py, card_mechanics_parser.py, event_restrictions_parser.py, passive_parser.py, passive_text_rules.py, skill_parser.py, skill_parser_state.py, skill_tag_parser.py, mechanics_extractor.py, _coerce.py
│   ├── catalogs/                      # Pure domain catalogs: support_catalog.py, tactical_dictionary.py
│   ├── combat/                        # Turn-level simulation: damage_engine.py, stats_engine.py, stats_formulas.py, card_heuristics.py, leader_coverage.py, rotations.py, synergy.py
│   └── solver/                        # Constraint solver: engine.py, team_builder.py, leader_selection.py, scoring.py, scoring_profiles.py, mechanics_scoring.py, damage_sim.py, gimmicks.py, gimmick_rules.py, mission_solver.py, pool.py
│
├── automation/                        # Screen state machine, OCR, box scanner & stateless tasks
│   ├── stamina_meat.py                # Aged Meat stamina restoration planner & screen inspector
│   ├── vision/                        # engine.py (Vision, frame_context, SHARED_OCR_CACHE), game_state.py (StateDetector, GameState), screen_finders.py
│   ├── scanner/                       # Box scanner pipeline: filter_manager.py, swipe_controller.py, banner_extractor.py, catalog_matcher.py, detail_evaluator.py, card_registry.py, session_context.py
│   └── tasks/                         # Stateless-per-tick tasks: base_task.py, task_recovery.py, eza_farm.py, link_level_deck.py, stage_farm.py, box_scanner.py
│
├── integrations/                      # External I/O boundaries: ADB & DokkanDB/DokkanInfo
│   ├── adb_client.py                  # ADBProtocol & ADBClient: persistent shell, screencap, low-latency input
│   ├── adb_discovery.py               # Emulator auto-discovery, mDNS, wireless QR pairing (`segno`) & `scrcpy` launcher
│   └── dokkandb/                      # client.py, stage_queries.py, card_queries.py, stage_parser.py, dokkaninfo_fallback.py, cache.py
│
└── assets/                            # Bundled static configuration, desktop UI & vision templates
    ├── config/settings.yaml           # Default user configuration and normalized coordinates
    ├── templates/glb/                 # Resolution-normalized OpenCV match templates
    └── ui/                            # PyWebView desktop frontend (`scouter.html`, `css/`, `js/`, `partials/`)

tools/
├── run_matrix.py                      # Cross-OS 5-tier verification matrix orchestrator (`fast`, `web`, `pr`, `release`, `soak`)
├── build_exe.py                       # Standalone PyInstaller build SSOT (no manual .spec files)
├── benchmarks/
│   ├── bench_hotpaths.py              # ADB persistent shell hot-path throughput benchmark
│   ├── bench_solver.py                # Deterministic solver latency & damage throughput benchmark
│   └── bench_vision.py                # Deterministic Vision / StateDetector frame latency benchmark
├── fuzzing/
│   ├── audit_dokkandb_mechanics.py    # Mechanics parser coverage & accuracy auditor (`soak`)
│   ├── fuzz_team_solver.py            # Seeded deterministic solver fuzzer (`soak`)
│   └── fuzz_dokkandb_offline.py       # Seeded offline DokkanDB parser fuzzer (`soak`)
└── generators/
    ├── export_web_data.py             # Deterministic `web/data/*.json` exporter
    ├── generate_diagrams.py           # Architecture SVG generator (`docs/architecture_pipeline.svg`)
    └── template_helper.py             # Template capture and crop helper utility
```

> [!NOTE]
> **Complete Elimination of Legacy Shims & Schema Versioning**: All `schema_version` boilerplate (`CURRENT_SCHEMA_VERSION`, `validate_schema_version`), `LEGACY_STAGE_ALIASES`, deprecated `ai`/`discord`/`endgame` config sections, manual PyInstaller `.spec` files, and legacy autonomous endgame/episodic-memory modules have been permanently eliminated from the repository and are enforced by CI AST gatekeepers.

### 2.1. Strict 5-Layer Dependency Hierarchy

The internal module hierarchy strictly conforms to a 5-layer architecture enforced by AST analysis in CI (`tests/ci/test_architectural_invariants.py`). Lower layers never depend on disallowed upper layers:

| Tier | Layer Name | Modules | Responsibilities & Invariants |
| :---: | :--- | :--- | :--- |
| **Tier 0** | **External I/O Integrations** | `integrations/adb_client.py`, `integrations/adb_discovery.py`, `integrations/dokkandb/` | ADB transport/discovery, DokkanDB/DokkanInfo API, caching & fallback. Must NOT import `ui/`, `automation/`, `ai/`, `core.updater`, or `user_box.json` (only `core.system_tools` allowed). |
| **Tier 1** | **Pure Deterministic AI** | `ai/models/` (`skill_models.py`, …), `ai/parsers/`, `ai/catalogs/` (`support_catalog.py`, `tactical_dictionary.py`), `ai/combat/` (`leader_coverage.py`, `stats_formulas.py`, …), `ai/solver/` (`leader_selection.py`, …) | 100% pure, I/O-free team solving, combat simulation, and mechanics parsing. Internal sublayers are strictly acyclic (`ai/models/` → `ai/parsers/` → `ai/catalogs/` → `ai/combat/` → `ai/solver/`). Must NOT import `automation/`, `adb_client`, `cv2`, HTTP clients, perform file/network I/O, define global client singletons, or use lazy imports in `ai/combat/` or `ai/solver/`. |
| **Tier 2** | **Automation & Perception** | `automation/vision/`, `automation/scanner/`, `automation/tasks/`, `automation/stamina_meat.py` | OpenCV/RapidOCR screen state machine, box scanner, and stateless farming tasks. `automation/tasks/` must never import `cv2`; `automation/` only imports leaf `core/` primitives (`core.system_tools`, never `core.bot_engine`, `core.catalogs`, `core.storage`, or `core.updater`) and whitelisted `ai/` DTOs/parsers. |
| **Tier 3** | **Core Lifecycle & Primitives** | `core/bot_engine.py`, `core/catalogs/`, `core/storage/`, `core/system_tools.py`, `core/updater.py` | Task lifecycle, catalog sync (`core/catalogs/`), atomic JSON storage (`core/storage/`), update checks, and acyclic shared leaf primitive (`core/system_tools.py` — zero upward or sibling `core/` imports). Must NOT import `ui/` or `cv2`. |
| **Tier 4** | **Interactive Presentation** | `ui/desktop_app.py`, `ui/desktop_api.py`, `ui/desktop_serializers.py`, `ui/desktop_tactical.py`, `ui/cli.py`, `ui/panels.py`, `ui/briefing.py`, `ui/formatters.py`, `ui/report_formatters.py`, `ui/team_presentation.py`, `ui/wizards/` (frozen) | Headless CLI, native PyWebView Desktop GUI (`--gui`), Rich panels, and frozen TUI wizards. Must NOT import `integrations/`, ADB, `vision`, `game_state`, `cv2`, or internal `ai/parsers/`. |

---

## 3. Stateless Tick Loop & Invariant Guarantees

The application runtime maintains resilient execution across emulator freezes, app crashes, and network hiccups through strict invariant handling:

### Critical Invariants:
1. **Stateless-Per-Tick Farming Loop**:
   - `BotEngine` instantiates a stateless `BaseTask` (`eza_farm.py`, `link_level_deck.py`, `stage_farm.py`, `box_scanner.py`) with shared recovery helpers in `task_recovery.py`.
   - Each tick captures a fresh frame via `ADBClient`, derives `GameState` via `StateDetector` + `screen_finders.py`, and executes the state handler without relying on fragile multi-tick assumptions.
2. **Frame Context Caching & Short-Circuit State Detection**:
   - Every detection tick runs inside `with vision.frame_context(screen):`, caching grayscale conversions and scaled image pyramids per frame to avoid redundant OpenCV work.
   - `StateDetector.detect()` evaluates critical interrupts (`STAMINA_EMPTY`, `NETWORK_ERROR`, `DATA_DOWNLOAD`, etc.) first and short-circuits along `_DEFAULT_ORDER`.
   - Latency is gated in `pr` and `release` by `tools/benchmarks/bench_vision.py` (synthetic 1080×2400 frames).
3. **Lazy RapidOCR Singleton (`SHARED_OCR_CACHE`)**:
   - RapidOCR ONNX Runtime sessions are lazily initialized once per process via `get_shared_ocr()` (`SHARED_OCR_CACHE`), preventing repeated model load overhead and memory bloat across scanner and farming ticks.
4. **Low-Latency Persistent ADB Shell & Discovery Separation**:
   - `ADBClient` maintains a persistent `adb shell` pipe for hot-path `tap_fast`, `tap_burst`, and `swipe` commands, falling back transparently to one-shot `adb` commands on `BrokenPipeError` / pipe failure.
   - Emulator auto-discovery, mDNS, wireless QR pairing (`segno`), and `scrcpy` launching are isolated in `integrations/adb_discovery.py` so transport hot paths remain lean and free of discovery overhead.
5. **Deterministic Solver Precomputation & `slots=True` Models**:
   - All domain dataclasses across `src/` use `slots=True` to minimize memory footprint and attribute lookup cost.
   - `DokkanConstraintSolver` precomputes `StageContext` and `SolveEvalCache` once per solve, turning leader-skill coverage checks (`LeaderSkillSpec`) into $O(1)$ set operations.
   - Latency and throughput are gated in `pr` and `release` by `tools/benchmarks/bench_solver.py` (synthetic box, rich-passive multi-phase boss box, and `calculate_damage_taken` throughput > 100,000 calcs/s).
6. **Pure `ai/` Layer & Zero-I/O Boundary**:
   - `ai/` contains zero I/O, zero ADB/Vision imports, zero `BLE001` exemptions, and zero mutable global client singletons (`register_shared_*`/`get_shared_*` banned; `stats_engine.py` uses a bounded `OrderedDict` LRU cache with explicit `DokkanDBStatsProtocol` client injection). Internal sublayers are AST-acyclic (`ai/models/` → `ai/parsers/` → `ai/catalogs/` → `ai/combat/` → `ai/solver/`) with zero lazy imports in `ai/combat/` and `ai/solver/` hot paths.
7. **Atomic Persistence & Corruption Safety**:
   - All persisted JSON, YAML, and binary files are written atomically via SSOT helpers (`atomic_write_json`, `atomic_write_yaml`, `atomic_write_bytes`) in `core/system_tools.py` (zero hand-rolled atomic writes outside `core/system_tools.py`).
   - Malformed JSON/YAML or invalid root structures never crash the engine silently: `OwnershipStore` and `BotEngine` back up corrupted files to `.bak` and reset cleanly, while `core/storage/box_store.py` enforces fail-fast `ValueError`/`TypeError` on corrupted box JSON.
8. **Automated AST, Hygiene & Desktop UI Contract Gates (`test_architectural_invariants.py`)**:
   - Every Python module under `src/dokkan_scouter/` is statically gated in CI (`fast` tier): 5-layer import rules, leaf `core/` primitive isolation (`core/system_tools.py` zero upward/sibling imports; `automation/` banned from `core.bot_engine`, `core.catalogs`, `core.storage`, `core.updater`), `ai/` zero-I/O & internal DAG acyclicity (`ai/models/` → `ai/parsers/` → `ai/catalogs/` → `ai/combat/` → `ai/solver/`), zero `ai/` global client singletons or `ai/combat/`/`ai/solver/` lazy imports, zero hand-rolled atomic writes outside `core/system_tools.py`, mandatory `from __future__ import annotations`, `slots=True` on all `@dataclass` definitions, zero `# type: ignore` in `src/`, Pyright `reportUnknown*` strict on all of `src/dokkan_scouter/`, `<= 1,000` LOC/file, `<= 350` LOC/function, global `S110`, zero `formatters.py` under `ai/`, zero `LEGACY_STAGE_ALIASES`, ban on reintroducing `core/i18n.py` / `assets/locales/`, and AST-verified zero unused keys in `settings.yaml`.
   - Desktop UI contracts (`assets/ui/`): CI verifies that `<!-- @include ... -->` directives in `scouter.html` resolve cleanly, every `pywebview.api.<method>` call in JS matches a public method on `DesktopScouterApi` (`ui/desktop_api.py`), and JS files pass `node --check` when Node is available.

---

## 4. The 4 Frozen Contracts

These four contracts are stable boundaries. Modifications require explicit compatibility verification and corresponding CI test updates.

### 4.1. Unified Atomic Persistence (`user_box.json`, `ownership.json`, `settings.yaml`)
All persisted data files are resolved through `AppPaths` (`core/system_tools.py`), written atomically, and validated in the `fast`/`pr` tiers by `tests/ci/test_persistence_contracts.py`:

| File | Owner Module | Responsibility | Corruption Policy |
| :--- | :--- | :--- | :--- |
| **`user_box.json`** | `core/storage/box_store.py` | Scanned character inventory (`cards` list/metadata) | Fail-fast `ValueError`/`TypeError` on malformed JSON |
| **`ownership.json`** | `core/storage/ownership_store.py` | Owned card ID set for lazy box & solver filtering | Backs up to `.bak` and resets to empty store |
| **`settings.yaml`** | `core/bot_engine.py` | User preferences, device config & normalized coords | Backs up to `.bak` and merges defaults cleanly |

### 4.2. User Configuration Contract (`assets/config/settings.yaml`)
Validated on every `fast` run by `test_settings_yaml_contract()`:
- **Required top-level sections**: `bot`, `device`, `farming`, `link_leveling`, `vision`.
- **Permanently pruned keys/sections**: `schema_version`, `ai`, `discord`, `endgame` (must never be reintroduced).
- **Normalized coordinates**: Touch coordinates (`box_confirm_coords`) are stored as `[0.0..1.0, 0.0..1.0]` ratios independent of screen resolution.

### 4.3. Vision Asset Contracts (`assets/templates/glb/`)
- **Inline English CLI**: All user-facing strings are English-only and live inline in source modules (`core/i18n.py` and `assets/locales/` are permanently removed and banned by CI AST gates).
- **Template Assets**: OpenCV templates under `assets/templates/glb/` are packaged into standalone distributions by `tools/build_exe.py` and smoke-tested on Windows and macOS in `.github/workflows/release.yml`.

### 4.4. Standalone Packaging SSOT (`tools/build_exe.py`) & Version Parity
- **`tools/build_exe.py`**: Exclusive Single Source of Truth for PyInstaller standalone builds (`Dokkan-Scouter`); manual `.spec` files are forbidden. Release builds gate on `needs: [verify]` (`run_matrix.py --tier release --strict-sla`) before packaging and run binary `--help` + asset directory (`templates`, `config`) smoke tests across Windows and macOS.
- **4-Way Version Parity**: `pyproject.toml`, `src/dokkan_scouter/_version.py` (`__version__`), `README.md` release badge, and `CHANGELOG.md` latest header must always match, enforced on every `fast` run by `tests/ci/test_version_parity.py`.

---

## 5. Dry-Run Test Harness & 5-Tier Testing Architecture

The codebase decouples domain logic and automation flows from physical Android emulators, wall-clock sleeps, and live HTTP APIs through a unified test harness in `tests/harness/`:

- **`FakeADBClient`**: In-memory `ADBProtocol` implementation recording taps, swipes, key events, and serving scripted frames without invoking `adb`.
- **`VirtualClock`**: Deterministic injectable clock eliminating real `time.sleep` delays in multi-tick farming and scanner loops.
- **`FakeDokkanDBClient`**: Offline DokkanDB/DokkanInfo stub serving deterministic card, event, and multi-phase boss stage payloads with zero network I/O.
- **`fake_ocr` (`FastSyntheticOCR`, `DeterministicStubOCR`)**: Deterministic OCR stubs matching synthetic frame metadata without ONNX runtime latency.
- **`fake_vision_frames`**: Synthetic 1080×2400 OpenCV frame builders (`create_synthetic_stamina_empty_frame`, `create_synthetic_results_frame`, `create_synthetic_battle_frame`, `create_synthetic_team_confirm_frame`, `paste_template_on_canvas`) for deterministic `Vision` / `StateDetector` verification.
- **`scenario_runner` (`FakeVision`, `FastSyntheticFrame`)**: High-level scenario harness driving multi-tick state transitions for farming tasks.

### The 5-Tier Test Pyramid (`tools/run_matrix.py`)

To guarantee fast developer iteration alongside cross-OS CI stability, test execution is structured into five deterministic tiers orchestrated by `tools/run_matrix.py` (with non-benchmark steps running in parallel and CPU-sensitive benchmarks executing sequentially in isolation):

| Tier | Marker / Profile | Scope & Constraints | SLA (Local / CI) | Command |
| :--- | :--- | :--- | :---: | :--- |
| **Tier 1: Fast Track** | `fast` (`not slow and not ci`) | Ruff lint/format, Pyright (`src/dokkan_scouter`), AST/version/persistence gates, `Web JS Syntax` (`node --check`), `JS UI Harness` (`node --test`), and fast logical tests; zero network/ADB I/O. | **< 20s** / 60s | `uv run python tools/run_matrix.py --tier fast` |
| **Tier 2: Web Gate** | `web` | `Web JS Syntax` (`node --check`), `JS UI Harness` (`node --test`), `Contract Parity Harness` (`node --test`), version parity + web server + web export tests (run on `ubuntu-latest` in `.github/workflows/web-release.yml`). | **< 15s** / 45s | `uv run python tools/run_matrix.py --tier web` |
| **Tier 3: PR Gate** | `pr` | `fast` (full workspace Pyright) + `Contract Parity Harness` + `tools/benchmarks/bench_*.py` + `tools/build_exe.py --help` (run across `windows-latest` & `macos-latest` in CI). | **< 25s** / 90s | `uv run python tools/run_matrix.py --tier pr` |
| **Tier 4: Release Gate** | `release` (`ci` + `slow`) | `pr` + remaining `-m ci` release/artifact tests + `-m slow` multi-cycle E2E tests (run across `windows-latest` & `macos-latest` in CI and `.github/workflows/release.yml`). | **< 60s** / 180s | `uv run python tools/run_matrix.py --tier release` |
| **Tier 5: Soak (Opt-in)** | `soak` | Full pytest suite + seeded `tools/fuzzing/fuzz_*.py` + `tools/fuzzing/audit_dokkandb_mechanics.py --strict` (scheduled/manual across `macos-latest` & `windows-latest` in `.github/workflows/ci.yml`). | *Opt-in* | `uv run python tools/run_matrix.py --tier soak` |

---

## 6. Open Architectural Tensions & Trade-offs

1. **UI Template & Coordinate Fragility**: `automation/` relies on normalized coordinates (`settings.yaml`) and GLB OpenCV templates (`assets/templates/glb/`). While `Vision.frame_context(screen)` and `get_shared_ocr()` bound per-tick latency, major game UI updates still require refreshing template crops via `tools/generators/template_helper.py`.
2. **External DokkanDB / DokkanInfo Upstream Drift**: Stage and card metadata depend on third-party JSON endpoints (`integrations/dokkandb/`). Local caching, `dokkaninfo_fallback.py`, and the `soak` mechanics auditor (`audit_dokkandb_mechanics.py --strict`) mitigate upstream changes without eliminating external schema risk.
3. **Scoped `BLE001` at I/O & Automation Boundaries**: Broad `except Exception` (`BLE001`) is restricted in `pyproject.toml` to I/O, automation, UI, and lifecycle boundaries (`automation/`, `integrations/`, `ui/`, `core/bot_engine.py`, `core/updater.py`, `__main__.py`) so transient emulator or network glitches are handled cleanly without masking bugs, while pure `ai/` enforces zero `BLE001`.
4. **Strict LOC Caps (`1,000` LOC/file, `350` LOC/function)**: Hard AST caps in `test_architectural_invariants.py` prevent unbounded god-modules and god-functions, trading occasional targeted helper extraction for predictable AI-friendly context windows.
5. **Target UI Model — Precision Glass v6 Desktop/Web Split & Minimal Dependencies (`9` runtime + `4` dev)**:
   - **Desktop Automation Studio (`--gui`)**: Frameless PyWebView desktop GUI (`ui/desktop_app.py` + `ui/desktop_api.py` + `assets/ui/`) organized into 5 core views and 4 modals, paired with a headless CLI (`ui/cli.py`) for automation and scripting. Legacy Rich/Questionary TUI wizards (`ui/wizards/`) are frozen.
   - **Static Web App (`web/`)**: Zero-backend static frontend deployable on GitHub Pages or Vercel, fed by normalized JSON bundles in `web/data/` generated by `uv run python tools/generators/export_web_data.py` (supports optional `--include-local-cache` to merge local DokkanDB cache / `user_box.json` cards).
   - Runtime dependencies remain strictly bounded (`numpy`, `pyyaml`, `rich`, `opencv-python-headless`, `requests`, `questionary`, `rapidocr-onnxruntime`, `segno`, `pywebview`).
