"""Build the unsigned one-file sync-utility binary for the current platform.

Usage:
    python build.py                 # builds dist/stagewire-link[.exe]
    python build.py --name my-name  # custom binary name

CI uses the same script for its Windows/macOS/Linux matrix, so local builds and
release builds are identical apart from the platform.
"""

import argparse
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="stagewire-link")
    parser.add_argument("--clean", action="store_true", help="remove build artifacts first")
    arguments = parser.parse_args()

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
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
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
    binary = ROOT / "dist" / f"{arguments.name}{suffix}"
    print(f"Built {binary} ({system}, unsigned)")


if __name__ == "__main__":
    main()
