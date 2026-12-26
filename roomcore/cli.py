"""Command-line diagnostics and playback planning for the initial scaffold."""

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence, TextIO

from roomcore import __version__
from roomcore.app import RoomCoreApp, create_app
from roomcore.errors import RoomCoreError
from roomcore.modules.wake import WAKE_VOLUME_CAP


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="roomcore",
        description="RoomCore room automation core (scaffold: no audio playback yet).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="RoomCore {0}".format(__version__),
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Configuration file (default: ./config.local.json).",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=None,
        help="State file (default: platform user data directory).",
    )

    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "status",
        help="Show platform, configuration, and persisted state details.",
    )
    plan_parser = subparsers.add_parser(
        "plan",
        help="Validate a mode and show the playback that would be requested.",
    )
    plan_parser.add_argument("mode", choices=("sleep", "wake"))
    return parser


def main(
    argv: Optional[Sequence[str]] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    """Run the CLI and return a process exit code."""
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help(out)
        return 0

    try:
        app = create_app(config_path=args.config, state_path=args.state)
        if args.command == "status":
            _print_status(app, out)
            return 0
        if args.command == "plan":
            plan = app.engine.plan(args.mode)
            out.write(
                "Mode: {0}\nTrack: {1}\nVolume: {2}%\n".format(
                    plan.mode, plan.track, plan.volume
                )
            )
            return 0
    except RoomCoreError as exc:
        err.write("error: {0}\n".format(exc))
        return 1

    err.write("error: unknown command\n")
    return 2


def _print_status(app: RoomCoreApp, out: TextIO) -> None:
    active_mode = app.state.load().active_mode
    out.write("RoomCore {0}\n".format(__version__))
    out.write("Platform: {0}\n".format(app.platform.name))
    out.write("Config: {0}\n".format(app.config_path))
    out.write("State: {0}\n".format(app.state.path))
    out.write("Active mode: {0}\n".format(active_mode or "none"))
    out.write("Modes:\n")

    sleep_track = (
        str(app.config.sleep.track)
        if app.config.sleep.track is not None
        else "not configured"
    )
    wake_track = (
        str(app.config.wake.track)
        if app.config.wake.track is not None
        else "not configured"
    )
    out.write(
        "  sleep: track={0}, volume={1}%\n".format(
            sleep_track, _effective_volume("sleep", app.config.sleep.volume)
        )
    )
    out.write(
        "  wake: track={0}, volume={1}% (cap {2}%)\n".format(
            wake_track,
            _effective_volume("wake", app.config.wake.volume),
            WAKE_VOLUME_CAP,
        )
    )


def _effective_volume(mode: str, volume: int) -> int:
    if mode == "wake":
        return min(volume, WAKE_VOLUME_CAP)
    return volume
