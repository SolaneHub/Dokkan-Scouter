---

# 🎮 Dokkan-Scouter - Commands & Usage Guide

> ⚠️ **SPECIALIZED ENDGAME CAPABILITIES:**  
> 1. **Extreme Z-Battle (EZA Lv. 999):** Auto-climbing and infinite Platinum Hercule Statue (Zeni) farming.
> 2. **Chamber of Spirit and Time / Quest Link Leveling:** High-speed Link Level grinding with automatic team deck replenishment.
> 3. **Autonomous Character Box Scanner:** Full on-device RapidOCR box cataloging into `~/.dokkan-scouter/user_box.json` with DokkanDB sync.
> 4. **AI Team Builder & Challenge Solver:** Deterministic multi-mission constraint solving and mathematically optimal rotation planning.

---

## 💻 1. Launching the Bot (1-Click Launchers & Standalone)

You can launch the bot immediately with a simple **double-click** (no terminal commands needed):
* **On Windows:** Double-click `Dokkan-Scouter.bat`.
* **On macOS:** Double-click `Dokkan-Scouter.command` (automatically opens Terminal, removes browser quarantine, and runs standalone binary).

> 💡 **macOS Note:** If executing the binary directly from terminal rather than using `.command`, remove browser download quarantine with: `xattr -dr com.apple.quarantine .`

---

Alternatively, you can run it from any shell / terminal (PowerShell, CMD, bash, zsh):

```bash
# Windows (PowerShell / CMD):
.\Dokkan-Scouter.bat
# or with Python directly:
python -m dokkan_scouter

# macOS:
./Dokkan-Scouter
```

---

## ⚡ 2. Command-Line Arguments & Flags

You can pass arguments directly to the executable to perform specific tasks without opening the interactive console:

| Flag | Argument | Description |
|---|---|---|
| `--doctor` | *none* | Runs a complete system diagnostic check (scrcpy, adb, OS, connected devices) |
| `--devices` | *none* | Displays all connected Android devices (USB or Wi-Fi) |
| `--eza` | `[level=999]` | Automatically navigates to EZA Events, scrolls to the bottom, finds the first uncompleted EZA (< 999), and farms up to the target level (default: `999`) |
| `--link` | `[runs]` | Starts Link Level farming for N runs (or until stamina depleted if omitted). Prompts for stage (Area 39-3, Area 35-1, Chamber) if not preset. Auto-loops using "Attempt Again" and configures filters on Run 1 only |
| `--stage` | `[stage_id\|runs]` | Sets target stage for AI Endgame run (e.g. `17370143`) or runs repeated farming |
| `--ur` | *none* | Filters character box for UR rarity unmaxed cards during Link Level farming (can combine with `--lr`) |
| `--lr` | *none* | Filters character box for LR rarity unmaxed cards during Link Level farming (can combine with `--ur`) |
| `--scan-box` | `[max_cards]` | Autonomously scans character box using on-device RapidOCR, enriches metadata via DokkanDB, and saves to `~/.dokkan-scouter/user_box.json` (debug logs in `~/.dokkan-scouter/box_scan.log`) |
| `--ai-run` | `[stage_id]` | Starts autonomous Trial & Error loop with episodic memory against Red Zone and Blue Zone challenge bosses (default: `17370143` Broly) |
| `--team` | `[stage\|url]` | Runs deterministic Team Builder for a DokkanDB stage URL, event/stage, alias, or interactive selector |
| `--yes`, `-y` | *none* | Skips interactive confirmation and mission selection prompts |
| `--dry-run` | *none* | Runs AI Endgame loop or tasks in dry-run mode (simulation without live device taps) |
| `--force-solve` | *none* | Ignores cached winning teams and forces re-running the teambuilder solver |
| `--challenge` | `[event_name]` | Analyzes challenge event missions using AI and builds optimal team compositions from `~/.dokkan-scouter/user_box.json` |
| `--boost` / `--no-boost` | *none* | Enables (`--boost`) or disables (`--no-boost`) using Boost energy charges during Link Level farming |
| `--meat` / `--no-meat` | *none* | Enables (`--meat`) or disables (`--no-meat`) balanced Aged Meat (S/M/L) stamina refill |
| `--scrcpy` | *none* | Opens the zero-latency screen mirroring window |
| `--config` | `<path>` | Path to custom configuration file (default: `config/settings.yaml`) |

### Quick Examples:
```bash
# Full box synchronization and scan with DokkanDB enrichment:
dokkan-scouter scan-box

# Start AI Trial & Error loop against Red Zone Broly:
dokkan-scouter ai-run --stage 17370143
# or using string slug:
dokkan-scouter ai-run --stage 17370143 --dry-run

# Start AI Trial & Error loop against Beast Gohan (Blue Zone / SMB):
dokkan-scouter ai-run --stage 20101

# Run system doctor in English (default):
./Dokkan-Scouter --doctor

# Run system doctor in Italian:
./Dokkan-Scouter --doctor

# Start automatic EZA climbing directly:
./Dokkan-Scouter --eza

# Farm 30 runs of Link Leveling with UR and LR cards:
./Dokkan-Scouter --link 30 --ur --lr

# Farm Link Leveling with only LR cards:
./Dokkan-Scouter --link --lr

# Scan the first 100 character cards:
./Dokkan-Scouter --scan-box 100

# Launch phone screen mirroring window:
./Dokkan-Scouter --scrcpy
```

