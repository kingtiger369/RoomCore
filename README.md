# RoomCore

RoomCore is a lightweight, modular room automation core. Its current product scope is intentionally narrow:

- **Sleep mode**: at the daily Sleep time, randomly pick one supported track from the Sleep music folder and play it once.
- **Wake mode**: at the daily Wake time, randomly pick one supported track from the Wake music folder and play it once at a limited volume (maximum **30%**).

The deployment target is an old, low-resource mini PC running **Windows 8.1** with **Python 3.11.9**. Development happens on a separate laptop, so the code must not assume the development and deployment machines share an operating system, Python installation, paths, or audio hardware.

## Current status: Phase 2 scheduled playback

Implemented now:

- Configuration loading and strict validation for Sleep and Wake.
- Daily local-time schedules: default Sleep **20:15**, default Wake **04:20**.
- Optional per-mode music folders (`music/sleep/` and `music/wake/` by default) and optional legacy `track` paths.
- Random one-shot selection and playback of **MP3** and **WAV** files.
- A real Windows audio backend using the built-in MCI API through the standard-library `ctypes` module (**no third-party Python packages**).
- One-shot playback only: tracks never loop or repeat, and one track is selected per event.
- Wake mode volume cap of **30%** (enforced by the Wake module itself, not only by configuration).
- Manual Sleep/Wake triggers, manual stop (including stopping a running scheduler from another terminal), and a foreground scheduler command.
- Midnight-crossing daily schedules, duplicate-trigger prevention, persisted last-triggered dates, and no replay of events missed while RoomCore was not running or while the process stalled beyond a short grace period.
- Safe handling of empty folders and playback errors without crashing the scheduler.
- Configuration loading and validation tests, scheduler tests, mocked-audio backend tests, and real-hardware-optional audio tests.
- Standard-library `unittest` tests and a Python 3.8 grammar compatibility guard.

Out of scope for this phase and intentionally **not** implemented:

- ESP32, sensors, AI, voice control, networking, a GUI, a database, or a web server.
- Playlists, track history, avoiding repeats across separate events, or shuffle/loop modes.
- Pausing/resuming playback; playback is one-shot from start to finish or stopped manually.

## Architecture

| Component | Location | Responsibility |
| --- | --- | --- |
| Core Engine | `roomcore/core/engine.py` | Coordinates registered mode modules, the audio boundary, state persistence, and events. Contains no OS-specific code. |
| Sleep Module | `roomcore/modules/sleep.py` | Validates Sleep volume and returns a plan for one randomly selected Sleep track. |
| Wake Module | `roomcore/modules/wake.py` | Validates Wake volume, applies the 30% volume cap, and returns a plan for one randomly selected Wake track. |
| Music Library | `roomcore/music.py` | Scans a folder for supported MP3/WAV files, picks one at random, and handles legacy track fallback/errors. |
| Audio Interface | `roomcore/audio/base.py` | Abstract playback boundary: `play(track, volume)`, `stop()`, `is_playing()`. |
| Windows Audio Backend | `roomcore/audio/windows_mci.py` | Built-in Windows MCI backend using `winmm.dll` via `ctypes`; plays one MP3/WAV at a time, controls volume, detects completion, and stops playback. |
| Audio Fallback | `roomcore/audio/unavailable.py` | Explicit unavailable backend used on platforms without a supported backend. |
| Audio Backend Selection | `roomcore/audio/factory.py` | Selects the Windows MCI backend on Windows; unavailable elsewhere. |
| Scheduler | `roomcore/scheduler.py` | Runs daily local-time events, prevents duplicates, skips missed/stale events, polls playback completion, and reports errors safely. |
| Stop Control | `roomcore/control.py` | Small marker file next to the state file for cross-process manual stop requests. |
| Platform Adapter | `roomcore/platform/` | Isolates OS-specific path conventions (`windows.py`, `posix.py`) and host selection (`factory.py`). |
| Configuration Management | `roomcore/config/manager.py` | Loads and strictly validates JSON configuration, resolves track/music paths and schedule times, and reports errors. |
| State Persistence | `roomcore/state/store.py` | Loads and atomically saves runtime state (`active_mode` and `last_triggered` dates). |
| Event Management | `roomcore/events/bus.py` | Synchronous publish/subscribe with unsubscribe support. |
| Composition Root | `roomcore/app.py` | Wires concrete modules, audio backend, state, and adapters together. |
| CLI | `roomcore/cli.py`, `roomcore/__main__.py` | Status, planning, scheduler start, manual triggers, and stop via `python -m roomcore`. |

