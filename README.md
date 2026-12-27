# RoomCore

RoomCore is a lightweight, modular room automation core. Its current product scope is intentionally narrow:

- **Sleep mode**: at the daily Sleep time, randomly pick one supported track from the Sleep music folder and play it once.
- **Wake mode**: at the daily Wake time, randomly pick one supported track from the Wake music folder and play it once at a limited volume (maximum **30%**).
- **ESP32 serial device**: minimal newline-delimited JSON serial communication with an ESP32 running the included MicroPython firmware (`ping`/`pong` protocol test and status commands).

The deployment target is an old, low-resource mini PC running **Windows 8.1** with **Python 3.11.9**. Development happens on a separate laptop, so the code must not assume the development and deployment machines share an operating system, Python installation, paths, or audio hardware. The ESP32 firmware is uploaded from the laptop with Thonny; the mini PC runs RoomCore only and does **not** need Thonny or the Arduino IDE.

## Current status: Phase 3 ESP32 serial integration

Implemented now:

- Configuration loading and strict validation for Sleep, Wake, and an optional serial device section.
- Daily local-time schedules: default Sleep **20:15**, default Wake **04:20**.
- Optional per-mode music folders (`music/sleep/` and `music/wake/` by default) and optional legacy `track` paths.
- Random one-shot selection and playback of **MP3** and **WAV** files.
- A real Windows audio backend using the built-in MCI API through the standard-library `ctypes` module (**no third-party Python packages** for audio/scheduling).
- One-shot playback only: tracks never loop or repeat, and one track is selected per event.
- Wake mode volume cap of **30%** (enforced by the Wake module itself, not only by configuration).
- Manual Sleep/Wake triggers, manual stop (including stopping a running scheduler from another terminal), and a foreground scheduler command.
- Midnight-crossing daily schedules, duplicate-trigger prevention, persisted last-triggered dates, and no replay of events missed while RoomCore was not running or while the process stalled beyond a short grace period.
- Safe handling of empty folders and playback errors without crashing the scheduler.
- ESP32 MicroPython firmware at `firmware/esp32/main.py` using USB serial at 115200 baud, newline-delimited JSON, `ping` → `pong` with matching request id and `device: "ESP32"`, and safe handling of malformed lines.
- A modular serial adapter with lazy **pySerial 3.5** loading, configurable COM port/baud/timeouts, ESP32 auto-reset startup delay, request-id validation, safe ignoring of boot/malformed/non-matching serial lines, timeout/disconnect handling, cleanup, and safe reconnection on later requests.
- CLI `device test` and `device status` commands with `--port` override.
- Standard-library `unittest` tests (serial tests use mocked transport; no real ESP32 hardware is required or claimed) and a Python 3.8 grammar compatibility guard.

Out of scope for this phase and intentionally **not** implemented:

- Wi-Fi, external sensors, relays, automation actions, AI, voice control, networking services, a GUI, a database, or a web server.
- Any ESP32 command beyond `ping`/`pong`.
- Playlists, track history, avoiding repeats across separate events, or shuffle/loop modes.
- Pausing/resuming audio playback; playback is one-shot from start to finish or stopped manually.

## Architecture

