"""Reusable newline-delimited JSON protocol helpers for RoomCore devices."""

import json
from collections.abc import Mapping as MappingABC
from typing import Any, Dict, Mapping, Union

from roomcore.errors import DeviceProtocolError

DEFAULT_BAUD_RATE = 115200
ESP32_DEVICE_NAME = "ESP32"


def encode_message(message: Mapping[str, Any]) -> bytes:
    """Encode *message* as one compact newline-delimited UTF-8 JSON line."""
    if not isinstance(message, MappingABC):
        raise DeviceProtocolError("Protocol message must be a JSON object.")
    try:
        text = json.dumps(
            dict(message), ensure_ascii=False, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise DeviceProtocolError(
            "Could not encode protocol message: {0}".format(exc)
        ) from None
    return (text + "\n").encode("utf-8")


def decode_message(line: Union[bytes, bytearray, str]) -> Dict[str, Any]:
    """Decode one JSON protocol line, rejecting malformed or non-object data."""
    if isinstance(line, (bytes, bytearray)):
        try:
            text = bytes(line).decode("utf-8")
        except UnicodeDecodeError:
            raise DeviceProtocolError(
                "Protocol message is not valid UTF-8."
            ) from None
    elif isinstance(line, str):
        text = line
    else:
        raise DeviceProtocolError("Protocol message must be text or bytes.")

    stripped = text.strip()
    if not stripped:
        raise DeviceProtocolError("Protocol message is empty.")
    try:
        data = json.loads(stripped)
    except (TypeError, ValueError) as exc:
        raise DeviceProtocolError(
            "Malformed JSON protocol message: {0}".format(exc)
        ) from None
    if not isinstance(data, dict):
        raise DeviceProtocolError("Protocol message must be a JSON object.")
    return data


def build_ping_request(request_id: int) -> Dict[str, Any]:
    """Build a ping request with an integer request id."""
    if isinstance(request_id, bool) or not isinstance(request_id, int):
        raise DeviceProtocolError("Request id must be an integer.")
    return {"type": "ping", "id": request_id}


def validate_response_id(response: Mapping[str, Any], request_id: int) -> None:
    """Ensure a response carries the same integer id as its request."""
    if not isinstance(response, MappingABC):
        raise DeviceProtocolError("Response must be a JSON object.")
    if isinstance(request_id, bool) or not isinstance(request_id, int):
        raise DeviceProtocolError("Request id must be an integer.")
    response_id = response.get("id")
    if (
        isinstance(response_id, bool)
        or not isinstance(response_id, int)
        or response_id != request_id
    ):
        raise DeviceProtocolError(
            "Response id {0!r} did not match request id {1!r}.".format(
                response_id, request_id
            )
        )


def validate_pong(
    response: Mapping[str, Any],
    request_id: int,
    expected_device: str = ESP32_DEVICE_NAME,
) -> Dict[str, Any]:
    """Validate a ping response's type, matching id, and device identity."""
    if not isinstance(response, MappingABC):
        raise DeviceProtocolError("Response must be a JSON object.")
    response_type = response.get("type")
    if response_type != "pong":
        raise DeviceProtocolError(
            "Expected response type 'pong', got {0!r}.".format(response_type)
        )
    validate_response_id(response, request_id)
    device = response.get("device")
    if device != expected_device:
        raise DeviceProtocolError(
            "Expected device {0!r}, got {1!r}.".format(expected_device, device)
        )
    return dict(response)
