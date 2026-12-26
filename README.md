# RoomCore

RoomCore is a lightweight, modular room automation core. The first product scope is intentionally narrow:

- **Sleep mode**: play a user-selected relaxing audio track.
- **Wake mode**: play a user-selected motivational audio track at a limited volume.

The deployment target is an old, low-resource mini PC running **Windows 8.1**. Development happens on a separate laptop, so the code must not assume the development and deployment machines share an operating system, Python installation, paths, or audio hardware.

## Current status: Phase 1 scaffold

This repository currently contains the initial architecture scaffold and its tests. It is **not yet an audio player**.

Implemented now:

- Configuration loading and validation for Sleep and Wake.
- Mode modules that validate their track and produce a playback plan.
- Wake mode volume cap of **30%** (enforced by the Wake module itself, not only by configuration).
- Core engine orchestration through an abstract audio boundary, with unit tests using a fake audio backend.
- A JSON state store with atomic writes.
- A small synchronous event bus.
- Platform adapters for user data directory conventions.
- A diagnostic CLI: `status` and `plan`.
- Standard-library `unittest` tests and a Python 3.8 grammar compatibility test.

Intentionally **not** implemented yet:

- Any real audio playback backend.
- An `activate` / `play` CLI command.
- Schedules, sensors, ESP32 integration, voice commands, networking, a GUI, a database, or a web server.

Audio playback is gated on evaluating candidate backends for Python 3.8 and Windows 8.1 compatibility. No backend has been selected or installed.

## Architecture

| Component | Location | Responsibility |
| --- | --- | --- |
| Core Engine | `roomcore/core/engine.py` | Coordinates registered mode modules, the audio boundary, state persistence, and events. Contains no OS-specific code. |
| Sleep Module | `roomcore/modules/sleep.py` | Validates the Sleep track and volume, then returns a playback plan. |
| Wake Module | `roomcore/modules/wake.py` | Validates the Wake track and volume, applies the 30% volume cap, then returns a playback plan. |
| Audio Interface | `roomcore/audio/base.py` | Abstract playback boundary (`play(track, volume)`). `roomcore/audio/unavailable.py` is the explicit disabled adapter used until a backend is chosen. |
| Platform Adapter | `roomcore/platform/` | Isolates OS-specific path conventions (`windows.py`, `posix.py`) and host selection (`factory.py`). |
| Configuration Management | `roomcore/config/manager.py` | Loads and strictly validates JSON configuration, resolves track paths, and reports errors. |
| State Persistence | `roomcore/state/store.py` | Loads and atomically saves the small amount of runtime state (currently `active_mode`). |
| Event Management | `roomcore/events/bus.py` | Synchronous publish/subscribe with unsubscribe support. |
| Composition Root | `roomcore/app.py` | Wires concrete modules and adapters together. |
| CLI | `roomcore/cli.py`, `roomcore/__main__.py` | Read-only diagnostics and playback planning via `python -m roomcore`. |

Dependency direction:

```text
CLI / future triggers
        |
        v
   CoreEngine ---------> StateStore
     |   |   |
     |   |   +----------> EventBus
     |   +--------------> AudioInterface (abstract; disabled adapter for now)
     +------------------> ModeModule (SleepModule / WakeModule)
```

Rules for future work:

- Core business logic must not call Windows-specific APIs directly.
- Operating-system details belong behind `PlatformAdapter` or behind concrete audio adapters.
- Mode-specific rules (for example, the Wake volume cap) belong in the mode modules.
- The engine talks to the audio boundary only; it must not know which audio library is used.
- Keep components replaceable so later ESP32, sensor, or voice integrations can be added as new modules/adapters rather than by growing the core engine.

## Project structure