| Component | Location | Responsibility |
| --- | --- | --- |
| Core Engine | `roomcore/core/engine.py` | Coordinates registered mode modules, the audio boundary, state persistence, and events. Contains no OS-specific code and is untouched by serial device wiring. |
| Sleep Module | `roomcore/modules/sleep.py` | Validates Sleep volume and returns a plan for one randomly selected Sleep track. |
| Wake Module | `roomcore/modules/wake.py` | Validates Wake volume, applies the 30% volume cap, and returns a plan for one randomly selected Wake track. |
| Music Library | `roomcore/music.py` | Scans a folder for supported MP3/WAV files, picks one at random, and handles legacy track fallback/errors. |
| Audio Interface | `roomcore/audio/base.py` | Abstract playback boundary: `play(track, volume)`, `stop()`, `is_playing()`. |
| Windows Audio Backend | `roomcore/audio/windows_mci.py` | Built-in Windows MCI backend using `winmm.dll` via `ctypes`; plays one MP3/WAV at a time, controls volume, detects completion, and stops playback. |
| Audio Fallback | `roomcore/audio/unavailable.py` | Explicit unavailable backend used on platforms without a supported backend. |
| Audio Backend Selection | `roomcore/audio/factory.py` | Selects the Windows MCI backend on Windows; unavailable elsewhere. |
| Scheduler | `roomcore/scheduler.py` | Runs daily local-time events, prevents duplicates, skips missed/stale events, polls playback completion, and reports errors safely. |
| Stop Control | `roomcore/control.py` | Small marker file next to the state file for cross-process manual stop requests. |
| Device Protocol | `roomcore/devices/protocol.py` | Reusable newline-delimited JSON encoding/decoding, ping request building, response-id validation, and pong validation. |
| Serial Device Adapter | `roomcore/devices/serial_adapter.py` | Lazy pySerial connection, configurable port/baud/timeouts, request/response exchange, safe cleanup, and reconnection on failures. |
| ESP32 Firmware | `firmware/esp32/main.py`, `firmware/esp32/README.md` | Self-contained MicroPython USB serial firmware and Thonny upload/test instructions. |
| Platform Adapter | `roomcore/platform/` | Isolates OS-specific path conventions (`windows.py`, `posix.py`) and host selection (`factory.py`). |
| Configuration Management | `roomcore/config/manager.py` | Loads and strictly validates JSON configuration for Sleep, Wake, and serial settings; resolves paths and schedule times. |
| State Persistence | `roomcore/state/store.py` | Loads and atomically saves runtime state (`active_mode` and `last_triggered` dates). Serial commands do not write state. |
| Event Management | `roomcore/events/bus.py` | Synchronous publish/subscribe with unsubscribe support. |
| Composition Root | `roomcore/app.py` | Wires modules, audio backend, state, adapters, and a lazy serial device object. |
| CLI | `roomcore/cli.py`, `roomcore/__main__.py` | Status, planning, scheduler start, manual triggers, stop, and device commands via `python -m roomcore`. |

Dependency direction:

```text
CLI / Scheduler                         Device CLI (device test/status)
       |                                          |
       v                                          v
  CoreEngine ---------> StateStore          SerialDevice ---------> Device Protocol
    |   |   |                                    |
    |   |   +----------> EventBus                +--> pySerial 3.5 (lazy, real COM port)
    |   +--------------> AudioInterface
    +------------------> ModeModule (Sleep/Wake -> Music Library)
```

Rules kept intact:

- Core business logic does not call Windows-specific APIs directly.
- Operating-system details stay behind `PlatformAdapter` or behind concrete audio/serial adapters.
- Mode-specific rules (for example, the Wake 30% volume cap) stay in the mode modules.
- The engine talks to the audio boundary only; it does not know which audio library is used.
- Serial device code is isolated in `roomcore/devices/` and does not touch the scheduler, audio playback, or persisted playback state.
- `firmware/esp32/main.py` contains no Wi-Fi, sensor, or relay code.

## Project structure

```text
roomcore/
├── .gitattributes
├── .gitignore
├── README.md
├── config.example.json
├── requirements.txt
├── firmware/
│   └── esp32/
│       ├── README.md
│       └── main.py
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
│   ├── devices/
│   │   ├── __init__.py
│   │   ├── protocol.py
│   │   └── serial_adapter.py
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
    ├── test_firmware.py
    ├── test_modules.py
    ├── test_music.py
    ├── test_platform.py
    ├── test_protocol.py
    ├── test_python38_compat.py
    ├── test_scheduler.py
    ├── test_serial_adapter.py
    └── test_state.py
```

## Requirements

- **Windows** (target: Windows 8.1) for real audio playback and COM-port serial access.
- Python **3.11.9** (the verified runtime on the development laptop); the code is also kept to Python 3.8-compatible syntax as a safety floor for older Windows 8.1 setups.
- Git for version control.
- Audio output device and the Windows audio service running (`Audiosrv` / `AudioEndpointBuilder`).
- MP3 playback uses the Windows MCI/DirectShow MP3 decoder already present on standard Windows installations. Windows "N"/"KN" editions may require Microsoft's Media Feature Pack.
- WAV playback uses the built-in Windows audio support (PCM WAV recommended).
- **For ESP32 serial communication only**: `pyserial==3.5` from `requirements.txt` (pure-Python wheel). Install it on the laptop/mini PC with `python -m pip install -r requirements.txt`. It is imported lazily only when a device command actually connects; Sleep/Wake audio playback and scheduling do not require it.
- **On the mini PC**: Python + RoomCore + pySerial only. Thonny and the Arduino IDE are used on the laptop for firmware upload and are not needed on the mini PC.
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

