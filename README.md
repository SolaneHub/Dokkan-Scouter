<p align="center">
  <img src="docs/github/official_banner.png" alt="Dokkan-Scouter — Dragon Ball Z Dokkan Battle Automation" width="100%">
</p>

<h1 align="center">Dokkan-Scouter — DBZ Dokkan Battle Automation</h1>

<p align="center">
  <strong>An autonomous, high-performance companion bringing computer-vision farming, character box scanning, and deterministic AI team building to <em>Dragon Ball Z: Dokkan Battle</em>.</strong>
</p>

<p align="center">
  <a href="https://github.com/SolaneHub/Dokkan-Scouter/releases"><img src="https://img.shields.io/badge/release-v5.5.0-blue.svg" alt="Release"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.12%2B-blue.svg" alt="Python"></a>
  <a href="https://github.com/SolaneHub/Dokkan-Scouter/releases"><img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-lightgrey.svg" alt="Platform"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/code%20style-ruff-000000.svg" alt="Code Style: Ruff"></a>
  <a href="https://github.com/microsoft/pyright"><img src="https://img.shields.io/badge/type%20checked-pyright-green.svg" alt="Type Checked: Pyright"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT%20with%20Attribution-yellow.svg" alt="License: MIT with Attribution"></a>
  <a href="#security"><img src="https://img.shields.io/badge/VirusTotal-Transparent%20Audit-blue.svg?logo=virustotal" alt="VirusTotal: Transparent Audit"></a>
</p>

<p align="center">
  <a href="https://github.com/SolaneHub/Dokkan-Scouter/releases/latest">
    <img src="https://img.shields.io/badge/Download-Latest%20Release-5865F2?style=for-the-badge&logo=github&logoColor=white" alt="Download Latest Release">
  </a>
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> •
  <a href="#launcher-options">Launcher Options</a> •
  <a href="#automation-matrix">Automation Matrix</a> •
  <a href="#development">Development</a> •
  <a href="#security">Security</a> •
  <a href="#license">License</a>
</p>

---

<h2 id="quick-start">🚀 Quick Start</h2>

