"""One direct connection to a mesh neighbor: a blocking reader thread that
only ever pushes parsed messages to a callback (never touches game state or
a GUI widget directly — see mesh_peer.py's inbound queue), plus a synchronous
send() for the main thread to call.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from bt_mighty.network.framing import MessageFramer


class PeerLink:
    def __init__(
        self,
        sock,
        on_message: Callable[[dict], None],
        on_closed: Optional[Callable[[], None]] = None,
    ):
        self._sock = sock
        self._framer = MessageFramer(sock)
        self._on_message = on_message
        self._on_closed = on_closed
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._reader_loop, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def send_dict(self, obj: dict) -> None:
        """Called synchronously from the main thread (via RelayNode/MeshPeer)."""
        try:
            self._framer.send(obj)
        except OSError:
            pass  # link is dead; on_closed will fire (or already has) via the reader thread

    def close(self) -> None:
        self._stop.set()
        try:
            self._sock.shutdown(2)
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass

    def _reader_loop(self) -> None:
        try:
            for msg in self._framer.recv_messages():
                if self._stop.is_set():
                    break
                self._on_message(msg)
        except OSError:
            pass
        finally:
            if self._on_closed is not None:
                self._on_closed()
