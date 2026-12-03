"""Build the unsigned one-file sync-utility binary for the current platform.

Usage:
    python build.py                 # builds dist/stagewire-link[.exe] (macOS: stagewire-link.app)
    python build.py --name my-name  # custom binary name
    python build.py --package ASSET # also archive it as dist/ASSET (see package())

CI uses the same script for its Windows/macOS/Linux matrix, so local builds and
release builds are identical apart from the platform.
"""

import argparse
import importlib.util
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Without these the build either fails (PyInstaller) or produces a binary that crashes on start
# (the runtime dependencies are bundled from whichever Python runs this script).
REQUIRED_MODULES = {
    "PyInstaller": "pyinstaller",
    "httpx": "httpx",
    "certifi": "certifi",
    "websockets": "websockets",
    "pystray": "pystray",
    "PIL": "pillow",
}


def link_python() -> Path | None:
    """Link's own virtual environment interpreter, if one exists next to this script."""
    candidate = ROOT / ".venv" / ("Scripts/python.exe" if platform.system() == "Windows" else "bin/python")
    return candidate if candidate.exists() else None


def check_environment() -> None:
    """Stop early, with the fix, when this Python cannot build Link.

    The usual cause is running the script from another project's virtual environment (the API's,
    say), which has none of Link's dependencies.
    """
    missing = [pkg for module, pkg in REQUIRED_MODULES.items() if importlib.util.find_spec(module) is None]
    if not missing:
        return
    own = link_python()
    if own is not None and Path(sys.executable).resolve() != own.resolve():
        fix = f"Use Link's own virtual environment instead:\n\n    {own} {Path(__file__).name}"
    else:
        fix = 'Install Link and its build tools into this environment:\n\n    pip install -e ".[dev]"'
    raise SystemExit(
        f"Cannot build Stagewire Link with {sys.executable}: missing {', '.join(missing)}.\n\n{fix}\n"
    )


def package(system: str, name: str, asset: str) -> Path:
    """Archive the build output as ``dist/<asset>`` and return that path.

    Windows ships the bare ``.exe``. macOS ships the ``.app`` bundle zipped with ``ditto``: a plain
    zip drops the executable bit and the symlinks inside the bundle, which leaves an app that will
    not launch. Linux ships a ``.tar.gz`` because tar keeps the executable bit, so users do not need
    ``chmod +x`` after downloading.
    """
    dist = ROOT / "dist"
    target = dist / asset
    if system == "darwin":
        subprocess.run(
            ["ditto", "-c", "-k", "--keepParent", str(dist / f"{name}.app"), str(target)], check=True
        )
    elif system == "windows":
        (dist / f"{name}.exe").replace(target)
    else:
        with tarfile.open(target, "w:gz") as archive:
            archive.add(dist / name, arcname=name)
    return target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="stagewire-link")
    parser.add_argument("--package", metavar="ASSET", help="archive the build as dist/ASSET")
    parser.add_argument("--clean", action="store_true", help="remove build artifacts first")
    arguments = parser.parse_args()
    check_environment()

    if arguments.clean:
        for directory in ("build", "dist"):
            target = ROOT / directory
            if target.exists():
                import shutil

                shutil.rmtree(target)
        spec = ROOT / f"{arguments.name}.spec"
        if spec.exists():
            spec.unlink()

    system = platform.system().lower()
    suffix = ".exe" if system == "windows" else ""
    # macOS gets a windowed one-dir build: PyInstaller only produces a launchable .app that way
    # (onefile + windowed is deprecated there), and --windowed also stops a Terminal window opening
    # when the app is double-clicked. Other platforms stay a single self-extracting file.
    mode = (
        ["--windowed", "--osx-bundle-identifier", "se.stagewire.link"]
        if system == "darwin"
        else ["--onefile"]
    )
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        *mode,
        # PyInstaller converts this PNG to .icns (macOS) / .ico (Windows) with Pillow. It is a copy of
        # the web app's 512px icon, kept here so Link's build does not reach outside tools/.
        "--icon",
        str(ROOT / "icon.png"),
        "--noconfirm",
        "--name",
        arguments.name,
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT),
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        f"{ROOT / 'src' / 'stagewire_link' / 'assets' / 'stagewire.png'}{';' if system == 'windows' else ':'}stagewire_link/assets",
        str(ROOT / "entrypoint.py"),
    ]
    subprocess.run(command, cwd=ROOT, check=True)
    built = ROOT / "dist" / (f"{arguments.name}.app" if system == "darwin" else f"{arguments.name}{suffix}")
    print(f"Built {built} ({system}, unsigned)")
    if arguments.package:
        print(f"Packaged {package(system, arguments.name, arguments.package)}")


if __name__ == "__main__":
    main()