1. **Download**: Grab the latest native build (`Dokkan-Scouter.exe` for Windows or `Dokkan-Scouter.dmg` for macOS) from [Releases](https://github.com/SolaneHub/Dokkan-Scouter/releases/latest).
2. **Launch**: Open `Dokkan-Scouter.exe` on Windows, or drag `Dokkan-Scouter.app` from the `.dmg` into **Applications** on macOS (or run `uv run python -m dokkan_scouter` from source).
3. **Connect & Farm**: Start your Android emulator (BlueStacks, LDPlayer, MuMu 12) or connect a phone via USB/Wireless ADB. The bot auto-detects your device and opens Desktop Studio.

---

<h2 id="launcher-options">🎛️ Launcher Options</h2>

Launch Desktop Studio with no flags or use the minimal launcher flags:

| Option / Flag | Default / Argument | Functionality & Action |
| :--- | :--- | :--- |
| *(no flags)* | Desktop Studio | Launches the native PyWebView Desktop Studio (`dokkan-scouter`) |
| **`--web`** | *(Action)* | Starts the local HTTP web server backed by the Python AI solver |
| **`--config`** | `config/settings.yaml` | Selects a custom YAML configuration file |
| **`--version`, `-v`** | *(Action)* | Prints the current Dokkan-Scouter version and exits |
| **`--help`, `-h`** | *(Action)* | Displays launcher usage help and exits |

> [!TIP]
> For full launcher and UI workflow details, see [docs/COMMANDS.md](docs/COMMANDS.md).

---

<h2 id="automation-matrix">🎮 Automation Matrix</h2>

Each mode runs stateless per tick over ADB + OpenCV/RapidOCR:

| Mode | Target Stage / Event | In-Game Action | Stamina | Deck & Recovery Behavior |
| :--- | :--- | :--- | :---: | :--- |
| **EZA 999 (Zeni Farm)** | Selected Z-Battle (< Lv. 999) | Auto-climbs consecutive Z-Battle levels | **0 STA** | Preserves current team, selects friend leaders, recovers on crash |
| **Link Leveling (Quest 39-3 / 35-1)** | Story Area 39-3 (5 fights) / 35-1 (4 fights) | Rapid *Attempt Again* looping + Incredible Gems | 25–40 STA | Cumulative `--ur`/`--lr` filters, swaps maxed units, optional Aged Meat refill |
| **Link Leveling (Chamber)** | *Chamber of Spirit and Time* (SUPER) | Clears daily *1. Saiyan Training* event | 40 STA | Applies *Released* + *Level Up Possible* filters on Run 1 |
| **Character Box Scanner** | Character List (Box) | Calibrated grid scrolling, RapidOCR & rainbow detection | **0 STA** | Syncs DokkanDB passives, categories & links into `user_box.json` |
| **AI Team & Mission Solver** | Red Zone / Supreme Battle Spectacle / EZA | Deterministic team synthesis + optional live `EndgameRunner` | **0 STA** | Slot 1 tank validation, rotation optimization, episodic post-defeat retry |

> [!NOTE]
> Screen mirroring (`scrcpy`), ADB diagnostics, and all farming/scanning tasks are launched directly from Desktop Studio.

### Precision Glass v6 UI Split (Desktop + Web)

Dokkan-Scouter ships two complementary interfaces under the Precision Glass v6 design system:

- **Desktop Automation Studio (`dokkan-scouter`)**: Frameless PyWebView desktop application (`ui/desktop_app.py`, `ui/desktop_api.py`, `assets/ui/`) featuring 5 core views and 4 interactive modals connected directly to `BotEngine`.
- **Local / Static Web App (`--web` / `web/`)**: Client-side Event Clearing & Box Solver app deployable on GitHub Pages or Vercel, or served locally with `dokkan-scouter --web`. Regenerate its deterministic JSON bundles (`web/data/events.json`, `cards.json`) with:
  ```bash
  uv run python tools/generators/export_web_data.py
  # Optionally merge real cards from your local DokkanDB cache / user_box.json:
  uv run python tools/generators/export_web_data.py --include-local-cache
  ```

---

<h2 id="development">🛠️ Development Guide</h2>

This project uses [`uv`](https://github.com/astral-sh/uv) for dependency management and execution.

```bash
# Sync virtual environment
uv sync

# Fast verification (ruff lint/format, pyright strict, AST/version/persistence gates, fast tests)
uv run python tools/run_matrix.py --tier fast

# Full release verification (fast + solver/vision benchmarks, CI invariants, slow E2E tests)
uv run python tools/run_matrix.py --tier release

# Build standalone distribution
uv run python tools/build_exe.py
```

Detailed architectural blueprints and system contracts are documented in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). For contributor guidelines and agent directives, refer to [AGENTS.md](AGENTS.md).

---

<h2 id="security">🔒 Security & Verification</h2>

Release archives are built in clean, isolated virtual machines via GitHub Actions ([.github/workflows/release.yml](.github/workflows/release.yml)) with native GitHub SHA-256 digests, GitHub Build Provenance Attestations, and VirusTotal scan links in every release note:

| Artifact | Platform | Verification |
| :--- | :--- | :--- |
| **`Dokkan-Scouter.exe`** | Windows (x64) | GitHub SHA-256 + Build Attestation + VirusTotal |
| **`Dokkan-Scouter.dmg`** | macOS (`Dokkan-Scouter.app`) | GitHub SHA-256 + Build Attestation + VirusTotal |

Compare a downloaded artifact locally against the SHA-256 digest shown on the GitHub Release asset:

```powershell
# Windows (PowerShell)
Get-FileHash .\Dokkan-Scouter.exe -Algorithm SHA256
```

```bash
# macOS
shasum -a 256 Dokkan-Scouter.dmg
```

Verify GitHub Build Provenance Attestation with the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify Dokkan-Scouter.exe -R SolaneHub/Dokkan-Scouter
gh attestation verify Dokkan-Scouter.dmg -R SolaneHub/Dokkan-Scouter
```

Prefer not to run prebuilt binaries? You can always inspect and run directly from source with `uv run python -m dokkan_scouter`.

> [!NOTE]
> Unsigned PyInstaller binaries can occasionally trigger generic cloud ML heuristics on Windows Defender (e.g. `!ml`). The project is 100% open-source, strictly local, and collects zero telemetry—see [SECURITY.md](SECURITY.md) and [docs/legal/PRIVACY.md](docs/legal/PRIVACY.md).

---

<h2 id="license">📜 License</h2>

Licensed under the **[MIT License (with Attribution)](LICENSE)**. See [LICENSE](LICENSE), [docs/legal/PRIVACY.md](docs/legal/PRIVACY.md), and [docs/legal/TERMS.md](docs/legal/TERMS.md) for complete details.

*Dragon Ball Z: Dokkan Battle* is a trademark of BIRD STUDIO / SHUEISHA, TOEI ANIMATION, BANDAI NAMCO Entertainment Inc., and Akatsuki Inc. This project is an unofficial community tool.
