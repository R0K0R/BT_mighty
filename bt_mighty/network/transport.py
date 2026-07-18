"""Socket construction. This is the ONLY module that ever touches transport-
specific socket APIs — everything above it (PeerLink, MeshPeer, RelayNode)
just deals with objects that have `.sendall()`/`.recv()`/`.close()`, so a
Bluetooth RFCOMM socket and a TCP loopback socket are interchangeable here.

`create_tcp_listen_socket`/`create_tcp_connect_socket` are the dev/test
transport (used by --transport tcp and by the automated test suite, since
this sandbox has no Bluetooth hardware). `create_bluetooth_listen_socket`/
`create_bluetooth_connect_socket` (added in a later milestone) are the real
AF_BLUETOOTH/BTPROTO_RFCOMM implementation for actual hardware.
"""

from __future__ import annotations

import socket
from typing import Tuple


def create_tcp_listen_socket(port: int = 0, backlog: int = 8) -> socket.socket:
    """Bind a TCP loopback listening socket. port=0 lets the OS pick a free
    port (read it back via sock.getsockname()[1])."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    sock.listen(backlog)
    return sock


def create_tcp_connect_socket(address: Tuple[str, int]) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(address)
    return sock


# There's no SDP/discovery in this project (see network/membership.py's
# docstring) — every peer listens on the same pre-agreed RFCOMM channel so
# the only manual step is exchanging Bluetooth MAC addresses, not channels.
DEFAULT_RFCOMM_CHANNEL = 4


def create_bluetooth_listen_socket(channel: int = DEFAULT_RFCOMM_CHANNEL, backlog: int = 8) -> socket.socket:
    """Bind an RFCOMM listening socket. Requires Python 3.9+ on Windows (see
    version_check.py); Linux has had this via BlueZ since Python 3.2. Both
    devices must already be OS-level Bluetooth-paired beforehand — this
    project does no pairing or SDP advertising of its own."""
    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    sock.bind((socket.BDADDR_ANY, channel))
    sock.listen(backlog)
    return sock


def create_bluetooth_connect_socket(address: Tuple[str, int]) -> socket.socket:
    """address = (peer_bluetooth_mac_address, rfcomm_channel)."""
    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    sock.connect(address)
    return sock
