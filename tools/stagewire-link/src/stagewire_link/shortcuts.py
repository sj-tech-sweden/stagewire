"""Create a desktop launcher for the sync utility on the current platform."""

import os
import platform
import subprocess
import sys
from pathlib import Path


def create_shortcut() -> Path:
    """Return the path of the launcher that was created."""
    binary = Path(sys.executable).resolve()
    system = platform.system()
    home = Path.home()

    if system == "Windows":
        desktop = Path(os.getenv("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        desktop.mkdir(parents=True, exist_ok=True)
        target = desktop / "Stagewire Sync.lnk"
        script = (
            f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{target}'); "
            f"$s.TargetPath='{binary}'; $s.Arguments='run'; $s.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            check=True,
        )
        return target

    if system == "Darwin":
        target = home / "Desktop" / "Stagewire Sync.command"
        target.write_text(f'#!/bin/sh\nexec "{binary}" run\n', encoding="utf-8")
        target.chmod(0o755)
        return target

    applications = home / ".local" / "share" / "applications"
    applications.mkdir(parents=True, exist_ok=True)
    target = applications / "stagewire-link.desktop"
    target.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Stagewire Sync\n"
        "Comment=Push Stagewire channel names and colours to Mixing Station\n"
        f"Exec={binary} run\n"
        "Terminal=true\n",
        encoding="utf-8",
    )
    target.chmod(0o644)
    return target
