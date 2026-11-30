"""Command line entry point."""

import argparse
import asyncio
import logging

from .config import Config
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


def main() -> None:
    parser = argparse.ArgumentParser(prog="stagewire-link")
    parser.add_argument("command", choices=("settings", "shortcut", "run", "check"))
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
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # httpx logs one INFO line per request; the utility reads every channel on
    # each sync, which would drown out its own status messages.
    logging.getLogger("httpx").setLevel(logging.WARNING)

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

    engine = SyncEngine(config, dry_run=arguments.dry_run, once=arguments.once)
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
        server = build_server()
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