If `python` is not on `PATH` but the Windows Python launcher is installed, use `py -3.11` in place of `python` (or the Python 3.11.9 interpreter you intend to use). The automated test suite uses the standard library and mocked serial transport, so no hardware is needed to run it.

### 3. Install the pinned serial dependency (for ESP32 features)

```powershell
python -m pip install -r requirements.txt
```

This installs `pyserial==3.5`. Sleep/Wake playback and scheduling continue to work without it.

### 4. Create configuration and add music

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

### 5. Test a manual trigger

```powershell
python -m roomcore trigger sleep
python -m roomcore trigger wake
python -m roomcore stop
```

`trigger sleep` and `trigger wake` each select **one** random track, play it once from start to finish, then exit. `stop` requests that active playback stop, including playback owned by a running scheduler in another terminal.

### 6. Run the scheduler

```powershell
python -m roomcore start
```

`start` runs in the foreground until `Ctrl+C`. At each due local time it picks one random track from that mode's folder and plays it once. Keep the terminal/process running to receive scheduled events.

## ESP32 setup: Thonny firmware upload and COM port

The firmware is in `firmware/esp32/main.py` and its detailed instructions are in `firmware/esp32/README.md`.

### Upload firmware from the laptop with Thonny

1. Connect the ESP32 to the laptop with a USB data cable.
2. In Thonny, choose **Run > Configure interpreter > MicroPython (ESP32)** and select the ESP32 serial port.
3. If the board has no MicroPython firmware, use **Tools > Options > Interpreter > Install or update firmware** to install a MicroPython ESP32 build.
4. Open `firmware/esp32/main.py` in Thonny.
5. Choose **File > Save copy... > MicroPython device** and save it as `main.py` in the device root. Overwrite an existing `main.py` if asked.
6. Reset the ESP32 (or reconnect USB). MicroPython starts `main.py` automatically at boot.
7. Close Thonny or disconnect its serial session before running RoomCore device commands. Only one program can hold a COM port at a time.

No Wi-Fi configuration, sensors, relays, or extra libraries are needed on the ESP32.

### Configure the COM port

Find the ESP32 port in Windows **Device Manager > Ports (COM & LPT)** (for example `COM3` or `COM4`). The port can change after reconnecting USB or plugging into a different USB port. RoomCore does not assume a fixed COM port.

Add or edit the `serial` section in `config.local.json` on the machine that talks to the ESP32:

```json
{
  "serial": {
    "enabled": true,
    "port": "COM3",
    "baud_rate": 115200,
    "timeout": 1.0,
    "startup_delay": 2.0
  }
}
```

You can also override the configured port for one command with `--port`, for example:

```powershell
python -m roomcore device test --port COM4
python -m roomcore device status --port COM4
```

`--port` overrides `serial.port` and enables that one command even if `serial.enabled` is `false` in the configuration. `serial.enabled` must be `true` for device commands without `--port`.

### Test the connection

```powershell
python -m roomcore device test
python -m roomcore device status
```

Expected successful `device test` output:

```text
Pong OK: device=ESP32, id=1, type=pong
```

Expected `device status` output when disabled and when connected:

```text
Serial enabled: no
Port: not configured
Baud rate: 115200
Timeout: 1s
Connection: disabled
```

```text
Serial enabled: yes
Port: COM3
Baud rate: 115200
Timeout: 1s
Connection: connected (device=ESP32, id=1)
```

`device status` reports configuration even when the device is unavailable; if connecting/pinging fails it prints `Connection: unavailable (...)` and returns exit code `1`. `device test` returns exit code `1` with a clear `error: ...` message on disabled/missing ports, timeouts (including when only boot text, malformed lines, or non-matching responses arrive), disconnects, or a missing pySerial installation.

### Protocol

Newline-delimited JSON, one JSON object per line:

- Host request: `{"type":"ping","id":1}\n`
- ESP32 response: `{"type":"pong","id":1,"device":"ESP32"}\n`

RoomCore validates the response type (`pong`), matching integer request id, and device identity (`ESP32`). Non-JSON boot/malformed lines and non-matching responses are ignored while RoomCore keeps reading until a valid matching pong arrives or the configured timeout expires. The protocol helpers in `roomcore/devices/protocol.py` are reusable for future command types. The firmware ignores malformed and unknown messages and keeps listening without crashing.

### Serial behavior and safety limits