```text
roomcore/
├── .gitattributes
├── .gitignore
├── README.md
├── config.example.json
├── roomcore/
│   ├── __init__.py
│   ├── __main__.py
│   ├── app.py
│   ├── cli.py
│   ├── errors.py
│   ├── audio/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── unavailable.py
│   ├── config/
│   │   ├── __init__.py
│   │   └── manager.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── engine.py
│   │   └── models.py
│   ├── events/
│   │   ├── __init__.py
│   │   └── bus.py
│   ├── modules/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── sleep.py
│   │   └── wake.py
│   ├── platform/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── factory.py
│   │   ├── posix.py
│   │   └── windows.py
│   └── state/
│       ├── __init__.py
│       └── store.py
└── tests/
    ├── __init__.py
    ├── test_cli.py
    ├── test_config.py
    ├── test_engine.py
    ├── test_events.py
    ├── test_modules.py
    ├── test_platform.py
    ├── test_python38_compat.py
    └── test_state.py
```

## Requirements

- Python **3.8+** (the compatibility floor is Python 3.8 for Windows 8.1).
- Git for version control.
- No third-party Python packages, no virtual environment required to run the current code, and no install step.
- Run commands from the repository root so `python -m roomcore` and `python -m unittest` can find the package.

## Quick start

The repository is a private GitHub repository. Use an account with access to `kingtiger369/RoomCore`; Git prompts for GitHub authentication on a new computer if no saved credential is available.

### 1. Clone the repository

```powershell
git clone https://github.com/kingtiger369/RoomCore.git
cd RoomCore
```

### 2. Verify Python and run the tests

```powershell
python --version
python -m unittest discover -s tests -v
python -m roomcore --help
python -m roomcore status
```

If `python` is not on `PATH` but the Windows Python launcher is installed, use `py -3.8` in place of `python` (or the Python 3.8+ interpreter you intend to use). No Python packages need to be installed.

### 3. Try planning with a local configuration

```powershell
Copy-Item config.example.json config.local.json
# Place your own files at audio/sleep.mp3 and audio/wake.mp3, or edit the track paths in config.local.json.
python -m roomcore plan sleep
python -m roomcore plan wake
```

On a POSIX shell, use `cp config.example.json config.local.json` instead of `Copy-Item`.

`status` works without a configuration file and shows the defaults. `plan` requires a configured track file that exists at the resolved path.

### CLI reference

Global options must appear before the subcommand:

```text
python -m roomcore [--config PATH] [--state PATH] status
python -m roomcore [--config PATH] [--state PATH] plan {sleep,wake}
```

- `status` shows the platform adapter, config path, state path, active mode, and each mode's configured track and effective volume. It does not write state.
- `plan sleep` and `plan wake` validate the mode and print the track and effective volume that would be requested. Planning has no side effects: it does not play audio and does not write state.
- `--config` defaults to `config.local.json` in the current directory.
- `--state` defaults to `<platform user data directory>/state.json`.
- `plan` fails with a clear error if the track is not configured, the configured file does not exist, or the configuration is invalid.
- There is no playback command yet. `CoreEngine.activate()` exists and is covered with test doubles, but the application wires it to `UnavailableAudioInterface`, which always refuses to play. This prevents the scaffold from pretending playback works before a backend is evaluated.

## Configuration

Copy `config.example.json` to `config.local.json` and edit the copy:

```json
{
  "sleep": {
    "track": "audio/sleep.mp3",
    "volume": 30
  },
  "wake": {
    "track": "audio/wake.mp3",
    "volume": 25
  }
}
```

Rules:

- `track` must be a string, `null`, or omitted. A blank string, `null`, or omitted track means "not configured".
- Relative track paths are resolved relative to the directory containing the configuration file, not the current working directory.
- Absolute track paths are accepted. JSON strings need escaped backslashes on Windows; forward slashes are simpler.
- `volume` must be an integer from `0` to `100` inclusive. Strings, floats, booleans, and out-of-range values are rejected.
- Missing mode sections or missing fields fall back to defaults: Sleep volume `30`, Wake volume `20`, track unconfigured.
- If the configuration file does not exist, defaults are used. If it exists but is malformed or contains unknown keys, RoomCore reports an error instead of silently ignoring it.
- Configuration files are read as UTF-8; a UTF-8 byte-order mark (common from Windows editors) is accepted.
- **Wake volume is always capped at 30%**, even if the configuration requests a higher value. `status` and `plan` show the effective volume. The cap is applied in `WakeModule` so it cannot be bypassed by loading a hand-edited config.
- `config.local.json` is ignored by Git. Do not commit private settings, credentials, or personal audio files.

