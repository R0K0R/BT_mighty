"""Runtime guard for the one real platform/version gap this project has: the
stdlib socket module's AF_BLUETOOTH/BTPROTO_RFCOMM support only landed on
Windows in CPython 3.9 (bpo-36590); Linux has had it since Python 3.2 via
BlueZ. Rather than fail with a confusing socket error deep in transport.py,
check up front and say so plainly.
"""

from __future__ import annotations

import sys


class UnsupportedPlatformError(RuntimeError):
    pass


def check_supported() -> None:
    if sys.platform == "win32" and sys.version_info < (3, 9):
        raise UnsupportedPlatformError(
            "BT_mighty needs Python 3.9 or newer on Windows: the standard library's "
            "Bluetooth RFCOMM socket support was only added to Windows in Python 3.9 "
            f"(you're running {sys.version_info.major}.{sys.version_info.minor}). "
            "Linux supports Python 3.7+. See README.md for details."
        )
