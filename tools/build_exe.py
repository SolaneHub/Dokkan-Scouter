"""
Build script to compile Dokkan-Scouter into native standalone distributions in dist/.
- Windows (--onefile): dist/Dokkan-Scouter.exe (native GUI executable with .ico icon)
- macOS (--onedir):   dist/Dokkan-Scouter.app (native app bundle with .icns icon)

Usage:
  python tools/build_exe.py
  python tools/build_exe.py --onefile
  python tools/build_exe.py --console
"""

import argparse
import contextlib
import io
import os
import shutil
import subprocess
import sys

if sys.platform == "win32":
    with contextlib.suppress(Exception):
        if isinstance(sys.stdout, io.TextIOWrapper):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if isinstance(sys.stderr, io.TextIOWrapper):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def copy_docs(root_dir: str, target_dir: str) -> None:
    """Copies documentation to the target distribution folder."""
    for doc_file in [
        "COMMANDS.md",
        "README.md",
    ]:
        candidates = [
            os.path.join(root_dir, doc_file),
            os.path.join(root_dir, "docs", doc_file),
        ]
        dst_doc = os.path.join(target_dir, doc_file)
        for src_doc in candidates:
            if os.path.isfile(src_doc):
                shutil.copy2(src_doc, dst_doc)
                print(f"✓ Copied {doc_file} to: {dst_doc}")
                break


def build(onefile: bool = False, console: bool = False) -> None:
    print("=" * 60)
    print("🔨 DOKKAN BATTLE BOT - STANDALONE BUILDER")
    print("=" * 60)
    os_label = "Windows" if sys.platform == "win32" else "macOS"
    mode_label = "Single File (--onefile)" if onefile else "Distribution Folder (--onedir)"
    window_mode = "--console" if console else "--windowed"
    print(f"Target platform: {sys.platform} ({os_label})")
    print(f"Build mode:      {mode_label} ({window_mode})")

    # 1. Verify PyInstaller installation
    try:
        import PyInstaller

        print(f"✓ PyInstaller found: v{PyInstaller.__version__}")
    except ImportError:
        print(
            "✗ PyInstaller not found. Please install dependencies with 'uv sync' or execute via 'uv run python tools/build_exe.py'"
        )
        sys.exit(1)

    # 2. Paths configuration
    root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    main_py = os.path.join(root_dir, "src", "dokkan_scouter", "__main__.py")
    pkg_assets_dir = os.path.join(root_dir, "src", "dokkan_scouter", "assets")
    dist_dir = os.path.join(root_dir, "dist")

    sep = ";" if sys.platform == "win32" else ":"
    add_pkg_assets = f"{pkg_assets_dir}{sep}dokkan_scouter/assets"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--name",
        "Dokkan-Scouter",
        window_mode,
        "--clean",
        "--noconfirm",
        "--add-data",
        add_pkg_assets,
        "--paths",
        os.path.join(root_dir, "src"),
        "--collect-submodules",
        "dokkan_scouter",
        "--hidden-import",
        "cv2",
        "--hidden-import",
        "numpy",
        "--hidden-import",
        "yaml",
        "--hidden-import",
        "webview",
        "--collect-all",
        "rapidocr_onnxruntime",
    ]

    if onefile:
        cmd.append("--onefile")
    else:
        cmd.append("--onedir")

    icon_name = (
        "dokkan-scouter-icon.ico"
        if sys.platform == "win32"
        else ("dokkan-scouter-icon.icns" if sys.platform == "darwin" else "dokkan-scouter-icon.png")
    )
    icon_path = os.path.join(pkg_assets_dir, "ui", icon_name)
    if os.path.isfile(icon_path):
        cmd.extend(["--icon", icon_path])

    cmd.append(main_py)

    print("\nExecuting PyInstaller command...")
    print(" ".join(cmd))
    res = subprocess.run(cmd, cwd=root_dir, check=False)
    if res.returncode != 0:
        print(f"\n❌ Build error (Exit code: {res.returncode})")
        sys.exit(res.returncode)

    # 3. Post-build distribution output summary
    print("\n📦 Setting up distribution output in dist/...")
    if onefile:
        target_output_dir = dist_dir
    else:
        target_output_dir = os.path.join(dist_dir, "Dokkan-Scouter")
        if window_mode == "--console":
            copy_docs(root_dir, target_output_dir)

    # Report native artifacts or create optional console launchers
    if sys.platform == "win32" and onefile:
        exe_path = os.path.join(dist_dir, "Dokkan-Scouter.exe")
        if os.path.isfile(exe_path):
            print(f"✓ Built native Windows executable: {exe_path}")
    elif sys.platform == "win32" and window_mode == "--console":
        launcher_bat = os.path.join(target_output_dir, "Dokkan-Scouter.bat")
        with open(launcher_bat, "w", encoding="utf-8") as f:
            f.write('@echo off\r\ncd /d "%~dp0"\r\nDokkan-Scouter.exe %*\r\npause\r\n')
        print("✓ Created 1-click launcher: Dokkan-Scouter.bat (Windows)")
    elif sys.platform == "darwin" and window_mode == "--windowed":
        app_path = os.path.join(dist_dir, "Dokkan-Scouter.app")
        if os.path.isdir(app_path):
            print(f"✓ Built native macOS app bundle: {app_path}")
    elif sys.platform == "darwin":
        launcher_mac = os.path.join(target_output_dir, "Dokkan-Scouter.command")
        with open(launcher_mac, "w", encoding="utf-8", newline="\n") as f:
            f.write(
                "#!/bin/bash\n"
                'DIR="$(cd "$(dirname "$0")" && pwd)"\n'
                'cd "$DIR"\n'
                'xattr -dr com.apple.quarantine "$DIR" 2>/dev/null || true\n'
                'if [ -f "./Dokkan-Scouter" ]; then\n'
                '    ./Dokkan-Scouter "$@"\n'
                'elif [ -f "./dokkan-scouter" ]; then\n'
                '    ./dokkan-scouter "$@"\n'
                "fi\n"
            )
        with contextlib.suppress(Exception):
            os.chmod(launcher_mac, 0o755)
        print("✓ Created 1-click launcher: Dokkan-Scouter.command (macOS)")

    bin_name = "Dokkan-Scouter.exe" if sys.platform == "win32" else "Dokkan-Scouter"
    bin_path = (
        os.path.join(dist_dir, "Dokkan-Scouter.app")
        if (sys.platform == "darwin" and window_mode == "--windowed")
        else os.path.join(target_output_dir, bin_name)
    )

    print("\n" + "=" * 60)
    print("🎉 BUILD COMPLETED SUCCESSFULLY!")
    print("=" * 60)
    print(f"Output path: {bin_path}")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Standalone terminal builder for Dokkan-Scouter")
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="Compile into a single executable file instead of a directory",
    )
    parser.add_argument(
        "--console",
        action="store_true",
        help="Build with a console/terminal window instead of a native GUI app",
    )
    args = parser.parse_args()
    build(onefile=args.onefile, console=args.console)
