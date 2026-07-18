"""Newline-delimited JSON framing over any stream socket (TCP or Bluetooth
RFCOMM — both are plain byte streams with no built-in message boundaries).
"""

from __future__ import annotations

import json
from typing import Iterator


class MessageFramer:
    def __init__(self, sock):
        self._sock = sock
        self._buf = b""

    def send(self, obj: dict) -> None:
        data = json.dumps(obj, separators=(",", ":")).encode("utf-8") + b"\n"
        self._sock.sendall(data)

    def recv_messages(self) -> Iterator[dict]:
        """Blocks on the underlying socket, yielding one dict per complete
        line. Returns (stops iteration) when the peer closes the connection."""
        while True:
            newline_index = self._buf.find(b"\n")
            while newline_index == -1:
                chunk = self._sock.recv(4096)
                if not chunk:
                    return
                self._buf += chunk
                newline_index = self._buf.find(b"\n")
            line, self._buf = self._buf[:newline_index], self._buf[newline_index + 1:]
            if line:
                yield json.loads(line.decode("utf-8"))
