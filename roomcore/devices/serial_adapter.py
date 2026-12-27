"""Timeout-bounded serial transport using pySerial when real I/O is needed."""

import time
from collections.abc import Mapping as MappingABC
from dataclasses import replace
from typing import Any, Callable, Dict, Mapping, Optional

from roomcore.config.manager import SerialConfig
from roomcore.devices.protocol import (
    build_ping_request,
    decode_message,
    encode_message,
    validate_pong,
    validate_response_id,
)
from roomcore.errors import (
    DeviceError,
    DeviceProtocolError,
    DeviceTimeoutError,
    DeviceUnavailableError,
)

_READ_POLL_SECONDS = 0.01


def _open_pyserial(
    port: str, baudrate: int, timeout: float, write_timeout: float
) -> Any:
    """Import pySerial lazily and open one serial port."""
    try:
        import serial
    except ImportError:
        raise DeviceUnavailableError(
            "pySerial is not installed. Install requirements.txt with: "
            "python -m pip install -r requirements.txt"
        ) from None
    try:
        return serial.Serial(
            port=port,
            baudrate=baudrate,
            timeout=timeout,
            write_timeout=write_timeout,
        )
    except Exception as exc:
        raise DeviceUnavailableError(
            "Could not open serial port {0}: {1}".format(port, exc)
        ) from None


class SerialDevice:
    """One configurable serial connection with lazy connect and safe reconnect."""

    def __init__(
        self,
        config: SerialConfig,
        serial_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._config = config
        self._serial_factory = serial_factory
        self._serial: Optional[Any] = None

    @property
    def enabled(self) -> bool:
        return self._config.enabled

    @property
    def port(self) -> Optional[str]:
        return self._config.port

    @property
    def baud_rate(self) -> int:
        return self._config.baud_rate

    @property
    def timeout(self) -> float:
        return self._config.timeout

    @property
    def startup_delay(self) -> float:
        return self._config.startup_delay

    @property
    def is_connected(self) -> bool:
        if self._serial is None:
            return False
        if not bool(getattr(self._serial, "is_open", True)):
            self._serial = None
            return False
        return True

    def with_port(
        self, port: Optional[str], enabled: Optional[bool] = None
    ) -> "SerialDevice":
        """Return a new adapter with a different port (sharing the factory)."""
        return SerialDevice(
            replace(
                self._config,
                port=port,
                enabled=self._config.enabled if enabled is None else enabled,
            ),
            serial_factory=self._serial_factory,
        )

    def connect(self) -> None:
        """Open the configured port if needed; raise DeviceUnavailableError."""
        if not self._config.enabled:
            raise DeviceUnavailableError(
                "Serial device is disabled in configuration (serial.enabled)."
            )
        if not self._config.port:
            raise DeviceUnavailableError(
                "Serial port is not configured (set serial.port or pass --port)."
            )
        if self.is_connected:
            return

        factory = self._serial_factory or _open_pyserial
        try:
            serial_obj = factory(
                port=self._config.port,
                baudrate=self._config.baud_rate,
                timeout=self._config.timeout,
                write_timeout=self._config.timeout,
            )
        except DeviceError:
            self._serial = None
            raise
        except Exception as exc:
            self._serial = None
            raise DeviceUnavailableError(
                "Could not open serial port {0}: {1}".format(
                    self._config.port, exc
                )
            ) from None

        self._serial = serial_obj
        try:
            # Opening an ESP32 serial port can auto-reset the board. Give the
            # bootloader and MicroPython firmware time to become ready before
            # the first request is sent, then discard any startup output.
            if self._config.startup_delay > 0:
                time.sleep(self._config.startup_delay)
            reset = getattr(serial_obj, "reset_input_buffer", None)
            if callable(reset):
                reset()
        except Exception as exc:
            self.close()
            raise DeviceUnavailableError(
                "Could not initialize serial port {0}: {1}".format(
                    self._config.port, exc
                )
            ) from None

    def close(self) -> None:
        """Close any open port. Safe to call repeatedly."""
        serial_obj = self._serial
        self._serial = None
        if serial_obj is not None:
            try:
                serial_obj.close()
            except Exception:
                pass

    def ping(self, request_id: int = 1, timeout: Optional[float] = None) -> Dict[str, Any]:
        """Send a ping and wait for a matching ESP32 pong response."""
        request = build_ping_request(request_id)
        return self._exchange(
            request,
            timeout=timeout,
            validator=lambda response: validate_pong(response, request_id),
        )

    def request(
        self, message: Mapping[str, Any], timeout: Optional[float] = None
    ) -> Dict[str, Any]:
        """Send one JSON message and return its matching decoded response.

        If the request includes an ``id``, non-JSON lines and responses with a
        different id are ignored until a matching response arrives or timeout.
        Timeouts and disconnects close the port so a later call can reconnect
        cleanly from a fresh input buffer.
        """
        return self._exchange(message, timeout=timeout)

    def _exchange(
        self,
        message: Mapping[str, Any],
        timeout: Optional[float] = None,
        validator: Optional[Callable[[Mapping[str, Any]], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        payload = encode_message(message)
        request_id = message.get("id") if isinstance(message, MappingABC) else None
        self.connect()

        wait_seconds = self._config.timeout if timeout is None else timeout
        if (
            isinstance(wait_seconds, bool)
            or not isinstance(wait_seconds, (int, float))
            or wait_seconds <= 0
        ):
            self.close()
            raise DeviceTimeoutError("Serial timeout must be greater than 0.")

        deadline = time.monotonic() + float(wait_seconds)
        try:
            self._reset_input_buffer()
            serial_obj = self._serial
            if serial_obj is None:
                raise DeviceUnavailableError("Serial port is not connected.")
            serial_obj.write(payload)
            flush = getattr(serial_obj, "flush", None)
            if callable(flush):
                flush()
            return self._read_response(
                deadline,
                float(wait_seconds),
                request_id=request_id,
                validator=validator,
            )
        except DeviceError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise DeviceUnavailableError(
                "Serial communication with {0} failed: {1}".format(
                    self._config.port, exc
                )
            ) from None

    def _reset_input_buffer(self) -> None:
        serial_obj = self._serial
        if serial_obj is None:
            return
        reset = getattr(serial_obj, "reset_input_buffer", None)
        if callable(reset):
            reset()

    def _read_response(
        self,
        deadline: float,
        wait_seconds: float,
        request_id: Optional[int] = None,
        validator: Optional[Callable[[Mapping[str, Any]], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        serial_obj = self._serial
        if serial_obj is None:
            raise DeviceUnavailableError("Serial port is not connected.")
        while True:
            if time.monotonic() >= deadline:
                raise DeviceTimeoutError(
                    "Timed out after {0:g}s waiting for response from {1}.".format(
                        wait_seconds, self._config.port
                    )
                )
            raw = serial_obj.readline()
            if not raw:
                time.sleep(_READ_POLL_SECONDS)
                continue
            try:
                response = decode_message(raw)
            except DeviceProtocolError:
                continue
            if validator is not None:
                try:
                    return validator(response)
                except DeviceProtocolError:
                    continue
            if request_id is not None:
                try:
                    validate_response_id(response, request_id)
                except DeviceProtocolError:
                    continue
            return response
