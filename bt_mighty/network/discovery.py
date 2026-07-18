"""Best-effort local Bluetooth adapter MAC address lookup, so the lobby
screen can display something for others to copy instead of making everyone
dig through OS settings. There's no portable stdlib-only way to query this
(socket.AF_BLUETOOTH only wraps RFCOMM connect/bind/listen, not adapter
enumeration) — so this shells out to OS-specific tools and returns None on
any failure. Callers MUST always show a manual-entry fallback regardless;
this is a convenience, never the only way to find the address.
"""

from __future__ import annotations

import re
import subprocess
import sys
from typing import List, Optional, Tuple


def get_local_bt_address() -> Optional[str]:
    if sys.platform.startswith("linux"):
        return _linux_lookup()
    if sys.platform == "win32":
        return _windows_lookup()
    return None


def _run(cmd: List[str], timeout: float = 3.0) -> Optional[str]:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return result.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None


def _linux_lookup() -> Optional[str]:
    attempts: List[Tuple[List[str], str]] = [
        (["bluetoothctl", "show"], r"Controller\s+([0-9A-Fa-f:]{17})"),
        (["hciconfig"], r"([0-9A-Fa-f:]{17})"),
    ]
    for cmd, pattern in attempts:
        out = _run(cmd)
        if out:
            match = re.search(pattern, out)
            if match:
                return match.group(1).upper()
    return None


def _windows_lookup() -> Optional[str]:
    ps_script = (
        "(Get-CimInstance Win32_PNPEntity | "
        "Where-Object { $_.Name -match 'Bluetooth' -and $_.DeviceID -match '_VID' } | "
        "Select-Object -First 1 -ExpandProperty DeviceID)"
    )
    out = _run(["powershell", "-NoProfile", "-Command", ps_script], timeout=5.0)
    if out:
        match = re.search(r"([0-9A-Fa-f]{2}[:_-]){5}[0-9A-Fa-f]{2}", out)
        if match:
            return match.group(0).replace("_", ":").replace("-", ":").upper()
    return None