Dependency direction:

```text
CLI / Scheduler
       |
       v
  CoreEngine ---------> StateStore
    |   |   |
    |   |   +----------> EventBus
    |   +--------------> AudioInterface (Windows MCI backend on Windows)
    +------------------> ModeModule (SleepModule / WakeModule -> Music Library)
```

Rules kept intact:

- Core business logic does not call Windows-specific APIs directly.
- Operating-system details stay behind `PlatformAdapter` or behind concrete audio adapters.
- Mode-specific rules (for example, the Wake 30% volume cap) stay in the mode modules.
- The engine talks to the audio boundary only; it does not know which audio library is used.

## Project structure

```text
roomcore/
├── .gitattributes
├── .gitignore
├── README.md
├── config.example.json
├── music/
│   ├── sleep/.gitkeep
│   └── wake/.gitkeep
├── roomcore/
│   ├── __init__.py
│   ├── __main__.py
│   ├── app.py
│   ├── cli.py
│   ├── control.py
│   ├── errors.py
│   ├── music.py
│   ├── scheduler.py
│   ├── audio/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── factory.py
│   │   ├── unavailable.py
│   │   └── windows_mci.py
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
    ├── test_audio.py
    ├── test_cli.py
    ├── test_config.py
    ├── test_engine.py
    ├── test_events.py
    ├── test_modules.py
    ├── test_music.py
    ├── test_platform.py
    ├── test_python38_compat.py
    ├── test_scheduler.py
    └── test_state.py
```

## Requirements

- **Windows** (target: Windows 8.1) for real audio playback. The Windows backend uses the built-in MCI API (`winmm.dll`); no `pip install`, virtual environment, or third-party package is required.
- Python **3.11.9** (the verified runtime on the development laptop); the code is also kept to Python 3.8-compatible syntax as a safety floor for older Windows 8.1 setups.
- Git for version control.
- Audio output device and the Windows audio service running (`Audiosrv` / `AudioEndpointBuilder`).
- MP3 playback uses the Windows MCI/DirectShow MP3 decoder already present on standard Windows installations. Windows "N"/"KN" editions may require Microsoft's Media Feature Pack.
- WAV playback uses the built-in Windows audio support (PCM WAV recommended).
- Run commands from the repository root so `python -m roomcore` and `python -m unittest` can find the package.

## Quick start (development laptop or mini PC)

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

If `python` is not on `PATH` but the Windows Python launcher is installed, use `py -3.11` in place of `python` (or the Python 3.11.9 interpreter you intend to use). No Python packages need to be installed.

### 3. Create configuration and add music

```powershell
Copy-Item config.example.json config.local.json
# Add your own .mp3 or .wav files to music\sleep\ and music\wake\.
python -m roomcore status
python -m roomcore plan sleep
```

On a POSIX shell, use `cp config.example.json config.local.json` instead of `Copy-Item`.

