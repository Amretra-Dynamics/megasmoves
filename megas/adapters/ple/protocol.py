# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""PLE serve protocol v1 constants, validation, and Streamable HTTP URL policy.

Matches `google-research/ple` (`docs/protocol.md`, `kit/protocol.py`, commit
`40357c967e22240509792623c54ffd4a61e044d3`).
"""

from __future__ import annotations

import json
import math
import re
from typing import Any
import urllib.parse

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 16 << 20
MAX_WRITE_BYTES = 10_000_000
MAX_HTTP_BYTES = 10_000_000
MAX_READ_BYTES = 10_000_000
WRITE_CHUNK_BYTES = 4 << 20
MAX_IN_FLIGHT = 8
MAX_TIMEOUT_SEC = 600
MAX_FINAL_CHARS = 1_000_000
MAX_LOG_CHARS = 20_000
MAX_ID_CHARS = 128
MAX_COUNT = (1 << 53) - 1
HTTP_METHODS = ("GET", "POST", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS")


class PLEProtocolError(Exception):
    """Raised when a local request would violate the PLE v1 protocol or returns ok: false."""


class SessionCancelled(Exception):
    """Raised when the evaluator sends cancel or closes the WebSocket."""


def validate_text(label: str, value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise PLEProtocolError(f"{label} must be a non-empty string")
    if "\x00" in value:
        raise PLEProtocolError(f"{label} contains a NUL byte")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise PLEProtocolError(f"{label} contains invalid UTF-8 (unpaired surrogate)") from None
    return value


def clamp_timeout(value: Any, default: int = 120, cap: int = MAX_TIMEOUT_SEC) -> int:
    if value is None:
        return min(default, cap)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PLEProtocolError("timeout_sec must be a finite number")
    if isinstance(value, float) and not math.isfinite(value):
        raise PLEProtocolError("timeout_sec must be a finite number")
    return min(max(1, int(value)), cap)


def positive_int(value: Any, default: int = 0, cap: int | None = None) -> int:
    number = 0.0
    if isinstance(value, int) and not isinstance(value, bool):
        number = float(value) if value < 1e300 else float(MAX_COUNT)
        if 0 <= value <= MAX_COUNT:
            return value if cap is None else min(value, cap)
    elif not isinstance(value, bool):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return default
    if not math.isfinite(number) or number <= 0:
        return default
    out = min(math.ceil(number), MAX_COUNT)
    return out if cap is None else min(out, cap)


def serialize_frame(message: dict[str, Any]) -> str:
    frame = json.dumps(message, allow_nan=False)
    if len(frame) > MAX_FRAME_BYTES:
        raise PLEProtocolError(
            f"{message.get('type', 'frame')} exceeds 16 MiB limit ({len(frame)} bytes)"
        )
    return frame


def truncate_final(text: str) -> str:
    if len(text) <= MAX_FINAL_CHARS:
        return text
    return text[:MAX_FINAL_CHARS] + "\n[... truncated at protocol 1 MiB limit]"


def mcp_allows(url: str, servers: list[dict[str, Any]]) -> bool:
    """Validate URL matches an authorized task MCP server without traversal tricks."""
    try:
        path = urllib.parse.urlsplit(url).path
    except ValueError:
        return False
    decoded = urllib.parse.unquote(path)
    if (
        re.search(r"%2f|%5c|\\", path, re.IGNORECASE)
        or ";" in decoded
        or {".", ".."} & set(decoded.split("/"))
    ):
        return False
    for server in servers:
        base = str(server.get("url") or "")
        if base and (
            url == base
            or ("?" not in base and url.startswith(base + "?"))
            or url.startswith(base.rstrip("/") + "/")
        ):
            return True
    return False
