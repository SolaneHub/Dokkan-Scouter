# Dokkan-Scouter — Launcher & Usage Guide

> **Specialized Capabilities (available inside Desktop Studio):**
> 1. **Extreme Z-Battle (EZA Lv. 999):** Auto-climbing and infinite Platinum Hercule Statue (Zeni) farming.
> 2. **Chamber of Spirit and Time / Quest Link Leveling:** High-speed Link Level grinding with automatic team deck replenishment.
> 3. **Autonomous Character Box Scanner:** Full on-device RapidOCR box cataloging into `~/.dokkan-scouter/user_box.json` with DokkanDB sync.
> 4. **AI Team Builder & Challenge Solver:** Deterministic multi-mission constraint solving and optimal rotation planning.

---

## 1. Launching Desktop Studio

You can launch Dokkan-Scouter directly from the packaged executable or from source:

```bash
# Packaged executable (Windows / macOS):
./Dokkan-Scouter

# From source with uv:
uv run dokkan-scouter
# or:
uv run python -m dokkan_scouter
```

> **macOS Note:** If executing the binary directly from terminal, remove browser download quarantine with: `xattr -dr com.apple.quarantine .`

---

## 2. Minimal Launcher Flags

`dokkan-scouter` exposes a minimal set of launcher flags. All automation tasks, box scanning, team building, and device diagnostics are controlled inside Desktop Studio.

| Flag | Argument | Description |
|---|---|---|
| *(none)* | — | Launches the native PyWebView Desktop Studio (`dokkan-scouter`) |
| `--web` | *none* | Starts the local HTTP web server backed by the Python AI solver |
| `--config` | `<path>` | Path to custom YAML configuration file (default: `config/settings.yaml`) |
| `--version`, `-v` | *none* | Prints `Dokkan-Scouter vX.Y.Z` and exits |
| `--help`, `-h` | *none* | Displays help message and exits |

### Examples
```bash
# Launch Desktop Studio with default config:
dokkan-scouter

# Launch Desktop Studio with a custom settings file:
dokkan-scouter --config path/to/settings.yaml

# Launch the local web server backed by the Python AI solver:
dokkan-scouter --web

# Check version:
dokkan-scouter --version
```

---

## 3. Compiling Standalone Executables (`tools/build_exe.py`)

If you modify the source code and wish to recompile the `dist/Dokkan-Scouter` distribution:

```bash
# Compile standalone distribution directory (--onedir)
uv run python tools/build_exe.py

# Or compile into a single standalone executable (--onefile)
uv run python tools/build_exe.py --onefile
```