- Baud rate defaults to **115200**.
- After opening/reopening the port, the adapter waits `serial.startup_delay` (default **2.0s**) before the first request so the ESP32 can boot after USB auto-reset; this wait happens once per connection. Boot logs, empty lines, malformed/non-JSON lines, and non-matching responses are then ignored until a valid matching pong arrives or the response deadline expires.
- The adapter uses configurable read/write timeouts (`serial.timeout`, default **1.0s**) and an overall response deadline, so a missing or disconnected device cannot block RoomCore indefinitely. Total bounded time per connection attempt is at most `startup_delay + timeout` (default about **3s**).
- On open failure, write/read error, or timeout, the adapter closes the port and reports a `DeviceError`; a later request attempts a fresh connection and clears stale input. Non-JSON boot/malformed lines and responses that do not match the expected pong/id are skipped until a valid response arrives or the timeout expires.
- Device commands are separate from the scheduler and audio backend, and they do not modify playback state or active audio.
- pySerial is imported lazily; without it, core RoomCore features still run and device commands report that pySerial is not installed.

## Mini PC installation, update, and startup (Windows 8.1, Python 3.11.9)

Replace `C:\RoomCore` with your chosen checkout path. These are generic commands; no machine-specific path is stored in the repository.

First install or update the repository and Python dependency:

```powershell
cd C:\RoomCore
git clone https://github.com/kingtiger369/RoomCore.git .
# On an existing checkout, update instead of cloning:
# git pull --ff-only
py -3.11 --version
py -3.11 -m pip install -r requirements.txt
py -3.11 -m unittest discover -s tests -v
Copy-Item config.example.json config.local.json
# Copy personal MP3/WAV files into music\sleep\ and music\wake\.
# Edit config.local.json for times, volumes, music folders, and serial.port/COM port.
py -3.11 -m roomcore status
py -3.11 -m roomcore trigger sleep
py -3.11 -m roomcore device test --port COM3
py -3.11 -m roomcore device status
py -3.11 -m roomcore start
```

Notes for the mini PC:

- Firmware is uploaded to the ESP32 from the laptop with Thonny; the mini PC only needs the ESP32 connected by USB and `pyserial` installed. GitHub is used to get the RoomCore code (including `firmware/esp32/main.py`) onto the mini PC.
- The mini PC does not need Thonny or the Arduino IDE.
- Use Device Manager on the mini PC to find the ESP32 COM port, then put that port in `config.local.json` or pass `--port`. Do not assume the laptop's COM number is the same.
- The scheduler state file defaults to `%LOCALAPPDATA%\RoomCore\state.json` on Windows. The stop marker is written next to it as `state.json.stop` and consumed by the running scheduler/trigger loop.

For automatic scheduler startup, create a Windows Task Scheduler task that starts at logon (or a shortcut in the Startup folder) with:

- **Working directory / Start in**: `C:\RoomCore`
- **Program**: `py.exe` (or the full path to `python.exe`)
- **Arguments**: `-3.11 -m roomcore --config C:\RoomCore\config.local.json start`

To stop audio playback on the mini PC from another terminal:

```powershell
cd C:\RoomCore
py -3.11 -m roomcore stop
```

Notes for reliable operation:

- The PC must be awake and logged in (for the logon task) at the scheduled time. If the PC is off, asleep, or the scheduler was not running at the scheduled time, the event is skipped, not replayed later.
- Run only **one** scheduler instance at a time; there is no cross-process scheduler lock.
- If audio playback is interrupted by `Ctrl+C` in the scheduler terminal, RoomCore stops the current playback.
- Close Thonny/serial terminals before using `device test` or `device status` on the same COM port.

## CLI reference

Global options must appear before the subcommand:

```text
python -m roomcore [--config PATH] [--state PATH] status
python -m roomcore [--config PATH] [--state PATH] plan {sleep,wake}
python -m roomcore [--config PATH] [--state PATH] start
python -m roomcore [--config PATH] [--state PATH] trigger {sleep,wake}
python -m roomcore [--config PATH] [--state PATH] stop
python -m roomcore [--config PATH] [--state PATH] device test [--port PORT]
python -m roomcore [--config PATH] [--state PATH] device status [--port PORT]
```