## Runtime state and privacy

Runtime state is stored as `state.json`, versioned, and written atomically via a temporary file and replace:

```json
{
  "active_mode": "sleep",
  "version": 1
}
```

Default state locations:

- **Windows**: `%LOCALAPPDATA%\RoomCore\state.json`
- **POSIX**: `$XDG_DATA_HOME/roomcore/state.json`, or `~/.local/share/roomcore/state.json` if `XDG_DATA_HOME` is unset or relative

The current CLI only reads state; it does not create or modify the state file. Saving is exercised by tests through `StateStore` and the engine.

`.gitignore` excludes local configuration, `.env` files, keys, personal audio extensions, the root `audio/` directory, runtime state, Python caches, virtual environments, and common editor files. Directory patterns such as `/audio/` and `/state/` are anchored to the repository root so they cannot hide the `roomcore/audio/` and `roomcore/state/` packages.

## Tests

Tests use only the Python standard library (`unittest`); `pytest` is not required.

```powershell
python -m unittest discover -s tests -v
```

Coverage includes:

- Configuration defaults, path resolution, UTF-8 BOM handling, and rejection of invalid fields.
- Sleep planning, Wake volume capping, missing tracks, missing files, and invalid volumes.
- Engine activation order, event publication, state persistence, and failure behavior using a fake audio backend.
- Event subscription, delivery order, and unsubscription.
- Atomic state round-trips and malformed state rejection.
- Windows and POSIX user data directory selection.
- CLI `status`, `plan`, help output, and clean error reporting.
- Parsing every `.py` file with Python 3.8 grammar rules.

## Python 3.8 and Windows 8.1 compatibility

Compatibility choices in this scaffold:

- Standard library only; no runtime dependencies to audit for Python 3.8 or Windows 8.1 wheels yet.
- No Python 3.9+ syntax or APIs: no built-in generic annotations such as `list[str]`, no `X | Y` union types, no structural pattern matching, no `removeprefix`/`removesuffix`, and no `zoneinfo`.
- `from __future__ import annotations` is not relied upon.
- Filesystem work uses `pathlib`; OS-specific directory conventions are isolated in `roomcore/platform/`.
- No Windows API calls are used. The Windows adapter only reads environment variables and uses `pathlib`.
- The test suite parses all source files with `ast.parse(..., feature_version=(3, 8))` as a grammar guard.

Important limits of that validation:

- The scaffold was developed on Windows with **Python 3.11.9**. Python 3.8 was not installed in the inspected environment, so the suite has **not yet been executed under a real Python 3.8 interpreter**.
- Grammar compatibility does not prove runtime compatibility of every standard-library behavior or of any future audio dependency.
- The development laptop and the target Windows 8.1 mini PC are different machines. No changes have been made to the mini PC, and its hardware, audio device, and Python installation have not been inspected.
- Before audio playback is implemented, candidate backends must be evaluated for Windows 8.1 support, Python 3.8 compatibility, audio format coverage, reliable volume control, and suitability for low-resource hardware.

## Next phase

The next development phase should begin only after approval:

1. Evaluate audio backend options against the Python 3.8 / Windows 8.1 constraints.
2. Decide whether a third-party dependency is justified and, if so, obtain approval before installing anything.
3. Validate the test suite and a minimal playback path under Python 3.8 on a suitable environment before touching the mini PC.
4. Implement a concrete audio adapter behind `AudioInterface`, then expose and verify activation commands.