---

## ⌨️ 3. Interactive CLI Console (`dokkan-scouter>`)

Running the executable without extra arguments enters the interactive Rich terminal console with real-time colored log output.

### Available Console Commands:

| Command | Syntax | Description |
|---|---|---|
| `doctor` / `check` | `doctor` | Validates ADB, scrcpy, OS compatibility, and connected devices |
| `devices` | `devices` | Lists all detected Android devices |
| `connect` | `connect [serial]` | Connects to a specific device or auto-detects the first available |
| `scrcpy` | `scrcpy` | Opens the phone screen mirroring window |
| `scrcpy-stop` | `scrcpy-stop` | Closes the scrcpy mirroring process |
| `inspect` / `state` | `inspect` | Captures the active screen and prints the detected game state |
| `shot` | `shot [name.png]` | Takes and saves a screenshot of the current screen |
| `eza` | `eza [level\|auto]` | Opens interactive DokkanDB selector (arrow keys & search) or starts directly if specified |
| `link` | `link [runs] [--ur] [--lr] [--boost]` | Opens interactive stage selection dropdown (Area 39 Stage 3, Area 35 Stage 1, Chamber of Spirit and Time). Supports cumulative `--ur` and `--lr` rarity flags. Loops directly via "Attempt Again" and configures box filters on Run 1 only |
| `stage` / `farm` | `stage [runs] [--boost]` | Repeatedly clears manually selected stage in-game until stamina runs out (or for N runs). Re-runs stage using "Attempt Again" and automatically exits when stamina is depleted |
| `scan-box` | `scan-box [max]` | Scans character box in automated swipe cycles, detecting titles, rainbow stars, copies, and saves to `~/.dokkan-scouter/user_box.json` (debug logs in `~/.dokkan-scouter/box_scan.log`) |
| `ai-run` | `ai-run [stage_id]` | Starts autonomous Trial & Error loop with combat telemetry against Red Zone and Blue Zone challenge bosses (e.g. `17370143`, `17380083`) |
| `challenge` / `ai-team` | `challenge [event]` | Synthesizes optimal team compositions and rotations for event missions using AI and scanned box |
| `status` | `status` | Shows current bot status, statistics, and running tasks |
| `pause` | `pause` | Temporarily pauses the running farming task |
| `resume` | `resume` | Resumes a paused farming task |
| `stop` | `stop` | Immediately aborts the running farming task |
| `help` | `help` | Displays the command summary table |
| `exit` / `quit` | `exit` | Safely shuts down the application |

---

## 🖥️ 4. Desktop GUI (`--gui`) & CLI Subcommands

Launch the native PyWebView Desktop GUI (primary interactive interface for Team Builder, Mission Optimizer, Box Inventory, and Farming):
```bash
dokkan-scouter --gui
```

### Real CLI Subcommands (`dokkan-scouter <subcommand>`)
* `scan-box` (`--scan-box`, `--fresh`): Performs on-device RapidOCR scans of your character box, enriches via DokkanDB, and saves to `~/.dokkan-scouter/user_box.json` (logs in `~/.dokkan-scouter/box_scan.log`).
* `enrich-box`: Re-enriches existing `user_box.json` entries against DokkanDB metadata.
* `challenge` (`--challenge [STAGE]`): Opens Challenge Event Team Builder & Mission Optimizer (Red Zone, Supreme Magnificent Battle).
* `ai` (`--ai [STAGE]`): Opens AI Team Builder & Tactical Advisor.
* `team` (`--team [STAGE]`): Runs deterministic Team Builder for a DokkanDB stage URL, event/stage, alias, or interactive selector.
* `eza` / `link` / `stage`: Starts EZA climbing, Link Level farming, or generic stage farming.
* `doctor` / `devices`: Runs environment diagnostics (`scrcpy`, `adb`, OS) or lists connected Android devices.

---

## 🛠️ 5. Compiling Standalone Executables (`build_exe.py`)

If you modify the source code and wish to recompile the `dist/Dokkan-Scouter` distribution:

```bash
# Compile standalone distribution directory (--onedir)
python build_exe.py

# Or compile into a single standalone executable (--onefile)
python build_exe.py --onefile
```
The build script automatically handles:
1. Bundling Python runtime and all dependencies (`opencv`, `numpy`, `rich`).
2. Setting `console=True` (strictly terminal-only, no GUI wrappers).
3. Embedding all CV template assets from `templates/glb/`.
4. Copying `config/settings.yaml` and documentation files into the distribution folder.
5. Generating 1-click launchers (`Dokkan-Scouter.bat`, `Dokkan-Scouter.command`).