- `status` shows the platform adapter, config path, state path, serial configuration summary, active mode, persisted last-triggered dates, schedule times, music folders, legacy track paths, and effective volumes. It does not write state.
- `plan sleep` and `plan wake` validate a mode and print one randomly selected track and its effective volume without playing audio or writing state.
- `start` runs the daily Sleep/Wake scheduler until interrupted.
- `trigger sleep` / `trigger wake` manually plays one random track once and waits for completion; they do not update scheduled `last_triggered` dates.
- `stop` writes a stop request and asks the local audio backend to stop playback; a running scheduler/trigger loop consumes the request and stops within about one second.
- `device test` connects once, sends `{"type":"ping","id":1}`, validates the `pong` response, closes the port, and exits.
- `device status` reports serial settings and, when enabled/configured, performs a bounded ping to report connected/unavailable status. `--port` overrides the configured port for that command.
- `--config` defaults to `config.local.json` in the current directory.
- `--state` defaults to `<platform user data directory>/state.json`.
- Errors such as a missing folder, empty music folder, unsupported format, invalid config, playback failure, disabled/missing serial port, or a serial timeout (if no valid matching response arrives) print a clear `error: ...` message and exit with code `1`.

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
  },
  "serial": {
    "enabled": false,
    "port": null,
    "baud_rate": 115200,
    "timeout": 1.0,
    "startup_delay": 2.0
  }
}
```

Rules for Sleep/Wake (unchanged and backward compatible):

- `time` is the daily local time in 24-hour `HH:MM` format (`00:00`-`23:59`). Defaults: Sleep `20:15`, Wake `04:20`. Schedules cross midnight normally.
- `music_dir` is an optional string folder path or `null`/blank. When omitted, it defaults to `<config directory>/music/sleep` or `<config directory>/music/wake`. Relative paths resolve relative to the directory containing the configuration file, not the current working directory. A `null` or blank value disables folder scanning for that mode.
- Supported audio files are `.mp3` and `.wav` (case-insensitive). Other files in the music folder are ignored.
- `track` is still accepted for backward compatibility: a string path, `null`, or omitted. When the mode's music folder contains supported files, the folder is used. When it has none, the configured legacy `track` file is used if present and supported. Relative track paths resolve relative to the configuration file directory.
- `volume` must be an integer from `0` to `100` inclusive. Strings, floats, booleans, and out-of-range values are rejected. Defaults: Sleep `30`, Wake `20`.
- Missing mode sections or missing fields fall back to defaults. Unknown keys are rejected.
- If the configuration file does not exist, defaults are used (including default music folders relative to that path's directory and default times/volumes).
- **Wake volume is always capped at 30%**, even if the configuration requests a higher value. The cap is applied in `WakeModule` so it cannot be bypassed by a hand-edited config. `status`, `plan`, and `trigger wake` show/use the effective volume.

Rules for `serial` (optional, backward compatible):

- The entire `serial` section may be omitted; an older config with only `sleep`/`wake` remains valid. Missing serial fields use defaults.
- `enabled` must be a JSON boolean (`true`/`false`). Default `false`. Device commands without `--port` refuse to connect while disabled.
- `port` is a string such as `"COM3"` or `null`/blank. Default `null` (no fixed COM port assumed). Leading/trailing whitespace is stripped. `--port` on `device test`/`device status` overrides it for that command.
- `baud_rate` must be an integer from `1` to `4000000`. Default `115200` (the firmware's fixed baud rate).
- `timeout` must be a number greater than `0` and at most `60` seconds. Default `1.0`; used as both serial read/write timeout and response deadline.
- `startup_delay` must be a number from `0` to `60` seconds. Default `2.0`; after opening/reopening the port, RoomCore waits this long for ESP32 auto-reset and MicroPython startup before sending the first request, then ignores boot/malformed lines while waiting up to `timeout` for the matching response. Set `0` to disable the startup wait (for example, if auto-reset is disabled).
- Unknown serial keys and wrong types are rejected. Configuration files are read as UTF-8; a UTF-8 byte-order mark is accepted.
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
- Serial device commands do not write scheduler/playback state.

`.gitignore` excludes local configuration, `.env` files, keys, personal audio extensions, the root `audio/` directory, personal files inside `music/sleep/` and `music/wake/` (while keeping `.gitkeep` and the folders), runtime state and stop markers, Python caches, virtual environments, and common editor files.

## Tests

Tests use only the Python standard library (`unittest`); `pytest` is not required, and serial tests use fake transports so no ESP32 hardware is needed.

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

- Configuration defaults, times, music directories, serial defaults/validation, legacy track compatibility, path resolution, UTF-8 BOM handling, and rejection of invalid fields/times/paths/serial settings.
- Music folder scanning for MP3/WAV (case-insensitive), ignoring unsupported files, empty/missing folders, random single selection, and legacy fallback.
- Sleep planning, Wake volume capping, missing tracks/files, unsupported legacy formats, and invalid volumes.
- Engine activation order, event publication, state persistence, preserving `last_triggered`, manual stop, playback completion, and failure behavior using fake audio.
- Scheduler due-time triggers, single playback without looping, duplicate prevention across ticks and restarts, midnight crossing, missed events after downtime, stale events past the grace period, Sleep/Wake switching, empty-folder/playback errors without crashing, and stop requests.
- Windows MCI backend command construction, volume mapping, ID3v2 tag stripping, temporary-copy cleanup, MP3/WAV handling, playback replacement, completion, stop, and error handling using a fake MCI interface.
- Optional real Windows audio playback/completion/stop with a generated WAV (and manual verification with a tagged MP3 on the development laptop).
- Newline-delimited JSON protocol encoding/decoding, malformed/non-object/invalid-UTF-8 rejection, ping request building, pong validation, response type/id/device checks, and request-id validation.
- Serial adapter behavior with mocked serial communication: disabled/portless config, baud/port/timeout forwarding, ESP32 startup delay once per connection, ping/pong writes, multi-request IDs, ignored boot/empty/malformed/non-matching lines before a valid pong, timeout, disconnected factory, read/write disconnect, reset failure, cleanup, reconnection, `--port` override behavior, lazy pySerial loading, missing pySerial error, and nonexistent COM-port error.
- ESP32 firmware ping/pong handling, request-id preservation, malformed/unknown line handling, and non-dict message handling via importing the firmware functions without running its infinite loop.
- Event subscription, delivery order, and unsubscription.
- Atomic state round-trips, legacy state loading, `last_triggered` validation, and malformed state rejection.
- Windows and POSIX user data directory selection.
- CLI `status`, `plan`, `start`, `trigger`, `stop`, `device test`, `device status`, help output, and clean error reporting with mocked audio/serial where needed.
- Parsing every Python source file (RoomCore, tests, and `firmware/esp32/main.py`) with Python 3.8 grammar rules.

## Windows 8.1 and Python 3.11.9 compatibility

Compatibility choices:

- Core audio/scheduling/CLI use only the Python standard library.
- Serial communication uses pinned **`pyserial==3.5`**, a pure-Python wheel with Windows and Python 3.x support; it is imported lazily only for device commands.
- No Python 3.9+ syntax or APIs in the code: no built-in generic annotations, no `X | Y` union types, no structural pattern matching, no `removeprefix`/`removesuffix`, and no `zoneinfo`.
- `from __future__ import annotations` is not relied upon.
- Filesystem work uses `pathlib`; OS-specific directory conventions are isolated in `roomcore/platform/`; the Windows audio adapter is isolated in `roomcore/audio/windows_mci.py`; serial I/O is isolated in `roomcore/devices/serial_adapter.py`.
- The audio backend uses only Windows built-in APIs (`winmm.dll`, MCI `mpegvideo` device) available on Windows 8.1 and later.
- The ESP32 firmware uses only MicroPython built-ins (`sys`, `time`, `ujson`/`json`) and USB serial, with no Wi-Fi or extra libraries.
- The test suite parses all Python sources with `ast.parse(..., feature_version=(3, 8))` as a grammar guard.

Verification status and limits:

- **Verified on the development laptop**: Windows 10, Python **3.11.9**, full test suite passing, optional real-hardware WAV playback/completion/stop test passing, a real tagged MP3 playing through the audio backend, and an end-to-end real `trigger sleep` CLI run with a WAV file. Laptop audio device: Realtek High Definition Audio with Windows audio services running.
- **Verified for serial dependency**: `pyserial==3.5` was installed into an isolated temporary directory on the laptop (removed afterward) and imported under Python 3.11.9; attempting a nonexistent COM port produced a clean `DeviceUnavailableError`. No global package installation was left behind.
- **Not tested with real ESP32 hardware**: no ESP32 or real COM-port ping/pong exchange was performed. Serial adapter and firmware tests are mocked/unit tests only. Real ESP32 verification is still required using the Thonny upload and `device test` steps above.
- **Not yet verified**: real execution on the Windows 8.1 mini PC or its audio/serial hardware. The mini PC has not been inspected or modified. Windows 8.1 has the required `winmm.dll`/MCI API and pySerial supports Windows in principle, but actual audio/COM-port behavior on that hardware still needs to be tested.
- **Not yet executed under a real Python 3.8 interpreter**: the development environment has Python 3.11.9 only; Python 3.8 compatibility is checked by grammar parsing and standard-library choices, not by running the suite under 3.8. The target runtime is Python 3.11.9.