- `music\sleep\` is the default Sleep music folder; `music\wake\` is the default Wake music folder.
- Users add or remove MP3/WAV files freely; no code or configuration change is required when files within the configured folder change.
- You can also point each mode at another folder with `music_dir` in `config.local.json`.
- The older `track` setting is still supported as a single-file fallback when the mode's music folder has no supported files.

### 4. Test a manual trigger

```powershell
python -m roomcore trigger sleep
python -m roomcore trigger wake
python -m roomcore stop
```

`trigger sleep` and `trigger wake` each select **one** random track, play it once from start to finish, then exit. `stop` requests that active playback stop, including playback owned by a running scheduler in another terminal.

### 5. Run the scheduler

```powershell
python -m roomcore start
```

`start` runs in the foreground until `Ctrl+C`. At each due local time it picks one random track from that mode's folder and plays it once. Keep the terminal/process running to receive scheduled events.

## Mini PC installation and startup (Windows 8.1, Python 3.11.9)

Replace `C:\RoomCore` with your chosen checkout path. These are generic commands; no machine-specific path is stored in the repository.

```powershell
cd C:\RoomCore
git clone https://github.com/kingtiger369/RoomCore.git .
py -3.11 --version
py -3.11 -m unittest discover -s tests -v
Copy-Item config.example.json config.local.json
# Copy personal MP3/WAV files into music\sleep\ and music\wake\, then edit config.local.json.
py -3.11 -m roomcore status
py -3.11 -m roomcore trigger wake
```

For automatic startup, create a Windows Task Scheduler task that starts at logon (or run a shortcut in the Startup folder) with:

- **Working directory / Start in**: `C:\RoomCore`
- **Program**: `py.exe` (or the full path to `python.exe`)
- **Arguments**: `-3.11 -m roomcore --config C:\RoomCore\config.local.json start`

To stop playback on the mini PC from another terminal:

```powershell
cd C:\RoomCore
py -3.11 -m roomcore stop
```

The scheduler state file defaults to `%LOCALAPPDATA%\RoomCore\state.json` on Windows. The stop marker is written next to it as `state.json.stop` and consumed by the running scheduler/trigger loop.

Notes for reliable operation on the mini PC:

- The PC must be awake and logged in (for the logon task) at the scheduled time. If the PC is off, asleep, or the scheduler was not running at the scheduled time, the event is skipped, not replayed later.
- Run only **one** scheduler instance at a time; there is no cross-process scheduler lock.
- If playback is interrupted by `Ctrl+C` in the scheduler terminal, RoomCore stops the current playback.

## CLI reference

Global options must appear before the subcommand:

```text
python -m roomcore [--config PATH] [--state PATH] status
python -m roomcore [--config PATH] [--state PATH] plan {sleep,wake}
python -m roomcore [--config PATH] [--state PATH] start
python -m roomcore [--config PATH] [--state PATH] trigger {sleep,wake}
python -m roomcore [--config PATH] [--state PATH] stop
```

- `status` shows the platform adapter, config path, state path, active mode, persisted last-triggered dates, schedule times, music folders, legacy track paths, and effective volumes. It does not write state.
- `plan sleep` and `plan wake` validate a mode and print one randomly selected track and its effective volume without playing audio or writing state.
- `start` runs the daily Sleep/Wake scheduler until interrupted.
- `trigger sleep` / `trigger wake` manually plays one random track once and waits for completion; they do not update scheduled `last_triggered` dates.
- `stop` writes a stop request and asks the local audio backend to stop playback; a running scheduler/trigger loop consumes the request and stops within about one second.
- `--config` defaults to `config.local.json` in the current directory.
- `--state` defaults to `<platform user data directory>/state.json`.
- Errors such as a missing folder, empty music folder, unsupported format, invalid config, or playback failure print a clear `error: ...` message and exit with code `1`.

## Configuration

Copy `config.example.json` to `config.local.json` and edit the copy:

```json
{
  "sleep": {
    "time": "20:15",
    "volume": 30,
    "music_dir": "music/sleep"
  },
  "wake": {
    "time": "04:20",
    "volume": 20,
    "music_dir": "music/wake"
  }
}
```

Rules:

- `time` is the daily local time in 24-hour `HH:MM` format (`00:00`-`23:59`). Defaults: Sleep `20:15`, Wake `04:20`. Schedules cross midnight normally.
- `music_dir` is an optional string folder path or `null`/blank. When omitted, it defaults to `<config directory>/music/sleep` or `<config directory>/music/wake`. Relative paths resolve relative to the directory containing the configuration file, not the current working directory. A `null` or blank value disables folder scanning for that mode.
- Supported audio files are `.mp3` and `.wav` (case-insensitive). Other files in the music folder are ignored.
- `track` is still accepted for backward compatibility: a string path, `null`, or omitted. When the mode's music folder contains supported files, the folder is used. When it has none, the configured legacy `track` file is used if present and supported. Relative track paths resolve relative to the configuration file directory.
- `volume` must be an integer from `0` to `100` inclusive. Strings, floats, booleans, and out-of-range values are rejected. Defaults: Sleep `30`, Wake `20`.
- Missing mode sections or missing fields fall back to defaults. Unknown keys are rejected.
- If the configuration file does not exist, defaults are used (including default music folders relative to that path's directory and default times/volumes). If it exists but is malformed, RoomCore reports an error instead of silently ignoring it.
- Configuration files are read as UTF-8; a UTF-8 byte-order mark (common from Windows editors) is accepted.
- **Wake volume is always capped at 30%**, even if the configuration requests a higher value. The cap is applied in `WakeModule` so it cannot be bypassed by a hand-edited config. `status`, `plan`, and `trigger wake` show/use the effective volume.
- `config.local.json`, personal audio files, and music folder contents (except `.gitkeep`) are ignored by Git. Do not commit private settings, credentials, or personal audio files.

## Playback behavior and audio backend

- The Windows backend uses `winmm.dll` MCI commands (`mciSendStringW`): `open ... type mpegvideo`, `setaudio <alias> volume to <0-1000>`, `play <alias>`, `status <alias> mode`, `stop`, and `close`.
- One playback alias is active at a time. Starting a new mode/track stops and closes the previous alias, so Sleep/Wake changes replace playback cleanly rather than layering tracks.
- `play` is issued once without repeat; completion is detected when MCI reports the device is no longer `playing`. The alias is then closed and state returns to idle.
- MCI volume is set per playback from 0-100% (mapped to MCI's 0-1000 scale); RoomCore does not alter the system-wide mixer volume.
- Some Windows MCI builds fail to open MP3 files that begin with an ID3v2 tag. The backend detects an ID3v2 header and plays a temporary copy with the tag stripped, deleting the temporary copy when playback ends or stops.
- MP3 decoding depends on the Windows built-in MCI/DirectShow MP3 codec; WAV uses the built-in Windows audio support. No ffmpeg, VLC, or Python audio package is installed or required.

## Scheduler behavior

- On `start`, each mode's next occurrence is the first scheduled local time strictly after startup. Events earlier than startup are treated as missed and are **not** replayed after shutdown/power loss/restart.
- While running, an event triggers when the local clock reaches its scheduled time and is no later than a **60-second grace period** after it. If the process stalls longer than the grace period (for example, the machine sleeps/resumes), the stale event is skipped and the next future occurrence is armed.
- Each event attempts to trigger at most once. The triggered date is persisted in `state.json` under `last_triggered` before audio starts; repeated ticks or a restart later the same day cannot duplicate the same scheduled event.
- Playback errors (for example, an empty folder or audio device failure) are reported to stderr but do not stop the scheduler; the next event still runs.
- At most one random track is selected per event. Tracks are chosen independently for each event; the same track may be chosen again on a later event/day.
- A stop request or `Ctrl+C` stops active playback; it does not cancel future scheduled events.

## Runtime state and privacy

Runtime state is stored as `state.json`, versioned, and written atomically via a temporary file and replace:

```json
{
  "active_mode": null,
  "last_triggered": {
    "sleep": "2026-01-01",
    "wake": "2026-01-02"
  },
  "version": 1
}
```

- `active_mode` is `"sleep"`, `"wake"`, or `null`.
- `last_triggered` is optional for backward compatibility with earlier state files and maps each mode to the last scheduled date (`YYYY-MM-DD`) that was triggered.
- Default state locations:
  - **Windows**: `%LOCALAPPDATA%\RoomCore\state.json`
  - **POSIX**: `$XDG_DATA_HOME/roomcore/state.json`, or `~/.local/share/roomcore/state.json` if `XDG_DATA_HOME` is unset or relative
- The manual stop marker is `<state file>.stop` (for example `%LOCALAPPDATA%\RoomCore\state.json.stop`) and is removed when consumed.

`.gitignore` excludes local configuration, `.env` files, keys, personal audio extensions, the root `audio/` directory, personal files inside `music/sleep/` and `music/wake/` (while keeping `.gitkeep` and the folders), runtime state and stop markers, Python caches, virtual environments, and common editor files.

## Tests

Tests use only the Python standard library (`unittest`); `pytest` is not required.

```powershell
python -m unittest discover -s tests -v
```

Real-hardware audio tests are optional and skipped by default:

```powershell
$env:ROOMCORE_REAL_AUDIO_TEST = "1"
python -m unittest tests.test_audio -v
Remove-Item Env:ROOMCORE_REAL_AUDIO_TEST
```

Coverage includes:

- Configuration defaults, times, music directories, legacy track compatibility, path resolution, UTF-8 BOM handling, and rejection of invalid fields/times/paths.
- Music folder scanning for MP3/WAV (case-insensitive), ignoring unsupported files, empty/missing folders, random single selection, and legacy fallback.
- Sleep planning, Wake volume capping, missing tracks/files, unsupported legacy formats, and invalid volumes.
- Engine activation order, event publication, state persistence, preserving `last_triggered`, manual stop, playback completion, and failure behavior using fake audio.
- Scheduler due-time triggers, single playback without looping, duplicate prevention across ticks and restarts, midnight crossing, missed events after downtime, stale events past the grace period, Sleep/Wake switching, empty-folder/playback errors without crashing, and stop requests.
- Windows MCI backend command construction, volume mapping, ID3v2 tag stripping, temporary-copy cleanup, MP3/WAV handling, playback replacement, completion, stop, and error handling using a fake MCI interface.
- Optional real Windows audio playback/completion/stop with a generated WAV (and manual verification with a tagged MP3 on the development laptop).
- Event subscription, delivery order, and unsubscription.
- Atomic state round-trips, legacy state loading, `last_triggered` validation, and malformed state rejection.
- Windows and POSIX user data directory selection.
- CLI `status`, `plan`, `start`, `trigger`, `stop`, help output, and clean error reporting with mocked audio where needed.
- Parsing every `.py` file with Python 3.8 grammar rules.

## Windows 8.1 and Python 3.11.9 compatibility

Compatibility choices:

- Standard library only; no third-party dependencies or wheels to audit.
- No Python 3.9+ syntax or APIs in the code: no built-in generic annotations, no `X | Y` union types, no structural pattern matching, no `removeprefix`/`removesuffix`, and no `zoneinfo`.
- `from __future__ import annotations` is not relied upon.
- Filesystem work uses `pathlib`; OS-specific directory conventions are isolated in `roomcore/platform/`; the Windows audio adapter is isolated in `roomcore/audio/windows_mci.py`.
- The audio backend uses only Windows built-in APIs (`winmm.dll`, MCI `mpegvideo` device) available on Windows 8.1 and later.
- The test suite parses all source files with `ast.parse(..., feature_version=(3, 8))` as a grammar guard.

Verification status and limits:

- **Verified on the development laptop**: Windows 10, Python **3.11.9**, full test suite passing, optional real-hardware WAV playback/completion/stop test passing, a real tagged MP3 playing through the backend, and an end-to-end real `trigger sleep` CLI run with a WAV file. Laptop audio device: Realtek High Definition Audio with Windows audio services running.
- **Not yet verified**: real execution on the Windows 8.1 mini PC or its audio device. The mini PC has not been inspected or modified. Windows 8.1 has the required `winmm.dll`/MCI API in principle, but actual MP3/WAV output on that hardware still needs to be tested using the steps above.
- **Not yet executed under a real Python 3.8 interpreter**: the development environment has Python 3.11.9 only; Python 3.8 compatibility is checked by grammar parsing and standard-library choices, not by running the suite under 3.8. The target runtime is Python 3.11.9.
