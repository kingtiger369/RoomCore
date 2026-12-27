"""Command-line interface for RoomCore status, scheduling, and playback."""

import argparse
import datetime
import sys
import time
from pathlib import Path
from typing import Dict, Optional, Sequence, TextIO

from roomcore import __version__
from roomcore.app import RoomCoreApp, create_app
from roomcore.control import consume_stop_request, request_stop
from roomcore.errors import RoomCoreError
from roomcore.modules.wake import WAKE_VOLUME_CAP
from roomcore.scheduler import Scheduler

TRIGGER_POLL_INTERVAL = 0.1


class _SafeTextWriter:
    """Write CLI text even if the Windows console code page cannot encode it."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        try:
            return self._stream.write(text)
        except UnicodeEncodeError:
            encoding = getattr(self._stream, "encoding", None) or "utf-8"
            safe = text.encode(encoding, "backslashreplace").decode(encoding)
            return self._stream.write(safe)

    def flush(self) -> None:
        self._stream.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="roomcore",
        description="RoomCore scheduled Sleep/Wake one-shot music playback.",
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
        help="Show platform, configuration, schedule, and persisted state details.",
    )
    plan_parser = subparsers.add_parser(
        "plan",
        help="Validate a mode and show one randomly selected playback request.",
    )
    plan_parser.add_argument("mode", choices=("sleep", "wake"))
    subparsers.add_parser(
        "start",
        help="Run the daily Sleep/Wake scheduler in the foreground until interrupted.",
    )
    trigger_parser = subparsers.add_parser(
        "trigger",
        help="Manually play one random track for a mode once, then exit.",
    )
    trigger_parser.add_argument("mode", choices=("sleep", "wake"))
    subparsers.add_parser(
        "stop",
        help="Request that any active playback (including a running scheduler) stop.",
    )
    device_parser = subparsers.add_parser(
        "device",
        help="Test or inspect the configured ESP32 serial device.",
    )
    device_subparsers = device_parser.add_subparsers(dest="device_command")
    device_subparsers.required = True
    test_parser = device_subparsers.add_parser(
        "test",
        help="Connect and perform a ping/pong protocol test.",
    )
    test_parser.add_argument(
        "--port",
        default=None,
        help="Override configured serial port (for example COM3).",
    )
    status_parser = device_subparsers.add_parser(
        "status",
        help="Report configured serial settings and connection status.",
    )
    status_parser.add_argument(
        "--port",
        default=None,
        help="Override configured serial port (for example COM3).",
    )
    return parser


def main(
    argv: Optional[Sequence[str]] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    """Run the CLI and return a process exit code."""
    out = _SafeTextWriter(sys.stdout) if stdout is None else stdout
    err = _SafeTextWriter(sys.stderr) if stderr is None else stderr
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
        if args.command == "start":
            return _run_scheduler(app, out, err)
        if args.command == "trigger":
            return _run_trigger(app, args.mode, out)
        if args.command == "stop":
            return _run_stop(app, out)
        if args.command == "device":
            return _run_device(app, args, out, err)
    except RoomCoreError as exc:
        err.write("error: {0}\n".format(exc))
        return 1
    except KeyboardInterrupt:
        err.write("Interrupted.\n")
        return 130

    err.write("error: unknown command\n")
    return 2


def _schedules(app: RoomCoreApp) -> Dict[str, datetime.time]:
    schedules: Dict[str, datetime.time] = {}
    for mode, settings in (("sleep", app.config.sleep), ("wake", app.config.wake)):
        if settings.time is not None:
            schedules[mode] = settings.time
    return schedules


def _run_scheduler(app: RoomCoreApp, out: TextIO, err: TextIO) -> int:
    def report(mode: str, exc: Exception) -> None:
        err.write("error ({0}): {1}\n".format(mode, exc))

    scheduler = Scheduler(
        engine=app.engine,
        state=app.state,
        schedules=_schedules(app),
        on_error=report,
    )
    out.write(
        "Scheduler started (sleep {0}, wake {1}). Press Ctrl+C to stop.\n".format(
            app.config.sleep.time.strftime("%H:%M")
            if app.config.sleep.time is not None
            else "off",
            app.config.wake.time.strftime("%H:%M")
            if app.config.wake.time is not None
            else "off",
        )
    )
    out.flush()
    try:
        scheduler.run_forever()
    except KeyboardInterrupt:
        try:
            app.engine.stop()
        except RoomCoreError as exc:
            err.write("error: {0}\n".format(exc))
        out.write("Scheduler stopped.\n")
        return 0
    return 0


def _run_trigger(app: RoomCoreApp, mode: str, out: TextIO) -> int:
    consume_stop_request(app.state.path)
    plan = app.engine.activate(mode)
    out.write(
        "Playing {0}: {1} at {2}%\n".format(plan.mode, plan.track, plan.volume)
    )
    out.flush()
    try:
        while app.engine.is_playing():
            if consume_stop_request(app.state.path):
                app.engine.stop()
                out.write("Playback stopped.\n")
                return 0
            time.sleep(TRIGGER_POLL_INTERVAL)
    except KeyboardInterrupt:
        app.engine.stop()
        out.write("Playback stopped.\n")
        return 0
    if consume_stop_request(app.state.path):
        app.engine.stop()
        out.write("Playback stopped.\n")
        return 0
    app.engine.complete_playback()
    out.write("Playback finished.\n")
    return 0


def _run_stop(app: RoomCoreApp, out: TextIO) -> int:
    request_stop(app.state.path)
    app.engine.stop()
    out.write("Stop requested.\n")
    return 0


def _run_device(
    app: RoomCoreApp, args: argparse.Namespace, out: TextIO, err: TextIO
) -> int:
    device = app.device
    if args.port is not None:
        port = args.port.strip() or None
        device = device.with_port(port, enabled=True if port else None)

    if args.device_command == "status":
        return _print_device_status(device, out)
    if args.device_command == "test":
        try:
            response = device.ping(1)
        except RoomCoreError as exc:
            err.write("error: {0}\n".format(exc))
            return 1
        finally:
            device.close()
        out.write(
            "Pong OK: device={0}, id={1}, type={2}\n".format(
                response.get("device"),
                response.get("id"),
                response.get("type"),
            )
        )
        return 0
    err.write("error: unknown device command\n")
    return 2


def _print_device_status(device, out: TextIO) -> int:
    out.write("Serial enabled: {0}\n".format("yes" if device.enabled else "no"))
    out.write("Port: {0}\n".format(device.port or "not configured"))
    out.write("Baud rate: {0}\n".format(device.baud_rate))
    out.write("Timeout: {0:g}s\n".format(device.timeout))
    if not device.enabled:
        out.write("Connection: disabled\n")
        return 0
    if not device.port:
        out.write("Connection: port not configured\n")
        return 1
    try:
        response = device.ping(1)
    except RoomCoreError as exc:
        out.write("Connection: unavailable ({0})\n".format(exc))
        return 1
    finally:
        device.close()
    out.write(
        "Connection: connected (device={0}, id={1})\n".format(
            response.get("device"), response.get("id")
        )
    )
    return 0


def _print_status(app: RoomCoreApp, out: TextIO) -> None:
    state = app.state.load()
    active_mode = state.active_mode
    out.write("RoomCore {0}\n".format(__version__))
    out.write("Platform: {0}\n".format(app.platform.name))
    out.write("Config: {0}\n".format(app.config_path))
    out.write("State: {0}\n".format(app.state.path))
    out.write(
        "Serial: enabled={0}, port={1}, baud={2}\n".format(
            "yes" if app.config.serial.enabled else "no",
            app.config.serial.port or "not configured",
            app.config.serial.baud_rate,
        )
    )
    out.write("Active mode: {0}\n".format(active_mode or "none"))
    if state.last_triggered:
        out.write(
            "Last triggered: {0}\n".format(
                ", ".join(
                    "{0}={1}".format(mode, state.last_triggered[mode])
                    for mode in sorted(state.last_triggered)
                )
            )
        )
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
    sleep_time = (
        app.config.sleep.time.strftime("%H:%M")
        if app.config.sleep.time is not None
        else "not configured"
    )
    wake_time = (
        app.config.wake.time.strftime("%H:%M")
        if app.config.wake.time is not None
        else "not configured"
    )
    out.write(
        "  sleep: track={0}, volume={1}%, time={2}, music_dir={3}\n".format(
            sleep_track,
            _effective_volume("sleep", app.config.sleep.volume),
            sleep_time,
            app.config.sleep.music_dir or "not configured",
        )
    )
    out.write(
        "  wake: track={0}, volume={1}% (cap {2}%), time={3}, music_dir={4}\n".format(
            wake_track,
            _effective_volume("wake", app.config.wake.volume),
            WAKE_VOLUME_CAP,
            wake_time,
            app.config.wake.music_dir or "not configured",
        )
    )


def _effective_volume(mode: str, volume: int) -> int:
    if mode == "wake":
        return min(volume, WAKE_VOLUME_CAP)
    return volume
