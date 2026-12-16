"""Command line entry point."""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from .config import Config, resolve_log_level
from .engine import SyncEngine
from .ms_client import MixingStationClient


async def _check(config: Config) -> None:
    async with MixingStationClient(
        config.ms_base_url,
        password=config.ms_api_password,
        user=config.ms_api_user,
    ) as console:
        state = await console.check()
    print(f"Stagewire WebSocket: {config.stagewire_ws_url}")
    print(f"Mixing Station REST: {config.ms_base_url} ({state})")
    print("Ready. Run with `run` to receive channel lists.")


def in_app_bundle() -> bool:
    """True when running from a double-clicked macOS ``.app`` (PyInstaller --windowed build)."""
    return bool(getattr(sys, "frozen", False)) and ".app/Contents/MacOS/" in sys.executable


def app_data_dir() -> Path | None:
    """Per-user folder for settings/state of a packaged build, or None to keep the working directory.

    Settings and state are stored under *relative* names (next to wherever you run the binary).
    That breaks for packaged builds: Finder starts an .app with the working directory at ``/``
    (not writable), and a double-clicked Windows .exe lands in Downloads. Anything set through
    ``STAGEWIRE_SYNC_SETTINGS`` / ``STAGEWIRE_LINK_STATE`` is absolute by the caller's choice and is
    untouched; this only changes where the relative defaults land. Linux and source runs keep the
    working directory.
    """
    if in_app_bundle():
        return Path.home() / "Library" / "Application Support" / "Stagewire Link"
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        # Older releases saved the settings file next to the .exe; keep using it for anyone who
        # already has one instead of silently starting them from a blank configuration.
        if Path("stagewire-sync-settings.json").exists():
            return None
        return Path(os.getenv("APPDATA") or Path.home()) / "Stagewire Link"
    return None


def enter_app_data_dir() -> None:
    folder = app_data_dir()
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
        os.chdir(folder)


def restart_link() -> None:
    """Start a fresh copy of this program and exit, so new settings take effect.

    A new process (not ``os.execv``) because exec-ing a process that already runs the AppKit tray
    and several threads is unreliable on macOS. The child is detached into its own session so it
    outlives us, and told to wait for our settings port to free up (``STAGEWIRE_RESTARTING``)
    because it binds the same port. PyInstaller one-file builds extract into a temp folder owned by
    the parent and delete it when the parent exits, so the child must be told to extract its own
    copy (``PYINSTALLER_RESET_ENVIRONMENT``).
    """
    import subprocess

    command = [sys.executable] + (sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv)
    env = {**os.environ, "STAGEWIRE_RESTARTING": "1", "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(command, env=env, start_new_session=True, close_fds=True)  # noqa: S603
    os._exit(0)


def wait_for_settings_port(timeout: float = 15.0) -> None:
    """After a restart, wait until the previous copy has released the settings port."""
    import socket
    import time

    from .settings_ui import settings_port

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", settings_port())) != 0:
                return  # nothing listening any more
        time.sleep(0.2)


def default_command() -> str:
    """What a bare launch (double-clicking the .app) should do.

    Run when a token is already saved; otherwise open the settings page, because a first launch
    without configuration would otherwise exit immediately with nobody watching the console.
    """
    from .settings_ui import load_settings

    configured = bool(os.getenv("STAGEWIRE_UTILITY_TOKEN") or load_settings().get("utility_token"))
    return "run" if configured else "settings"


def main() -> None:
    parser = argparse.ArgumentParser(prog="stagewire-link")
    parser.add_argument("command", nargs="?", choices=("settings", "shortcut", "run", "check"))
    parser.add_argument(
        "--no-browser", action="store_true", help="do not open a browser for the settings UI"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="diff and log changes but write nothing"
    )
    parser.add_argument(
        "--once", action="store_true", help="exit after the first assignment is applied"
    )
    parser.add_argument(
        "--no-tray", action="store_true", help="run headless without the system-tray icon"
    )
    arguments = parser.parse_args()
    enter_app_data_dir()
    if os.environ.pop("STAGEWIRE_RESTARTING", None):
        wait_for_settings_port()
    if arguments.command is None:
        arguments.command = default_command()
    handlers: list[logging.Handler] = []
    if getattr(sys, "frozen", False):
        # A packaged app has no console to read (a double-clicked .app has none at all), so keep a
        # log next to the settings. Rotated so a long-running tray utility cannot fill the disk.
        from logging.handlers import RotatingFileHandler

        try:
            handlers.append(
                RotatingFileHandler(
                    "stagewire-link.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
                )
            )
        except OSError:
            pass  # unwritable folder: logging to the console (if any) still works
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    from .settings_ui import load_settings as load_local_settings

    logging.basicConfig(
        level=getattr(logging, resolve_log_level(load_local_settings())),
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers or None,
    )
    # httpx logs one INFO line per request; the utility reads every channel on
    # each sync, which would drown out its own status messages.
    # httpcore logs every send/receive step at DEBUG, and websockets every frame: under
    # STAGEWIRE_LOG_LEVEL=DEBUG they would bury Link's own lines, so they stay at WARNING.
    for noisy in ("httpx", "httpcore", "websockets"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if arguments.command == "settings":
        from .settings_ui import serve

        serve(open_browser=not arguments.no_browser)
        return

    if arguments.command == "shortcut":
        from .shortcuts import create_shortcut

        print(f"Created launcher: {create_shortcut()}")
        return

    try:
        config = Config.load()
    except ValueError as exc:
        parser.error(str(exc))

    if arguments.command == "check":
        asyncio.run(_check(config))
        return

    engine = SyncEngine(
        config,
        dry_run=arguments.dry_run,
        once=arguments.once,
        on_restart=None if arguments.once else restart_link,
    )
    if arguments.command == "run" and not arguments.no_tray and not arguments.once:
        import threading
        import time

        from .settings_ui import build_server
        from .status import snapshot
        from .tray import create_icon, run_tray

        # The tray runs on the main thread (macOS requirement); sync and the
        # local settings server run on daemon threads.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        def on_settings_saved() -> None:
            # Same rule as a Stagewire push: apply the level now and tell Stagewire what Link runs at.
            logging.getLogger().setLevel(resolve_log_level(load_local_settings()))
            asyncio.run_coroutine_threadsafe(engine.announce(), loop)

        server = build_server(on_restart=restart_link, on_saved=on_settings_saved)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def run_sync_loop() -> None:
            try:
                loop.run_until_complete(engine.run())
            except RuntimeError:
                pass  # the tray Quit callback stopped the loop

        sync_thread = threading.Thread(target=run_sync_loop, daemon=True)
        sync_thread.start()

        # Give the socket a moment to deliver the utility name from Stagewire,
        # so the static tray menu shows the right utility on first paint.
        for _ in range(30):
            if snapshot()["utility_name"]:
                break
            time.sleep(0.1)

        try:
            icon = create_icon(lambda: loop.call_soon_threadsafe(loop.stop))
            run_tray(icon)
        except Exception as exc:  # noqa: BLE001 - tray is optional, syncing is not
            logging.getLogger(__name__).warning("tray unavailable (%s); running headless", exc)
            sync_thread.join()
        finally:
            loop.call_soon_threadsafe(loop.stop)
            server.shutdown()
            server.server_close()
        return
    asyncio.run(engine.run())
